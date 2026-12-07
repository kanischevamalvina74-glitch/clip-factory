"""Обложка ролика: кадр из видео + крупный заголовок.

Обложка 1080×1920 (9:16) подходит для Shorts, Reels и TikTok. В сетке профиля Instagram показывает
центр 3:4 (1080×1440), поэтому заголовок всегда ставится внутрь этой области — и внутрь безопасной
зоны площадки, если она выбрана. Фон — кадр ролика без субтитров, стикеров и полосы прогресса,
затемнённый под заголовком, чтобы текст читался на любом кадре.
"""
from __future__ import annotations

import io
from typing import Literal, Optional

from PIL import Image, ImageDraw, ImageFilter
from pydantic import BaseModel, Field

from . import safezones
from .textlayout import fit_text, get_font

CoverStyle = Literal["plate", "outline", "clean"]
CoverPos = Literal["top", "center", "bottom"]
GRID_H = 1440  # видимая часть 3:4 в сетке профиля Instagram


class CoverSettings(BaseModel):
    title: Optional[str] = Field(None, max_length=90)   # None — название ролика
    t: Optional[float] = Field(None, ge=0, le=600)      # секунда кадра; None — середина первой сцены
    style: CoverStyle = "plate"
    position: CoverPos = "center"


def _rgb(hexs: str) -> tuple[int, int, int]:
    h = hexs.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def text_area(w: int, h: int, platform: Optional[str]) -> tuple[float, float, float, float]:
    """Где можно ставить заголовок: центр 3:4 ∩ безопасная зона площадки, с полями."""
    gy0 = (h - GRID_H * h / 1920) / 2
    x0, y0, x1, y1 = w * 0.08, gy0 + h * 0.03, w * 0.92, h - gy0 - h * 0.03
    z = safezones.zone(platform)
    if z is not None:
        sx0, sy0, sx1, sy1 = z.rect(w, h)
        x0, y0, x1, y1 = max(x0, sx0 + w * 0.02), max(y0, sy0), min(x1, sx1 - w * 0.02), min(y1, sy1)
    return x0, y0, x1, y1


def compose_cover(bg: Image.Image, title: str, cover: CoverSettings, accent: str = "#4C7DFF",
                  font_path: Optional[str] = None, platform: Optional[str] = None) -> Image.Image:
    img = bg.convert("RGB")
    w, h = img.size
    u = w / 1080
    title = " ".join((title or "").split()).upper() or "БЕЗ НАЗВАНИЯ"
    x0, y0, x1, y1 = text_area(w, h, platform)
    max_h = (y1 - y0) * 0.5
    max_w = x1 - x0 - 2 * 36 * u
    start, floor = int(150 * u), int(56 * u)
    longest = max(title.split(), key=len)
    while start > floor and get_font(start, 900, font_path).getlength(longest) > max_w:
        start = int(start * 0.92)  # слово целиком в строку: без переносов «ВЫСЫПАЕ-ШЬСЯ»
    font, lines, lh = fit_text(title, max_w, max_h, start, min_size=floor, weight=900, line_gap=1.08,
                               path=font_path)
    block_h = len(lines) * lh
    cy = {"top": y0 + block_h / 2 + 20 * u, "center": (y0 + y1) / 2,
          "bottom": y1 - block_h / 2 - 20 * u}[cover.position]
    top = cy - block_h / 2
    # затемнение: мягкая тень под текстом, чтобы читалось на светлом кадре
    shade = Image.new("L", (w, h), 0)
    ImageDraw.Draw(shade).rectangle((0, top - 160 * u, w, top + block_h + 160 * u), fill=150)
    shade = shade.filter(ImageFilter.GaussianBlur(90 * u))
    img = Image.composite(Image.new("RGB", (w, h), (0, 0, 0)), img, shade)
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    acc = _rgb(accent)
    for i, line in enumerate(lines):
        y = top + i * lh + lh / 2
        tw = font.getlength(line)
        if cover.style == "plate":
            pad = 28 * u
            box = (w / 2 - tw / 2 - pad, y - lh * 0.5, w / 2 + tw / 2 + pad, y + lh * 0.46)
            d.rounded_rectangle((box[0] + 10 * u, box[1] + 12 * u, box[2] + 10 * u, box[3] + 12 * u),
                                radius=int(18 * u), fill=(0, 0, 0, 110))
            d.rounded_rectangle(box, radius=int(18 * u), fill=acc + (255,))
            d.text((w / 2, y), line, font=font, fill=(255, 255, 255, 255), anchor="mm")
        elif cover.style == "outline":
            d.text((w / 2, y), line, font=font, fill=(255, 255, 255, 255), anchor="mm",
                   stroke_width=max(2, int(10 * u)), stroke_fill=(0, 0, 0, 255))
        else:
            d.text((w / 2 + 6 * u, y + 8 * u), line, font=font, fill=(0, 0, 0, 140), anchor="mm")
            d.text((w / 2, y), line, font=font, fill=(255, 255, 255, 255), anchor="mm")
    out = img.convert("RGBA")
    out.alpha_composite(ov)
    return out.convert("RGB")


def to_jpeg(img: Image.Image, quality: int = 90) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()
