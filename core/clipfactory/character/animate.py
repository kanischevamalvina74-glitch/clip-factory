"""Анимация персонажа в ролике: дыхание, моргание, рот под озвучку, кивки, жесты, появление.

Рот управляется энергией дорожки голоса: для каждого кадра считается RMS (и частота
пересечений нуля, чтобы отличить округлые «о/у»), сглаживается и переводится в 5 форм рта.
"""
from __future__ import annotations

import math
import random
import subprocess
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Optional, Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from pydantic import BaseModel, Field

from .assemble import SpriteCache
from .model import CANVAS_W, Arm, Character, Pose, pose_preset

Side = Literal["left", "right", "bottom"]


class CharacterUse(BaseModel):
    """Персонаж в проекте/серии: какой, где и какого размера."""
    character_id: Optional[str] = None
    placement: Side = "right"
    size: Literal["s", "m", "l"] = "m"
    framing: Literal["full", "half"] = "full"
    gestures: bool = True
    # второй персонаж («Диалог двух персонажей»): стоит с другой стороны, реплики сцен — по очереди
    partner_id: Optional[str] = None
    partner: Optional[Character] = Field(None, exclude=True)  # подставляет сервер по partner_id
    first_speaker: Literal["main", "partner"] = "main"


# ---------- звук → рот ----------
SR = 16000


def read_wav_mono(path: Path, ffmpeg: Optional[str] = None) -> np.ndarray:
    """PCM-сэмплы float32 в диапазоне [-1, 1], моно, 16 кГц."""
    try:
        with wave.open(str(path), "rb") as w:
            if w.getsampwidth() == 2:
                n, ch, sr = w.getnframes(), w.getnchannels(), w.getframerate()
                a = np.frombuffer(w.readframes(n), dtype="<i2").astype(np.float32) / 32768.0
                if ch > 1:
                    a = a.reshape(-1, ch).mean(axis=1)
                if sr != SR and len(a) > 1:
                    x = np.linspace(0, len(a) - 1, int(len(a) * SR / sr))
                    a = np.interp(x, np.arange(len(a)), a).astype(np.float32)
                return a
    except (wave.Error, EOFError):
        pass
    if not ffmpeg:
        from ..render import ffmpeg_exe
        ffmpeg = ffmpeg_exe()
    r = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                       capture_output=True)
    return np.frombuffer(r.stdout, dtype="<i2").astype(np.float32) / 32768.0


