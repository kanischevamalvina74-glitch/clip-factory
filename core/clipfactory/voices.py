"""Каталог русских голосов (Piper и Silero), загрузка в папку данных, прослушивание с кэшем.

Голоса Silero описаны в silero.py: несколько голосов делят один файл модели, поэтому
скачивание/удаление одного такого голоса скачивает/удаляет модель для всех её голосов.

Источник: https://huggingface.co/rhasspy/piper-voices (voices.json, проверено 2026-12-04).
Размеры и md5 взяты из voices.json. Пол диктора в MODEL_CARD не указан —
он определён по имени голоса и НЕ проверен по первоисточнику.
Лицензии — это лицензии датасетов из MODEL_CARD каждого голоса.
"""
from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .assets import AssetFile, Downloader
from .silero import MODELS as SILERO_MODELS, SILERO_BASE, SileroTTS, SileroVoice, missing_hint, silero_catalog

HF_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
PREVIEW_TEXT = "Привет! Так звучит мой голос в ваших роликах."
SPEED_MIN, SPEED_MAX = 0.8, 1.3


@dataclass(frozen=True)
class VoiceInfo:
    id: str
    name: str
    gender: str           # по имени голоса; в MODEL_CARD не указан (не проверено)
    size: int
    md5_onnx: str
    json_size: int
    md5_json: str
    license: str          # лицензия датасета из MODEL_CARD
    note: str = ""
    license_kind: str = "unknown"   # free | noncommercial | unknown

    engine = "piper"

    @property
    def speaker(self) -> str:
        return self.id.split("-")[1]

    def files(self) -> list[AssetFile]:
        rel = f"ru/ru_RU/{self.speaker}/medium/{self.id}"
        return [
            AssetFile(rel + ".onnx.json", self.id + ".onnx.json", self.json_size, md5=self.md5_json, is_json=True),
            AssetFile(rel + ".onnx", self.id + ".onnx", self.size, md5=self.md5_onnx),
        ]


CATALOG: list[VoiceInfo] = [
    VoiceInfo("ru_RU-irina-medium", "Ирина", "женский", 63201294, "21fbe77fdc68bdc35d7adb6bf4f52199",
              4765, "e239bb7f22d5de4a44ec6b1cb6c06bb5", "датасет RHVoice, лицензия не указана", "", "unknown"),
    VoiceInfo("ru_RU-denis-medium", "Денис", "мужской", 63221984, "0fdddcfaf23c01e9804bab8004e7d725",
              6196, "f4932d114829349b68007cbf4ee5147e", "датасет CC0", "нужен Piper 1.5+", "free"),
    VoiceInfo("ru_RU-dmitri-medium", "Дмитрий", "мужской", 63221984, "3f68914893fb107c454fd05e80196981",
              6197, "7ba9b8c1470022d238b09c997bd46a9f", "датасет CC0", "нужен Piper 1.5+", "free"),
    VoiceInfo("ru_RU-ruslan-medium", "Руслан", "мужской", 63201294, "731eb188e63b4c57320e38047ba2d850",
              4882, "ae6e273bd38d6ecb05c2d1969b24db0c", "датасет CC BY-NC-SA 4.0 (некоммерческое)",
              "только для личного использования", "noncommercial"),
]


def clamp_speed(speed: Optional[float]) -> float:
    try:
        v = float(speed if speed is not None else 1.0)
    except (TypeError, ValueError):
        v = 1.0
    return round(max(SPEED_MIN, min(SPEED_MAX, v)), 2)


def length_scale(speed: Optional[float]) -> float:
    """Скорость в UI (0.8 медленнее … 1.3 быстрее) -> --length_scale Piper (длина фонем, обратная величина)."""
    return round(1.0 / clamp_speed(speed), 3)


