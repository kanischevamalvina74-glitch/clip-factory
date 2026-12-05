"""Поиск долей (битов) в музыке и привязка склеек к ним. Только numpy + ffmpeg, без librosa.

1. ffmpeg декодирует трек в моно 11 025 Гц (не больше 4 минут).
2. Огибающая атак — спектральный поток (рост логарифма амплитуд по полосам) с шагом 256 сэмплов.
3. Темп — автокорреляция огибающей в диапазоне 60–180 BPM с мягким предпочтением ~110 BPM.
4. Фаза — сдвиг сетки, на который приходится больше всего энергии атак.
Это не точный трекер для сложной музыки, но для лупов и поп-треков сетка встаёт ровно.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Optional, Sequence

import numpy as np

SR = 11025
HOP = 128
N_FFT = 1024
MAX_S = 240


def decode_mono(path: Path, sr: int = SR, max_s: float = MAX_S) -> np.ndarray:
    from .render import ffmpeg_exe
    r = subprocess.run([ffmpeg_exe(), "-v", "error", "-t", str(max_s), "-i", str(path), "-ac", "1", "-ar", str(sr),
                        "-f", "s16le", "-"], capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("Не удалось прочитать звук: " + r.stderr.decode("utf-8", "replace")[-200:])
    return np.frombuffer(r.stdout, dtype="<i2").astype(np.float32) / 32768.0


def onset_envelope(y: np.ndarray, sr: int = SR) -> np.ndarray:
    if len(y) < N_FFT * 2:
        return np.zeros(1, dtype=np.float32)
    n = 1 + (len(y) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    frames = y[idx] * np.hanning(N_FFT)[None, :].astype(np.float32)
    mag = np.abs(np.fft.rfft(frames, axis=1))
    # 24 полосы по логарифмической шкале
    edges = np.unique(np.geomspace(2, mag.shape[1] - 1, 25).astype(int))
    bands = np.stack([mag[:, a:b].sum(axis=1) for a, b in zip(edges[:-1], edges[1:])], axis=1)
    logm = np.log1p(bands * 10)
    flux = np.maximum(0.0, np.diff(logm, axis=0)).sum(axis=1)
    flux = np.concatenate([[0.0], flux])
    flux -= np.convolve(flux, np.ones(16) / 16, mode="same")  # убираем медленный фон
    flux = np.maximum(flux, 0)
    m = flux.max()
    return (flux / m).astype(np.float32) if m > 0 else flux.astype(np.float32)


def estimate_tempo(env: np.ndarray, sr: int = SR, lo: float = 60, hi: float = 180) -> float:
    fps = sr / HOP
    if len(env) < fps * 3:
        return 0.0
    sm = np.convolve(env, np.array([1, 2, 3, 2, 1], dtype=np.float32) / 9, mode="same")
    e = sm - sm.mean()
    ac = np.correlate(e, e, mode="full")[len(e) - 1:]
    ac = ac / (len(e) - np.arange(len(ac)) + 1e-9)  # несмещённая оценка: длинные лаги не штрафуются
    grid = np.arange(lo, hi + 0.01, 0.25)
    lag = 60 * fps / grid
    val = np.interp(lag, np.arange(len(ac)), ac)
    prior = np.exp(-0.5 * (np.log2(grid / 110.0) / 0.9) ** 2)
    score = val * prior
    return float(grid[int(np.argmax(score))])


def comb_score(sm: np.ndarray, period: float, phase: float) -> float:
    pos = np.arange(phase, len(sm) - 1, period)
    return float(np.interp(pos, np.arange(len(sm)), sm).sum()) / max(1, len(pos)) if len(pos) else 0.0


def refine(env: np.ndarray, bpm: float, sr: int = SR) -> tuple[float, float]:
    """Уточняет темп и фазу гребёнкой: где сетка долей точнее всего попадает в атаки. -> (bpm, фаза в кадрах)."""
    fps = sr / HOP
    sm = np.convolve(env, np.array([1, 2, 1], dtype=np.float32) / 4, mode="same")
    best = (bpm, 0.0, -1.0)
    for b in np.arange(bpm * 0.97, bpm * 1.03, 0.1):
        period = 60 * fps / b
        for ph in np.arange(0, period, 0.5):
            sc = comb_score(sm, period, ph)
            if sc > best[2]:
                best = (float(b), float(ph), sc)
    return best[0], best[1]


def analyze(path: Path) -> dict:
    """{bpm, offset, duration, beats:[с]} для файла."""
    y = decode_mono(Path(path))
    dur = len(y) / SR
    env = onset_envelope(y)
    bpm = estimate_tempo(env)
    if bpm <= 0:
        return {"bpm": 0.0, "offset": 0.0, "duration": round(dur, 3), "beats": []}
    fps = SR / HOP
    bpm, ph = refine(env, bpm)
    period = 60.0 / bpm
    # кадр анализа → момент атаки: середина окна + сглаживание (поправка сверена на клик-треках)
    off = (ph / fps + N_FFT / 2 / SR + 2.5 * HOP / SR) % period
    beats = [round(off + k * period, 4) for k in range(int((dur - off) / period) + 1)]
    return {"bpm": round(bpm, 1), "offset": round(off, 4), "duration": round(dur, 3), "beats": beats}


class BeatCache:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir) / "beats"
        self.dir.mkdir(parents=True, exist_ok=True)

    def get(self, path: Path) -> dict:
        p = Path(path)
        st = p.stat()
        key = hashlib.sha1(f"{p.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:16]
        f = self.dir / f"{key}.json"
        if f.is_file():
            try:
                return json.loads(f.read_text("utf-8"))
            except Exception:  # noqa: BLE001
                pass
        res = analyze(p)
        f.write_text(json.dumps(res), "utf-8")
        return res


# ---------- сетка в времени ролика и привязка ----------
def video_grid(info: dict, total: float, start_s: float = 0.0, unit: str = "beat") -> list[float]:
    """Доли музыки во времени ролика с учётом обрезки начала и зацикливания трека."""
    bpm, dur = info.get("bpm") or 0, info.get("duration") or 0
    if bpm <= 0 or dur <= 0:
        return []
    period = 60.0 / bpm
    step = {"half": period / 2, "beat": period, "bar": period * 4}.get(unit, period)
    off = float(info.get("offset") or 0.0)
    out: list[float] = []
    loop = 0
    while loop * dur - start_s < total + step and loop < 50:
        base = loop * dur - start_s
        t = off
        while t < dur - 1e-6:
            v = base + t
            if 0 <= v <= total + step:
                out.append(round(v, 4))
            t += step
        loop += 1
    return sorted(set(out))


def snap_durations(durations: Sequence[float], grid: Sequence[float], strength: float,
                   minimum: Optional[Sequence[float]] = None, step: Optional[float] = None) -> list[float]:
    """Сдвигает склейки сцен ВПЕРЁД на ближайшую долю, если сдвиг не больше strength × шага сетки.
    Сцены только удлиняются — так голос не обрезается. Последняя сцена тоже встаёт на долю."""
    if not grid or strength <= 0:
        return list(durations)
    g = np.asarray(sorted(grid))
    if step is None:
        step = float(np.median(np.diff(g))) if len(g) > 1 else 0.5
    tol = strength * step + 1e-6
    out, st = [], 0.0
    for i, d in enumerate(durations):
        lo = st + (minimum[i] if minimum is not None else d)
        natural = st + d
        end = max(natural, lo)
        k = int(np.searchsorted(g, end - 1e-6))
        if k < len(g) and g[k] - end <= tol:
            end = float(g[k])
        out.append(round(end - st, 4))
        st = end
    return out


def snap_time(t: float, grid: Sequence[float], strength: float, step: Optional[float] = None) -> float:
    if not grid or strength <= 0:
        return t
    g = np.asarray(sorted(grid))
    if step is None:
        step = float(np.median(np.diff(g))) if len(g) > 1 else 0.5
    k = int(np.argmin(np.abs(g - t)))
    return float(g[k]) if abs(g[k] - t) <= strength * step / 2 + 1e-6 else t
