"""Второй движок озвучки: Silero TTS (https://github.com/snakers4/silero-models), только CPU.

Источник списков: models.yml и README репозитория silero-models (проверено 2026-12-04).

* v5_6_ru — 5 русских дикторов (aidar, baya, kseniya, xenia, eugene), сам ставит ударения,
  умеет вопросы. Лицензия CC BY-NC 4.0 → только для личного некоммерческого использования.
* v5_cis_base — дикторы языков России и СНГ, у каждого есть вариант с префиксом ``ru_``
  (говорит по-русски). Лицензия MIT. Модель НЕ ставит ударения сама: текст размечается
  пакетом silero-stress (MIT, CPU). Дикторы — носители других языков, поэтому у всех
  пометка «может быть акцент» (по языку-источнику, на слух не оценивалось).

Пол: в README для этих моделей таблиц пола нет. Пол определён по имени, а для имён,
по которым его не понять, — по средней высоте голоса в тестовом образце. Не проверено.

PyTorch не входит в обязательные зависимости: без него голоса Silero видны в каталоге,
но помечены «нужно установить».
"""
from __future__ import annotations

import importlib.util
import re
import subprocess
import threading
import wave
from array import array
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .assets import AssetFile

SILERO_BASE = "https://models.silero.ai/models/tts/ru"
SAMPLE_RATE = 24000
TORCH_HINT = "нужно установить: pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu"
STRESS_HINT = "нужно установить: pip install silero-stress"
MAX_CHUNK = 800  # символов за один вызов модели


@dataclass(frozen=True)
class SileroModel:
    id: str
    file: str
    size: int            # байт, по HTTP content-length 2026-12-04
    license: str
    license_kind: str    # free | noncommercial
    needs_stress: bool   # True — ударения расставляет silero-stress
    sha256_seen: str = ""  # sha256 при загрузке в песочнице 2026-12-04 (справочно; при первой загрузке пишется свой .sha256)

    def files(self) -> list[AssetFile]:
        return [AssetFile(self.file, self.file, self.size)]


MODELS: dict[str, SileroModel] = {
    "v5_6_ru": SileroModel("v5_6_ru", "v5_6_ru.pt", 147664410, "CC BY-NC 4.0 (только личное использование)",
                           "noncommercial", False,
                           "04cc9b1d08ce38bcaa9d02c488d80d3e6806d17f7eaa7c95982f36a3cbf50b2e"),
    "v5_cis_base": SileroModel("v5_cis_base", "v5_cis_base.pt", 91680514, "MIT", "free", True,
                               "ba41b18f6a707ad93605a162998865e7c087153d2e010a26dd02229dab0e672a"),
}

# (speaker, имя, пол, язык-источник диктора) — пол не проверен
RU_SPEAKERS = [
    ("aidar", "Айдар", "мужской"), ("baya", "Бая", "женский"), ("kseniya", "Ксения", "женский"),
    ("xenia", "Ксеня", "женский"), ("eugene", "Евгений", "мужской"),
]
LANGS = {"bak": "башкирский", "tat": "татарский", "erz": "эрзянский", "udm": "удмуртский",
         "bel": "белорусский", "chv": "чувашский", "kat": "грузинский", "aze": "азербайджанский",
         "ukr": "украинский", "kjh": "хакасский", "xal": "калмыцкий", "kir": "киргизский",
         "mdf": "мокшанский", "tgk": "таджикский", "uzb": "узбекский", "hye": "армянский",
         "kaz": "казахский", "sah": "якутский", "kbd": "кабардино-черкесский"}
_P = " (по высоте голоса)"
CIS_SPEAKERS = [
    ("ru_aigul", "Айгуль", "женский", "bak"), ("ru_albina", "Альбина", "женский", "tat"),
    ("ru_alexandr", "Александр", "мужской", "erz"), ("ru_alfia", "Альфия", "женский", "bak"),
    ("ru_alfia2", "Альфия 2", "женский", "bak"), ("ru_bogdan", "Богдан", "мужской", "udm"),
    ("ru_dmitriy", "Дмитрий", "мужской", "bel"), ("ru_ekaterina", "Екатерина", "женский", "chv"),
    ("ru_vika", "Вика", "женский", "kat"), ("ru_gamat", "Гамат", "мужской", "aze"),
    ("ru_igor", "Игорь", "мужской", "ukr"), ("ru_karina", "Карина", "женский", "kjh"),
    ("ru_kejilgan", "Кеджилган", "мужской" + _P, "xal"), ("ru_kermen", "Кермен", "женский", "xal"),
    ("ru_marat", "Марат", "мужской", "tat"), ("ru_miyau", "Мияу", "мужской" + _P, "bak"),
    ("ru_nurgul", "Нургуль", "женский", "kir"), ("ru_oksana", "Оксана", "женский", "mdf"),
    ("ru_onaoy", "Онаой", "женский" + _P, "tgk"), ("ru_ramilia", "Рамиля", "женский", "bak"),
    ("ru_roman", "Роман", "мужской", "ukr"), ("ru_safarhuja", "Сафархуджа", "мужской", "tgk"),
    ("ru_saida", "Саида", "женский", "uzb"), ("ru_sibday", "Сибдай", "скорее мужской" + _P, "kjh"),
    ("ru_zara", "Зара", "женский", "hye"), ("ru_zhadyra", "Жадыра", "женский", "kaz"),
    ("ru_zhazira", "Жазира", "женский", "kaz"), ("ru_zinaida", "Зинаида", "женский", "sah"),
    ("ru_eduard", "Эдуард", "мужской", "kbd"),
]