class VoiceManager:
    def __init__(self, data_dir: Path, catalog: Optional[list] = None, base_url: str = HF_BASE,
                 downloader: Optional[Downloader] = None, silero_base: str = SILERO_BASE,
                 silero_loader: Optional[Callable] = None, silero_stresser: Optional[Callable] = None):
        self.dir = Path(data_dir) / "voices"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.silero_dir = self.dir / "silero"
        self.cache_dir = self.dir / ".preview"
        self.catalog = list(catalog if catalog is not None else CATALOG + silero_catalog())
        self.base_url = base_url
        self.silero_base = silero_base
        self.silero_loader = silero_loader      # для тестов: мок модели
        self.silero_stresser = silero_stresser  # для тестов: мок расстановки ударений
        self.dl = downloader or Downloader(timeout=120)
        self._preview_lock = threading.Lock()

    def get(self, voice_id: str):
        return next((v for v in self.catalog if v.id == voice_id), None)

    @staticmethod
    def _key(v) -> str:
        """Ключ загрузки: у голосов Silero — общая модель."""
        return f"silero:{v.model}" if isinstance(v, SileroVoice) else v.id

    def model_path(self, voice_id: str) -> Optional[Path]:
        v = self.get(voice_id)
        if isinstance(v, SileroVoice):
            p = self.silero_dir / v.m.file
            return p if p.is_file() else None
        onnx, cfg = self.dir / f"{voice_id}.onnx", self.dir / f"{voice_id}.onnx.json"
        return onnx if onnx.is_file() and cfg.is_file() else None

    def installed(self, voice_id: str) -> bool:
        return self.model_path(voice_id) is not None

    def needs(self, v) -> Optional[str]:
        """Чего не хватает для синтеза (подсказка установки) или None."""
        if isinstance(v, SileroVoice) and self.silero_loader is None:
            return missing_hint(v)
        return None

    def list(self) -> list[dict]:
        out = []
        for v in self.catalog:
            st = self.dl.state(self._key(v))
            out.append({"id": v.id, "name": v.name, "gender": v.gender, "gender_verified": False,
                        "size_bytes": v.size, "license": v.license, "note": v.note,
                        "engine": v.engine, "license_kind": v.license_kind,
                        "personal_only": v.license_kind != "free",
                        "accent": bool(getattr(v, "accent_lang", "")),
                        "model": getattr(v, "model", v.id),
                        "needs": self.needs(v),
                        "installed": self.installed(v.id), "download": st.public()})
        return out

    def _dl_args(self, v):
        if isinstance(v, SileroVoice):
            return self._key(v), v.files(), self.silero_dir, self.silero_base
        return v.id, v.files(), self.dir, self.base_url

    def start_download(self, voice_id: str) -> dict:
        v = self._must(voice_id)
        return self.dl.start(*self._dl_args(v)).public()

    def download_sync(self, voice_id: str) -> dict:
        v = self._must(voice_id)
        return self.dl.run(*self._dl_args(v)).public()

    def siblings(self, voice_id: str) -> list[str]:
        """Голоса, которые пропадут вместе с этим при удалении (общая модель)."""
        v = self._must(voice_id)
        if isinstance(v, SileroVoice):
            return [x.id for x in self.catalog if isinstance(x, SileroVoice) and x.model == v.model]
        return [v.id]

    def delete(self, voice_id: str) -> list[str]:
        v = self._must(voice_id)
        gone = self.siblings(voice_id)
        if isinstance(v, SileroVoice):
            for p in (self.silero_dir / v.m.file, self.silero_dir / (v.m.file + ".sha256")):
                p.unlink(missing_ok=True)
        else:
            for p in (self.dir / f"{voice_id}.onnx", self.dir / f"{voice_id}.onnx.json"):
                p.unlink(missing_ok=True)
        for vid in gone:
            for p in self.cache_dir.glob(f"{vid}_*.wav"):
                p.unlink(missing_ok=True)
        return gone

    def engine(self, voice_id: str, speed: Optional[float], piper_factory: Callable[[str, float], object]):
        """Готовый движок для голоса из каталога. RuntimeError, если голос не скачан или нет зависимостей."""
        v = self._must(voice_id)
        model = self.model_path(voice_id)
        if not model:
            raise RuntimeError("Голос не скачан: откройте «Голоса» и нажмите «Скачать»")
        sp = clamp_speed(speed)
        if isinstance(v, SileroVoice):
            hint = self.needs(v)
            if hint:
                raise RuntimeError(f"Для голосов Silero {hint}")
            return SileroTTS(str(model), v, sp, model_loader=self.silero_loader, stresser=self.silero_stresser)
        return piper_factory(str(model), length_scale(sp))

    def _must(self, voice_id: str) -> VoiceInfo:
        v = self.get(voice_id)
        if not v:
            raise KeyError(voice_id)
        return v

    def preview(self, voice_id: str, speed: Optional[float], tts_factory: Callable[[str, float], object]) -> Path:
        """WAV с фразой PREVIEW_TEXT. Кэшируется по голосу, скорости и тексту.
        tts_factory(model, length_scale) нужен только для Piper."""
        model = self.model_path(voice_id)
        if not model:
            raise FileNotFoundError(voice_id)
        sp = clamp_speed(speed)
        tag = hashlib.sha1(f"{PREVIEW_TEXT}|{model.stat().st_size}".encode()).hexdigest()[:8]
        out = self.cache_dir / f"{voice_id}_{sp:.2f}_{tag}.wav"
        with self._preview_lock:
            if out.is_file() and out.stat().st_size > 44:
                return out
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tts = self.engine(voice_id, sp, tts_factory)
            tmp = out.with_suffix(".tmp.wav")
            tts.synthesize(PREVIEW_TEXT, tmp)
            tmp.replace(out)
        return out
