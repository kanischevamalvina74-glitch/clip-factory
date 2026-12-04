"""Озвучка: подключаемые движки. Только локальные — облачного TTS нет."""
from __future__ import annotations

import shutil
import sys
import subprocess
import wave
from pathlib import Path
from typing import Optional, Protocol

from .config import TTSSettings


class TTSEngine(Protocol):
    name: str

    def available(self) -> bool: ...

    def synthesize(self, text: str, out_wav: Path) -> float: ...


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate() or 1)


class NoTTS:
    name = "none"

    def available(self) -> bool:
        return True

    def synthesize(self, text: str, out_wav: Path) -> float:
        raise RuntimeError("Озвучка выключена")


class PiperTTS:
    """Piper (https://github.com/rhasspy/piper): бинарник + голос .onnx на машине пользователя."""
    name = "piper"

    def __init__(self, binary: str, model: str, length_scale: float = 1.0):
        self.binary = binary
        self.model = model
        self.length_scale = length_scale

    def _bin(self) -> Optional[str]:
        if self.binary and Path(self.binary).is_file():
            return self.binary
        return shutil.which(self.binary or "piper")

    @staticmethod
    def _module() -> bool:
        """Piper, поставленный как Python-пакет (pip install piper-tts)."""
        import importlib.util
        return importlib.util.find_spec("piper") is not None

    def _cmd(self) -> Optional[list]:
        exe = self._bin()
        if exe:
            return [exe]
        if self._module():
            return [sys.executable, "-m", "piper"]
        return None

    def available(self) -> bool:
        return bool(self._cmd()) and bool(self.model) and Path(self.model).is_file()

    def synthesize(self, text: str, out_wav: Path) -> float:
        cmd = self._cmd()
        if not cmd or not self.available():
            raise RuntimeError("Piper не найден: укажите путь к piper и голосу .onnx в настройках")
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        args = [*cmd, "--model", self.model, "--output_file", str(out_wav)]
        if abs(self.length_scale - 1.0) > 1e-3:
            args += ["--length_scale", f"{self.length_scale:.3f}"]
        r = subprocess.run(args,
                           input=text.encode("utf-8"), capture_output=True, timeout=300)
        if r.returncode != 0 or not out_wav.exists():
            raise RuntimeError("Piper завершился с ошибкой: " + r.stderr.decode("utf-8", "replace")[-300:])
        return wav_duration(out_wav)


def make_tts(s: TTSSettings, model: Optional[str] = None, length_scale: float = 1.0) -> TTSEngine:
    """Движок озвучки. model — путь к .onnx (голос проекта); без него — голос из настроек."""
    if model:
        return PiperTTS(s.piper_path, model, length_scale)
    if s.engine == "piper":
        return PiperTTS(s.piper_path, s.piper_model, length_scale)
    return NoTTS()


def voices_info(s: TTSSettings) -> dict:
    from .silero import TORCH_HINT, STRESS_HINT, stress_available, torch_available
    piper = PiperTTS(s.piper_path, s.piper_model)
    torch_ok, stress_ok = torch_available(), stress_available()
    return {
        "engine": s.engine,
        "engines": [
            {"id": "none", "name": "Без озвучки", "available": True},
            {"id": "piper", "name": "Piper (локально)", "available": piper.available(),
             "binary_found": bool(piper._cmd()), "model": s.piper_model},
            {"id": "silero", "name": "Silero (локально, CPU)", "available": torch_ok,
             "torch": torch_ok, "stress": stress_ok,
             "hint": None if torch_ok and stress_ok else (TORCH_HINT if not torch_ok else STRESS_HINT)},
        ],
    }
