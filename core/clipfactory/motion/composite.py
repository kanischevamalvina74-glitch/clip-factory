"""Наложение прозрачного слоя «Моушн» на готовый ролик ffmpeg-ом (звук копируется как есть)."""
from __future__ import annotations

import re
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Optional

from ..render import SOFTWARE_ENCODER, ffmpeg_exe


@lru_cache(maxsize=4)
def _decoders(exe: str) -> str:
    try:
        r = subprocess.run([exe, "-hide_banner", "-decoders"], capture_output=True, timeout=20)
        return r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def alpha_format(exe: Optional[str] = None) -> str:
    """«webm» (VP9 с альфой, маленький файл), если ffmpeg умеет читать его альфу (libvpx-vp9);
    иначе «mov» (ProRes 4444 — встроенный декодер есть в любой сборке ffmpeg)."""
    names = {ln.split()[1] for ln in _decoders(exe or ffmpeg_exe()).splitlines() if len(ln.split()) > 1}
    return "webm" if "libvpx-vp9" in names else "mov"


def video_size(path: Path, exe: Optional[str] = None) -> tuple[int, int]:
    """Ширина и высота видео по выводу «ffmpeg -i» (ffprobe в сборке imageio-ffmpeg нет)."""
    r = subprocess.run([exe or ffmpeg_exe(), "-hide_banner", "-i", str(path)], capture_output=True)
    err = r.stderr.decode("utf-8", "replace")
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", err)
    if not m:
        raise RuntimeError("ffmpeg не прочитал размер видео: " + err[-300:])
    return int(m.group(1)), int(m.group(2))


def overlay_cmd(exe: str, base: Path, layer: Path, out: Path, size: tuple[int, int], fmt: str) -> list[str]:
    w, h = size
    dec = ["-c:v", "libvpx-vp9"] if fmt == "webm" else []
    name, args, pix = SOFTWARE_ENCODER
    graph = (f"[1:v]scale={w}:{h}:flags=bicubic,format=rgba[ov];"
             f"[0:v][ov]overlay=0:0:eof_action=pass:format=auto,format={pix}[v]")
    return [exe, "-y", "-loglevel", "error", "-i", str(base), *dec, "-i", str(layer),
            "-filter_complex", graph, "-map", "[v]", "-map", "0:a?", "-c:v", name, *args,
            "-c:a", "copy", "-movflags", "+faststart", str(out)]


def overlay(base: Path, layer: Path, out: Path, fmt: str) -> Path:
    exe = ffmpeg_exe()
    cmd = overlay_cmd(exe, Path(base), Path(layer), Path(out), video_size(Path(base), exe), fmt)
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg (наложение «Моушн»): " + r.stderr.decode("utf-8", "replace")[-400:])
    return Path(out)


def preview_over_color(layer: Path, out: Path, fmt: str, color: str = "#26272A", seconds: float = 3.0) -> Path:
    """Пример для кнопки «Проверить»: слой поверх однотонного фона 540×960."""
    exe = ffmpeg_exe()
    dec = ["-c:v", "libvpx-vp9"] if fmt == "webm" else []
    c = color.lstrip("#")
    cmd = [exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x{c}:s=540x960:r=30:d={seconds:.2f}",
           *dec, "-i", str(layer), "-filter_complex",
           "[1:v]scale=540:960,format=rgba[ov];[0:v][ov]overlay=0:0:shortest=1,format=yuv420p[v]",
           "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg (пример «Моушн»): " + r.stderr.decode("utf-8", "replace")[-400:])
    return Path(out)
