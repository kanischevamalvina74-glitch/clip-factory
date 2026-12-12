"""«Мой голос»: своя запись вместо TTS и перенос своего тембра на любой голос Piper/Silero.

1. Запись (простой режим): микрофон в приложении или загруженный файл — на всю озвучку или по сценам.
   Любой формат приводится ffmpeg к WAV 44.1 кГц моно в папке данных проекта.
2. Клон тембра (локально): образец 10–60 с → профиль голоса (эмбеддинг тембра OpenVoice V2).
   При рендере речь выбранного голоса Piper/Silero прогоняется через конвертер тембра OpenVoice V2
   (https://github.com/myshell-ai/OpenVoice, MIT; веса https://huggingface.co/myshell-ai/OpenVoiceV2, MIT).
   Нужен PyTorch (CPU; CUDA — если есть и включено). Код конвертера — в third_party/openvoice.

Профили хранятся только локально. Создать профиль можно только с подтверждением
«Это мой голос, или у меня есть разрешение владельца».
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .assets import AssetFile, Downloader

OV_BASE = "https://huggingface.co/myshell-ai/OpenVoiceV2/resolve/main/converter"
OV_FILES = [
    # размеры и sha256 — по загрузке 2026-12-04
    AssetFile("config.json", "config.json", 838,
              sha256="9dfff60350b8c63f2c664efd92a61b2516efb22671466960f0e5dfebd881fa47", is_json=True),
    AssetFile("checkpoint.pth", "checkpoint.pth", 131320490,
              sha256="9652c27e92b6b2a91632590ac9962ef7ae2b712e5c5b7f4c34ec55ee2b37ab9e"),
]
OV_DIRNAME = "openvoice_v2"
SAMPLE_MIN_S, SAMPLE_MAX_S = 10.0, 60.0
CONSENT_TEXT = "Это мой голос, или у меня есть разрешение владельца"
CLONE_HINT = ("нужно установить: pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu "
              "и pip install numpy")
REC_EXT = (".wav", ".mp3", ".ogg", ".oga", ".webm", ".m4a", ".aac", ".flac", ".opus")


def ffmpeg() -> str:
    from .render import ffmpeg_exe
    return ffmpeg_exe()


def to_wav(src: Path, dst: Path, sr: int = 44100, max_s: Optional[float] = None) -> float:
    """Любой аудиофайл (в т.ч. webm/ogg с микрофона браузера) → WAV моно. Возвращает длину."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg(), "-y", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", str(sr)]
    if max_s:
        cmd += ["-t", f"{max_s:.2f}"]
    tmp = dst.with_name(dst.stem + ".tmp.wav")
    r = subprocess.run(cmd + [str(tmp)], capture_output=True)
    if r.returncode != 0 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        raise ValueError("Не удалось прочитать аудио: " + r.stderr.decode("utf-8", "replace")[-200:])
    tmp.replace(dst)
    from .tts import wav_duration
    d = wav_duration(dst)
    if d < 0.3:
        dst.unlink(missing_ok=True)
        raise ValueError("Запись слишком короткая или пустая")
    return d


# ---------- 1. своя запись ----------
class Recordings:
    """Записи голоса проекта: recordings/<pid>/full.wav и scene_<i>.wav."""

    def __init__(self, data_dir: Path):
        self.root = Path(data_dir) / "recordings"

    def _dir(self, pid: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", pid):
            raise ValueError("bad project id")
        return self.root / pid

    @staticmethod
    def key_name(key: str) -> str:
        if key == "full":
            return "full.wav"
        if re.fullmatch(r"\d{1,3}", key):
            return f"scene_{int(key)}.wav"
        raise ValueError("Ключ записи: full или номер сцены")

    def save(self, pid: str, key: str, src: Path) -> float:
        return to_wav(src, self._dir(pid) / self.key_name(key), max_s=600)

    def path(self, pid: str, key: str) -> Optional[Path]:
        p = self._dir(pid) / self.key_name(key)
        return p if p.is_file() else None

    def delete(self, pid: str, key: Optional[str] = None) -> None:
        d = self._dir(pid)
        if key is None:
            shutil.rmtree(d, ignore_errors=True)
        else:
            (d / self.key_name(key)).unlink(missing_ok=True)

    def list(self, pid: str) -> dict:
        from .tts import wav_duration
        d = self._dir(pid)
        full: Optional[float] = None
        scenes: dict[str, float] = {}
        if (d / "full.wav").is_file():
            full = round(wav_duration(d / "full.wav"), 2)
        for p in sorted(d.glob("scene_*.wav")):
            scenes[p.stem.split("_")[1]] = round(wav_duration(p), 2)
        return {"full": full, "scenes": scenes}

    def for_render(self, pid: str, mode: str) -> Optional[dict]:
        d = self._dir(pid)
        if mode == "full":
            p = d / "full.wav"
            return {"full": p} if p.is_file() else None
        scenes = {int(p.stem.split("_")[1]): p for p in d.glob("scene_*.wav")}
        return {"scenes": scenes} if scenes else None


# ---------- 2. клон тембра ----------
def torch_available() -> bool:
    return importlib.util.find_spec("torch") is not None and importlib.util.find_spec("numpy") is not None


def cuda_available() -> bool:
    if not torch_available():
        return False
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:  # noqa: BLE001
        return False


@dataclass
class Profile:
    id: str
    name: str
    created: float
    sample_s: float
    consent: str

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "created": self.created, "sample_s": round(self.sample_s, 1),
                "consent": self.consent}


