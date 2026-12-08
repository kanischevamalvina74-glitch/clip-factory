"""Голос под окно сцены раскадровки.

У сцены с fixed=True длина задана раскадровкой («0–2», «2–5»…). Если озвучка не помещается
(голос + 0,4 с паузы длиннее окна), темп речи поднимается — но так, чтобы итоговая скорость
не вышла за SPEED_MAX каталога голосов (с учётом скорости, уже выбранной для проекта).
Не помогло — сцена удлиняется, как у обычных роликов, и об этом пишется пояснение.

До рендера (в предпросмотре раскадровки) голоса ещё нет — длина речи оценивается по числу
символов (edit.CHARS_PER_S), это оценка, а не замер.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from ..edit import CHARS_PER_S
from ..voices import SPEED_MAX, SPEED_MIN, clamp_speed

PAUSE_S = 0.4      # как в render.render_video: голос + 0,4 с
MIN_GAIN = 1.02    # меньше — не трогаем звук


def _n(x: float, d: int = 1) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def max_tempo(project_speed: Optional[float]) -> float:
    """Во сколько раз ещё можно ускорить голос, не выходя за SPEED_MAX."""
    return max(1.0, SPEED_MAX / clamp_speed(project_speed))


def needed_tempo(voice_s: float, window_s: float) -> float:
    room = max(0.3, window_s - PAUSE_S)
    return voice_s / room


def estimate(text: str, window_s: float, project_speed: Optional[float] = None) -> dict:
    """Оценка для предпросмотра: сколько займёт речь и поместится ли она в окно сцены."""
    text = (text or "").strip()
    if not text:
        return {"speech_s": 0.0, "speed": None, "status": "silent", "message": "Без голоса"}
    base = clamp_speed(project_speed)
    speech = len(text) / CHARS_PER_S / base
    need = needed_tempo(speech, window_s)
    if need <= 1.0:
        return {"speech_s": round(speech, 2), "speed": base, "status": "ok",
                "message": f"≈{_n(speech)} с речи — помещается"}
    top = max_tempo(project_speed)
    speed = round(min(SPEED_MAX, max(SPEED_MIN, base * need)), 2)
    if need <= top:
        return {"speech_s": round(speech, 2), "speed": speed, "status": "faster",
                "message": f"≈{_n(speech)} с речи — голос ускорится до ×{_n(speed, 2)}"}
    over = speech / top + PAUSE_S - window_s
    return {"speech_s": round(speech, 2), "speed": SPEED_MAX, "status": "too_long",
            "message": f"≈{_n(speech)} с речи не помещается даже на ×{_n(SPEED_MAX, 2)}: сцена станет длиннее "
                       f"на ≈{_n(over)} с. Сократите текст или расширьте окно."}


def fit_wav(src: Path, voice_s: float, window_s: float, top: float, out: Path) -> tuple[Path, float, str]:
    """(файл голоса, его длина, пояснение или ""). Ускоряет запись ffmpeg atempo (высота голоса та же)."""
    need = needed_tempo(voice_s, window_s)
    if need < MIN_GAIN or top < MIN_GAIN:
        if need >= MIN_GAIN:
            return src, voice_s, "не помещается"
        return src, voice_s, ""
    tempo = min(need, top)
    from ..silero import atempo
    if not out.is_file():
        tmp = out.with_suffix(".tmp.wav")
        atempo(src, tmp, tempo)
        tmp.replace(out)
    dur = voice_s / tempo
    try:
        from ..tts import wav_duration
        dur = wav_duration(out)
    except Exception:  # noqa: BLE001 — не WAV: оценка по темпу
        pass
    return out, dur, ("" if need <= top + 1e-6 else "не помещается")
