"""Шрифты и перенос строк с учётом русской типографики."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from .config import DEFAULT_FONT

# Короткие слова, которые не оставляем в конце строки — «висячие» предлоги и союзы.
_HANGING = {"в", "во", "и", "к", "ко", "с", "со", "о", "об", "у", "а", "на", "не", "по", "за", "из",
            "от", "до", "для", "без", "но", "ни", "же", "ли", "что", "как", "the", "a", "an", "to", "of"}

_FALLBACKS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]


def font_path(name: str | None = None) -> str:
    if name and Path(name).is_file():
        return str(name)
    if DEFAULT_FONT.is_file():
        return str(DEFAULT_FONT)
    for p in _FALLBACKS:
        if Path(p).is_file():
            return p
    raise FileNotFoundError("Не найден шрифт с кириллицей")


@lru_cache(maxsize=256)
def get_font(size: int, weight: int = 700, path: str | None = None) -> ImageFont.FreeTypeFont:
    p = font_path(path)
    f = ImageFont.truetype(p, max(6, int(size)))
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass  # не вариативный шрифт
    return f


def _glue(words: list[str]) -> list[str]:
    """Склеивает висячий предлог со следующим словом неразрывным пробелом."""
    out: list[str] = []
    i = 0
    while i < len(words):
        w = words[i]
        while w.split("\u00a0")[-1].lower().strip("«(\"") in _HANGING and i + 1 < len(words):
            i += 1
            w = w + "\u00a0" + words[i]
        out.append(w)
        i += 1
    return out


def _split_long(word: str, font, max_w: float) -> list[str]:
    parts, cur = [], ""
    for ch in word:
        if cur and font.getlength(cur + ch + "-") > max_w:
            parts.append(cur + "-")
            cur = ch
        else:
            cur += ch
    if cur:
        parts.append(cur)
    return parts


def wrap(text: str, font, max_w: float) -> list[str]:
    def width(s: str) -> float:
        return font.getlength(s.replace("\u00a0", " "))

    lines: list[str] = []
    for para in str(text).split("\n"):
        queue = _glue(para.split())
        cur = ""
        while queue:
            w = queue.pop(0)
            cand = (cur + " " + w) if cur else w
            if width(cand) <= max_w:
                cur = cand
                continue
            if width(w) > max_w and "\u00a0" in w:
                queue[:0] = w.split("\u00a0")  # склейка не влезает — расклеиваем
                continue
            if cur:
                lines.append(cur)
                cur = ""
            if width(w) > max_w:
                pieces = _split_long(w, font, max_w)
                lines.extend(pieces[:-1])
                w = pieces[-1]
            cur = w
        if cur:
            lines.append(cur)
    return [ln.replace("\u00a0", " ") for ln in lines]


def fit_text(text: str, max_w: float, max_h: float, start: int, min_size: int = 28, weight: int = 800,
             line_gap: float = 1.12, path: str | None = None):
    """Подбирает размер шрифта, чтобы текст влез в прямоугольник. -> (font, lines, line_h)."""
    size = start
    while True:
        f = get_font(size, weight, path)
        lines = wrap(text, f, max_w)
        lh = size * line_gap
        if len(lines) * lh <= max_h or size <= min_size:
            return f, lines, lh
        size = max(min_size, int(size * 0.9))