class OpenVoiceConverter:
    """Конвертер тембра OpenVoice V2 (код из third_party/openvoice, без водяных знаков)."""

    def __init__(self, model_dir: Path, device: str = "cpu"):
        import torch
        from .third_party.openvoice import utils
        from .third_party.openvoice.models import SynthesizerTrn
        hps = utils.get_hparams_from_file(str(model_dir / "config.json"))
        model = SynthesizerTrn(len(getattr(hps, "symbols", [])), hps.data.filter_length // 2 + 1,
                               n_speakers=hps.data.n_speakers, **hps.model).to(device)
        model.eval()
        ckpt = torch.load(str(model_dir / "checkpoint.pth"), map_location=torch.device(device))
        model.load_state_dict(ckpt["model"], strict=False)
        self.model, self.hps, self.device, self.torch = model, hps, device, torch
        self.sr = hps.data.sampling_rate

    def _load(self, path: Path):
        """Аудио → float32 моно с частотой модели (через ffmpeg, без librosa)."""
        import numpy as np
        r = subprocess.run([ffmpeg(), "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(self.sr),
                            "-f", "f32le", "-"], capture_output=True)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg: " + r.stderr.decode("utf-8", "replace")[-200:])
        return self.torch.from_numpy(np.frombuffer(r.stdout, dtype=np.float32).copy())

    def _spec(self, y):
        from .third_party.openvoice.mel_processing import spectrogram_torch
        h = self.hps.data
        return spectrogram_torch(y.unsqueeze(0).to(self.device), h.filter_length, h.sampling_rate, h.hop_length,
                                 h.win_length, center=False).to(self.device)

    def embedding(self, path: Path):
        with self.torch.no_grad():
            spec = self._spec(self._load(path))
            return self.model.ref_enc(spec.transpose(1, 2)).unsqueeze(-1).detach()

    def convert(self, src: Path, tgt_se, out: Path, tau: float = 0.3) -> None:
        from .silero import write_wav
        with self.torch.no_grad():
            src_se = self.embedding(src)
            spec = self._spec(self._load(src))
            lengths = self.torch.LongTensor([spec.size(-1)]).to(self.device)
            audio = self.model.voice_conversion(spec, lengths, sid_src=src_se, sid_tgt=tgt_se, tau=tau)[0][0, 0]
        write_wav(out, audio.cpu().float(), self.sr)


