"""Векторная геометрия персонажа: контуры, аффинные преобразования, SVG и растеризация Pillow.

Один и тот же набор фигур рисуется в SVG (превью в интерфейсе) и в PNG/кадры видео,
поэтому то, что пользователь видит в конструкторе, совпадает с роликом.
Без внешних зависимостей (только Pillow): безье разворачиваются в ломаные, заливка — полигоны
с суперсэмплингом.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence

from PIL import Image, ImageColor, ImageDraw

Pt = tuple[float, float]
Poly = list[Pt]
RGBA = tuple[int, int, int, int]


# ---------- цвет ----------
def rgb(c: str) -> tuple[int, int, int]:
    try:
        return ImageColor.getrgb(c)[:3]
    except Exception:
        return (128, 128, 128)


def hexc(c: Sequence[float]) -> str:
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, round(v)))) for v in c[:3])


def mix(a: str, b: str, k: float) -> str:
    ra, rb = rgb(a), rgb(b)
    return hexc([ra[i] + (rb[i] - ra[i]) * k for i in range(3)])


def shade(c: str, k: float) -> str:
    """k<0 — темнее, k>0 — светлее. Тень чуть уводится в тёплый/холодный тон, а не в серый."""
    if k < 0:
        return mix(c, mix("#1a1030", c, 0.35), -k)
    return mix(c, "#ffffff", k)


def rgba(c: str, alpha: float = 1.0) -> RGBA:
    r, g, b = rgb(c)
    return (r, g, b, int(round(255 * max(0.0, min(1.0, alpha)))))


def luminance(c: str) -> float:
    r, g, b = (v / 255 for v in rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


# ---------- контуры ----------
def _seg_count(p0: Pt, p1: Pt, p2: Pt, p3: Optional[Pt] = None) -> int:
    pts = [p0, p1, p2] + ([p3] if p3 else [])
    ln = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
    return max(4, min(28, int(ln / 7) + 3))


class P:
    """Построитель контура: M/L/Q/C/Z в абсолютных координатах → ломаные."""

    def __init__(self) -> None:
        self.polys: list[Poly] = []
        self._cur: Poly = []

    def M(self, x: float, y: float) -> "P":
        if len(self._cur) > 1:
            self.polys.append(self._cur)
        self._cur = [(x, y)]
        return self

    def L(self, x: float, y: float) -> "P":
        self._cur.append((x, y))
        return self

    def Q(self, x1: float, y1: float, x: float, y: float) -> "P":
        p0 = self._cur[-1]
        n = _seg_count(p0, (x1, y1), (x, y))
        for i in range(1, n + 1):
            t = i / n
            a, b, c = (1 - t) ** 2, 2 * (1 - t) * t, t * t
            self._cur.append((a * p0[0] + b * x1 + c * x, a * p0[1] + b * y1 + c * y))
        return self

    def C(self, x1: float, y1: float, x2: float, y2: float, x: float, y: float) -> "P":
        p0 = self._cur[-1]
        n = _seg_count(p0, (x1, y1), (x2, y2), (x, y))
        for i in range(1, n + 1):
            t = i / n
            a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
            self._cur.append((a * p0[0] + b * x1 + c * x2 + d * x, a * p0[1] + b * y1 + c * y2 + d * y))
        return self

    def Z(self) -> "P":
        if len(self._cur) > 1:
            self.polys.append(self._cur)
        self._cur = []
        return self

    def done(self) -> list[Poly]:
        if len(self._cur) > 1:
            self.polys.append(self._cur)
            self._cur = []
        return self.polys

    def poly(self) -> Poly:
        return self.done()[0]


def ellipse(cx: float, cy: float, rx: float, ry: float, n: int = 0, a0: float = 0.0) -> Poly:
    n = n or max(16, min(64, int((rx + ry) / 3)))
    return [(cx + rx * math.cos(a0 + 2 * math.pi * i / n), cy + ry * math.sin(a0 + 2 * math.pi * i / n))
            for i in range(n)]


def arc(cx: float, cy: float, rx: float, ry: float, a_from: float, a_to: float, n: int = 24) -> Poly:
    """Дуга эллипса, углы в градусах, 0° — вправо, 90° — вниз (экранные координаты)."""
    return [(cx + rx * math.cos(math.radians(a_from + (a_to - a_from) * i / n)),
             cy + ry * math.sin(math.radians(a_from + (a_to - a_from) * i / n))) for i in range(n + 1)]


def rrect(x0: float, y0: float, x1: float, y1: float, r: float) -> Poly:
    r = max(0.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    pts: Poly = []
    for cx, cy, a in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        pts += arc(cx, cy, r, r, a, a + 90, 6)
    return pts


def capsule(x0: float, y0: float, x1: float, y1: float, r0: float, r1: float) -> Poly:
    """Скруглённый «огурец» между двумя точками с разной толщиной концов (руки, ноги, пальцы)."""
    ang = math.atan2(y1 - y0, x1 - x0)
    pts: Poly = []
    for i in range(13):
        a = ang + math.pi / 2 + math.pi * i / 12
        pts.append((x0 + r0 * math.cos(a), y0 + r0 * math.sin(a)))
    for i in range(13):
        a = ang - math.pi / 2 + math.pi * i / 12
        pts.append((x1 + r1 * math.cos(a), y1 + r1 * math.sin(a)))
    return pts


def bbox(polys: Iterable[Poly]) -> tuple[float, float, float, float]:
    xs, ys = [], []
    for p in polys:
        for x, y in p:
            xs.append(x)
            ys.append(y)
    if not xs:
        return (0, 0, 0, 0)
    return (min(xs), min(ys), max(xs), max(ys))


# ---------- операции над полигонами ----------
def clip_convex(subject: Poly, clip: Poly) -> Poly:
    """Sutherland–Hodgman: subject ∩ clip (clip — выпуклый, любой обход)."""
    if len(clip) < 3 or len(subject) < 3:
        return []
    area = sum(clip[i][0] * clip[(i + 1) % len(clip)][1] - clip[(i + 1) % len(clip)][0] * clip[i][1]
               for i in range(len(clip)))
    sign = 1 if area > 0 else -1

    def inside(p: Pt, a: Pt, b: Pt) -> bool:
        return sign * ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) >= 0

    def inter(p: Pt, q: Pt, a: Pt, b: Pt) -> Pt:
        x1, y1, x2, y2 = p[0], p[1], q[0], q[1]
        x3, y3, x4, y4 = a[0], a[1], b[0], b[1]
        den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        if abs(den) < 1e-9:
            return q
        t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
        return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))

    out = list(subject)
    for i in range(len(clip)):
        a, b = clip[i], clip[(i + 1) % len(clip)]
        inp, out = out, []
        if not inp:
            break
        s = inp[-1]
        for e in inp:
            if inside(e, a, b):
                if not inside(s, a, b):
                    out.append(inter(s, e, a, b))
                out.append(e)
            elif inside(s, a, b):
                out.append(inter(s, e, a, b))
            s = e
    return out


def point_in_poly(x: float, y: float, poly: Poly) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
            inside = not inside
        j = i
    return inside


def hatch(poly: Poly, angle_deg: float, spacing: float) -> list[Poly]:
    """Штриховка полигона параллельными отрезками (для карандашного стиля)."""
    a = math.radians(angle_deg)
    ca, sa = math.cos(a), math.sin(a)
    rot = [(x * ca + y * sa, -x * sa + y * ca) for x, y in poly]  # повёрнутая система: штрихи горизонтальны
    ys = [p[1] for p in rot]
    segs: list[Poly] = []
    y = min(ys) + spacing / 2
    n = len(rot)
    while y < max(ys):
        xs = []
        for i in range(n):
            (x1, y1), (x2, y2) = rot[i], rot[(i + 1) % n]
            if (y1 > y) != (y2 > y):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            if xs[k + 1] - xs[k] > 2:
                p0 = (xs[k] * ca - y * sa, xs[k] * sa + y * ca)
                p1 = (xs[k + 1] * ca - y * sa, xs[k + 1] * sa + y * ca)
                segs.append([p0, p1])
        y += spacing
    return segs


def dots_in(poly: Poly, step: float, r_min: float, r_max: float, origin: Pt, reach: float) -> list[tuple[float, float, float]]:
    """Растровые точки комикса внутри полигона; радиус растёт к origin (самая тёмная зона)."""
    x0, y0, x1, y1 = bbox([poly])
    out = []
    row = 0
    y = y0 + step / 2
    while y < y1:
        x = x0 + step / 2 + (step / 2 if row % 2 else 0)
        while x < x1:
            if point_in_poly(x, y, poly):
                k = max(0.0, 1 - math.dist((x, y), origin) / reach)
                r = r_min + (r_max - r_min) * k
                if r > 0.6:
                    out.append((x, y, r))
            x += step
        y += step * 0.87
        row += 1
    return out


def jitter(poly: Poly, amp: float, seed: int, closed: bool = True, overshoot: float = 0.0) -> Poly:
    """Дрожание линии «от руки»: плавный детерминированный шум вдоль контура."""
    pts = list(poly) + ([poly[0]] if closed else [])
    out: Poly = []
    n = len(pts)
    for i, (x, y) in enumerate(pts):
        t = i / max(1, n - 1)
        dx = amp * (math.sin(seed * 1.7 + t * 23.0) + 0.5 * math.sin(seed * 3.1 + t * 57.0))
        dy = amp * (math.cos(seed * 2.3 + t * 19.0) + 0.5 * math.sin(seed * 0.7 + t * 61.0))
        out.append((x + dx, y + dy))
    if overshoot and len(out) > 2:
        (ax, ay), (bx, by) = out[0], out[1]
        d = math.dist((ax, ay), (bx, by)) or 1
        out.insert(0, (ax - (bx - ax) / d * overshoot, ay - (by - ay) / d * overshoot))
        (ax, ay), (bx, by) = out[-1], out[-2]
        d = math.dist((ax, ay), (bx, by)) or 1
        out.append((ax + (ax - bx) / d * overshoot, ay + (ay - by) / d * overshoot))
    return out


# ---------- матрицы (a, b, c, d, e, f): x' = a x + c y + e; y' = b x + d y + f ----------
Mat = tuple[float, float, float, float, float, float]
IDENT: Mat = (1, 0, 0, 1, 0, 0)


def mat_mul(m: Mat, n: Mat) -> Mat:
    """m ∘ n: сначала n, затем m."""
    a, b, c, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return (a * a2 + c * b2, b * a2 + d * b2, a * c2 + c * d2, b * c2 + d * d2,
            a * e2 + c * f2 + e, b * e2 + d * f2 + f)


def translate(dx: float, dy: float) -> Mat:
    return (1, 0, 0, 1, dx, dy)


def rotate(deg: float, cx: float = 0.0, cy: float = 0.0) -> Mat:
    r = math.radians(deg)
    ca, sa = math.cos(r), math.sin(r)
    return mat_mul(translate(cx, cy), mat_mul((ca, sa, -sa, ca, 0, 0), translate(-cx, -cy)))


def scale(sx: float, sy: Optional[float] = None, cx: float = 0.0, cy: float = 0.0) -> Mat:
    sy = sx if sy is None else sy
    return mat_mul(translate(cx, cy), mat_mul((sx, 0, 0, sy, 0, 0), translate(-cx, -cy)))


def apply(m: Mat, p: Pt) -> Pt:
    a, b, c, d, e, f = m
    return (a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + f)


def mat_scale(m: Mat) -> float:
    return math.sqrt(abs(m[0] * m[3] - m[1] * m[2]))


# ---------- сцена ----------
@dataclass
class Shape:
    polys: list[Poly]
    fill: Optional[str] = None
    stroke: Optional[str] = None
    width: float = 0.0
    alpha: float = 1.0
    closed: bool = True
    layer: str = ""
    dots: list[tuple[float, float, float]] = field(default_factory=list)  # кружки (растр комикса)


@dataclass
class Group:
    children: list = field(default_factory=list)
    m: Mat = IDENT
    layer: str = ""

    def add(self, *items) -> "Group":
        for it in items:
            if isinstance(it, (list, tuple)):
                self.children.extend(it)
            elif it is not None:
                self.children.append(it)
        return self


def tag(node, layer: str):
    """Проставить слой всем фигурам поддерева (метки и обводка части в редакторе)."""
    if isinstance(node, Shape):
        node.layer = layer
    elif isinstance(node, Group):
        for c in node.children:
            tag(c, layer)
    elif isinstance(node, (list, tuple)):
        for c in node:
            tag(c, layer)
    return node


def layer_order(shapes: list[Shape]) -> list[str]:
    """Слои в порядке отрисовки (снизу вверх)."""
    seen: list[str] = []
    for s in shapes:
        if s.layer and s.layer not in seen:
            seen.append(s.layer)
    return seen


def flatten(node, m: Mat = IDENT, layer: str = "") -> list[Shape]:
    """Сводит дерево групп к списку фигур в координатах холста."""
    if isinstance(node, Shape):
        lay = node.layer or layer
        s = mat_scale(m)
        polys = [[apply(m, p) for p in poly] for poly in node.polys]
        dots = [(*apply(m, (x, y)), r * s) for x, y, r in node.dots]
        return [Shape(polys, node.fill, node.stroke, node.width * s, node.alpha, node.closed, lay, dots)]
    out: list[Shape] = []
    if isinstance(node, Group):
        mm = mat_mul(m, node.m)
        for ch in node.children:
            out.extend(flatten(ch, mm, node.layer or layer))
    elif isinstance(node, (list, tuple)):
        for ch in node:
            out.extend(flatten(ch, m, layer))
    return out


def layer_boxes(shapes: list[Shape]) -> dict[str, list[float]]:
    acc: dict[str, list[float]] = {}
    for s in shapes:
        if not s.layer:
            continue
        pad = s.width / 2 if s.stroke else 0
        pts = [p for poly in s.polys for p in poly] + [(x, y) for x, y, _ in s.dots]
        if not pts:
            continue
        x0 = min(p[0] for p in pts) - pad
        y0 = min(p[1] for p in pts) - pad
        x1 = max(p[0] for p in pts) + pad
        y1 = max(p[1] for p in pts) + pad
        b = acc.get(s.layer)
        acc[s.layer] = [x0, y0, x1, y1] if not b else [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)]
    return {k: [round(v[0], 1), round(v[1], 1), round(v[2] - v[0], 1), round(v[3] - v[1], 1)] for k, v in acc.items()}


def to_svg(shapes: list[Shape], w: int, h: int) -> str:
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">']
    for s in shapes:
        d = " ".join("M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in poly) + (" Z" if s.closed else "")
                     for poly in s.polys if len(poly) > 1)
        op = f' opacity="{s.alpha:.2f}"' if s.alpha < 0.999 else ""
        if d:
            fill = s.fill if (s.fill and s.closed) else "none"
            stroke = (f' stroke="{s.stroke}" stroke-width="{s.width:.2f}" stroke-linejoin="round" '
                      f'stroke-linecap="round"') if s.stroke and s.width > 0 else ""
            out.append(f'<path d="{d}" fill="{fill}"{stroke}{op}/>')
        if s.dots:
            col = s.fill or s.stroke or "#000"
            circles = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.2f}"/>' for x, y, r in s.dots)
            out.append(f'<g fill="{col}"{op}>{circles}</g>')
    out.append("</svg>")
    return "".join(out)


def _draw_shape(d: ImageDraw.ImageDraw, s: Shape, k: float, ox: float, oy: float, alpha_mult: float = 1.0) -> None:
    a = 1.0 if alpha_mult is None else alpha_mult
    for poly in s.polys:
        pts = [((x - ox) * k, (y - oy) * k) for x, y in poly]
        if len(pts) < 2:
            continue
        if s.fill and s.closed and len(pts) > 2:
            d.polygon(pts, fill=rgba(s.fill, a))
        if s.stroke and s.width > 0:
            w = max(1, int(round(s.width * k)))
            line = pts + ([pts[0], pts[1]] if s.closed and len(pts) > 2 else [])
            col = rgba(s.stroke, a)
            d.line(line, fill=col, width=w, joint="curve")
            if not s.closed and w > 2:
                for x, y in (pts[0], pts[-1]):
                    d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=col)
    if s.dots:
        col = rgba(s.fill or s.stroke or "#000000", a)
        for x, y, r in s.dots:
            x, y, r = (x - ox) * k, (y - oy) * k, r * k
            d.ellipse((x - r, y - r, x + r, y + r), fill=col)


def rasterize(shapes: list[Shape], w: int, h: int, view: tuple[float, float, float] = (0.0, 0.0, 1.0),
              ss: int = 2) -> Image.Image:
    """Растр RGBA w×h. view = (x0, y0, масштаб) — какая область холста попадает в картинку."""
    vx, vy, vs = view
    k = vs * ss
    img = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    i = 0
    n = len(shapes)
    while i < n:
        s = shapes[i]
        if s.alpha >= 0.999:
            _draw_shape(d, s, k, vx, vy)
            i += 1
            continue
        # серия полупрозрачных фигур с одинаковой прозрачностью рисуется на отдельный слой по их рамке
        j = i
        while j < n and shapes[j].alpha < 0.999 and abs(shapes[j].alpha - s.alpha) < 1e-3:
            j += 1
        run = shapes[i:j]
        polys = [p for r in run for p in r.polys] + [[(x - rr, y - rr), (x + rr, y + rr)] for r in run for x, y, rr in r.dots]
        bx0, by0, bx1, by1 = bbox(polys)
        pad = max((r.width for r in run), default=0) + 2
        x0 = max(0, int(((bx0 - vx) * k) - pad * k))
        y0 = max(0, int(((by0 - vy) * k) - pad * k))
        x1 = min(img.width, int(((bx1 - vx) * k) + pad * k) + 1)
        y1 = min(img.height, int(((by1 - vy) * k) + pad * k) + 1)
        if x1 > x0 and y1 > y0:
            layer = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            for r in run:
                _draw_shape(ld, r, k, vx + x0 / k, vy + y0 / k)
            if s.alpha < 0.999:
                al = layer.getchannel("A").point(lambda v, a=s.alpha: int(v * a))
                layer.putalpha(al)
            img.alpha_composite(layer, (x0, y0))
        i = j
    if ss > 1:
        img = img.convert("RGBa").resize((w, h), Image.Resampling.LANCZOS).convert("RGBA")
    return img