def voice_features(voice: Sequence[tuple[float, Path]], total: float, fps: int) -> tuple[np.ndarray, np.ndarray]:
    """(энергия RMS, частота пересечений нуля) для каждого кадра ролика."""
    n = max(1, int(round(total * fps)))
    buf = np.zeros(int(total * SR) + SR, dtype=np.float32)
    for start, wav in voice:
        a = read_wav_mono(Path(wav))
        i0 = int(max(0.0, start) * SR)
        i1 = min(len(buf), i0 + len(a))
        if i1 > i0:
            buf[i0:i1] += a[: i1 - i0]
    hop = SR / fps
    win = int(hop * 1.5)
    rms = np.zeros(n, dtype=np.float32)
    zcr = np.zeros(n, dtype=np.float32)
    for k in range(n):
        c = int(k * hop + hop / 2)
        seg = buf[max(0, c - win // 2): c + win // 2]
        if len(seg) < 4:
            continue
        rms[k] = float(np.sqrt(np.mean(seg * seg)))
        zcr[k] = float(np.mean(np.abs(np.diff(np.signbit(seg).astype(np.int8)))))
    return rms, zcr


def mouth_track(rms: np.ndarray, zcr: Optional[np.ndarray] = None) -> list[int]:
    """Энергия → формы рта 0..4 (0 закрыт, 1 чуть, 2 средне, 3 широко, 4 округло)."""
    if len(rms) == 0:
        return []
    voiced = rms[rms > 0.004]
    ref = float(np.percentile(voiced, 92)) if len(voiced) else 1.0
    ref = max(ref, 0.02)
    lvl = np.clip(rms / ref, 0, 1.4)
    # сглаживание: открывается быстро, закрывается чуть медленнее
    sm = np.zeros_like(lvl)
    prev = 0.0
    for i, v in enumerate(lvl):
        prev = prev + (v - prev) * (0.75 if v > prev else 0.45)
        sm[i] = prev
    zmed = float(np.median(zcr[zcr > 0])) if zcr is not None and np.any(zcr > 0) else 0.0
    out: list[int] = []
    for i, v in enumerate(sm):
        if v < 0.12:
            m = 0
        elif v < 0.32:
            m = 1
        elif v < 0.62:
            m = 2
        else:
            m = 3
        if m >= 2 and zcr is not None and zmed > 0 and zcr[i] < zmed * 0.6:
            m = 4
        out.append(m)
    # убрать одиночные «вспышки» длиной в кадр
    for i in range(1, len(out) - 1):
        if out[i - 1] == out[i + 1] != out[i] and abs(out[i] - out[i - 1]) >= 2:
            out[i] = out[i - 1]
    return out


# ---------- жесты ----------
@dataclass
class Event:
    kind: Literal["enter", "wave", "point", "nod"]
    start: float
    dur: float
    arm: str = "r"


def plan_events(scenes: Sequence[tuple[str, float, float]], use: CharacterUse) -> list[Event]:
    """scenes — (шаблон, начало, длительность). Жест «показать на текст» — на списках, диаграммах, призыве."""
    ev: list[Event] = [Event("enter", 0.0, 0.7)]
    if not use.gestures:
        return ev
    # в углу жестикулирует рука, обращённая к центру кадра (внешняя ушла бы за край)
    point_arm = "l" if use.placement in ("right", "bottom") else "r"
    wave_arm = "r" if use.placement == "bottom" else point_arm
    if scenes:
        first_dur = scenes[0][2]
        ev.append(Event("wave", 0.55, min(1.7, max(0.8, first_dur - 0.7)), wave_arm))
    for i, (tpl, start, dur) in enumerate(scenes):
        if i > 0:
            ev.append(Event("nod", start + 0.05, 0.55))
        if i > 0 and tpl in ("bullets", "bar_chart", "cta", "quote") and dur >= 1.8:
            ev.append(Event("point", start + 0.35, min(2.2, dur - 0.6), point_arm))
    return ev


def blink_times(total: float, seed: int = 7) -> list[float]:
    rnd = random.Random(seed)
    out, t = [], 1.1
    while t < total:
        out.append(t)
        if rnd.random() < 0.15:
            out.append(t + 0.32)  # двойное моргание
        t += rnd.uniform(2.3, 4.8)
    return out


def _env(p: float, ramp: float = 0.22) -> float:
    """0→1→0 с плавными краями (доля ramp на подъём/спад)."""
    if p <= 0 or p >= 1:
        return 0.0
    if p < ramp:
        x = p / ramp
    elif p > 1 - ramp:
        x = (1 - p) / ramp
    else:
        return 1.0
    return x * x * (3 - 2 * x)


def idle_motion(ch: Optional[Character], t: float, pose: Pose, energy: float = 0.0) -> Pose:
    """Мелкая анимация частей в покое: хвост, уши, крылья, пар/антенна/свечение, эмоция."""
    if ch is None:
        return pose
    emo = pose.emotion or ch.emotion
    pose.phase = (t / 1.6) % 1.0
    tail = ch.parts.get("tail")
    if tail is not None and tail.on:
        amp = tail.on_anim("amp", 35) / 100
        sway = 0.0
        if tail.on_anim("idle", 1):
            sway += 16 * amp * math.sin(2 * math.pi * t / 2.2)
        if emo == "happy" and tail.on_anim("wag", 1):
            sway += 22 * math.sin(2 * math.pi * t * 2.4)
        pose.tail = sway
    ears = ch.parts.get("ears")
    if ears is not None and ears.on and ears.on_anim("twitch", 1):
        # короткое подёргивание раз в ~3.7 с
        u = (t % 3.7) / 0.28
        pose.ears = 9 * math.sin(math.pi * u) if u < 1 else 0.0
    wings = ch.parts.get("wings")
    if wings is not None and wings.on and wings.on_anim("flap", 1):
        amp = wings.on_anim("amp", 40) / 100
        pose.wings = 30 * amp * (0.5 + 0.5 * math.sin(2 * math.pi * t / 1.3)) + 6 * energy
    return pose


def pose_at(t: float, events: Sequence[Event], mouth: int, blinks: Sequence[float], energy: float = 0.0,
            placement: Side = "right", ch: Optional[Character] = None) -> Pose:
    base = pose_preset(ch.pose) if ch is not None else Pose()
    pose = Pose(arm_l=base.arm_l, arm_r=base.arm_r, crouch=base.crouch, emotion=base.emotion,
                head_rot=base.head_rot)
    if ch is not None and ch.pose == "jump":
        # в ролике «прыжок» — мягкое подпрыгивание, а не висение в воздухе
        pose.lift = 30 * max(0.0, math.sin(2 * math.pi * t / 1.4))
    # дыхание и лёгкое покачивание
    pose.body_dy = base.body_dy + 2.2 * math.sin(2 * math.pi * t / 3.4)
    pose.head_dy = 1.2 * math.sin(2 * math.pi * t / 3.4 + 0.6)
    pose.head_rot += 1.3 * math.sin(t * 0.9) + 1.8 * energy * math.sin(t * 7.3)
    # моргание
    o = 1.0
    for b in (blinks if ch is None or ch.blink else ()):
        u = (t - b) / 0.17
        if 0 <= u <= 1:
            o = min(o, min(1.0, abs(u * 2 - 1) * 1.25))
    pose.eye_open = o
    pose.mouth = mouth if ch is None or ch.lipsync else 0
    idle_motion(ch, t, pose, energy)
    for e in events:
        p = (t - e.start) / e.dur if e.dur > 0 else 1
        if not 0 <= p <= 1:
            continue
        k = _env(p)
        if e.kind == "nod":
            pose.head_dy += 6.0 * math.sin(math.pi * p)
            pose.head_rot += 2.0 * math.sin(math.pi * p)
        elif e.kind == "wave":
            arm = pose.arm_r if e.arm == "r" else pose.arm_l
            arm.upper = 7 + (102 - 7) * k
            arm.fore = -6 + (78 + 18 * math.sin(2 * math.pi * 2.6 * (t - e.start)) + 6) * k
            arm.hand = "open" if k > 0.35 else "rest"
        elif e.kind == "point":
            arm = pose.arm_l if e.arm == "l" else pose.arm_r
            target = 150 if placement == "bottom" else 118
            arm.upper = 7 + (target - 7) * k
            arm.fore = -6 + (-2 + 6) * k + 3 * math.sin(2 * math.pi * 1.2 * (t - e.start)) * k
            arm.hand = "point" if k > 0.35 else "rest"
    return pose


def speaker_spans(scenes: Sequence[tuple[str, float, float]], first: str = "main") -> dict[str, list[tuple[float, float]]]:
    """Кто говорит в какой сцене: реплики по очереди, начиная с first."""
    out: dict[str, list[tuple[float, float]]] = {"main": [], "partner": []}
    order = ["main", "partner"] if first == "main" else ["partner", "main"]
    for i, (_tpl, start, dur) in enumerate(scenes):
        out[order[i % 2]].append((start, start + dur))
    return out


# ---------- наложение на кадр ----------
SIZES = {"full": {"s": 0.34, "m": 0.44, "l": 0.56}, "half": {"s": 0.30, "m": 0.40, "l": 0.50}}
HALF_CROP_H = 640.0  # «по пояс»: верх холста до талии


class CharacterLayer:
    """Рисует анимированного персонажа поверх кадров ролика."""

    def __init__(self, ch: Character, use: CharacterUse, frame_w: int, frame_h: int, fps: int,
                 scenes: Sequence[tuple[str, float, float]], total: float,
                 voice: Sequence[tuple[float, Path]] = (), mouth: Optional[list[int]] = None,
                 energy: Optional[np.ndarray] = None, speaking: Optional[Sequence[tuple[float, float]]] = None):
        self.ch, self.use = ch, use
        self.speaking = list(speaking) if speaking is not None else None
        self.w, self.h, self.fps, self.total = frame_w, frame_h, fps, total
        frac = SIZES[use.framing][use.size]
        crop_h = HALF_CROP_H if use.framing == "half" else 1024.0
        # запас по ширине, чтобы поднятые руки не обрезались
        self.crop = (-120.0, 0.0, CANVAS_W + 120.0, crop_h)
        self.sprite_h = int(frame_h * frac)
        self.cache = SpriteCache(ch, self.sprite_h, self.crop)
        self.sprite_w = int(round((self.crop[2] - self.crop[0]) * self.sprite_h / crop_h))
        self.events = plan_events(scenes, use)
        self.blinks = blink_times(total, seed=sum(map(ord, ch.name)) % 101)
        if mouth is None:
            if voice:
                rms, zcr = voice_features(voice, total, fps)
                mouth = mouth_track(rms, zcr)
                ref = float(np.percentile(rms[rms > 0.004], 92)) if np.any(rms > 0.004) else 1.0
                energy = np.clip(rms / max(ref, 0.02), 0, 1)
            else:
                mouth = []
        self.mouth = mouth
        self.energy = energy if energy is not None else np.zeros(len(mouth), dtype=np.float32)
        self._shadow: Optional[Image.Image] = None

    def anchor(self) -> tuple[int, int]:
        """Левый верхний угол спрайта на кадре."""
        margin = int(self.w * 0.02)
        body_w = int(CANVAS_W * self.sprite_h / (self.crop[3] - self.crop[1]))
        pad_x = (self.sprite_w - body_w) // 2
        if self.use.placement == "left":
            x = margin - pad_x
        elif self.use.placement == "right":
            x = self.w - margin - body_w - pad_x
        else:
            x = (self.w - self.sprite_w) // 2
        if self.use.framing == "half":
            y = self.h - self.sprite_h
        else:
            y = self.h - self.sprite_h - int(self.h * 0.015)
        return x, y

    def pose(self, t: float) -> Pose:
        k = min(len(self.mouth) - 1, int(t * self.fps)) if self.mouth else -1
        m = self.mouth[k] if k >= 0 else 0
        en = float(self.energy[k]) if 0 <= k < len(self.energy) else 0.0
        if self.speaking is not None and not any(a <= t < b for a, b in self.speaking):
            m, en = 0, 0.0  # молчит, пока говорит собеседник
        return pose_at(t, self.events, m, self.blinks, en, self.use.placement, self.ch)

    def _contact_shadow(self) -> Image.Image:
        if self._shadow is None:
            w = int(self.sprite_h * 0.3)
            h = max(4, int(w * 0.16))
            im = Image.new("RGBA", (w + 40, h + 40), (0, 0, 0, 0))
            ImageDraw.Draw(im).ellipse((20, 20, 20 + w, 20 + h), fill=(0, 0, 0, 70))
            self._shadow = im.filter(ImageFilter.GaussianBlur(8))
        return self._shadow

    def draw(self, frame: Image.Image, t: float) -> None:
        sprite = self.cache.get(self.pose(t))
        x, y = self.anchor()
        # появление: выезд из-за края кадра + проявление
        enter = next((e for e in self.events if e.kind == "enter"), None)
        alpha = 1.0
        if enter and t < enter.start + enter.dur:
            p = max(0.0, (t - enter.start) / enter.dur)
            e = 1 - (1 - p) ** 3
            if self.use.placement == "right":
                x += int((1 - e) * self.sprite_w * 0.6)
            elif self.use.placement == "left":
                x -= int((1 - e) * self.sprite_w * 0.6)
            else:
                y += int((1 - e) * self.sprite_h * 0.5)
            alpha = min(1.0, p * 1.6)
        if self.use.framing == "full":
            sh = self._contact_shadow()
            cx = x + self.sprite_w // 2
            foot_y = y + int(self.sprite_h * 0.965)
            _paste(frame, _with_alpha(sh, alpha), cx - sh.width // 2, foot_y - sh.height // 2)
        img = _with_alpha(sprite, alpha) if alpha < 1 else sprite
        _paste(frame, img, x, y)


def _with_alpha(im: Image.Image, a: float) -> Image.Image:
    if a >= 0.999:
        return im
    im = im.copy()
    im.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
    return im


def _paste(frame: Image.Image, im: Image.Image, x: int, y: int) -> None:
    """alpha_composite с обрезкой по краям кадра (Pillow не принимает отрицательные координаты)."""
    sx, sy = max(0, -x), max(0, -y)
    dx, dy = max(0, x), max(0, y)
    w = min(im.width - sx, frame.width - dx)
    h = min(im.height - sy, frame.height - dy)
    if w > 0 and h > 0:
        frame.alpha_composite(im, (dx, dy), (sx, sy, sx + w, sy + h))


OPPOSITE: dict = {"right": "left", "left": "right", "bottom": "right"}


class DuoLayer:
    """Два персонажа в кадре: основной и собеседник по разные стороны, рот — у того, чья реплика."""

    def __init__(self, ch: Character, partner: Character, use: CharacterUse, frame_w: int, frame_h: int, fps: int,
                 scenes: Sequence[tuple[str, float, float]], total: float,
                 voice: Sequence[tuple[float, Path]] = ()):
        main_place = use.placement if use.placement != "bottom" else "left"
        u_main = use.model_copy(update={"placement": main_place, "partner": None})
        u_part = use.model_copy(update={"placement": OPPOSITE[main_place], "partner": None, "partner_id": None})
        spans = speaker_spans(scenes, use.first_speaker)
        rms_mouth: Optional[list[int]] = None
        energy = None
        if voice:
            rms, zcr = voice_features(voice, total, fps)
            rms_mouth = mouth_track(rms, zcr)
            ref = float(np.percentile(rms[rms > 0.004], 92)) if np.any(rms > 0.004) else 1.0
            energy = np.clip(rms / max(ref, 0.02), 0, 1)
        self.main = CharacterLayer(ch, u_main, frame_w, frame_h, fps, scenes, total, mouth=rms_mouth or [],
                                   energy=energy, speaking=spans["main"])
        self.partner = CharacterLayer(partner, u_part, frame_w, frame_h, fps, scenes, total, mouth=rms_mouth or [],
                                      energy=energy, speaking=spans["partner"])
        # собеседник машет в своей первой реплике, а не в начале ролика
        if spans["partner"]:
            p0 = spans["partner"][0][0]
            for e in self.partner.events:
                if e.kind == "wave":
                    e.start = p0 + 0.4
        self.blinks_offset = 0.9
        self.partner.blinks = [b + self.blinks_offset for b in self.partner.blinks]
        self.ch, self.use = ch, use

    def pose(self, t: float) -> Pose:
        return self.main.pose(t)

    def draw(self, frame: Image.Image, t: float) -> None:
        self.partner.draw(frame, t)
        self.main.draw(frame, t)


def layer_for(ch: Character, use: CharacterUse, frame_w: int, frame_h: int, fps: int,
              scenes: Sequence[tuple[str, float, float]], total: float, voice: Sequence[tuple[float, Path]] = ()):
    """Слой персонажа ролика: один персонаж или пара, если в CharacterUse есть собеседник."""
    if use.partner is not None:
        return DuoLayer(ch, use.partner, use, frame_w, frame_h, fps, scenes, total, voice=voice)
    return CharacterLayer(ch, use, frame_w, frame_h, fps, scenes, total, voice=voice)
