"""«Живые сцены»: от сценария к кадрам с персонажем, губами под голос и титрами.

Этапы (у каждого — доля прогресса и оценка оставшегося времени):
  1. описания кадров (LLM, кэш по тексту сцен);
  2. озвучка сцен (кэш по тексту и голосу) — нужна до липсинка;
  3. кадры сцен: облако NVIDIA или своя видеокарта (кэш по описанию, seed и персонажу —
     смена голоса или музыки кадры не перерисовывает). Если у персонажа выбран «портрет»
     (вкладка «Генерация»), он — референс персонажа (IP-Adapter / FLUX.2 klein) вместо плоского
     рисунка, его описание идёт в промпты, а картинка — в ключ кэша;
  4. губы под голос: MuseTalk на своей видеокарте (кэш по кадру и звуку);
  5. время слов для субтитров: Groq Whisper (если включено) или равномерно по длине слов.
Дальше обычный render_video с backdrop/overlay из compose.py.

Если что-то из этого невозможно (нет NVIDIA, нет модуля, не хватило памяти), поднимается
LiveUnavailable с человеческим текстом — ядро тогда собирает обычный 2D-ролик и показывает
этот текст рядом с кнопкой «Повторить». Отдельные сцены без кадра/губ не ломают ролик.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
from PIL import Image

from ..config import ProjectLive
from ..script import Script, speech_text
from .catalog import LiveModels
from .compose import LiveBackdrop, LiveOverlay, SceneVisual, even_words
from .gpu import GpuCache
from .lipsync import LipsyncFailed, MuseTalkLite, face_box
from .local_flux import MIN_RAM_MB, LocalFlux, deps_problem, total_ram_mb
from .local_sd import H, W, LocalSD, StillJob
from .prompts import NEGATIVE, full_prompt, scene_prompts, stable_seed
from .vram import Cancelled, LiveUnavailable, Quirks

log = logging.getLogger("clipfactory.live")

DEPS = ("torch", "diffusers", "transformers", "accelerate", "safetensors", "peft")
# доли общего прогресса подготовки (остальное — сборка видео)
STAGES = [("prompts", "Описания кадров", 0.03), ("voice", "Озвучка сцен", 0.07), ("stills", "Кадры сцен", 0.45),
          ("lips", "Губы под голос", 0.33), ("words", "Субтитры", 0.02)]
PREP_SHARE = 0.85
# априорные секунды на единицу работы (уточняются по факту); это оценки, не замеры.
# Значения разнородные (числа и словари по профилю), поэтому Any — как PRIOR в character/generate.py
PRIOR: dict[str, Any] = {"4gb": {"still": 40.0, "lips_per_s": 35.0}, "6gb+": {"still": 12.0, "lips_per_s": 12.0},
                         "cloud": {"still": 6.0}, "voice": 2.0, "render_per_s": 1.2,
                         "flux": {"4gb": 75.0, "6gb+": 20.0}}   # FLUX.2 klein NF4, 4 шага — тоже оценки
SD_TAG = "dreamshaper-8+lcm+ipa-plus"
FLUX_TAG = "flux2-klein-4b-nf4+ref"
ENGINE_NAMES = {"sd15": "«Быстро» (SD 1.5)", "flux2_klein": "«Высокое качество» (FLUX.2 klein)"}


def deps_installed() -> bool:
    for n in DEPS:
        try:
            if importlib.util.find_spec(n) is None:
                return False
        except (ImportError, ValueError):
            return False
    return True


def _sha(*parts) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8"))
        h.update(b"|")
    return h.hexdigest()[:20]


def file_sha(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:20]


def fit_9x16(img: Image.Image, w: int = W, h: int = H) -> Image.Image:
    img = img.convert("RGB")
    k = max(w / img.width, h / img.height)
    r = img.resize((max(w, round(img.width * k)), max(h, round(img.height * k))), Image.Resampling.LANCZOS)
    x0, y0 = (r.width - w) // 2, (r.height - h) // 2
    return r.crop((x0, y0, x0 + w, y0 + h))


@dataclass
class Progress:
    cb: Callable[[float, str, Optional[float]], None]
    start: float = field(default_factory=time.time)
    stage: str = ""
    base: float = 0.0
    share: float = 0.0
    eta_extra: float = 0.0   # оценка оставшихся этапов, с

    def enter(self, sid: str, eta_extra: float = 0.0) -> None:
        acc = 0.0
        for s, _, sh in STAGES:
            if s == sid:
                self.stage, self.base, self.share = s, acc, sh
                break
            acc += sh
        self.eta_extra = eta_extra
        self._t0 = time.time()
        self.update(0.0, None)

    def update(self, k: float, eta_stage: Optional[float]) -> None:
        label = next((n for s, n, _ in STAGES if s == self.stage), self.stage)
        frac = PREP_SHARE * (self.base + self.share * max(0.0, min(1.0, k)))
        eta = None if eta_stage is None else max(0.0, eta_stage + self.eta_extra)
        self.cb(frac, label, eta)


@dataclass
class LiveResult:
    backdrop: LiveBackdrop
    overlay: LiveOverlay
    recording: Optional[dict]
    notices: list[str]
    backend: str
    engine: str = ""          # sd15 | flux2_klein | "" (только облако)


class LivePipeline:
    def __init__(self, data_dir: Path, models: LiveModels, gpu: GpuCache, keys: Callable[[str], str],
                 cloud_settings: Callable[[], object], cloud_http=None, libs=None,
                 sd_factory: Optional[Callable] = None, lips_factory: Optional[Callable] = None,
                 deps_check: Callable[[], bool] = deps_installed, flux_factory: Optional[Callable] = None,
                 flux_deps: Callable[[], str] = deps_problem, ram_mb: Callable[[], int] = total_ram_mb):
        self.data = Path(data_dir)
        self.cache = self.data / "live" / "cache"
        self.models, self.gpu, self.keys = models, gpu, keys
        self.cloud_settings = cloud_settings
        self.word_timer: Optional[Callable] = None  # main: asr.WordTimer по настройкам
        # main: выбранный «портрет» персонажа (вкладка «Генерация») → (путь к PNG, данные варианта) или None
        self.portrait_of: Optional[Callable[[object], Optional[tuple[Path, dict]]]] = None
        self.quirks = Quirks(self.data)
        self.libs = libs
        self.deps_check = deps_check
        if cloud_http is None:
            from ..cloud import CloudHTTP
            cloud_http = CloudHTTP()
        self.http = cloud_http
        self.sd_factory = sd_factory or (lambda prof, cancel: LocalSD(self.models, prof.id, prof.gpu.name,
                                                                      self.quirks, self.libs, cancel))
        self.flux_factory = flux_factory or (lambda prof, cancel: LocalFlux(self.models, prof.id, prof.gpu.name,
                                                                            self.quirks, self.libs, cancel))
        self.flux_deps, self.ram_mb = flux_deps, ram_mb
        self.lips_factory = lips_factory or (lambda prof, cancel: MuseTalkLite(self.models, self.quirks, prof.gpu.name,
                                                                                prof.id, self.libs, cancel))

    # ---------- что доступно ----------
    def cloud_image_model(self) -> Optional[str]:
        cs = self.cloud_settings()
        probed = list(getattr(cs, "nvidia_image_models", []) or [])
        ok = [m["id"] for m in probed if m.get("available")]
        want = getattr(cs, "nvidia_image_model", "") or ""
        if want and (want in ok or not probed):
            return want
        if ok:
            return ok[0]
        return None if probed else "black-forest-labs/flux.1-schnell"  # ещё не проверяли — пробуем основную

    def availability(self) -> dict:
        prof = self.gpu.get()
        deps = self.deps_check()
        img_pack, lip_pack = self.models.installed("images"), self.models.installed("lipsync")
        flux_pack = self.models.installed("flux")
        flux = self.flux_status(prof, deps, flux_pack)
        nv_key = bool(self.keys("nvidia"))
        cloud_model = self.cloud_image_model() if nv_key else None
        local_images = prof.id != "none" and deps and (img_pack or flux["available"])
        local_lips = prof.id != "none" and deps and lip_pack
        reasons = []
        if prof.id == "none":
            reasons.append(prof.title + " — локально «Живые сцены» не работают.")
        elif not deps:
            reasons.append("Нужен модуль «Живые сцены» (PyTorch с CUDA, diffusers): «Настройки» → «Модули».")
        elif not img_pack and not flux["available"]:
            reasons.append("Скачайте набор «Кадры сцен» в «Настройках» → «Модули».")
        if not nv_key:
            cloud_reason = "Ключ NVIDIA не введён («Настройки» → «Облачные сервисы»)."
        elif not cloud_model:
            cloud_reason = "Ключ NVIDIA проверен, но ни одна модель картинок для него не отвечает."
        else:
            cloud_reason = ""
        return {"profile": prof.id, "gpu": prof.gpu.name, "deps": deps,
                "packs": {"images": img_pack, "lipsync": lip_pack, "flux": flux_pack}, "flux": flux,
                "local_images": local_images, "local_lipsync": local_lips,
                "cloud_images": bool(nv_key and cloud_model), "cloud_model": cloud_model,
                "available": bool(local_images or (nv_key and cloud_model)),
                "reasons": reasons + ([cloud_reason] if cloud_reason else []),
                "local_reason": " ".join(reasons), "cloud_reason": cloud_reason,
                "lipsync_reason": "" if local_lips else (
                    "Губы под голос работают только на своей видеокарте NVIDIA от 4 ГБ с набором «Губы под голос»."
                    if prof.id == "none" or not deps else "Скачайте набор «Губы под голос» в «Модулях».")}

    def flux_status(self, prof, deps: bool, pack: bool) -> dict:
        """Можно ли сейчас «Высокое качество» (FLUX.2 klein) и если нет — почему (по-русски)."""
        ram = self.ram_mb()
        reason = ""
        if prof.id == "none":
            reason = prof.title + " — для FLUX.2 klein нужна NVIDIA от 4 ГБ."
        elif not deps:
            reason = "Нужен модуль «Живые сцены» (PyTorch с CUDA, diffusers): «Настройки» → «Модули»."
        elif self.flux_deps():
            reason = self.flux_deps()
        elif not pack:
            reason = "Скачайте набор «Кадры — высокое качество» (≈4,8 ГБ) в «Настройках» → «Модули»."
        elif ram and ram < MIN_RAM_MB:
            reason = (f"Для FLUX.2 klein нужно от 12 ГБ ОЗУ (части модели ждут своей очереди в памяти), "
                      f"а в компьютере ≈{round(ram / 1024)} ГБ.")
        return {"available": not reason, "reason": reason, "pack": pack, "ram_mb": ram}

    def resolve_engine(self, live: ProjectLive, av: dict) -> tuple[str, Optional[str]]:
        """Какой движок рисует кадры на своей видеокарте и пояснение, если выбранный недоступен."""
        img_pack, flux = av["packs"]["images"], av["flux"]
        if getattr(live, "engine", "sd15") == "flux2_klein":
            if flux["available"]:
                return "flux2_klein", None
            if img_pack:
                return "sd15", (f"«Высокое качество» (FLUX.2 klein) сейчас недоступно: {flux['reason']} "
                                "Кадры нарисованы в режиме «Быстро» (SD 1.5).")
            raise LiveUnavailable(flux["reason"])
        if img_pack:
            return "sd15", None
        if flux["available"]:
            return "flux2_klein", ("Набор «Кадры сцен» (SD 1.5) не скачан — кадры нарисованы в режиме "
                                   "«Высокое качество» (FLUX.2 klein), это медленнее.")
        raise LiveUnavailable("Скачайте набор «Кадры сцен» в «Настройках» → «Модули».")

    def choose_backend(self, live: ProjectLive, av: dict) -> str:
        if live.backend == "local":
            if not av["local_images"]:
                raise LiveUnavailable(av["local_reason"] or "Своя видеокарта недоступна для «Живых сцен».")
            return "local"
        if live.backend == "nvidia":
            if not av["cloud_images"]:
                raise LiveUnavailable(av["cloud_reason"] or "Облако NVIDIA недоступно.")
            return "nvidia"
        if av["cloud_images"]:
            return "nvidia"
        if av["local_images"]:
            return "local"
        raise LiveUnavailable(" ".join(av["reasons"]) or "«Живые сцены» недоступны.")

    # ---------- персонаж: «портрет» и ключ кэша ----------
    def portrait(self, ch) -> Optional[tuple[Path, dict]]:
        """Выбранный «портрет» персонажа, если он есть и файл на месте."""
        if ch is None or self.portrait_of is None:
            return None
        try:
            got = self.portrait_of(ch)
        except Exception:  # noqa: BLE001 — сбой хранилища не должен ломать ролик
            return None
        if not got or not Path(got[0]).is_file():
            return None
        return Path(got[0]), dict(got[1] or {})

    def char_hash(self, ch, portrait: Optional[tuple[Path, dict]]) -> str:
        """Ключ кэша кадров по персонажу. Без «портрета» — как раньше (старый кэш остаётся годным),
        с «портретом» — ещё и по содержимому его картинки."""
        base = ch.model_dump() if ch is not None else None
        if portrait is None:
            return _sha(base)
        return _sha(base, "portrait", file_sha(portrait[0]))

    def reference_image(self, ch, portrait: Optional[tuple[Path, dict]], engine: str) -> Optional[Image.Image]:
        """Картинка персонажа для IP-Adapter (SD 1.5) или референса FLUX.2 klein: «портрет», если выбран,
        иначе плоский рисунок."""
        if ch is None:
            return None
        if portrait is not None:
            return Image.open(portrait[0]).convert("RGB")
        if engine == "flux2_klein":
            # та же картинка, что отдаёт GET /api/characters/{id}/reference.png (анфас, светлый фон)
            import io
            from ..character.api import reference_png
            return Image.open(io.BytesIO(reference_png(ch, 768))).convert("RGB")
        from ..character.assemble import character_image
        ref_rgba = character_image(ch, height=768)
        ref = Image.new("RGB", (max(512, ref_rgba.width), 768), (236, 237, 240))
        ref.paste(ref_rgba, ((ref.width - ref_rgba.width) // 2, 0), ref_rgba)
        return ref

    # ---------- основной запуск ----------
    def prepare(self, pid: str, script: Script, live: ProjectLive, *, tts=None, voice_key: str = "",
                recording: Optional[dict] = None, character=None, llm=None, voice_fit_max: float = 1.0,
                progress: Optional[Callable[[float, str, Optional[float]], None]] = None,
                cancel: Optional[Callable[[], bool]] = None) -> LiveResult:
        cancel = cancel or (lambda: False)
        pr = Progress(progress or (lambda *_: None))
        notices: list[str] = []
        av = self.availability()
        backend = self.choose_backend(live, av)
        prof = self.gpu.get()
        n = len(script.scenes)
        ch = character[0] if character else None
        seed = stable_seed(live.seed, pid)
        speech_s = sum(len(speech_text(s).split()) * 0.42 for s in script.scenes)
        engine = ""
        if backend == "local":
            engine, why = self.resolve_engine(live, av)
            if why:
                notices.append(why)
        if backend == "nvidia":
            still_s = PRIOR["cloud"]["still"]
        elif engine == "flux2_klein":
            still_s = PRIOR["flux"].get(prof.id, PRIOR["flux"]["4gb"])
        else:
            still_s = PRIOR.get(prof.id, PRIOR["4gb"])["still"]
        lips_on = live.lipsync and av["local_lipsync"]
        lips_eta = speech_s * PRIOR.get(prof.id, PRIOR["4gb"]).get("lips_per_s", 35.0) if lips_on else 0.0
        render_eta = sum(s.duration_s for s in script.scenes) * PRIOR["render_per_s"]

        def check():
            if cancel():
                raise Cancelled()

        # 1. описания кадров
        pr.enter("prompts", n * PRIOR["voice"] + n * still_s + lips_eta + render_eta)
        if llm is None:
            from .prompts import fallback_prompt, story_fallback
            prompts = [story_fallback(s.visual) if s.visual else fallback_prompt(i, n)
                       for i, s in enumerate(script.scenes)]
            from_llm = False
        else:
            prompts, from_llm = scene_prompts(script, llm, self.cache / "prompts")
        if not from_llm:
            notices.append("Описания кадров сделаны по шаблону: модель для сценариев не ответила.")
        check()

        # 2. озвучка сцен
        pr.enter("voice", n * still_s + lips_eta + render_eta)
        wavs: dict[int, Path] = {}
        rec_out = recording
        if recording and recording.get("scenes"):
            wavs = {int(k): Path(v) for k, v in recording["scenes"].items() if v and Path(v).is_file()}
        elif recording and recording.get("full"):
            if lips_on:
                notices.append("Запись на весь ролик: губы под голос работают только с записью по сценам.")
            lips_on = False
        elif tts is not None and getattr(tts, "name", "none") != "none":
            vdir = self.cache / "voice"
            vdir.mkdir(parents=True, exist_ok=True)
            long_ones = []
            for i, s in enumerate(script.scenes):
                check()
                text = speech_text(s)
                if not text:  # немая сцена раскадровки
                    continue
                out = vdir / f"{_sha(text, voice_key)}.wav"
                if not out.is_file():
                    tmp = out.with_suffix(".tmp.wav")
                    tts.synthesize(text, tmp)
                    tmp.replace(out)
                if s.fixed:  # раскадровка: голос — в окно сцены (до губ, чтобы они совпали с ускоренной речью)
                    from ..storyboard.timing import fit_wav
                    from ..tts import wav_duration
                    fit_path = vdir / f"{_sha(text, voice_key, 'fit', s.duration_s, round(voice_fit_max, 3))}.wav"
                    out, _dur, why = fit_wav(out, wav_duration(out), s.duration_s, voice_fit_max, fit_path)
                    if why:
                        long_ones.append(i + 1)
                wavs[i] = out
                pr.update((i + 1) / n, (n - i - 1) * PRIOR["voice"])
            if long_ones:
                notices.append(f"Голос в сценах {', '.join(map(str, long_ones))} не поместился в окно раскадровки "
                               "даже с ускорением — эти сцены стали длиннее.")
            rec_out = {"scenes": {i: str(p) for i, p in wavs.items()}}
        if not wavs and lips_on:
            lips_on = False
            notices.append("Без голоса губы не двигаются: выберите голос в «Озвучке».")

        # 3. кадры сцен
        pr.enter("stills", lips_eta + render_eta)
        portrait = self.portrait(ch)
        pmeta = portrait[1] if portrait else None
        chash = self.char_hash(ch, portrait)
        prompts_full = [full_prompt(p, live.look, ch, speaking=i in wavs, portrait=pmeta) for i, p in enumerate(prompts)]
        stills: list[Optional[Path]] = [None] * n
        sdir = self.cache / "stills"
        sdir.mkdir(parents=True, exist_ok=True)
        def tag_of(eng: str) -> str:
            return FLUX_TAG if eng == "flux2_klein" else SD_TAG

        def path_of(tag: Optional[str], i: int) -> Path:  # None — облачная модель не выбрана
            return sdir / f"{_sha(tag, prompts_full[i], seed, live.look, chash, W, H)}.png"

        model_tag = self.cloud_image_model() if backend == "nvidia" else tag_of(engine)
        paths = [path_of(model_tag, i) for i in range(n)]
        t0, done = time.time(), 0

        def tick():
            nonlocal done
            done += 1
            per = (time.time() - t0) / max(1, done)
            pr.update(done / n, (n - done) * per)

        todo = []
        for i, pth in enumerate(paths):
            if pth.is_file():
                stills[i] = pth
                tick()
            else:
                todo.append(i)
        if todo and backend == "nvidia":
            failed_cloud = self._cloud_stills(todo, prompts_full, paths, seed, stills, notices, tick, check)
            if failed_cloud and live.backend == "auto" and av["local_images"]:
                notices.append("Облако NVIDIA не ответило — недостающие кадры рисует своя видеокарта.")
                engine, why = self.resolve_engine(live, av)
                if why:
                    notices.append(why)
                for i in failed_cloud:
                    paths[i] = path_of(tag_of(engine), i)
                todo = failed_cloud
                backend = "nvidia+local"
            else:
                todo = []
        if todo and engine == "flux2_klein":
            try:
                self._flux_stills(prof, todo, prompts_full, paths, seed, ch, chash, stills, tick, cancel,
                                  portrait)
                todo = []
            except LiveUnavailable as e:
                todo = [i for i in todo if stills[i] is None]
                if not av["packs"]["images"]:
                    raise LiveUnavailable(f"{e} Набор «Кадры сцен» (SD 1.5) для запасного пути не скачан.") from None
                notices.append(f"«Высокое качество»: {e} Недостающие кадры нарисованы в режиме «Быстро» (SD 1.5).")
                engine = "sd15"
                for i in todo:
                    paths[i] = path_of(SD_TAG, i)
                    if paths[i].is_file():
                        stills[i] = paths[i]
                        tick()
                todo = [i for i in todo if stills[i] is None]
        if todo:
            self._local_stills(prof, todo, prompts_full, paths, seed, ch, chash, stills, tick, cancel, portrait)
        missing = [i + 1 for i, p in enumerate(stills) if p is None]
        if missing and len(missing) == n:
            raise LiveUnavailable("Ни один кадр сцены не получился. " + (notices[-1] if notices else ""))
        if missing:
            notices.append(f"Сцены {', '.join(map(str, missing))} — с обычным фоном (кадр не получился).")
        check()

        # 4. губы под голос
        visuals = [SceneVisual(still=stills[i], camera=script.scenes[i].camera) for i in range(n)]
        pr.enter("lips", render_eta)
        if lips_on:
            self._lips(prof, visuals, wavs, notices, pr, cancel)
        elif live.lipsync and not av["local_lipsync"] and wavs:
            notices.append(av["lipsync_reason"])
        check()

        # 5. субтитры
        pr.enter("words", render_eta)
        use_groq = bool(getattr(self.cloud_settings(), "whisper_captions", False)) and bool(self.keys("groq"))
        for i, sv in enumerate(visuals):
            wav = wavs.get(i)
            if not wav:
                continue
            sv.words = self._words(wav, script.scenes[i], use_groq, notices)
        pr.update(1.0, render_eta)
        return LiveResult(LiveBackdrop(visuals), LiveOverlay(visuals, captions=live.captions), rec_out,
                          list(dict.fromkeys(notices)), backend, engine)

    # ---------- превью из кэша (без LLM и без видеокарты) ----------
    def cached_visuals(self, pid: str, script: Script, live: ProjectLive, character=None) -> Optional[list[SceneVisual]]:
        from .prompts import scene_hash
        pf = self.cache / "prompts" / f"prompts_{scene_hash(script)}.json"
        n = len(script.scenes)
        try:
            prompts = json.loads(pf.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            from .prompts import fallback_prompt, story_fallback
            prompts = [story_fallback(s.visual) if s.visual else fallback_prompt(i, n)
                       for i, s in enumerate(script.scenes)]
        if len(prompts) != n:
            return None
        ch = character[0] if character else None
        seed = stable_seed(live.seed, pid)
        portrait = self.portrait(ch)
        pmeta = portrait[1] if portrait else None
        chash = self.char_hash(ch, portrait)
        from ..cloud import IMAGE_MODELS
        tags = ([FLUX_TAG, SD_TAG] if getattr(live, "engine", "sd15") == "flux2_klein" else [SD_TAG, FLUX_TAG]) + \
            [m.id for m in IMAGE_MODELS]
        out: list[SceneVisual] = []
        any_found = False
        for p in prompts:
            found = None
            for speaking in (True, False):
                full = full_prompt(p, live.look, ch, speaking=speaking, portrait=pmeta)
                for tag in tags:
                    cand = self.cache / "stills" / f"{_sha(tag, full, seed, live.look, chash, W, H)}.png"
                    if cand.is_file():
                        found = cand
                        break
                if found:
                    break
            any_found = any_found or bool(found)
            out.append(SceneVisual(still=found, camera=script.scenes[len(out)].camera))
        return out if any_found else None

    # ---------- кадры: облако ----------
    def _cloud_stills(self, todo, prompts_full, paths, seed, stills, notices, tick, check) -> list[int]:
        from ..cloud import CloudError, ContentFiltered, RateLimited, nvidia_image, soften_prompt
        model = self.cloud_image_model()
        key = self.keys("nvidia")
        failed: list[int] = []
        for i in todo:
            check()
            raw = None
            try:
                try:
                    raw = nvidia_image(self.http, key, model, prompts_full[i], seed)
                except ContentFiltered:
                    raw = nvidia_image(self.http, key, model, soften_prompt(prompts_full[i]), seed + 1)
            except ContentFiltered:
                notices.append(f"Сцена {i + 1}: фильтр NVIDIA дважды отклонил описание — сцена с обычным фоном. "
                               "Перефразируйте текст сцены и повторите.")
            except RateLimited as e:
                notices.append(str(e))
                failed.append(i)
            except CloudError as e:
                notices.append(str(e))
                failed.append(i)
            if raw:
                import io
                im = fit_9x16(Image.open(io.BytesIO(raw)))
                tmp = paths[i].with_suffix(".tmp.png")
                im.save(tmp)
                tmp.replace(paths[i])
                stills[i] = paths[i]
            tick()
        return failed

    # ---------- кадры: своя видеокарта ----------
    def _local_stills(self, prof, todo, prompts_full, paths, seed, ch, chash, stills, tick, cancel,
                      portrait=None) -> None:
        sd = self.sd_factory(prof, cancel)
        emb = None
        ref = self.reference_image(ch, portrait, "sd15")
        if ref is not None:
            emb = sd.character_embeds(ref, self.cache / "embeds" / f"{chash}.pt")
        jobs = [StillJob(i, prompts_full[i], NEGATIVE, seed, paths[i]) for i in todo]

        def done(j: StillJob):
            stills[j.idx] = j.out
            tick()

        sd.generate(jobs, emb, on_done=done)
        for j in jobs:
            if j.out.is_file():
                stills[j.idx] = j.out

    # ---------- кадры: своя видеокарта, «Высокое качество» ----------
    def _flux_stills(self, prof, todo, prompts_full, paths, seed, ch, chash, stills, tick, cancel,
                     portrait=None) -> None:
        fx = self.flux_factory(prof, cancel)
        ref_path = None
        ref = self.reference_image(ch, portrait, "flux2_klein")
        if ref is not None:
            ref_path = fx.character_embeds(ref, self.cache / "refs" / f"{chash}.png")
        jobs = [StillJob(i, prompts_full[i], "", seed, paths[i]) for i in todo]

        def done(j: StillJob):
            stills[j.idx] = j.out
            tick()

        fx.generate(jobs, ref_path, on_done=done)
        for j in jobs:
            if j.out.is_file():
                stills[j.idx] = j.out

    # ---------- губы ----------
    def _lips(self, prof, visuals: list[SceneVisual], wavs: dict[int, Path], notices, pr: Progress, cancel) -> None:
        ldir = self.cache / "lips"
        ldir.mkdir(parents=True, exist_ok=True)
        todo, no_face = [], []
        for i, sv in enumerate(visuals):
            if sv.still is None or i not in wavs:
                continue
            img = sv.image()
            assert img is not None  # still проверен выше и указывает на готовый кадр
            box = face_box(img)
            if not box:
                no_face.append(i + 1)
                continue
            sv.box = box
            key = ldir / f"{_sha(file_sha(sv.still), file_sha(wavs[i]), box)}.npz"
            if key.is_file():
                try:
                    sv.lips = np.load(key)["frames"]
                    continue
                except Exception:  # noqa: BLE001
                    key.unlink(missing_ok=True)
            todo.append((i, key))
        if no_face:
            notices.append(f"В сценах {', '.join(map(str, no_face))} лицо не найдено — они без движения губ.")
        if not todo:
            return
        t0 = time.time()
        try:
            with self.lips_factory(prof, cancel) as mt:
                for k, (i, key) in enumerate(todo):
                    frames = mt.run(visuals[i].image(), visuals[i].box, wavs[i],
                                    progress=lambda f, k=k: pr.update((k + f) / len(todo), None))
                    np.savez_compressed(key, frames=frames)
                    visuals[i].lips = frames
                    per = (time.time() - t0) / (k + 1)
                    pr.update((k + 1) / len(todo), per * (len(todo) - k - 1))
        except LipsyncFailed as e:
            notices.append(str(e))

    # ---------- время слов ----------
    def _words(self, wav: Path, scene, use_groq: bool, notices) -> list[dict]:
        from ..character.animate import read_wav_mono
        text = speech_text(scene)
        if self.word_timer is not None:
            timer = self.word_timer()
            if timer.enabled:
                dur = len(read_wav_mono(wav)) / 16000
                got = timer.scene(wav, text.split(), dur)
                notices.extend(timer.notices)
                if got:
                    return [{"word": w, "start": a, "end": b} for w, a, b in got]
                if timer.notices:
                    notices.append("Время слов рассчитано приблизительно.")
                return even_words(text, dur)
        cache = self.cache / "words" / f"{file_sha(wav)}.json"
        if use_groq:
            if cache.is_file():
                try:
                    return json.loads(cache.read_text("utf-8"))
                except Exception:  # noqa: BLE001
                    pass
            from ..cloud import CloudError, groq_words
            try:
                words = groq_words(self.http, self.keys("groq"), wav)
                if words:
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    cache.write_text(json.dumps(words, ensure_ascii=False), "utf-8")
                    return words
            except CloudError as e:
                notices.append(f"Субтитры по словам: {e} Время слов рассчитано приблизительно.")
        dur = len(read_wav_mono(wav)) / 16000
        return even_words(speech_text(scene), dur)
