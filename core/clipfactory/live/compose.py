"""Сборка кадра «Живой сцены»: кадр сцены + губы MuseTalk + наезд камеры + субтитры по словам.

Наезд камеры — Ken Burns: плавное приближение 1.00→1.08 и лёгкий сдвиг, направление
чередуется по сценам. Настоящий параллакс (карта глубины) и генерация видео (Wan 2.1) —
точки расширения: VideoSource ниже можно заменить источником с готовыми кадрами.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

VOICE_OFFSET = 0.15   # голос сцены стартует через 0.15 с (как в render.render_video)
ZOOM = 0.08


@dataclass
class SceneVisual:
    still: Optional[Path] = None                  # None — у сцены обычный фон
    lips: Optional[np.ndarray] = None             # (N, h, w, 3) кадры области лица
    box: Optional[tuple[int, int, int, int]] = None
    words: list[dict] = field(default_factory=list)   # [{word, start, end}] от начала голоса сцены
    camera: str = "auto"                          # script.CameraName: движение камеры по кадру
    _img: Optional[Image.Image] = None
    _mask: Optional[Image.Image] = None

    def image(self) -> Optional[Image.Image]:
        if self._img is None and self.still and Path(self.still).is_file():
            self._img = Image.open(self.still).convert("RGB")
        return self._img

    def mask(self) -> Optional[Image.Image]:
        if self._mask is None and self.box:
            x1, y1, x2, y2 = self.box
            w, h = x2 - x1, y2 - y1
            m = Image.new("L", (w, h), 0)
            ImageDraw.Draw(m).ellipse((w * 0.12, h * 0.42, w * 0.88, h * 1.02), fill=255)  # нижняя часть лица
            self._mask = m.filter(ImageFilter.GaussianBlur(max(2, w // 14)))
        return self._mask


ZOOM_STRONG = 0.18   # «зум», «крупно», «наезд» из раскадровки
PAN = 0.05           # «таймлапс», «панорама»: сдвиг вбок при постоянном приближении


def ken_burns(k: float, index: int, camera: str = "auto") -> tuple[float, float, float]:
    """(масштаб, сдвиг x, сдвиг y) в долях кадра для прогресса сцены k∈[0,1].
    camera — движение из раскадровки (script.CameraName); "auto" — как раньше: лёгкий наезд/отъезд по очереди."""
    e = k * k * (3 - 2 * k)  # smoothstep
    if camera == "static":
        return 1.0, 0.0, 0.0
    if camera == "zoom_in":
        return 1.0 + ZOOM_STRONG * e, 0.0, 0.0
    if camera == "zoom_out":
        return 1.0 + ZOOM_STRONG * (1 - e), 0.0, 0.0
    if camera == "pan":
        z = 1.0 + 2 * PAN
        sign = 1 if index % 2 == 0 else -1
        return z, sign * PAN * (2 * e - 1), 0.0
    z = 1.0 + ZOOM * (e if index % 2 == 0 else 1 - e)
    dirs = [(0.3, -0.2), (-0.3, 0.1), (0.2, 0.3), (-0.2, -0.3)]
    dx, dy = dirs[index % len(dirs)]
    return z, dx * (z - 1), dy * (z - 1)


class LiveBackdrop:
    """backdrop(index, t, dur) для render.render_frame."""

    def __init__(self, scenes: list[SceneVisual], fps: int = 30):
        self.scenes, self.fps = scenes, fps
        self.w, self.h = 1080, 1920
        self._scrim: Optional[Image.Image] = None

    def bind(self, w: int, h: int, durations: list[float]) -> None:
        self.w, self.h = w, h
        self._scrim = None

    def scrim(self) -> Image.Image:
        if self._scrim is None:
            g = Image.new("L", (1, 256))
            for y in range(256):
                k = y / 255
                g.putpixel((0, y), int(200 * max(0.0, k - 0.55) / 0.45) if k > 0.55 else int(90 * max(0.0, 0.18 - k) / 0.18))
            a = g.resize((self.w, self.h), Image.Resampling.BILINEAR)
            self._scrim = Image.merge("RGBA", (Image.new("L", (self.w, self.h), 0),) * 3 + (a,))
        return self._scrim

    def frame_of(self, sv: SceneVisual, t: float) -> Optional[Image.Image]:
        img = sv.image()
        if img is None:
            return None
        if sv.lips is not None and sv.box is not None and len(sv.lips):
            k = int(round((t - VOICE_OFFSET) * self.fps))
            if 0 <= k < len(sv.lips):
                img = img.copy()
                img.paste(Image.fromarray(sv.lips[k], "RGB"), sv.box[:2], sv.mask())
        return img

    def __call__(self, index: int, t: float, dur: float) -> Optional[Image.Image]:
        if not 0 <= index < len(self.scenes):
            return None
        sv = self.scenes[index]
        img = self.frame_of(sv, t)
        if img is None:
            return None
        z, dx, dy = ken_burns(max(0.0, min(1.0, t / dur if dur else 0)), index, sv.camera)
        iw, ih = img.size
        # вписываем 9:16 по высоте/ширине, затем приближаем
        cw, ch = iw / z, ih / z
        cx, cy = iw / 2 + dx * iw, ih / 2 + dy * ih
        x0 = min(max(0.0, cx - cw / 2), iw - cw)
        y0 = min(max(0.0, cy - ch / 2), ih - ch)
        out = img.resize((self.w, self.h), Image.Resampling.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch)).convert("RGBA")
        out.alpha_composite(self.scrim())
        return out


def even_words(text: str, dur: float) -> list[dict]:
    """Время слов без распознавания: по длине слов на всю длину озвучки."""
    words = [w for w in (text or "").split() if w.strip()]
    if not words or dur <= 0:
        return []
    weights = [len(w) + 2 for w in words]
    total = sum(weights)
    out, t = [], 0.0
    for w, k in zip(words, weights):
        d = dur * k / total
        out.append({"word": w, "start": t, "end": t + d})
        t += d
    return out


def chunks(words: list[dict], max_words: int = 4, max_chars: int = 26) -> list[list[dict]]:
    out: list[list[dict]] = []
    cur: list[dict] = []
    for w in words:
        if cur and (len(cur) >= max_words or sum(len(x["word"]) + 1 for x in cur) + len(w["word"]) > max_chars):
            out.append(cur)
            cur = []
        cur.append(w)
        if w["word"][-1:] in ".!?…":
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


class LiveOverlay:
    """Титры «Живых сцен»: заголовок сцены сверху и субтитры по словам снизу."""

    def __init__(self, scenes: list[SceneVisual], captions: bool = True):
        self.scenes, self.captions = scenes, captions
        self._chunks = [chunks(sv.words) for sv in scenes]

    def __call__(self, d: ImageDraw.ImageDraw, ctx, index: int, scene, t: float, ga: float) -> None:
        from ..render import _a, ease_out, prog
        from ..textlayout import fit_text, get_font
        # заголовок сцены — плашка сверху
        p = ease_out(prog(t, 0.0, 0.5))
        f, lines, lh = fit_text(scene.text, ctx.u(900), ctx.u(220), ctx.u(58), min_size=ctx.u(30), path=ctx.font_path)
        top = ctx.u(110)
        bw = max(f.getlength(x) for x in lines) + ctx.u(56)
        bh = len(lines) * lh + ctx.u(34)
        x0 = ctx.w / 2 - bw / 2
        d.rounded_rectangle((x0, top, x0 + bw, top + bh), radius=ctx.u(20), fill=ctx.dark + (_a(0.72 * p * ga),))
        for i, ln in enumerate(lines):
            d.text((ctx.w / 2, top + ctx.u(17) + i * lh), ln, font=f, fill=ctx.text + (_a(p * ga),), anchor="ma")
        # субтитры по словам
        if not self.captions or index >= len(self._chunks):
            return
        tv = t - 0.15
        groups = self._chunks[index]
        cur = next((g for g in groups if g[0]["start"] - 0.05 <= tv <= g[-1]["end"] + 0.25), None)
        if not cur:
            return
        font = get_font(ctx.u(76), 800, ctx.font_path)
        words = [w["word"] for w in cur]
        space = font.getlength(" ")
        widths = [font.getlength(w) for w in words]
        total = sum(widths) + space * (len(words) - 1)
        if total > ctx.w * 0.9:
            font = get_font(max(ctx.u(40), int(ctx.u(76) * ctx.w * 0.9 / total)), 800, ctx.font_path)
            space = font.getlength(" ")
            widths = [font.getlength(w) for w in words]
            total = sum(widths) + space * (len(words) - 1)
        x = ctx.w / 2 - total / 2
        y = ctx.h - ctx.u(430)
        pa = ease_out(prog(tv, cur[0]["start"] - 0.05, 0.18))
        for w, wd in zip(cur, widths):
            on = w["start"] <= tv <= w["end"] + 0.05
            col = ctx.accent if on else ctx.text
            d.text((x, y), w["word"], font=font, fill=col + (_a(pa * ga),), anchor="la",
                   stroke_width=max(2, ctx.u(5)), stroke_fill=(0, 0, 0, _a(0.85 * pa * ga)))
            x += wd + space
