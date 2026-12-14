"""Каталог голосов: русские (Piper и Silero) и по одному-два свободных голоса Piper для языков перевода, загрузка в папку данных, прослушивание с кэшем.

Голоса Silero описаны в silero.py: несколько голосов делят один файл модели, поэтому
скачивание/удаление одного такого голоса скачивает/удаляет модель для всех её голосов.

Источник: https://huggingface.co/rhasspy/piper-voices (voices.json, проверено 2026-12-04).
Размеры и md5 взяты из voices.json. Пол диктора в MODEL_CARD не указан —
он определён по имени голоса и НЕ проверен по первоисточнику.
Лицензии — это лицензии датасетов из MODEL_CARD каждого голоса.
"""
from __future__ import annotations

import builtins
import dataclasses
import hashlib
import json
import logging
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .assets import AssetFile, Downloader
from .silero import SILERO_BASE, SileroTTS, SileroVoice, missing_hint, silero_catalog

HF_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
# Голоса в rhasspy/piper-voices иногда переобучают: файлы меняются, а встроенные размеры и md5 устаревают
# («файл больше ожидаемого»). Перед загрузкой берём свежие размеры и md5 из voices.json того же репозитория.
MANIFEST_NAME = "voices.json"
log = logging.getLogger(__name__)
PREVIEW_TEXT = "Привет! Так звучит мой голос в ваших роликах."
PREVIEW_TEXTS = {
    "ru": PREVIEW_TEXT,
    "en": "Hi! This is how my voice sounds in your videos.",
    "es": "¡Hola! Así suena mi voz en tus vídeos.",
    "de": "Hallo! So klingt meine Stimme in deinen Videos.",
    "fr": "Salut ! Voici ma voix dans tes vidéos.",
    "pt": "Olá! É assim que a minha voz soa nos seus vídeos.",
    "it": "Ciao! Ecco come suona la mia voce nei tuoi video.",
    "uk": "Привіт! Так звучить мій голос у ваших роликах.",
}


def preview_text(lang: str) -> str:
    return PREVIEW_TEXTS.get(lang, PREVIEW_TEXT)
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

    @property
    def locale(self) -> str:
        return self.id.split("-")[0]

    @property
    def lang(self) -> str:
        return self.locale.split("_")[0]

    def files(self) -> list[AssetFile]:
        quality = self.id.split("-")[-1]
        rel = f"{self.lang}/{self.locale}/{self.speaker}/{quality}/{self.id}"
        return [
            AssetFile(rel + ".onnx.json", self.id + ".onnx.json", self.json_size, md5=self.md5_json, is_json=True),
            AssetFile(rel + ".onnx", self.id + ".onnx", self.size, md5=self.md5_onnx),
        ]


