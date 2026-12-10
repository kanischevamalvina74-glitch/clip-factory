"""Настройки Clip Factory: папка данных, LLM-провайдер, бренд, озвучка.

Настройки хранятся в settings.json в папке данных пользователя.
API-ключ никогда не возвращается наружу целиком — только в маске.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

PACKAGE_DIR = Path(__file__).resolve().parent
FONTS_DIR = PACKAGE_DIR / "fonts"
DEFAULT_FONT = FONTS_DIR / "Montserrat-Variable.ttf"


def default_data_dir() -> Path:
    override = os.environ.get("CLIPFACTORY_DATA")
    if override:
        return Path(override)
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "ClipFactory"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ClipFactory"
    # Linux: ~/.local/share/ClipFactory — та же папка, что у оболочки (AppImage/.deb). Раньше ядро
    # из исходников писало в ~/.local/share/clip-factory: если там уже есть данные, а новой папки нет,
    # остаёмся на старой, чтобы ничего не потерять.
    xdg = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    new, legacy = Path(xdg) / "ClipFactory", Path(xdg) / "clip-factory"
    if not (new / "settings.json").is_file() and (legacy / "settings.json").is_file():
        return legacy
    return new


class LLMSettings(BaseModel):
    provider: Literal["ollama", "openai-compatible", "groq", "nvidia"] = "ollama"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:7b"
    api_base_url: str = "https://openrouter.ai/api/v1"
    api_key: str = ""
    api_model: str = "openai/gpt-4o-mini"
    # облачные провайдеры: ключи — в хранилище ключей (keystore), не в settings.json
    groq_model: str = ""      # "" — выбрать первую подходящую из GET /models
    nvidia_model: str = "meta/llama-3.3-70b-instruct"
    temperature: float = Field(0.7, ge=0, le=2)
    timeout_s: float = Field(180, ge=5, le=1200)


class BrandSettings(BaseModel):
    background: str = "#1B1C1E"
    background2: str = "#26272A"
    accent: str = "#4C7DFF"
    text: str = "#F4F5F7"
    muted: str = "#9AA0AA"
    font: str = "Montserrat"
    logo_path: Optional[str] = None


class TTSSettings(BaseModel):
    engine: Literal["none", "piper"] = "none"
    piper_path: str = "piper"
    piper_model: str = ""  # свой путь к .onnx голосу (голос «custom»)
    default_voice: str = ""  # id голоса из каталога по умолчанию; "" — свой путь piper_model
    default_speed: float = Field(1.0, ge=0.8, le=1.3)
    music_volume: float = Field(0.18, ge=0, le=1)


class MyVoiceSettings(BaseModel):
    """«Мой голос»: где лежит модель OpenVoice (можно на HDD) и разрешено ли использовать видеокарту."""
    models_dir: str = ""   # "" — папка данных/models
    use_gpu: bool = False  # CUDA, если есть; иначе CPU


class CloudSettings(BaseModel):
    """Облако: что проверено кнопкой «Проверить ключ» и включённые функции (ключи хранятся отдельно)."""
    whisper_captions: bool = False          # Groq Whisper: точное время слов в субтитрах
    nvidia_image_model: str = ""            # выбранная модель картинок; "" — первая доступная
    nvidia_image_models: list[dict] = Field(default_factory=list)  # результат проверки


class AsrSettings(BaseModel):
    """Точное время слов в субтитрах: Whisper на своём компьютере (модуль «Whisper»)."""
    local: bool = False
    model: Literal["base", "small"] = "small"


class ProjectLive(BaseModel):
    """Режим «Живые сцены» конкретного ролика."""
    mode: Literal["classic", "live"] = "classic"
    backend: Literal["local", "nvidia", "auto"] = "auto"   # auto: облако NVIDIA, если нет — видеокарта
    look: Literal["character", "cinematic", "anime", "cartoon3d"] = "character"
    # движок кадров на своей видеокарте: «Быстро» (SD 1.5) или «Высокое качество» (FLUX.2 klein 4B, медленнее)
    engine: Literal["sd15", "flux2_klein"] = "sd15"
    lipsync: bool = True
    captions: bool = True
    seed: Optional[int] = Field(None, ge=0, le=2_147_483_647)  # None — от id проекта


class ProjectAudio(BaseModel):
    """Голос и музыка конкретного ролика (хранится в проекте)."""
    voice_id: Optional[str] = None      # None — по умолчанию; "none" — без голоса; "custom" — свой .onnx; "recorded" — своя запись
    voice_speed: Optional[float] = Field(None, ge=0.8, le=1.3)  # None — скорость по умолчанию
    recording_mode: Literal["full", "scenes"] = "scenes"  # своя запись: на весь ролик или по сценам
    voice_profile: Optional[str] = None  # профиль «Мой голос»: тембр переносится на голос Piper/Silero
    music_source: Optional[Literal["none", "library", "upload"]] = None  # None — свой файл, если загружен
    music_id: Optional[str] = None
    music_name: Optional[str] = None    # имя загруженного файла (для таймлайна)
    music_volume: Optional[float] = Field(None, ge=0, le=1)     # None — громкость из настроек
    music_ducking: bool = True
    music_fade_s: float = Field(1.5, ge=0, le=5)
    music_start_s: float = Field(0.0, ge=0, le=600)
    # трек «Из интернета» (Openverse/Jamendo): лицензия и атрибуция — в описание при экспорте
    music_license: Optional[str] = None
    music_attribution: Optional[str] = Field(None, max_length=600)
    music_page: Optional[str] = Field(None, max_length=400)


class MusicWebSettings(BaseModel):
    """Музыка «Из интернета»: Openverse — без ключа; Jamendo — бесплатный client_id с developer.jamendo.com."""
    jamendo_client_id: str = ""
    allow_noncommercial: bool = False   # CC BY-NC — только для личных роликов


class MotionSettings(BaseModel):
    """«Моушн»: анимированные титры, заголовок, концовка и переходы поверх ролика (модуль на Node.js).

    engine — чем рисовать: HyperFrames (Apache-2.0, основной), Remotion (лицензия Remotion: бесплатно
    для частных лиц и компаний до 3 человек) или «off». Пока модуль движка не установлен, ролики
    собираются как раньше. browser_path — свой Chrome/Chromium/Edge, если скачанный не подходит."""
    engine: Literal["hyperframes", "remotion", "off"] = "hyperframes"
    browser_path: str = Field("", max_length=1000)
    quality: Literal["draft", "standard"] = "standard"


class UISettings(BaseModel):
    first_run_done: bool = False   # мастер первого запуска пройден или пропущен


class Settings(BaseModel):
    llm: LLMSettings = LLMSettings()
    brand: BrandSettings = BrandSettings()
    tts: TTSSettings = TTSSettings()
    myvoice: MyVoiceSettings = MyVoiceSettings()
    cloud: CloudSettings = CloudSettings()
    asr: AsrSettings = AsrSettings()
    music_web: MusicWebSettings = MusicWebSettings()
    motion: MotionSettings = MotionSettings()
    ui: UISettings = UISettings()


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "•" * len(key)
    return key[:3] + "•" * 6 + key[-4:]


def is_masked(value: str) -> bool:
    return "•" in value


class SettingsStore:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / "settings.json"
        self._lock = threading.Lock()

    def load(self) -> Settings:
        with self._lock:
            if self.path.exists():
                try:
                    return Settings.model_validate_json(self.path.read_text("utf-8"))
                except Exception:
                    pass
            return Settings()

    def save(self, settings: Settings) -> None:
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(settings.model_dump_json(indent=2), "utf-8")
            os.replace(tmp, self.path)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass

    def public(self, settings: Optional[Settings] = None) -> dict:
        s = settings or self.load()
        data = json.loads(s.model_dump_json())
        data["llm"]["api_key"] = mask_key(s.llm.api_key)
        data["llm"]["api_key_set"] = bool(s.llm.api_key)
        return data

    def update(self, patch: dict) -> Settings:
        current = self.load()
        data = json.loads(current.model_dump_json())
        for section in ("llm", "brand", "tts", "myvoice", "cloud", "asr", "music_web", "motion", "ui"):
            if isinstance(patch.get(section), dict):
                incoming = dict(patch[section])
                incoming.pop("api_key_set", None)
                if section == "llm" and "api_key" in incoming:
                    k = incoming["api_key"]
                    if k is None or (isinstance(k, str) and is_masked(k)):
                        incoming.pop("api_key")
                data[section].update(incoming)
        new = Settings.model_validate(data)
        self.save(new)
        return new