class MyVoice:
    def __init__(self, data_dir: Path, models_dir: Optional[Path] = None, downloader: Optional[Downloader] = None,
                 base_url: str = OV_BASE, converter_factory: Optional[Callable[[Path, str], object]] = None):
        self.data = Path(data_dir)
        self.profiles_dir = self.data / "voice_profiles"
        self.default_models_dir = self.data / "models"
        self.models_dir = Path(models_dir) if models_dir else self.default_models_dir
        self.dl = downloader or Downloader(timeout=120)
        self.base_url = base_url
        self._factory = converter_factory
        self._conv: dict[tuple, object] = {}
        self._lock = threading.Lock()

    # --- модель ---
    def set_models_dir(self, path: Optional[str]) -> None:
        self.models_dir = Path(path).expanduser() if path else self.default_models_dir

    @property
    def model_dir(self) -> Path:
        return self.models_dir / OV_DIRNAME

    def model_installed(self) -> bool:
        return all((self.model_dir / f.name).is_file() for f in OV_FILES)

    def needs(self) -> Optional[str]:
        if self._factory is None and not torch_available():
            return CLONE_HINT
        return None

    def start_download(self) -> dict:
        return self.dl.start("openvoice_v2", OV_FILES, self.model_dir, self.base_url).public()

    def download_sync(self) -> dict:
        return self.dl.run("openvoice_v2", OV_FILES, self.model_dir, self.base_url).public()

    def delete_model(self) -> None:
        shutil.rmtree(self.model_dir, ignore_errors=True)
        self._conv.clear()

    def status(self, use_gpu: bool = False) -> dict:
        return {"torch": torch_available() or self._factory is not None, "cuda": cuda_available(),
                "needs": self.needs(), "model_installed": self.model_installed(),
                "model_size_bytes": sum(f.size or 0 for f in OV_FILES),
                "models_dir": str(self.models_dir), "default_models_dir": str(self.default_models_dir),
                "download": self.dl.state("openvoice_v2").public(), "device": self.device(use_gpu),
                "consent_text": CONSENT_TEXT, "sample_min_s": SAMPLE_MIN_S, "sample_max_s": SAMPLE_MAX_S,
                "profiles": [p.public() for p in self.profiles()]}

    def device(self, use_gpu: bool) -> str:
        return "cuda" if use_gpu and cuda_available() else "cpu"

    def converter(self, use_gpu: bool = False):
        if not self.model_installed():
            raise RuntimeError("Модель «Мой голос» не скачана: откройте «Мой голос» и нажмите «Скачать модель»")
        hint = self.needs()
        if hint:
            raise RuntimeError("Для «Мой голос» " + hint)
        dev = self.device(use_gpu)
        key = (str(self.model_dir), dev)
        with self._lock:
            if key not in self._conv:
                f = self._factory or (lambda d, dv: OpenVoiceConverter(d, dv))
                self._conv[key] = f(self.model_dir, dev)
            return self._conv[key]

    # --- профили ---
    def _pdir(self, pid: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{12}", pid):
            raise KeyError(pid)
        return self.profiles_dir / pid

    def profiles(self) -> list[Profile]:
        out = []
        for meta in sorted(self.profiles_dir.glob("*/profile.json")):
            try:
                out.append(Profile(**json.loads(meta.read_text("utf-8"))))
            except Exception:  # noqa: BLE001
                continue
        return sorted(out, key=lambda p: p.created)

    def get(self, pid: str) -> Optional[Profile]:
        try:
            meta = self._pdir(pid) / "profile.json"
        except KeyError:
            return None
        return Profile(**json.loads(meta.read_text("utf-8"))) if meta.is_file() else None

    def create_profile(self, name: str, consent: bool, sample: Path, use_gpu: bool = False) -> Profile:
        if not consent:
            raise PermissionError(f"Нужно подтверждение: «{CONSENT_TEXT}»")
        name = re.sub(r"\s+", " ", name or "").strip()[:60] or "Мой голос"
        pid = uuid.uuid4().hex[:12]
        d = self._pdir(pid)
        d.mkdir(parents=True, exist_ok=True)
        try:
            dur = to_wav(sample, d / "sample.wav", sr=22050, max_s=SAMPLE_MAX_S + 0.5)
            if dur < SAMPLE_MIN_S:
                raise ValueError(f"Образец {dur:.1f} с — нужно от {SAMPLE_MIN_S:.0f} до {SAMPLE_MAX_S:.0f} секунд")
            conv = self.converter(use_gpu)
            _save_se(conv.embedding(d / "sample.wav"), d)
            prof = Profile(pid, name, time.time(), dur, CONSENT_TEXT)
            (d / "profile.json").write_text(json.dumps(prof.__dict__, ensure_ascii=False), "utf-8")
            return prof
        except BaseException:
            shutil.rmtree(d, ignore_errors=True)
            raise

    def delete_profile(self, pid: str) -> None:
        shutil.rmtree(self._pdir(pid), ignore_errors=True)

    def sample_path(self, pid: str) -> Optional[Path]:
        p = self._pdir(pid) / "sample.wav"
        return p if p.is_file() else None

    def embedding(self, pid: str, device: str):
        return _load_se(self._pdir(pid), device)

    def wrap(self, base, profile_id: str, use_gpu: bool = False) -> "ClonedTTS":
        if not self.get(profile_id):
            raise RuntimeError("Профиль голоса не найден — выберите другой в редакторе")
        conv = self.converter(use_gpu)
        return ClonedTTS(base, conv, self.embedding(profile_id, self.device(use_gpu)))


def _save_se(se, d: Path) -> None:
    """Эмбеддинг тембра: se.pt (torch) или se.json (мок в тестах без torch)."""
    if hasattr(se, "cpu"):
        import torch
        torch.save(se.cpu(), str(d / "se.pt"))
    else:
        (d / "se.json").write_text(json.dumps(se), "utf-8")


def _load_se(d: Path, device: str):
    if (d / "se.pt").is_file():
        import torch
        return torch.load(str(d / "se.pt"), map_location=torch.device(device)).to(device)
    if (d / "se.json").is_file():
        return json.loads((d / "se.json").read_text("utf-8"))
    raise RuntimeError("Профиль голоса не найден — создайте его заново в «Мой голос»")


class ClonedTTS:
    """Голос Piper/Silero → тембр профиля."""
    name = "cloned"

    def __init__(self, base, converter, target_se):
        self.base, self.converter, self.target_se = base, converter, target_se

    def available(self) -> bool:
        return self.base.available()

    def synthesize(self, text: str, out_wav: Path) -> float:
        out_wav = Path(out_wav)
        with tempfile.TemporaryDirectory(prefix="cf_mv_") as tmp:
            src = Path(tmp) / "src.wav"
            self.base.synthesize(text, src)
            self.converter.convert(src, self.target_se, out_wav)
        from .tts import wav_duration
        return wav_duration(out_wav)
