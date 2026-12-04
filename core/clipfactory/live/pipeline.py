"""«Живые сцены»: от сценария к кадрам с персонажем, губами под голос и титрами.

Этапы (у каждого — доля прогресса и оценка оставшегося времени):
  1. описания кадров (LLM, кэш по тексту сцен);
  2. озвучка сцен (кэш по тексту и голосу) — нужна до липсинка;
  3. кадры сцен: облако NVIDIA или своя видеокарта (кэш по описанию, seed и персонажу —
     смена голоса или музыки кадры не перерисовывает);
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
from typing import Callable, Optional

import numpy as np
from PIL import Image

from ..config import ProjectLive
from ..script import Script
from .catalog import LiveModels
from .compose import LiveBackdrop, LiveOverlay, SceneVisual, even_words
from .gpu import GpuCache
from .lipsync import LipsyncFailed, MuseTalkLite, face_box
from .local_sd import H, W, LocalSD, StillJob
from .prompts import NEGATIVE, full_prompt, scene_prompts, stable_seed
from .vram import Cancelled, LiveUnavailable, Quirks

log = logging.getLogger("clipfactory.live")

DEPS = ("torch", "diffusers", "transformers", "accelerate", "safetensors", "peft")
# доли общего прогресса подготовки (остальное — сборка видео)
STAGES = [("prompts", "Описания кадров", 0.03), ("voice", "Озвучка сцен", 0.07), ("stills", "Кадры сцен", 0.45),
          ("lips", "Губы под голос", 0.33), ("words", "Субтитры", 0.02)]
PREP_SHARE = 0.85
# априорные секунды на единицу работы (уточняются по факту); это оценки, не замеры
PRIOR = {"4gb": {"still": 40.0, "lips_per_s": 35.0}, "6gb+": {"still": 12.0, "lips_per_s": 12.0},
         "cloud": {"still": 6.0}, "voice": 2.0, "render_per_s": 1.2}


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
    r = img.resize((max(w, round(img.width * k)), max(h, round(img.height * k))), Image.LANCZOS)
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


class LivePipeline:
    def __init__(self, data_dir: Path, models: LiveModels, gpu: GpuCache, keys: Callable[[str], str],
                 cloud_settings: Callable[[], object], cloud_http=None, libs=None,
                 sd_factory: Optional[Callable] = None, lips_factory: Optional[Callable] = None,
                 deps_check: Callable[[], bool] = deps_installed):
        self.data = Path(data_dir)
        self.cache = self.data / "live" / "cache"
        self.models, self.gpu, self.keys = models, gpu, keys
        self.cloud_settings = cloud_settings
        self.quirks = Quirks(self.data)
        self.libs = libs
        self.deps_check = deps_check
        if cloud_http is None:
            from ..cloud import CloudHTTP
            cloud_http = CloudHTTP()
        self.http = cloud_http
        self.sd_factory = sd_factory or (lambda prof, cancel: LocalSD(self.models, prof.id, prof.gpu.name,
                                                                      self.quirks, self.libs, cancel))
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
        nv_key = bool(self.keys("nvidia"))
        cloud_model = self.cloud_image_model() if nv_key else None
        local_images = prof.id != "none" and deps and img_pack
        local_lips = prof.id != "none" and deps and lip_pack
        reasons = []
        if prof.id == "none":
            reasons.append(prof.title + " — локально «Живые сцены» не работают.")
        elif not deps:
            reasons.append("Нужен модуль «Живые сцены» (PyTorch с CUDA, diffusers): «Настройки» → «Модули».")
        elif not img_pack:
            reasons.append("Скачайте набор «Кадры сцен» в «Настройках» → «Модули».")
        if not nv_key:
            cloud_reason = "Ключ NVIDIA не введён («Настройки» → «Облачные сервисы»)."
        elif not cloud_model:
            cloud_reason = "Ключ NVIDIA проверен, но ни одна модель картинок для него не отвечает."
        else:
            cloud_reason = ""
        return {"profile": prof.id, "gpu": prof.gpu.name, "deps": deps, "packs": {"images": img_pack, "lipsync": lip_pack},
                "local_images": local_images, "local_lipsync": local_lips,
                "cloud_images": bool(nv_key and cloud_model), "cloud_model": cloud_model,
                "available": bool(local_images or (nv_key and cloud_model)),
                "reasons": reasons + ([cloud_reason] if cloud_reason else []),
                "local_reason": " ".join(reasons), "cloud_reason": cloud_reason,
                "lipsync_reason": "" if local_lips else (
                    "Губы под голос работают только на своей видеокарте NVIDIA от 4 ГБ с набором «Губы под голос»."
                    if prof.id == "none" or not deps else "Скачайте набор «Губы под голос» в «Модулях».")}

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

    # ---------- основной запуск ----------
    def prepare(self, pid: str, script: Script, live: ProjectLive, *, tts=None, voice_key: str = "",
                recording: Optional[dict] = None, character=None, llm=None,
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
        speech_s = sum(len((s.voiceover or s.text).split()) * 0.42 for s in script.scenes)
        still_s = PRIOR["cloud"]["still"] if backend == "nvidia" else PRIOR.get(prof.id, PRIOR["4gb"])["still"]
        lips_on = live.lipsync and av["local_lipsync"]
        lips_eta = speech_s * PRIOR.get(prof.id, PRIOR["4gb"]).get("lips_per_s", 35.0) if lips_on else 0.0
        render_eta = sum(s.duration_s for s in script.scenes) * PRIOR["render_per_s"]

        def check():
            if cancel():
                raise Cancelled()

        # 1. описания кадров
        pr.enter("prompts", n * PRIOR["voice"] + n * still_s + lips_eta + render_eta)
        if llm is None:
            from .prompts import fallback_prompt
            prompts, from_llm = [fallback_prompt(i, n) for i in range(n)], False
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
            for i, s in enumerate(script.scenes):
                check()
                text = s.voiceover or " ".join([s.text] + (s.items or []))
                out = vdir / f"{_sha(text, voice_key)}.wav"
                if not out.is_file():
                    tmp = out.with_suffix(".tmp.wav")
                    tts.synthesize(text, tmp)
                    tmp.replace(out)
                wavs[i] = out
                pr.update((i + 1) / n, (n - i - 1) * PRIOR["voice"])
            rec_out = {"scenes": {i: str(p) for i, p in wavs.items()}}
        if not wavs and lips_on:
            lips_on = False
            notices.append("Без голоса губы не двигаются: выберите голос в «Озвучке».")

        # 3. кадры сцен
        pr.enter("stills", lips_eta + render_eta)
        chash = _sha(ch.model_dump() if ch is not None else None)
        prompts_full = [full_prompt(p, live.look, ch, speaking=i in wavs) for i, p in enumerate(prompts)]
        stills: list[Optional[Path]] = [None] * n
        sdir = self.cache / "stills"
        sdir.mkdir(parents=True, exist_ok=True)
        model_tag = self.cloud_image_model() if backend == "nvidia" else "dreamshaper-8+lcm+ipa-plus"
        paths = [sdir / f"{_sha(model_tag, pf, seed, live.look, chash, W, H)}.png" for pf in prompts_full]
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
                local_paths = [sdir / f"{_sha('dreamshaper-8+lcm+ipa-plus', prompts_full[i], seed, live.look, chash, W, H)}.png"
                               for i in range(n)]
                for i in failed_cloud:
                    paths[i] = local_paths[i]
                todo = failed_cloud
                backend = "nvidia+local"
            else:
                todo = []
        if todo:
            self._local_stills(prof, todo, prompts_full, paths, seed, ch, chash, stills, tick, cancel)
        missing = [i + 1 for i, p in enumerate(stills) if p is None]
        if missing and len(missing) == n:
            raise LiveUnavailable("Ни один кадр сцены не получился. " + (notices[-1] if notices else ""))
        if missing:
            notices.append(f"Сцены {', '.join(map(str, missing))} — с обычным фоном (кадр не получился).")
        check()

        # 4. губы под голос
        visuals = [SceneVisual(still=stills[i]) for i in range(n)]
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
                          list(dict.fromkeys(notices)), backend)

    # ---------- превью из кэша (без LLM и без видеокарты) ----------
    def cached_visuals(self, pid: str, script: Script, live: ProjectLive, character=None) -> Optional[list[SceneVisual]]:
        from .prompts import scene_hash
        pf = self.cache / "prompts" / f"prompts_{scene_hash(script)}.json"
        n = len(script.scenes)
        try:
            prompts = json.loads(pf.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            from .prompts import fallback_prompt
            prompts = [fallback_prompt(i, n) for i in range(n)]
        if len(prompts) != n:
            return None
        ch = character[0] if character else None
        seed = stable_seed(live.seed, pid)
        chash = _sha(ch.model_dump() if ch is not None else None)
        from ..cloud import IMAGE_MODELS
        tags = ["dreamshaper-8+lcm+ipa-plus"] + [m.id for m in IMAGE_MODELS]
        out, any_found = [], False
        for i, p in enumerate(prompts):
            found = None
            for speaking in (True, False):
                full = full_prompt(p, live.look, ch, speaking=speaking)
                for tag in tags:
                    cand = self.cache / "stills" / f"{_sha(tag, full, seed, live.look, chash, W, H)}.png"
                    if cand.is_file():
                        found = cand
                        break
                if found:
                    break
            any_found = any_found or bool(found)
            out.append(SceneVisual(still=found))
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
    def _local_stills(self, prof, todo, prompts_full, paths, seed, ch, chash, stills, tick, cancel) -> None:
        sd = self.sd_factory(prof, cancel)
        emb = None
        if ch is not None:
            from ..character.assemble import character_image
            ref_rgba = character_image(ch, height=768)
            ref = Image.new("RGB", (max(512, ref_rgba.width), 768), (236, 237, 240))
            ref.paste(ref_rgba, ((ref.width - ref_rgba.width) // 2, 0), ref_rgba)
            emb = sd.character_embeds(ref, self.cache / "embeds" / f"{chash}.pt")
        jobs = [StillJob(i, prompts_full[i], NEGATIVE, seed, paths[i]) for i in todo]

        def done(j: StillJob):
            stills[j.idx] = j.out
            tick()

        sd.generate(jobs, emb, on_done=done)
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
        return even_words(scene.voiceover or " ".join([scene.text] + (scene.items or [])), dur)
