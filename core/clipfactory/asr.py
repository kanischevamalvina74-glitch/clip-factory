"""Точное время слов для субтитров: распознавание речи на своём компьютере (faster-whisper).

faster-whisper (MIT) работает на CTranslate2 без PyTorch: на процессоре в int8 модель «small»
распознаёт сцену в 5–10 секунд быстрее реального времени. Это дополнительный модуль «Whisper»
(ставится в папку модулей), веса модели (MIT) качаются с Hugging Face при первом распознавании
в папку данных ``models/whisper``.

Распознанный текст почти никогда не совпадает со сценарием буква в букву (числа, ё, окончания),
поэтому на экран идут слова сценария, а из Whisper берётся только время: :func:`align_words`
сопоставляет два списка и раскладывает несовпавшие слова между соседними известными.
"""
from __future__ import annotations

import difflib
import logging
import re
import threading
from pathlib import Path
from typing import Callable, Optional, Sequence

from .modules import ModuleSpec, register_module

log = logging.getLogger("clipfactory.asr")

MODELS = {
    # id: (репозиторий Hugging Face, примерный размер)
    "base": ("Systran/faster-whisper-base", "≈145 МБ"),
    "small": ("Systran/faster-whisper-small", "≈465 МБ"),
}
DEFAULT_MODEL = "small"

Word = tuple[str, float, float]


register_module(ModuleSpec(
    id="whisper",
    name="Whisper на компьютере (faster-whisper)",
    purpose="Точное время слов в субтитрах без интернета и ключей: речь распознаётся на процессоре",
    imports=["faster_whisper"],
    pip=["faster-whisper>=1.1,<2"],
    size_hint="≈120 МБ + модель 145–465 МБ при первом ролике",
    used_by=["Субтитры по словам", "Живые сцены: субтитры"],
    docs_url="https://github.com/SYSTRAN/faster-whisper",
    notes=["Без PyTorch и видеокарты. Лицензии MIT: можно и в платной версии."],
))


# ---------- сопоставление со сценарием ----------
_NORM = re.compile(r"[^\w]+", re.U)


def norm(word: str) -> str:
    return _NORM.sub("", word.lower().replace("ё", "е"))


def _weight(w: str) -> int:
    return len(w) + 2


def align_words(script_words: Sequence[str], asr: Sequence[dict], dur: float,
                min_match: float = 0.35) -> Optional[list[Word]]:
    """Слова сценария со временем из распознавания. None — распознавание слишком не похоже на текст.

    asr — [{word, start, end}] в секундах от начала озвучки сцены.
    """
    words = [w for w in script_words if w.strip()]
    rec = [w for w in asr if norm(str(w.get("word", "")))]
    if not words or not rec or dur <= 0:
        return None
    a = [norm(w) for w in words]
    b = [norm(str(w["word"])) for w in rec]
    times: list[Optional[tuple[float, float]]] = [None] * len(words)
    matched = 0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                r = rec[j1 + k]
                times[i1 + k] = (float(r["start"]), float(r["end"]))
                matched += 1
        elif tag == "replace" and i2 - i1 == j2 - j1:
            # «3» ↔ «три», «её» ↔ «ее» и опечатки: тот же размер куска — берём время по порядку
            for k in range(i2 - i1):
                r = rec[j1 + k]
                times[i1 + k] = (float(r["start"]), float(r["end"]))
        elif tag == "replace" and j2 > j1:
            # кусок разной длины: делим общее время распознанных слов по длине слов сценария
            s0, e0 = float(rec[j1]["start"]), float(rec[j2 - 1]["end"])
            seg = words[i1:i2]
            tot = sum(_weight(w) for w in seg)
            t = s0
            for k, w in enumerate(seg):
                d = (e0 - s0) * _weight(w) / tot
                times[i1 + k] = (t, t + d)
                t += d
    if matched / len(words) < min_match:
        return None
    # слова без времени («delete»: Whisper их пропустил) — между соседями
    i = 0
    while i < len(words):
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(words) and times[j] is None:
            j += 1
        lt = times[i - 1] if i > 0 else None
        rt = times[j] if j < len(words) else None
        left = lt[1] if lt else 0.0
        right = rt[0] if rt else dur
        if right <= left:
            right = min(dur, left + 0.08 * (j - i))
        tot = sum(_weight(w) for w in words[i:j])
        t = left
        for k in range(i, j):
            d = (right - left) * _weight(words[k]) / tot
            times[k] = (t, t + d)
            t += d
        i = j
    out: list[Word] = []
    prev = 0.0
    for w, tm in zip(words, times):
        assert tm is not None
        s, e = max(prev, min(tm[0], dur)), min(max(tm[1], tm[0]), dur)
        if e - s < 0.05:
            e = min(dur, s + 0.05)
        out.append((w, round(s, 3), round(e, 3)))
        prev = s
    return out


# ---------- распознавание ----------
def available() -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec("faster_whisper") is not None
    except (ImportError, ValueError):
        return False


def model_downloaded(models_dir: Path, model: str) -> bool:
    repo = MODELS.get(model, MODELS[DEFAULT_MODEL])[0]
    snap = Path(models_dir) / ("models--" + repo.replace("/", "--")) / "snapshots"
    return snap.is_dir() and any(p.joinpath("model.bin").is_file() for p in snap.iterdir())


