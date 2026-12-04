"""Озвучка: подключаемые движки. Только локальные — облачного TTS нет."""
from __future__ import annotations

import shutil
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

    def __init__(self, binary: str, model: str):
        self.binary = binary
        self.model = model

    def _bin(self) -> Optional[str]:
        if self.binary and Path(self.binary).is_file():
            return self.binary
        return shutil.which(self.binary or "piper")

    def available(self) -> bool:
        return bool(self._bin()) and bool(self.model) and Path(self.model).is_file()

    def synthesize(self, text: str, out_wav: Path) -> float:
        exe = self._bin()
        if not exe or not self.available():
            raise RuntimeError("Piper не найден: укажите путь к piper и голосу .onnx в настройках")
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([exe, "--model", self.model, "--output_file", str(out_wav)],
                           input=text.encode("utf-8"), capture_output=True, timeout=300)
        if r.returncode != 0 or not out_wav.exists():
            raise RuntimeError("Piper завершился с ошибкой: " + r.stderr.decode("utf-8", "replace")[-300:])
        return wav_duration(out_wav)


def make_tts(s: TTSSettings) -> TTSEngine:
    if s.engine == "piper":
        return PiperTTS(s.piper_path, s.piper_model)
    return NoTTS()


def voices_info(s: TTSSettings) -> dict:
    piper = PiperTTS(s.piper_path, s.piper_model)
    return {
        "engine": s.engine,
        "engines": [
            {"id": "none", "name": "Без озвучки", "available": True},
            {"id": "piper", "name": "Piper (локально)", "available": piper.available(),
             "binary_found": bool(piper._bin()), "model": s.piper_model},
        ],
    }
