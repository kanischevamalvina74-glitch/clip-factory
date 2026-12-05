"""Окрас частей: градиент, полосы, кольца, горошек, пятна — поверх заливки стиля.

Узор вырезается по форме части (выпуклый отсекатель — полосы/прямоугольники; пятна и горошек
целиком внутри формы), поэтому одинаково выглядит в SVG-превью и в кадрах видео.
"""
from __future__ import annotations

import math
import random
from typing import Optional

from .geom import Poly, Shape, bbox, clip_convex, ellipse, mix, point_in_poly, rrect


def smooth(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def gradient(polys: list[Poly], c1: str, c2: str, at: float, layer: str, vertical: bool = True,
             reverse: bool = False, bands: int = 9, soft: float = 0.28) -> list[Shape]:
    """Плавный переход c1 → c2 ступенями. at (0..1) — где переход наполовину."""
    if not polys:
        return []
    x0, y0, x1, y1 = bbox(polys)
    out: list[Shape] = []
    lo, hi = max(0.0, at - soft), min(1.0, at + soft)
    if hi <= lo:
        lo, hi = at - 0.01, at + 0.01
    for i in range(bands):
        a = lo + (hi - lo) * i / bands
        b = 1.0 if i == bands - 1 else lo + (hi - lo) * (i + 1) / bands
        k = smooth((i + 1) / bands)
        if reverse:
            a, b = 1 - b, 1 - a
        if vertical:
            clip = rrect(x0 - 2, y0 + (y1 - y0) * a, x1 + 2, y0 + (y1 - y0) * b + 0.6, 0)
        else:
            clip = rrect(x0 + (x1 - x0) * a, y0 - 2, x0 + (x1 - x0) * b + 0.6, y1 + 2, 0)
        pcs = [q for q in (clip_convex(p, clip) for p in polys) if len(q) > 2]
        if pcs:
            out.append(Shape(pcs, mix(c1, c2, k), None, 0, 1, True, layer))
    return out


def stripes(polys: list[Poly], color: str, layer: str, n: int = 6, frac: float = 0.42, angle: float = 0.0,
            alpha: float = 1.0) -> list[Shape]:
    """Полосы поперёк формы (angle — наклон в градусах)."""
    if not polys:
        return []
    x0, y0, x1, y1 = bbox(polys)
    h = (y1 - y0) / max(1, n)
    w = x1 - x0
    out: list[Poly] = []
    t = math.tan(math.radians(angle))
    for i in range(n):
        a = y0 + h * (i + 0.5 - frac / 2)
        b = a + h * frac
        clip = [(x0 - 4, a - t * w / 2), (x1 + 4, a + t * w / 2), (x1 + 4, b + t * w / 2), (x0 - 4, b - t * w / 2)]
        out += [q for q in (clip_convex(p, clip) for p in polys) if len(q) > 2]
    return [Shape(out, color, None, 0, alpha, True, layer)] if out else []


def tabby(polys: list[Poly], color: str, layer: str, n: int = 4, depth: float = 0.3, seed: int = 3) -> list[Shape]:
    """Кошачьи полоски: клинья от краёв формы внутрь."""
    out: list[Poly] = []
    rnd = random.Random(seed)
    for poly in polys:
        x0, y0, x1, y1 = bbox([poly])
        for i in range(n):
            y = y0 + (y1 - y0) * (0.22 + 0.6 * i / max(1, n - 1)) + rnd.uniform(-3, 3)
            xs = _scan(poly, y)
            if len(xs) < 2:
                continue
            xl, xr = xs[0], xs[-1]
            w = (xr - xl) * depth
            th = max(4.0, (y1 - y0) * 0.035)
            for edge, s in ((xl, 1), (xr, -1)):
                tri = [(edge - s * 1.5, y - th), (edge + s * w, y + th * 0.3), (edge - s * 1.5, y + th)]
                out.append(tri)
    return [Shape(out, color, None, 0, 1, True, layer)] if out else []


def _scan(poly: Poly, y: float) -> list[float]:
    xs = []
    n = len(poly)
    for i in range(n):
        (ax, ay), (bx, by) = poly[i], poly[(i + 1) % n]
        if (ay > y) != (by > y):
            xs.append(ax + (y - ay) * (bx - ax) / (by - ay))
    return sorted(xs)


def spots(polys: list[Poly], color: str, layer: str, r: float, count: int, seed: int = 5,
          alpha: float = 1.0, regular: bool = False) -> list[Shape]:
    """Пятна / горошек, целиком внутри формы."""
    if not polys:
        return []
    rnd = random.Random(seed)
    x0, y0, x1, y1 = bbox(polys)
    out: list[Poly] = []
    tries = 0
    cand: list[tuple[float, float, float]] = []
    if regular:
        step = r * 3.2
        row = 0
        y = y0 + step / 2
        while y < y1:
            x = x0 + step / 2 + (step / 2 if row % 2 else 0)
            while x < x1:
                cand.append((x, y, r))
                x += step
            y += step * 0.86
            row += 1
    else:
        while len(cand) < count * 4 and tries < count * 40:
            tries += 1
            rr = r * rnd.uniform(0.6, 1.25)
            cand.append((rnd.uniform(x0, x1), rnd.uniform(y0, y1), rr))
    placed: list[tuple[float, float, float]] = []
    for cx, cy, rr in cand:
        if not regular and len(placed) >= count:
            break
        e = ellipse(cx, cy, rr, rr * (1 if regular else 0.8), 18)
        if not any(all(point_in_poly(x, y, p) for x, y in e[::3]) for p in polys):
            continue
        if not regular and any(math.dist((cx, cy), (px, py)) < (rr + pr) * 1.15 for px, py, pr in placed):
            continue
        placed.append((cx, cy, rr))
        out.append(e)
    return [Shape(out, color, None, 0, alpha, True, layer)] if out else []


def overlay(style, polys: list[Poly], base: str, layer: str, pattern: str = "solid", c2: Optional[str] = None,
            grad: bool = False, grad_at: float = 60.0, seed: int = 1) -> list[Shape]:
    """Узор и градиент части; цвета проводятся через тон стиля (бледнее в скетче)."""
    tone = getattr(style, "tone", lambda c: c)
    c2 = c2 or style_shade(base)
    out: list[Shape] = []
    if grad:
        out += gradient(polys, tone(base), tone(c2), grad_at / 100.0, layer)
    if pattern == "stripes":
        out += stripes(polys, tone(c2 if not grad else style_shade(base)), layer, n=7, frac=0.38)
    elif pattern == "dots":
        x0, y0, x1, y1 = bbox(polys)
        out += spots(polys, tone(c2), layer, max(3.0, (x1 - x0) * 0.035), 0, seed, regular=True)
    elif pattern == "spots":
        x0, y0, x1, y1 = bbox(polys)
        out += spots(polys, tone(c2), layer, max(6.0, (x1 - x0) * 0.1), 6, seed)
    elif pattern == "tabby":
        out += tabby(polys, tone(c2), layer, seed=seed)
    return out


def style_shade(c: str) -> str:
    from .geom import shade
    return shade(c, -0.28)


def insert_after_fill(over: list[Shape], n_fill: int, extra: list[Shape]) -> list[Shape]:
    """Узор ложится сразу после заливки, под тени, штриховку и контур стиля."""
    return over[:n_fill] + extra + over[n_fill:]