class LocalWhisper:
    """Модель грузится один раз и живёт, пока не сменят её размер. Одно распознавание за раз."""

    def __init__(self, models_dir: Path, factory: Optional[Callable[[str, Path], object]] = None):
        self.models_dir = Path(models_dir)
        self._factory = factory or self._default_factory
        self._lock = threading.Lock()
        self._model: object = None
        self._name = ""

    @staticmethod
    def _default_factory(model: str, root: Path):
        from faster_whisper import WhisperModel
        return WhisperModel(MODELS.get(model, MODELS[DEFAULT_MODEL])[0], device="cpu", compute_type="int8",
                            download_root=str(root))

    def _get(self, model: str):
        if self._model is None or self._name != model:
            self.models_dir.mkdir(parents=True, exist_ok=True)
            self._model = self._factory(model, self.models_dir)
            self._name = model
        return self._model

    def words(self, wav: Path, model: str = DEFAULT_MODEL, language: str = "ru", prompt: str = "") -> list[dict]:
        """[{word, start, end}] для файла озвучки сцены."""
        from .character.animate import read_wav_mono
        audio = read_wav_mono(Path(wav))
        with self._lock:
            m = self._get(model)
            segments, _info = m.transcribe(
                audio, language=language, word_timestamps=True, beam_size=1, vad_filter=False,
                condition_on_previous_text=False, initial_prompt=prompt[:400] or None)
            out = []
            for seg in segments:
                for w in getattr(seg, "words", None) or []:
                    text = str(w.word).strip()
                    if text:
                        out.append({"word": text, "start": float(w.start), "end": float(w.end)})
            return out


class WordTimer:
    """Время слов сцены по настройкам: свой Whisper, затем Groq, иначе None (оценка по длине слов).

    Результат кэшируется по содержимому звука и тексту — повторный рендер не распознаёт заново.
    """

    def __init__(self, cache_dir: Path, local: Optional[LocalWhisper], use_local: bool, model: str,
                 groq: Optional[Callable[..., list[dict]]] = None, language: str = "ru"):
        self.cache_dir = Path(cache_dir)
        self.language = language
        self.local, self.use_local, self.model, self.groq = local, use_local, model, groq
        self.notices: list[str] = []

    @property
    def enabled(self) -> bool:
        return (self.use_local and self.local is not None) or self.groq is not None

    def _cache(self, wav: Path, src: str) -> Path:
        import hashlib
        h = hashlib.sha256(Path(wav).read_bytes()).hexdigest()[:24]
        lang = "" if self.language == "ru" else f"-{self.language}"  # старый кэш русских роликов остаётся
        return self.cache_dir / f"{h}-{src}{lang}.json"

    def raw(self, wav: Path, prompt: str = "") -> list[dict]:
        import json
        if self.use_local and self.local is not None:
            if available():
                c = self._cache(wav, "local-" + self.model)
                if c.is_file():
                    try:
                        return json.loads(c.read_text("utf-8"))
                    except Exception:  # noqa: BLE001
                        pass
                try:
                    words = self.local.words(wav, self.model, language=self.language, prompt=prompt)
                    if words:
                        c.parent.mkdir(parents=True, exist_ok=True)
                        c.write_text(json.dumps(words, ensure_ascii=False), "utf-8")
                        return words
                except Exception as e:  # noqa: BLE001 — сеть при скачивании модели, битый файл и т.п.
                    log.warning("local whisper failed: %s", e)
                    self.notices.append(f"Whisper на компьютере не сработал ({str(e)[:160]}).")
            else:
                self.notices.append("Whisper на компьютере включён, но модуль не установлен (Настройки → Модули).")
        if self.groq is not None:
            c = self._cache(wav, "groq")
            if c.is_file():
                try:
                    return json.loads(c.read_text("utf-8"))
                except Exception:  # noqa: BLE001
                    pass
            try:
                words = self.groq(wav, self.language)
                if words:
                    c.parent.mkdir(parents=True, exist_ok=True)
                    c.write_text(json.dumps(words, ensure_ascii=False), "utf-8")
                    return words
            except Exception as e:  # noqa: BLE001
                self.notices.append(f"Субтитры по словам: {e}")
        return []

    def scene(self, wav: Path, script_words: Sequence[str], dur: float) -> Optional[list[Word]]:
        """Слова сценария со временем от начала озвучки сцены, или None — тогда оценка по длине слов."""
        if not self.enabled or not script_words:
            return None
        rec = self.raw(wav, " ".join(script_words))
        return align_words(script_words, rec, dur) if rec else None


# ---------- API ----------
def make_router(models_dir: Path, settings):
    """GET /api/asr — модуль, выбранная модель и что уже скачано. Включение — через PUT /api/settings {asr}."""
    from fastapi import APIRouter

    router = APIRouter()

    @router.get("/api/asr")
    def asr_status():
        st = settings.load().asr
        return {"installed": available(), "local": st.local, "model": st.model,
                "models": [{"id": k, "size": v[1], "downloaded": model_downloaded(models_dir, k)}
                           for k, v in MODELS.items()]}

    return router