@dataclass(frozen=True)
class SileroVoice:
    id: str
    name: str
    gender: str
    model: str
    speaker: str
    accent_lang: str = ""   # язык-источник диктора; "" — русский

    engine = "silero"

    @property
    def m(self) -> SileroModel:
        return MODELS[self.model]

    @property
    def size(self) -> int:
        return self.m.size

    @property
    def license(self) -> str:
        return self.m.license

    @property
    def license_kind(self) -> str:
        return self.m.license_kind

    @property
    def note(self) -> str:
        parts = []
        if self.accent_lang:
            parts.append(f"может быть акцент ({LANGS.get(self.accent_lang, self.accent_lang)})")
        if self.license_kind == "noncommercial":
            parts.append("только для личного использования")
        parts.append("одна модель на " + ("5 голосов" if self.model == "v5_6_ru" else f"{len(CIS_SPEAKERS)} голосов"))
        return " · ".join(parts)

    def files(self) -> list[AssetFile]:
        return self.m.files()


def silero_catalog() -> list[SileroVoice]:
    out = [SileroVoice(f"silero-{sp}", n, g, "v5_6_ru", sp) for sp, n, g in RU_SPEAKERS]
    out += [SileroVoice(f"silero-{sp}", n, g, "v5_cis_base", sp, lang) for sp, n, g, lang in CIS_SPEAKERS]
    return out


def torch_available() -> bool:
    return importlib.util.find_spec("torch") is not None


def stress_available() -> bool:
    return importlib.util.find_spec("silero_stress") is not None


def missing_hint(voice: SileroVoice) -> Optional[str]:
    if not torch_available():
        return TORCH_HINT
    if voice.m.needs_stress and not stress_available():
        return STRESS_HINT
    return None


# ---------- синтез ----------
_models: dict[str, object] = {}
_accentor: list = []
_load_lock = threading.Lock()
_run_lock = threading.Lock()


def load_model(path: Path):
    key = str(path)
    with _load_lock:
        if key not in _models:
            import torch  # noqa: WPS433 — опциональная зависимость
            torch.set_num_threads(max(1, min(4, (__import__("os").cpu_count() or 2))))
            m = torch.package.PackageImporter(str(path)).load_pickle("tts_models", "model")
            m.to(torch.device("cpu"))
            _models[key] = m
        return _models[key]


def accentor():
    with _load_lock:
        if not _accentor:
            from silero_stress import load_accentor  # опциональная зависимость
            _accentor.append(load_accentor())
        return _accentor[0]


def split_text(text: str, limit: int = MAX_CHUNK) -> list[str]:
    """Режет текст по предложениям на куски не длиннее limit символов."""
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    sents = re.split(r"(?<=[.!?…])\s+", text)
    out, cur = [], ""
    for s in sents:
        while len(s) > limit:
            cut = s.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            if cur:
                out.append(cur)
                cur = ""
            out.append(s[:cut].strip())
            s = s[cut:].strip()
        if cur and len(cur) + 1 + len(s) > limit:
            out.append(cur)
            cur = s
        else:
            cur = (cur + " " + s).strip()
    if cur:
        out.append(cur)
    return out


def write_wav(path: Path, samples, sr: int = SAMPLE_RATE) -> None:
    """samples — 1D float-тензор или последовательность float в [-1, 1]."""
    try:
        data = samples.clamp(-1, 1).mul(32767).round().short().tolist()
    except AttributeError:
        data = [int(max(-1.0, min(1.0, x)) * 32767) for x in samples]
    buf = array("h", data)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(buf.tobytes())


def atempo(src: Path, dst: Path, speed: float) -> None:
    """Меняет темп без смены высоты (ffmpeg atempo)."""
    from .render import ffmpeg_exe
    r = subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(src), "-filter:a",
                        f"atempo={speed:.3f}", str(dst)], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg (темп): " + r.stderr.decode("utf-8", "replace")[-300:])


class SileroTTS:
    name = "silero"

    def __init__(self, model_path: str, voice: SileroVoice, speed: float = 1.0, model_loader=None, stresser=None):
        self.model_path = Path(model_path)
        self.voice = voice
        self.speed = speed
        self._loader = model_loader or load_model
        self._stresser = stresser
        self._real = model_loader is None  # с настоящей моделью нужны torch (и silero-stress)

    def hint(self) -> Optional[str]:
        if not self.model_path.is_file():
            return "модель не скачана"
        return missing_hint(self.voice) if self._real else None

    def available(self) -> bool:
        return self.hint() is None

    def _stress(self, text: str) -> str:
        if not self.voice.m.needs_stress:
            return text
        fn = self._stresser or accentor()
        return fn(text)

    def synthesize(self, text: str, out_wav: Path) -> float:
        hint = self.hint()
        if hint:
            raise RuntimeError("Silero недоступен: " + hint)
        out_wav = Path(out_wav)
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        model = self._loader(self.model_path)
        chunks = split_text(text) or ["."]
        pieces = []
        with _run_lock:  # модель не потокобезопасна
            for ch in chunks:
                a = model.apply_tts(text=self._stress(ch), speaker=self.voice.speaker, sample_rate=SAMPLE_RATE)
                pieces.append(a)
        gap = int(SAMPLE_RATE * 0.12)
        if pieces and hasattr(pieces[0], "new_zeros"):  # тензоры torch
            import torch
            audio = torch.cat([x for p in pieces for x in (p, p.new_zeros(gap))][:-1])
        else:  # мок-модель в тестах
            audio = [x for p in pieces for x in list(p) + [0.0] * gap]
        if abs(self.speed - 1.0) > 1e-3:
            raw = out_wav.with_suffix(".raw.wav")
            write_wav(raw, audio)
            atempo(raw, out_wav, self.speed)
            raw.unlink(missing_ok=True)
        else:
            write_wav(out_wav, audio)
        from .tts import wav_duration
        return wav_duration(out_wav)