CATALOG: list[VoiceInfo] = [
    # 2026-12-07 голос переобучен в rhasspy/piper-voices (новые файлы, нужен Piper 1.5+)
    VoiceInfo("ru_RU-irina-medium", "Ирина", "женский", 63221984, "a7e61525daefc165af950d664ce644dd",
              6142, "1a22baddac31c67f5c0a20635a076955", "датасет RHVoice, лицензия не указана",
              "нужен Piper 1.5+", "unknown"),
    VoiceInfo("ru_RU-denis-medium", "Денис", "мужской", 63221984, "0fdddcfaf23c01e9804bab8004e7d725",
              6196, "f4932d114829349b68007cbf4ee5147e", "датасет CC0", "нужен Piper 1.5+", "free"),
    VoiceInfo("ru_RU-dmitri-medium", "Дмитрий", "мужской", 63221984, "3f68914893fb107c454fd05e80196981",
              6197, "7ba9b8c1470022d238b09c997bd46a9f", "датасет CC0", "нужен Piper 1.5+", "free"),
    VoiceInfo("ru_RU-ruslan-medium", "Руслан", "мужской", 63201294, "731eb188e63b4c57320e38047ba2d850",
              4882, "ae6e273bd38d6ecb05c2d1969b24db0c", "датасет CC BY-NC-SA 4.0 (некоммерческое)",
              "только для личного использования", "noncommercial"),
    # голоса для переводов: только датасеты, разрешающие коммерческое использование (MODEL_CARD, 2026-12-07)
    VoiceInfo("en_US-joe-medium", "Joe (английский)", "мужской", 63221984, "8dd388e2a102cbde27ca3fba4e78f488",
              6284, "52d70146e7b2340ff5fee410f2dc9041", "датасет CC0", "", "free"),
    VoiceInfo("en_US-john-medium", "John (английский)", "мужской", 63531379, "70480857f21f2560f3a232722023b36d",
              4965, "f2d04611b498e14d394385d1ec8a2d2d", "датасет LibriVox, общественное достояние", "", "free"),
    VoiceInfo("en_GB-cori-medium", "Cori (британский английский)", "женский", 63221984,
              "82937b3877db782440eecfe0b8cb204c", 6354, "01fe92fbeb956e4dec8c996e213cb085",
              "датасет CC BY 4.0 (NVIDIA Hi-Fi TTS)", "CC BY: укажите датасет в описании", "free"),
    VoiceInfo("es_ES-davefx-medium", "Davefx (испанский)", "мужской", 63221984, "0e0aa6d60c4cf692f86c27ee31801e01",
              6175, "8e9cb5395dc87dea98b87406b407c963", "датасет CC0", "", "free"),
    VoiceInfo("de_DE-thorsten-medium", "Thorsten (немецкий)", "мужской", 63221984,
              "e2fe077168bfe802e951e717dfa85873", 6455, "dac4f7530c978753aeb40f214245659f", "датасет CC0", "", "free"),
    VoiceInfo("fr_FR-siwis-medium", "Siwis (французский)", "женский", 63221984, "bb8456dcd54ce8143ee62c19bf2d4b41",
              6369, "9b6d1fac88510aa90c0cfc5a74e224fe", "датасет CC BY 4.0 (SIWIS)",
              "CC BY: укажите датасет в описании", "free"),
    VoiceInfo("pt_BR-faber-medium", "Faber (португальский, Бразилия)", "мужской", 63221984,
              "9bf6f0670e3651512a786434bd0a6efe", 6257, "ab7990a354da6eca95f2f259f8f6464a", "датасет CC0", "", "free"),
    VoiceInfo("it_IT-paola-medium", "Paola (итальянский)", "женский", 63221984, "a30ce2075673dad72e1b80847ba47543",
              6114, "f1cd952cef30216fe657e162f3404512", "датасет CC0", "", "free"),
    VoiceInfo("uk_UA-ukrainian_tts-medium", "Лада (украинский)", "женский", 76735663,
              "3366c3d4f31cb77966fb14d042956b4f", 2002, "3bf9b2b1fcc8e599947cdda4af130498", "датасет CC0",
              "в модели три диктора, используется первый", "free"),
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


def _fetch_manifest(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=15) as r:  # noqa: S310 — фиксированный https-адрес
        data = json.loads(r.read().decode("utf-8"))
    return data if isinstance(data, dict) else {}


class VoiceManager:
    def __init__(self, data_dir: Path, catalog: Optional[list] = None, base_url: str = HF_BASE,
                 downloader: Optional[Downloader] = None, silero_base: str = SILERO_BASE,
                 silero_loader: Optional[Callable] = None, silero_stresser: Optional[Callable] = None,
                 manifest_loader: Optional[Callable[[str], dict]] = None):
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
        self._manifest_loader = manifest_loader or _fetch_manifest
        self._manifest: Optional[dict] = None
        self._manifest_lock = threading.Lock()

    def _fresh_manifest(self) -> dict:
        """voices.json из того же источника; при ошибке сети — пустой (тогда встроенные значения)."""
        with self._manifest_lock:
            if self._manifest is None:
                url = self.base_url.rstrip("/") + "/" + MANIFEST_NAME
                try:
                    self._manifest = self._manifest_loader(url)
                except Exception as e:  # сеть, JSON — не мешаем загрузке
                    log.warning("Не удалось получить %s: %s", url, e)
                    return {}
            return self._manifest

    def _piper_files(self, v: "VoiceInfo") -> list[AssetFile]:
        files = v.files()
        entry = (self._fresh_manifest().get(v.id) or {}).get("files") or {}
        out = []
        for af in files:
            meta = entry.get(af.url)
            if isinstance(meta, dict) and isinstance(meta.get("size_bytes"), int) and meta.get("md5_digest"):
                if meta["size_bytes"] != af.size or meta["md5_digest"] != af.md5:
                    log.info("Голос %s обновлён в источнике: %s", v.id, af.name)
                af = dataclasses.replace(af, size=meta["size_bytes"], md5=meta["md5_digest"])
            out.append(af)
        return out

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
                        "lang": getattr(v, "lang", "ru"),
                        "model": getattr(v, "model", v.id),
                        "needs": self.needs(v),
                        "installed": self.installed(v.id), "download": st.public()})
        return out

    def _dl_args(self, v):
        if isinstance(v, SileroVoice):
            return self._key(v), v.files(), self.silero_dir, self.silero_base
        return v.id, self._piper_files(v), self.dir, self.base_url

    def start_download(self, voice_id: str) -> dict:
        v = self._must(voice_id)
        return self.dl.start(*self._dl_args(v)).public()

    def download_sync(self, voice_id: str) -> dict:
        v = self._must(voice_id)
        return self.dl.run(*self._dl_args(v)).public()

    def siblings(self, voice_id: str) -> builtins.list[str]:  # list здесь — метод класса
        """Голоса, которые пропадут вместе с этим при удалении (общая модель)."""
        v = self._must(voice_id)
        if isinstance(v, SileroVoice):
            return [x.id for x in self.catalog if isinstance(x, SileroVoice) and x.model == v.model]
        return [v.id]

    def delete(self, voice_id: str) -> builtins.list[str]:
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
        text = preview_text(getattr(self.get(voice_id), "lang", "ru"))
        tag = hashlib.sha1(f"{text}|{model.stat().st_size}".encode()).hexdigest()[:8]
        out = self.cache_dir / f"{voice_id}_{sp:.2f}_{tag}.wav"
        with self._preview_lock:
            if out.is_file() and out.stat().st_size > 44:
                return out
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tts = self.engine(voice_id, sp, tts_factory)
            tmp = out.with_suffix(".tmp.wav")
            tts.synthesize(text, tmp)
            tmp.replace(out)
        return out
