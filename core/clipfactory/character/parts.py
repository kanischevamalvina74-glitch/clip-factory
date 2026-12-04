"""Наборы частей персонажа в четырёх стилях.

Вся графика — собственная, построена кодом из кривых (без чужих ассетов).
Общая «анатомия» (точки крепления головы, плеч, рук, ног) одна, а стиль задаёт:
обработку поверхностей (обводка, тени, штриховка, растровые точки), форму глаз, рта, носа,
прядей и бликов волос, пропорции головы.
"""
from __future__ import annotations

import math
import zlib
from typing import Optional

from .geom import (P, Group, Poly, Shape, arc, bbox, capsule, clip_convex, dots_in, ellipse, hatch, jitter,
                   mat_mul, mix, rotate, rrect, scale, shade, translate)
from .model import Arm, Character, Layer, Pose

CX = 256.0
PAPER = "#f3efe7"
GRAPHITE = "#2e2f33"
INK = "#141416"


def _seed(name: str) -> int:
    return zlib.crc32(name.encode()) % 997


def mirror_x(poly: Poly) -> Poly:
    return [(-x, y) for x, y in poly][::-1]


def tr(poly: Poly, dx: float, dy: float) -> Poly:
    return [(x + dx, y + dy) for x, y in poly]


def sc(poly: Poly, sx: float, sy: float, cx: float = 0.0, cy: float = 0.0) -> Poly:
    return [(cx + (x - cx) * sx, cy + (y - cy) * sy) for x, y in poly]


def shadow_clip(poly: Poly, frac: float, dirx: float = 1.0, diry: float = 0.35) -> Poly:
    """Тень: пересечение фигуры с большим кругом, сдвинутым вправо-вниз (свет слева сверху)."""
    x0, y0, x1, y1 = bbox([poly])
    w, h = max(1.0, x1 - x0), max(1.0, y1 - y0)
    R = 1.6 * max(w, h)
    cx = (x0 + x1) / 2 + dirx * (w / 2 - frac * w + R)
    cy = (y0 + y1) / 2 + diry * h * 0.6
    return clip_convex(poly, ellipse(cx, cy, R, R, 72))


# =====================================================================================
class Style:
    id = "base"
    # пропорции головы (rx, ry, центр по y), глаз и рта
    head_rx, head_ry, head_cy = 90.0, 104.0, 206.0
    eye_y, eye_gap = 0.10, 36.0
    mouth_y, mouth_w = 0.52, 34.0
    brow_y = -0.24
    chin_k = 1.0  # острее подбородок < 1
    outline_w = 0.0

    def __init__(self, ch: Character):
        self.ch = ch
        self.skin = ch.head.color
        self.hair_c = ch.hair.color
        self.brow_c = shade(ch.hair.color, -0.35) if ch.hair.variant != "none" else shade(self.skin, -0.55)

    # ---------- обработка поверхностей ----------
    def line_color(self, color: str) -> str:
        return shade(color, -0.6)

    def surface(self, polys: list[Poly], color: str, layer: str, depth: float = 0.25,
                shadow: bool = True) -> tuple[list[Shape], list[Shape]]:
        """(подложка-обводка, заливка+тени). Подложки всех частей рисуются раньше заливок, чтобы
        соприкасающиеся части сливались в один силуэт."""
        raise NotImplementedError

    def line(self, poly: Poly, color: Optional[str], width: float, layer: str, closed: bool = False,
             alpha: float = 1.0) -> list[Shape]:
        return [Shape([poly], None, color or INK, width, alpha, closed, layer)]

    def both(self, polys, color, layer, depth=0.25, shadow=True) -> list[Shape]:
        u, o = self.surface(polys, color, layer, depth, shadow)
        return u + o

    # ---------- голова ----------
    def head_poly(self) -> Poly:
        v = self.ch.head.variant
        rx, ry = self.head_rx, self.head_ry
        cw, jw, chin, jy = {"oval": (1.0, 0.76, 0.55, 0.62), "round": (1.04, 0.92, 0.85, 0.58),
                            "square": (1.0, 0.95, 0.92, 0.70), "heart": (1.03, 0.60, 0.28, 0.58),
                            "long": (0.94, 0.80, 0.55, 0.70)}[v]
        if v == "long":
            ry *= 1.1
        if v == "round":
            ry *= 0.95
        chin *= self.chin_k
        p = P().M(0, -ry)
        p.C(rx * 0.62 * cw, -ry, rx * cw, -ry * 0.62, rx * cw, -ry * 0.05)
        p.C(rx * cw, ry * 0.25, rx * jw * 1.02, ry * (jy - 0.1), rx * jw, ry * jy)
        p.C(rx * jw * 0.92, ry * (jy + 0.18), rx * chin * 0.55, ry, 0, ry)
        p.C(-rx * chin * 0.55, ry, -rx * jw * 0.92, ry * (jy + 0.18), -rx * jw, ry * jy)
        p.C(-rx * jw * 1.02, ry * (jy - 0.1), -rx * cw, ry * 0.25, -rx * cw, -ry * 0.05)
        p.C(-rx * cw, -ry * 0.62, -rx * 0.62 * cw, -ry, 0, -ry)
        return p.poly()

    def ears(self) -> list[Poly]:
        rx, ry = self.head_rx, self.head_ry
        out = []
        for s in (-1, 1):
            out.append(ellipse(s * rx * 0.97, ry * 0.08, rx * 0.15, ry * 0.2, 28))
        return out

    def nose(self) -> list[Shape]:
        ry = self.head_ry
        p = P().M(-2, ry * 0.2).Q(6, ry * 0.32, 0, ry * 0.36).done()[0]
        return self.line(p, shade(self.skin, -0.4), 3, "head")

    def blush(self) -> list[Shape]:
        return []

    def eye(self, ex: float, ey: float, side: int, o: float) -> list[Shape]:
        raise NotImplementedError

    def brow(self, ex: float, ey: float, side: int) -> list[Shape]:
        w = 30 * self.ch.eyes.scale
        p = P().M(ex - side * w * 0.55, ey + 4).Q(ex, ey - 7, ex + side * w * 0.55, ey + 1).done()[0]
        return self.line(p, self.brow_c, 6, "eyes")

    # ---------- рот ----------
    def mouth_geom(self, v: int, w: float) -> tuple[Poly, float]:
        """Открытый рот (выпуклый полигон) для визем 1..4 и его высота."""
        hs = [0, 0.24, 0.42, 0.62, 0.52][v]
        ws = [1, 0.8, 0.88, 1.0, 0.56][v]
        ww, h = w * ws, w * hs
        if v == 4:
            return ellipse(0, h / 2, ww / 2, h / 2, 28), h
        p = P().M(-ww / 2, 0).Q(0, -h * 0.25, ww / 2, 0).Q(ww * 0.36, h, 0, h).Q(-ww * 0.36, h, -ww / 2, 0)
        return p.poly(), h

    def mouth(self, v: int) -> list[Shape]:
        m = self.ch.mouth
        w = self.mouth_w * m.scale
        lips = m.color
        interior = mix(lips, "#2a0d14", 0.72)
        out: list[Shape] = []
        variant = m.variant
        if v == 0 and variant != "grin":
            if variant == "smile":
                p = P().M(-w / 2, -2).Q(0, w * 0.34, w / 2, -2).done()[0]
            else:
                p = P().M(-w * 0.4, 1).Q(0, 4, w * 0.4, 1).done()[0]
            return self.line(p, shade(lips, -0.35), 3.4, "mouth")
        if v == 0:
            poly, h = self.mouth_geom(3, w * 1.05)
            poly = sc(poly, 1, 0.7)
            h *= 0.7
        else:
            poly, h = self.mouth_geom(v, w)
        out += self.mouth_fill(poly, h, w, interior, lips, v)
        return out

    def mouth_fill(self, poly: Poly, h: float, w: float, interior: str, lips: str, v: int) -> list[Shape]:
        out = [Shape([poly], interior, None, 0, 1, True, "mouth")]
        if v != 4 and h > 6:
            teeth = clip_convex(rrect(-w, -h, w, h * 0.26, 0), poly)
            if teeth:
                out.append(Shape([teeth], "#fbfaf7", None, 0, 1, True, "mouth"))
        tongue = clip_convex(ellipse(0, h * 0.95, w * 0.28, h * 0.38, 24), poly)
        if tongue and h > 5:
            out.append(Shape([tongue], mix(lips, "#ff8a8a", 0.35), None, 0, 1, True, "mouth"))
        return out

    # ---------- волосы ----------
    def hair_pad(self) -> float:
        v = self.ch.hair.variant
        return (3.0 if v == "buzz" else 11.0) * self.ch.hair.scale

    def dome(self, pad: float, a0: float = 166, a1: float = 374) -> Poly:
        rx, ry = self.head_rx, self.head_ry
        return arc(0, -ry * 0.04, rx + pad, ry + pad * 1.05, a0, a1, 40)

    def fringe_edge(self, variant: str) -> Poly:
        """Нижний край чёлки справа налево (координаты головы)."""
        rx, ry = self.head_rx, self.head_ry
        p = P()
        if variant == "buzz":
            p.M(rx * 0.96, ry * 0.02).Q(rx * 0.86, -ry * 0.5, rx * 0.45, -ry * 0.64)
            p.Q(0, -ry * 0.74, -rx * 0.45, -ry * 0.64).Q(-rx * 0.86, -ry * 0.5, -rx * 0.96, ry * 0.02)
        elif variant == "short":
            p.M(rx * 0.98, ry * 0.18).Q(rx * 0.92, -ry * 0.28, rx * 0.55, -ry * 0.42)
            p.Q(rx * 0.1, -ry * 0.52, -rx * 0.3, -ry * 0.36).Q(-rx * 0.62, -ry * 0.22, -rx * 0.86, -ry * 0.05)
            p.Q(-rx * 0.94, ry * 0.05, -rx * 0.98, ry * 0.18)
        elif variant == "bob":
            p.M(rx * 1.0, ry * 0.62).Q(rx * 0.9, ry * 0.1, rx * 0.86, -ry * 0.22)
            p.Q(rx * 0.5, -ry * 0.34, 0, -ry * 0.33).Q(-rx * 0.5, -ry * 0.34, -rx * 0.86, -ry * 0.22)
            p.Q(-rx * 0.9, ry * 0.1, -rx * 1.0, ry * 0.62)
        elif variant == "long":
            p.M(rx * 1.0, ry * 0.7).Q(rx * 0.9, ry * 0.05, rx * 0.72, -ry * 0.2)
            p.Q(rx * 0.35, -ry * 0.5, rx * 0.04, -ry * 0.66).L(-rx * 0.04, -ry * 0.66)
            p.Q(-rx * 0.35, -ry * 0.5, -rx * 0.72, -ry * 0.2).Q(-rx * 0.9, ry * 0.05, -rx * 1.0, ry * 0.7)
        elif variant == "ponytail":
            p.M(rx * 0.98, ry * 0.08).Q(rx * 0.86, -ry * 0.4, rx * 0.4, -ry * 0.58)
            p.Q(0, -ry * 0.66, -rx * 0.2, -ry * 0.5).Q(-rx * 0.55, -ry * 0.3, -rx * 0.86, -ry * 0.16)
            p.Q(-rx * 0.95, -ry * 0.02, -rx * 0.98, ry * 0.08)
        else:
            p.M(rx * 0.98, ry * 0.1).Q(0, -ry * 0.7, -rx * 0.98, ry * 0.1)
        return p.done()[0]

    def stylize_edge(self, edge: Poly, variant: str) -> Poly:
        return edge

    def _resample(self, poly: Poly, n: int) -> Poly:
        d = [0.0]
        for i in range(1, len(poly)):
            d.append(d[-1] + math.dist(poly[i - 1], poly[i]))
        total = d[-1] or 1
        out = []
        j = 0
        for k in range(n + 1):
            t = total * k / n
            while j < len(d) - 2 and d[j + 1] < t:
                j += 1
            seg = (d[j + 1] - d[j]) or 1
            u = (t - d[j]) / seg
            out.append((poly[j][0] + (poly[j + 1][0] - poly[j][0]) * u, poly[j][1] + (poly[j + 1][1] - poly[j][1]) * u))
        return out

    def spiky(self, edge: Poly, k: int, amp: float, power: float, start: float = 0.0, end: float = 1.0) -> Poly:
        pts = self._resample(edge, 120)
        out = []
        n = len(pts) - 1
        for i, (x, y) in enumerate(pts):
            t = i / n
            if start <= t <= end:
                u = ((t - start) / (end - start) * k) % 1.0
                f = (1 - abs(2 * u - 1)) ** power
                out.append((x, y + amp * (1 - f) * -1 + amp))
            else:
                out.append((x, y))
        return out

    def hair_front_polys(self) -> list[Poly]:
        v = self.ch.hair.variant
        if v in ("none",):
            return []
        if v == "curly":
            return self.curls_front()
        pad = self.hair_pad()
        edge = self.stylize_edge(self.fringe_edge(v), v)
        a0, a1 = (172, 368) if v == "buzz" else (166, 374)
        dome = self.dome(pad, a0, a1)
        # дуга купола идёт слева направо, край чёлки — справа налево
        start = (dome[-1][0], dome[-1][1])
        return [dome + [(start[0] * 0.995, max(start[1], edge[0][1] - 4))] + edge]

    def curls_front(self) -> list[Poly]:
        rx, ry = self.head_rx, self.head_ry
        pad = self.hair_pad()
        r = rx * 0.27 * self.ch.hair.scale
        cap = self.dome(pad - r * 0.3, 172, 368)
        out = [cap + [(rx * 0.7, -ry * 0.45), (-rx * 0.7, -ry * 0.45)]]
        for i in range(11):
            a = math.radians(168 + i * 20.4)
            out.append(ellipse((rx + pad - r * 0.6) * math.cos(a), -ry * 0.04 + (ry + pad - r * 0.55) * math.sin(a),
                               r, r * 0.95, 26))
        for x in (-0.5, -0.17, 0.17, 0.5):
            out.append(ellipse(rx * x, -ry * 0.52, r * 0.9, r * 0.8, 24))
        return out

    def hair_back_polys(self) -> list[Poly]:
        v = self.ch.hair.variant
        rx, ry = self.head_rx, self.head_ry
        pad = self.hair_pad()
        k = self.ch.hair.scale
        if v == "bob":
            w = rx + pad + 8 * k
            top = arc(0, -ry * 0.04, w, ry + pad + 6, 180, 360, 36)
            p = P().M(w, -ry * 0.04).Q(w + 8, ry * 0.5, w - 2, ry * 0.86)
            p.Q(w * 0.84, ry * 1.0, w * 0.6, ry * 0.92).L(-w * 0.6, ry * 0.92)
            p.Q(-w * 0.84, ry * 1.0, -w + 2, ry * 0.86).Q(-w - 8, ry * 0.5, -w, -ry * 0.04)
            return [top + p.poly()[1:]]
        if v == "long":
            w = rx + pad + 10 * k
            b = ry * 2.55
            top = arc(0, -ry * 0.04, w, ry + pad + 6, 180, 360, 36)
            right = P().M(w, -ry * 0.04).Q(w + 18, ry * 1.0, w + 24 * k, b).poly()[1:]
            bw = w + 24 * k
            bottom = self.stylize_bottom([(bw - i * (2 * bw) / 10, b + (8 if i % 2 else 0)) for i in range(11)])
            left = P().M(-bw, b).Q(-w - 18, ry * 1.0, -w, -ry * 0.04).poly()[1:]
            return [top + right + bottom + left]
        if v == "ponytail":
            p = P().M(rx * 0.35, -ry * 0.95).C(rx * 1.5, -ry * 1.05, rx * 1.55, ry * 0.4, rx * 1.12, ry * 1.55)
            p.Q(rx * 1.05, ry * 0.9, rx * 0.82, ry * 0.3).Q(rx * 0.9, -ry * 0.4, rx * 0.2, -ry * 0.75)
            return [p.poly()]
        if v == "curly":
            r = rx * 0.3 * k
            out = []
            for i in range(9):
                a = math.radians(150 + i * 30)
                out.append(ellipse((rx + pad) * math.cos(a), (ry + pad) * math.sin(a) * 0.95, r, r, 26))
            for s in (-1, 1):
                for j in range(3):
                    out.append(ellipse(s * (rx + pad * 0.6), ry * (0.15 + j * 0.3), r * 0.92, r * 0.9, 24))
            return out
        return []

    def stylize_bottom(self, pts: Poly) -> Poly:
        return pts

    def hair_extras(self, front: list[Poly]) -> list[Shape]:
        return []

    def ponytail_tie(self) -> list[Shape]:
        rx, ry = self.head_rx, self.head_ry
        if self.ch.hair.variant != "ponytail":
            return []
        return self.both([ellipse(rx * 1.02, -ry * 0.55, 11, 13, 20)], shade(self.hair_c, -0.4), "hair", shadow=False)

    # ---------- аксессуары головы ----------
    def accessory(self, acc_id: str, color: str, eyes: list[tuple[float, float]]) -> list[Shape]:
        rx, ry = self.head_rx, self.head_ry
        out: list[Shape] = []
        lw = max(3.0, self.outline_w * 0.8) + 1
        if acc_id in ("glasses_round", "glasses_square"):
            ew = 26 * self.ch.eyes.scale * self.eye_scale_k()
            for (ex, ey) in eyes:
                lens = ellipse(ex, ey, ew, ew * 0.88, 36) if acc_id == "glasses_round" else \
                    rrect(ex - ew * 1.05, ey - ew * 0.72, ex + ew * 1.05, ey + ew * 0.72, ew * 0.3)
                out.append(Shape([lens], "#ffffff", None, 0, 0.14, True, "accessories"))
                out += self.line(lens, color, lw, "accessories", closed=True)
            (lx, ly), (rx2, ry2) = eyes
            gap = ew * (1.0 if acc_id == "glasses_round" else 1.05)
            bridge = P().M(lx + gap, ly - 2).Q((lx + rx2) / 2, ly - 9, rx2 - gap, ry2 - 2).done()[0]
            out += self.line(bridge, color, lw, "accessories")
            for (ex, ey), s in zip(eyes, (-1, 1)):
                out += self.line([(ex + s * gap, ey - 3), (s * rx * 0.96, ry * 0.0)], color, lw * 0.85, "accessories")
        elif acc_id == "earrings":
            for s in (-1, 1):
                out += self.both([ellipse(s * rx * 0.99, ry * 0.31, 7, 7, 18)], color, "accessories", shadow=False)
        elif acc_id == "beanie":
            pad = self.hair_pad() + 8
            cap = self.dome(pad, 180, 360)
            body = cap + [(rx + pad, -ry * 0.36), (-(rx + pad), -ry * 0.36)]
            band = rrect(-(rx + pad + 4), -ry * 0.5, rx + pad + 4, -ry * 0.24, 10)
            u1, o1 = self.surface([body], color, "accessories")
            u2, o2 = self.surface([band], shade(color, -0.14), "accessories", shadow=False)
            out += u1 + u2 + o1 + o2
            for i in range(-4, 5):
                x = i * (rx + pad) / 5
                out += self.line([(x, -ry * 0.47), (x, -ry * 0.27)], shade(color, -0.32), 2.5, "accessories")
        elif acc_id == "cap":
            pad = self.hair_pad() + 6
            crown = self.dome(pad, 180, 360) + [(rx + pad, -ry * 0.42), (-(rx + pad), -ry * 0.42)]
            brim = P().M(-(rx + pad) * 1.02, -ry * 0.44).Q(0, -ry * 0.58, (rx + pad) * 1.3, -ry * 0.44)
            brim.Q((rx + pad) * 1.1, -ry * 0.26, 0, -ry * 0.3).Q(-(rx + pad), -ry * 0.3, -(rx + pad) * 1.02, -ry * 0.44)
            u1, o1 = self.surface([crown], color, "accessories")
            u2, o2 = self.surface([brim.poly()], shade(color, -0.18), "accessories", shadow=False)
            out += u1 + u2 + o1 + o2
            out += self.both([ellipse(0, -ry - pad - 1, 8, 5, 14)], shade(color, -0.3), "accessories", shadow=False)
        elif acc_id == "headphones":
            pad = self.hair_pad() + 10
            band = arc(0, -ry * 0.04, rx + pad, ry + pad, 182, 358, 30)
            out += self.line(band, shade(color, -0.2), 13, "accessories")
            out += self.line(band, shade(color, 0.25), 4, "accessories")
            for s in (-1, 1):
                out += self.both([rrect(s * (rx + 4) - 17, -ry * 0.18, s * (rx + 4) + 17, ry * 0.34, 15)], color,
                                 "accessories")
        return out

    def eye_scale_k(self) -> float:
        return 1.0

    # ---------- тело ----------
    def body_dims(self) -> dict:
        v = self.ch.body.variant
        k = self.ch.body.scale
        sw, ww, hw = {"slim": (74, 62, 68), "regular": (88, 72, 78), "broad": (104, 88, 90)}[v]
        return {"sw": sw * k, "ww": ww * k, "hw": hw * k, "neck": self.head_rx * 0.27,
                "sy": self.head_cy + self.head_ry + 38.0,
                "waist": 600.0, "ankle": 948.0, "L1": 128.0, "L2": 120.0}

    def torso_poly(self, d: dict) -> Poly:
        sw, ww, sy = d["sw"], d["ww"], d["sy"]
        p = P().M(CX - sw + 34, sy - 6).C(CX - sw + 6, sy - 6, CX - sw - 8, sy + 12, CX - sw - 8, sy + 48)
        p.Q(CX - sw + 2, sy + 150, CX - ww, d["waist"] + 6).Q(CX, d["waist"] + 14, CX + ww, d["waist"] + 6)
        p.Q(CX + sw - 2, sy + 150, CX + sw + 8, sy + 48).C(CX + sw + 8, sy + 12, CX + sw - 6, sy - 6, CX + sw - 34, sy - 6)
        return p.poly()

    def legs_polys(self, d: dict) -> list[Poly]:
        hw, top, ank = d["hw"], d["waist"] - 6, d["ankle"]
        cy = top + 96
        p = P().M(CX - hw + 4, top).Q(CX - hw - 6, top + 50, CX - hw + 2, top + 120).L(CX - hw + 14, ank)
        p.L(CX - 14, ank).L(CX - 5, cy).Q(CX, cy - 6, CX + 5, cy).L(CX + 14, ank).L(CX + hw - 14, ank)
        p.L(CX + hw - 2, top + 120).Q(CX + hw + 6, top + 50, CX + hw - 4, top)
        return [p.poly()]

    def shoes_polys(self, d: dict) -> list[Poly]:
        hw, ank = d["hw"], d["ankle"]
        out = []
        for s in (-1, 1):
            x_in, x_out = CX + s * 8, CX + s * (hw + 4)
            a, b = min(x_in, x_out), max(x_in, x_out)
            p = P().M(a, ank + 34).L(a, ank + 6).Q(a + 4, ank - 6, (a + b) / 2, ank - 6)
            p.Q(b - 4, ank - 6, b, ank + 6).L(b + (10 if s > 0 else 0), ank + 34)
            p.Q((a + b) / 2, ank + 40, a - (10 if s < 0 else 0), ank + 34)
            out.append(p.poly())
        return out

    def hand_polys(self, hand: str, inward: int) -> list[Poly]:
        if hand == "point":
            return [ellipse(0, 14, 17, 17, 24), capsule(0, 22, inward * 2, 56, 7, 6),
                    capsule(inward * 12, 6, inward * 16, 20, 7, 6)]
        if hand == "open":
            out = [ellipse(0, 16, 19, 19, 24)]
            for i, a in enumerate((-26, -9, 8, 24)):
                r = math.radians(a)
                ln = (25, 30, 29, 23)[i]
                out.append(capsule(math.sin(r) * 10, 24, math.sin(r) * (10 + ln), 24 + math.cos(r) * ln, 6, 5))
            out.append(capsule(inward * 14, 10, inward * 30, 2, 6.5, 5.5))
            return out
        return [ellipse(0, 18, 17, 21, 24), capsule(inward * 12, 8, inward * 16, 24, 7, 6)]

    def arm_group(self, d: dict, side: int, arm: Arm) -> Group:
        """side=-1 — рука слева на картинке, +1 — справа."""
        clothes = self.ch.clothes
        long_sleeve = clothes.variant in ("hoodie", "shirt", "sweater")
        top = clothes.color
        px, py = CX + side * (d["sw"] - 18), d["sy"] + 26
        L1, L2 = d["L1"], d["L2"]
        th_up = -side * arm.upper  # наружу: для левой руки — против часовой
        th_fore = -side * arm.fore
        upper = capsule(0, 8, 0, L1, 21, 19)
        fore = capsule(0, 0, 0, L2, 19, 16)
        inward = -side  # большой палец смотрит к телу
        hand = self.hand_polys(arm.hand, inward)
        m_up = mat_mul(translate(px, py), rotate(th_up))
        m_fore = mat_mul(m_up, mat_mul(translate(0, L1), rotate(th_fore)))
        m_hand = mat_mul(m_fore, translate(0, L2 - 6))
        # (подложки, заливки) для каждой части в своей системе координат
        parts: list[tuple] = []
        if long_sleeve:
            parts.append((m_up, [capsule(0, -4, 0, L1, 25, 22)], top, "clothes"))
            parts.append((m_fore, [capsule(0, 0, 0, L2 - 8, 22, 19)], top, "clothes"))
            parts.append((m_hand, hand, self.skin, "body"))
            cuff_c = shade(top, -0.16) if clothes.variant != "shirt" else shade(top, 0.22)
            parts.append((m_fore, [rrect(-21, L2 - 26, 21, L2 - 6, 7)], cuff_c, "clothes"))
        else:
            parts.append((m_up, [upper], self.skin, "body"))
            parts.append((m_fore, [fore], self.skin, "body"))
            parts.append((m_hand, hand, self.skin, "body"))
            sleeve = P().M(-25, -16).C(-18, -34, 18, -34, 25, -16).L(30, 62).Q(0, 72, -30, 62).Z().poly()
            parts.append((m_up, [sleeve], top, "clothes"))
        unders, overs = [], []
        for m, polys, col, lay in parts:
            u, o = self.surface(polys, col, lay, 0.22)
            unders.append(Group(u, m))
            overs.append(Group(o, m))
        return Group(unders + overs)

    def neck_polys(self, d: dict) -> list[Poly]:
        n = d["neck"]
        top = self.head_cy + self.head_ry * 0.55
        return [rrect(CX - n, top, CX + n, d["sy"] + 26, n * 0.6)]

    def clothes_details(self, d: dict) -> list[Shape]:
        c = self.ch.clothes
        top = c.color
        sy, n = d["sy"], d["neck"]
        out: list[Shape] = []
        v = c.variant
        if v in ("tshirt", "dress"):
            neckline = P().M(CX - n - 12, sy - 1).Q(CX, sy + 46, CX + n + 12, sy - 1).Z().poly()
            out += self.both([neckline], self.skin, "body", shadow=False)
            rim = P().M(CX - n - 13, sy).Q(CX, sy + 48, CX + n + 13, sy).done()[0]
            out += self.line(rim, shade(top, -0.3), 5, "clothes")
        elif v == "hoodie":
            hood = P().M(CX - n - 40, sy + 4).Q(CX, sy - 26, CX + n + 40, sy + 4).Q(CX + n + 10, sy + 56, CX, sy + 60)
            hood.Q(CX - n - 10, sy + 56, CX - n - 40, sy + 4)
            out += self.both([hood.poly()], shade(top, -0.14), "clothes", shadow=False)
            inner = P().M(CX - n - 6, sy).Q(CX, sy + 50, CX + n + 6, sy).Q(CX, sy - 6, CX - n - 6, sy).poly()
            out += self.both([inner], self.skin, "body", shadow=False)
            for s in (-1, 1):
                out += self.line([(CX + s * 14, sy + 40), (CX + s * 18, sy + 120)], shade(top, 0.45), 4, "clothes")
                out += self.both([ellipse(CX + s * 18, sy + 124, 4, 6, 12)], shade(top, 0.45), "clothes", shadow=False)
            pocket = [(CX - 58, d["waist"] - 80), (CX + 58, d["waist"] - 80), (CX + 72, d["waist"] - 8),
                      (CX - 72, d["waist"] - 8)]
            out += self.line(pocket[:2] + [pocket[2]] + [pocket[3]], shade(top, -0.28), 3.5, "clothes", closed=True)
        elif v == "shirt":
            vneck = [(CX - n - 4, sy - 2), (CX + n + 4, sy - 2), (CX, sy + 44)]
            out += self.both([vneck], self.skin, "body", shadow=False)
            col = shade(top, 0.3)
            for s in (-1, 1):
                flap = [(CX + s * (n + 8), sy - 6), (CX + s * 2, sy + 44), (CX + s * (n + 26), sy + 32)]
                out += self.both([flap], col, "clothes", shadow=False)
            out += self.line([(CX, sy + 46), (CX, d["waist"] + 8)], shade(top, -0.3), 2.5, "clothes")
            for i in range(4):
                out += self.both([ellipse(CX + 7, sy + 74 + i * 46, 3.5, 3.5, 10)], shade(top, -0.35), "clothes",
                                 shadow=False)
        elif v == "sweater":
            roll = rrect(CX - n - 12, sy - 34, CX + n + 12, sy + 10, 14)
            out += self.both([roll], shade(top, -0.1), "clothes", shadow=False)
            for i in range(-3, 4):
                x = CX + i * (n + 6) / 3.4
                out += self.line([(x, sy - 28), (x, sy + 4)], shade(top, -0.3), 2, "clothes")
            band = rrect(CX - d["ww"] - 2, d["waist"] - 22, CX + d["ww"] + 2, d["waist"] + 10, 8)
            out += self.both([band], shade(top, -0.1), "clothes", shadow=False)
        if v == "dress":
            belt = rrect(CX - d["ww"] - 2, d["waist"] - 12, CX + d["ww"] + 2, d["waist"] + 6, 6)
            out += self.both([belt], c.color2 or shade(top, -0.3), "clothes", shadow=False)
        return out

    def skirt_poly(self, d: dict) -> Poly:
        ww, w = d["ww"], d["waist"]
        p = P().M(CX - ww - 2, w - 6).Q(CX - ww - 30, w + 90, CX - ww - 64, w + 210)
        p.Q(CX, w + 236, CX + ww + 64, w + 210).Q(CX + ww + 30, w + 90, CX + ww + 2, w - 6)
        return p.poly()

    def skirt_extras(self, poly: Poly) -> list[Shape]:
        return []

    # ---------- сборка ----------
    def eye_positions(self) -> list[tuple[float, float]]:
        e = self.ch.eyes
        gap = self.eye_gap + e.dx * 0.5
        y = self.head_ry * self.eye_y + e.dy * 0.6
        return [(-gap, y), (gap, y)]

    def build(self, pose: Pose) -> list:
        ch = self.ch
        d = self.body_dims()
        hl = ch.head
        hcy = self.head_cy
        neck_y = hcy + self.head_ry * 0.75
        m_head = mat_mul(translate(CX + hl.dx, hcy + hl.dy + pose.head_dy + pose.body_dy),
                         mat_mul(rotate(pose.head_rot, 0, neck_y - hcy), scale(hl.scale)))
        m_hair = mat_mul(m_head, translate(ch.hair.dx, ch.hair.dy))
        m_body = mat_mul(translate(ch.body.dx, ch.body.dy), IDENT_M)
        m_upper = mat_mul(m_body, translate(0, pose.body_dy))

        nodes: list = []
        # 1. волосы сзади
        back = self.hair_back_polys()
        if back:
            u, o = self.surface(back, shade(self.hair_c, -0.12), "hair", 0.2)
            nodes.append(Group(u + o + self.back_extras(back), m_hair))
        # 2. ноги, обувь, шея, торс
        body_nodes: list = []
        v = ch.clothes.variant
        bottom = ch.clothes.color2 or "#3a3d44"
        if v == "dress":
            legs = [capsule(CX - 30, d["waist"] + 120, CX - 30, d["ankle"], 19, 14),
                    capsule(CX + 30, d["waist"] + 120, CX + 30, d["ankle"], 19, 14)]
            u1, o1 = self.surface(legs, self.skin, "body", 0.2)
        else:
            u1, o1 = self.surface(self.legs_polys(d), bottom, "clothes", 0.28)
        u2, o2 = self.surface(self.shoes_polys(d), ch.body.color, "body", 0.3)
        body_nodes += u1 + u2 + o1 + o2
        un, on = self.surface(self.neck_polys(d), self.skin, "body", 0.15, shadow=False)
        upper_nodes = un + on
        chin_shadow = clip_convex(ellipse(CX, hcy + self.head_ry * 0.85, self.head_rx * 0.5, 30, 30),
                                  self.neck_polys(d)[0])
        if chin_shadow:
            upper_nodes.append(Shape([chin_shadow], shade(self.skin, -0.2), None, 0, 1, True, "body"))
        torso = self.torso_poly(d)
        ut, ot = self.surface([torso], ch.clothes.color, "clothes", 0.26)
        upper_nodes += ut + ot
        if v == "dress":
            sk = self.skirt_poly(d)
            us, os_ = self.surface([sk], ch.clothes.color, "clothes", 0.3)
            upper_nodes += us + os_ + self.skirt_extras(sk)
        upper_nodes += self.clothes_details(d)
        nodes.append(Group(body_nodes, m_body))
        nodes.append(Group(upper_nodes, m_upper))
        # 3. руки
        nodes.append(Group([self.arm_group(d, -1, pose.arm_l), self.arm_group(d, 1, pose.arm_r)], m_upper))
        # 4. голова
        head: list = []
        ue, oe = self.surface(self.ears(), self.skin, "head", 0.3)
        uh, oh = self.surface([self.head_poly()], self.skin, "head", 0.22)
        head += ue + uh + oe + oh
        head += self.forehead_shadow()
        head += self.nose()
        head += self.blush()
        m = ch.mouth
        mouth_y = self.head_ry * self.mouth_y
        head.append(Group(self.mouth(pose.mouth), translate(m.dx, mouth_y + m.dy * 0.6)))
        eyes = self.eye_positions()
        e = ch.eyes
        for (ex, ey), side in zip(eyes, (-1, 1)):
            head += self.eye(ex, ey, side, max(0.0, min(1.0, pose.eye_open)))
            head += self.brow(ex, ey + self.head_ry * self.brow_y * (1 + (e.scale - 1) * 0.6) - 6, side)
        nodes.append(Group(head, m_head))
        front = self.hair_front_polys()
        hair_nodes: list = []
        if front:
            u, o = self.surface(front, self.hair_c, "hair", 0.18)
            hair_nodes += u + o + self.hair_extras(front)
        hair_nodes += self.ponytail_tie()
        if hair_nodes:
            nodes.append(Group(hair_nodes, m_hair))
        acc: list = []
        order = {"earrings": 0, "glasses_round": 1, "glasses_square": 1, "headphones": 2, "beanie": 3, "cap": 3}
        for a in sorted(ch.accessories, key=lambda a: order.get(a.id, 9)):
            acc += self.accessory(a.id, a.color, eyes)
        if acc:
            nodes.append(Group(acc, m_head))
        return nodes

    def back_extras(self, polys: list[Poly]) -> list[Shape]:
        return []

    def forehead_shadow(self) -> list[Shape]:
        v = self.ch.hair.variant
        if v in ("none", "buzz", "curly"):
            return []
        edge = self.stylize_edge(self.fringe_edge(v), v)
        band = [(x, y + 9 + self.ch.hair.dy) for x, y in edge] + [(x, y + self.ch.hair.dy) for x, y in edge[::-1]]
        clipped = clip_convex(band, self.head_poly())
        if not clipped:
            return []
        return [Shape([clipped], shade(self.skin, -0.16), None, 0, 0.9, True, "head")]


IDENT_M = (1, 0, 0, 1, 0, 0)


# =====================================================================================
class FlatStyle(Style):
    """Плоский рисунок: без обводки, геометрия, тональные тени."""
    id = "flat"

    def surface(self, polys, color, layer, depth=0.25, shadow=True):
        over = [Shape([p], color, None, 0, 1, True, layer) for p in polys]
        if shadow:
            sh = [s for s in (shadow_clip(p, depth) for p in polys) if len(s) > 2]
            if sh:
                over.append(Shape(sh, shade(color, -0.14), None, 0, 1, True, layer))
        return [], over

    def eye(self, ex, ey, side, o):
        e = self.ch.eyes
        k = e.scale
        dark = mix("#25232b", e.color, 0.35)
        out: list[Shape] = []
        if o < 0.2:
            p = P().M(ex - 10 * k, ey + 1).Q(ex, ey + 7 * k, ex + 10 * k, ey + 1).done()[0]
            return self.line(p, dark, 4, "eyes")
        if e.variant == "round":
            out.append(Shape([ellipse(ex, ey, 9.5 * k, 11.5 * k * o, 24)], dark, None, 0, 1, True, "eyes"))
        elif e.variant == "almond":
            p = P().M(ex - 13 * k, ey).Q(ex, ey - 17 * k * o, ex + 13 * k, ey).Q(ex, ey + 13 * k * o, ex - 13 * k, ey)
            out.append(Shape([p.poly()], dark, None, 0, 1, True, "eyes"))
        else:
            p = P().M(ex - 12 * k, ey - 2).L(ex + 12 * k, ey - 2).Q(ex, ey + 14 * k * o, ex - 12 * k, ey - 2)
            out.append(Shape([p.poly()], dark, None, 0, 1, True, "eyes"))
            out += self.line([(ex - 14 * k, ey - 3), (ex + 14 * k, ey - 3)], dark, 3.5, "eyes")
        if o > 0.5:
            out.append(Shape([ellipse(ex - 3.5 * k, ey - 4 * k, 3 * k, 3 * k, 12)], "#ffffff", None, 0, 1, True, "eyes"))
        return out

    def brow(self, ex, ey, side):
        w = 26 * self.ch.eyes.scale
        p = P().M(ex - side * w * 0.5, ey + 2).Q(ex, ey - 6, ex + side * w * 0.5, ey + 1).done()[0]
        return self.line(p, self.brow_c, 6.5, "eyes")

    def nose(self):
        ry = self.head_ry
        p = P().M(-7, ry * 0.3).Q(0, ry * 0.12, 7, ry * 0.3).Q(0, ry * 0.38, -7, ry * 0.3).poly()
        return [Shape([p], shade(self.skin, -0.16), None, 0, 1, True, "head")]

    def blush(self):
        rx, ry = self.head_rx, self.head_ry
        return [Shape([ellipse(s * rx * 0.56, ry * 0.36, 14, 8, 20) for s in (-1, 1)], "#ff7d7d", None, 0, 0.22,
                      True, "head")]

    def mouth_fill(self, poly, h, w, interior, lips, v):
        return super().mouth_fill(poly, h, w, interior, lips, v)


# =====================================================================================
class AnimeStyle(Style):
    """Аниме: крупная голова, острый подбородок, большие глаза с бликами, острые пряди."""
    id = "anime"
    head_rx, head_ry, head_cy = 100.0, 112.0, 204.0
    eye_y, eye_gap = 0.14, 41.0
    mouth_y, mouth_w = 0.6, 22.0
    brow_y = -0.3
    chin_k = 0.55
    outline_w = 3.2

    def line_color(self, color):
        return mix(shade(color, -0.62), "#3a1f24", 0.35)

    def surface(self, polys, color, layer, depth=0.25, shadow=True):
        lc = self.line_color(color)
        under = [Shape([p], lc, lc, self.outline_w * 2, 1, True, layer) for p in polys]
        over = [Shape([p], color, None, 0, 1, True, layer) for p in polys]
        if shadow:
            sh = [s for s in (shadow_clip(p, depth * 0.85, 1.0, 0.6) for p in polys) if len(s) > 2]
            if sh:
                over.append(Shape(sh, mix(shade(color, -0.2), "#7a4a8a", 0.12), None, 0, 1, True, layer))
        return under, over

    def eye_scale_k(self):
        return 1.15

    def eye(self, ex, ey, side, o):
        e = self.ch.eyes
        k = e.scale
        w, h = {"round": (50, 58), "almond": (54, 46), "sleepy": (52, 40)}[e.variant]
        w, h = w * k, h * k
        lash = "#2a1d22"
        out: list[Shape] = []

        def T(poly):  # локальные координаты «правого» глаза → картинка
            tilt = {"round": 0, "almond": -8, "sleepy": 3}[e.variant]
            r = math.radians(tilt)
            pts = []
            for x, y in poly:
                x2, y2 = x * math.cos(r) - y * math.sin(r), x * math.sin(r) + y * math.cos(r)
                pts.append((ex + side * x2, ey + y2))
            return pts if side > 0 else pts[::-1]

        if o < 0.18:
            p = P().M(-w / 2, h * 0.18).Q(0, h * 0.42, w / 2 + 4, h * 0.12).done()[0]
            out += self.line(T(p), lash, 5, "eyes")
            out += self.line(T([(w / 2 + 2, h * 0.12), (w / 2 + 10, h * 0.02)]), lash, 4, "eyes")
            return out
        top = -0.55 if e.variant != "sleepy" else -0.2
        sclera = P().M(-w / 2, h * 0.1).C(-w / 2, h * top, w / 2, h * top, w / 2, h * 0.02)
        sclera.C(w / 2, h * 0.6, -w / 2, h * 0.62, -w / 2, h * 0.1)
        scl = sc(sclera.poly(), 1, o, 0, h * 0.45)
        out.append(Shape([T(scl)], "#fffdfb", None, 0, 1, True, "eyes"))
        iris_c = e.color
        iris = clip_convex(ellipse(0, h * 0.1, w * 0.33, h * 0.44, 36), scl)
        if iris:
            out.append(Shape([T(iris)], shade(iris_c, -0.25), None, 0, 1, True, "eyes"))
            inner = clip_convex(ellipse(0, h * 0.14, w * 0.27, h * 0.38, 32), scl)
            if inner:
                out.append(Shape([T(inner)], iris_c, None, 0, 1, True, "eyes"))
            low = clip_convex(clip_convex(ellipse(0, h * 0.36, w * 0.26, h * 0.22, 28), scl), iris)
            if low:
                out.append(Shape([T(low)], shade(iris_c, 0.32), None, 0, 1, True, "eyes"))
            pupil = clip_convex(ellipse(0, h * 0.06, w * 0.14, h * 0.21, 24), scl)
            if pupil:
                out.append(Shape([T(pupil)], "#1a1216", None, 0, 1, True, "eyes"))
            for (hx, hy, hr) in ((-0.12, -0.08, 0.11), (0.1, 0.26, 0.05)):
                hl = clip_convex(ellipse(w * hx, h * hy, w * hr, w * hr, 16), scl)
                if hl:
                    out.append(Shape([T(hl)], "#ffffff", None, 0, 1, True, "eyes"))
        # верхнее веко с «хвостиком» и нижняя ресница
        lid = sc(P().M(-w / 2 - 2, h * 0.14).C(-w / 2, h * top - 1, w / 2, h * top - 1, w / 2 + 6, h * 0.0).done()[0],
                 1, o, 0, h * 0.45)
        out += self.line(T(lid), lash, 6.5, "eyes")
        out += self.line(T([(w / 2 + 4, h * 0.02 * o), (w / 2 + 13, -h * 0.12 * o)]), lash, 4.5, "eyes")
        out += self.line(T([(w * 0.1, h * 0.5), (w * 0.38, h * 0.38)]), lash, 2.5, "eyes", alpha=1.0)
        crease = sc(P().M(-w * 0.3, h * (top - 0.08)).Q(0, h * (top - 0.2), w * 0.36, h * (top - 0.04)).done()[0],
                    1, o, 0, h * 0.45)
        out += self.line(T(crease), shade(self.skin, -0.42), 2, "eyes")
        return out

    def brow(self, ex, ey, side):
        w = 30 * self.ch.eyes.scale
        p = P().M(ex - side * w * 0.5, ey + 3).Q(ex - side * 2, ey - 6, ex + side * w * 0.6, ey + 2).done()[0]
        return self.line(p, self.brow_c, 4, "eyes")

    def nose(self):
        ry = self.head_ry
        return self.line([(3, ry * 0.36), (-2, ry * 0.42)], shade(self.skin, -0.42), 2.6, "head")

    def blush(self):
        rx, ry = self.head_rx, self.head_ry
        out = [Shape([ellipse(s * rx * 0.52, ry * 0.4, 17, 8, 20) for s in (-1, 1)], "#ff6f88", None, 0, 0.3, True,
                     "head")]
        for s in (-1, 1):
            for i in range(3):
                x = s * rx * 0.52 + (i - 1) * 7
                out += self.line([(x + 3, ry * 0.37), (x - 1, ry * 0.43)], "#e0566f", 1.6, "head", alpha=0.6)
        return out

    def stylize_edge(self, edge, variant):
        if variant == "buzz":
            return edge
        n = {"short": 6, "bob": 7, "long": 6, "ponytail": 5}.get(variant, 6)
        return self.spiky(edge, n, self.head_ry * 0.17, 2.4, 0.05, 0.95)

    def stylize_bottom(self, pts):
        out = []
        for i in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            out += [(x0, y0), ((x0 + x1) / 2, max(y0, y1) + 26)]
        out.append(pts[-1])
        return out

    def hair_extras(self, front):
        if self.ch.hair.variant in ("buzz", "curly"):
            return []
        rx, ry = self.head_rx, self.head_ry
        pad = self.hair_pad()
        hl = shade(self.hair_c, 0.3) if self.hair_c != "#1f1a1c" else "#5a4a66"
        out = []
        for a0, a1 in ((212, 236), (246, 292), (302, 326)):
            outer = arc(0, -ry * 0.04, (rx + pad) * 0.8, (ry + pad) * 0.74, a0, a1, 10)
            inner = arc(0, -ry * 0.04, (rx + pad) * 0.8 - 10, (ry + pad) * 0.74 - 9, a1 - 3, a0 + 3, 10)
            out.append(Shape([outer + inner], hl, None, 0, 0.9, True, "hair"))
        return out


# =====================================================================================
class ComicStyle(Style):
    """Комикс: толстый чёрный контур, резкие тени с растровыми точками, контрастные блики."""
    id = "comic"
    head_rx, head_ry, head_cy = 88.0, 106.0, 208.0
    eye_y, eye_gap = 0.06, 35.0
    mouth_y, mouth_w = 0.55, 38.0
    brow_y = -0.22
    outline_w = 5.5

    def surface(self, polys, color, layer, depth=0.25, shadow=True):
        under = [Shape([p], INK, INK, self.outline_w * 2, 1, True, layer) for p in polys]
        over = [Shape([p], color, None, 0, 1, True, layer) for p in polys]
        if shadow:
            sh = [s for s in (shadow_clip(p, depth * 1.15, 1.0, 0.45) for p in polys) if len(s) > 2]
            if sh:
                dark = shade(color, -0.3)
                over.append(Shape(sh, dark, None, 0, 1, True, layer))
                dots = []
                for s in sh:
                    x0, y0, x1, y1 = bbox([s])
                    dots += dots_in(s, 8.5, 0.8, 2.9, (x1, y1), max(30.0, math.dist((x0, y0), (x1, y1))))
                if dots:
                    over.append(Shape([], shade(color, -0.5), None, 0, 1, True, layer, dots))
        return under, over

    def eye(self, ex, ey, side, o):
        e = self.ch.eyes
        k = e.scale
        w, h = {"round": (36, 30), "almond": (40, 24), "sleepy": (38, 20)}[e.variant]
        w, h = w * k, h * k
        out: list[Shape] = []
        if o < 0.2:
            p = P().M(ex - w / 2, ey).Q(ex, ey + h * 0.55, ex + w / 2, ey).done()[0]
            return self.line(p, INK, 5, "eyes")
        tilt = {"round": 0.0, "almond": -0.18, "sleepy": 0.1}[e.variant]
        outer_y = ey - side * 0 + h * tilt * -1
        p = P().M(ex - w / 2, ey).Q(ex, ey - h * 1.05 * o, ex + w / 2, outer_y if side > 0 else ey)
        p.Q(ex, ey + h * 0.7 * o, ex - w / 2, ey)
        scl = p.poly()
        if side < 0:
            scl = [(2 * ex - x, y) for x, y in scl][::-1]
        out.append(Shape([scl], INK, INK, 7, 1, True, "eyes"))
        out.append(Shape([scl], "#ffffff", None, 0, 1, True, "eyes"))
        iris = clip_convex(ellipse(ex + side * 2, ey + 1, w * 0.27, w * 0.27, 26), scl)
        if iris:
            out.append(Shape([iris], e.color, None, 0, 1, True, "eyes"))
            pupil = clip_convex(ellipse(ex + side * 2, ey + 1, w * 0.13, w * 0.13, 16), scl)
            if pupil:
                out.append(Shape([pupil], INK, None, 0, 1, True, "eyes"))
            hl = clip_convex(ellipse(ex - 3, ey - 4, 3.2, 3.2, 10), scl)
            if hl:
                out.append(Shape([hl], "#ffffff", None, 0, 1, True, "eyes"))
        lid = P().M(ex - side * (w / 2 + 2), ey + 1).Q(ex, ey - h * 1.12 * o, ex + side * (w / 2 + 7), ey - 4).done()[0]
        out += self.line(lid, INK, 6.5, "eyes")
        if e.variant == "sleepy":
            out += self.line([(ex - w / 2, ey - h * 0.3), (ex + w / 2, ey - h * 0.42)], INK, 4, "eyes")
        return out

    def brow(self, ex, ey, side):
        w = 34 * self.ch.eyes.scale
        p = [(ex - side * w * 0.55, ey + 6), (ex - side * w * 0.1, ey - 5), (ex + side * w * 0.6, ey - 1),
             (ex + side * w * 0.6, ey + 5), (ex - side * w * 0.1, ey + 3)]
        if side < 0:
            p = p[::-1]
        return [Shape([p], INK, None, 0, 1, True, "eyes")]

    def nose(self):
        ry = self.head_ry
        p = P().M(2, ry * 0.08).L(-8, ry * 0.36).Q(0, ry * 0.42, 9, ry * 0.36).done()[0]
        return self.line(p, INK, 4, "head")

    def mouth(self, v):
        m = self.ch.mouth
        w = self.mouth_w * m.scale
        if v == 0 and m.variant != "grin":
            if m.variant == "smile":
                p = P().M(-w / 2, -4).Q(0, w * 0.36, w / 2, -4).done()[0]
                ticks = self.line([(-w / 2 - 4, -8), (-w / 2 + 3, 0)], INK, 3.5, "mouth") + \
                    self.line([(w / 2 + 4, -8), (w / 2 - 3, 0)], INK, 3.5, "mouth")
            else:
                p = P().M(-w * 0.42, 2).Q(0, -2, w * 0.42, 3).done()[0]
                ticks = []
            under = self.line([(-w * 0.18, w * 0.42), (w * 0.18, w * 0.42)], INK, 3, "mouth")
            return self.line(p, INK, 5, "mouth") + ticks + under
        return super().mouth(v)

    def mouth_fill(self, poly, h, w, interior, lips, v):
        return [Shape([poly], INK, INK, 8, 1, True, "mouth")] + super().mouth_fill(poly, h, w, "#5b1420", lips, v)

    def stylize_edge(self, edge, variant):
        if variant == "buzz":
            return edge
        n = {"short": 4, "bob": 5, "long": 4, "ponytail": 3}.get(variant, 4)
        return self.spiky(edge, n, self.head_ry * 0.08, 1.4, 0.05, 0.95)

    def hair_extras(self, front):
        if self.ch.hair.variant == "curly":
            return []
        rx, ry = self.head_rx, self.head_ry
        pad = self.hair_pad()
        out = []
        for a, ln in ((228, 16), (250, 22), (272, 12)):
            r = math.radians(a)
            x = (rx + pad) * 0.72 * math.cos(r)
            y = -ry * 0.04 + (ry + pad) * 0.72 * math.sin(r)
            out.append(Shape([capsule(x, y, x + ln * 0.9, y + ln * 0.45, 4.5, 1.5)], shade(self.hair_c, 0.55), None, 0,
                             1, True, "hair"))
        return out

    def blush(self):
        rx, ry = self.head_rx, self.head_ry
        out = []
        for s in (-1, 1):
            for i in range(3):
                x = s * rx * 0.55 + (i - 1) * 8
                out += self.line([(x + 3, ry * 0.3), (x - 2, ry * 0.38)], INK, 2.2, "head", alpha=0.55)
        return out


# =====================================================================================
class SketchStyle(Style):
    """Скетч: двойная дрожащая графитовая линия, бледная заливка «по бумаге», штриховка теней."""
    id = "sketch"
    head_rx, head_ry, head_cy = 90.0, 106.0, 208.0
    eye_y, eye_gap = 0.08, 36.0
    mouth_y, mouth_w = 0.54, 34.0
    outline_w = 2.0

    def pale(self, color):
        return mix(color, PAPER, 0.42)

    def pencil(self, poly, layer, closed=True, w=2.0, seed=0) -> list[Shape]:
        s = seed or _seed(layer + str(len(poly)) + str(round(poly[0][0])))
        x0, y0, x1, y1 = bbox([poly])
        size = math.hypot(x1 - x0, y1 - y0)
        amp = max(0.35, min(1.4, size * 0.012))
        ov = max(1.5, min(8.0, size * 0.05))
        a = jitter(poly, amp, s, closed, overshoot=ov)
        b = jitter(poly, amp * 1.4, s + 11, closed, overshoot=ov * 1.4)
        return [Shape([a], None, GRAPHITE, w, 0.9, False, layer), Shape([b], None, GRAPHITE, w * 0.6, 0.5, False, layer)]

    def surface(self, polys, color, layer, depth=0.25, shadow=True):
        over = [Shape([p], self.pale(color), None, 0, 1, True, layer) for p in polys]
        if shadow:
            for p in polys:
                sh = shadow_clip(p, depth * 1.1, 1.0, 0.5)
                if len(sh) > 2:
                    lines = hatch(sh, 62, 6.5)
                    if lines:
                        over.append(Shape(lines, None, shade(color, -0.55), 1.4, 0.55, False, layer))
        for p in polys:
            over += self.pencil(p, layer)
        return [], over

    def line(self, poly, color, width, layer, closed=False, alpha=1.0):
        return self.pencil(poly, layer, closed, max(1.6, width * 0.6))

    def eye(self, ex, ey, side, o):
        e = self.ch.eyes
        k = e.scale
        w, h = {"round": (34, 26), "almond": (38, 20), "sleepy": (36, 16)}[e.variant]
        w, h = w * k, h * k
        out: list[Shape] = []
        if o < 0.2:
            p = P().M(ex - w / 2, ey).Q(ex, ey + h * 0.6, ex + w / 2, ey).done()[0]
            out += self.pencil(p, "eyes", False, 2.2)
            for i in range(3):
                x = ex + (i - 1) * w * 0.25
                out += self.pencil([(x, ey + h * 0.28), (x - side * 2, ey + h * 0.5)], "eyes", False, 1.4)
            return out
        p = P().M(ex - w / 2, ey).Q(ex, ey - h * 1.1 * o, ex + w / 2, ey).Q(ex, ey + h * 0.8 * o, ex - w / 2, ey)
        scl = p.poly()
        out.append(Shape([scl], "#fbf8f2", None, 0, 1, True, "eyes"))
        iris = clip_convex(ellipse(ex, ey, w * 0.25, w * 0.25, 24), scl)
        if iris:
            out.append(Shape([iris], self.pale(e.color), None, 0, 1, True, "eyes"))
            out.append(Shape(hatch(iris, 40, 3.2) + hatch(iris, -40, 4.2), None, shade(e.color, -0.5), 1.1, 0.7,
                             False, "eyes"))
            pupil = clip_convex(ellipse(ex, ey, w * 0.11, w * 0.11, 14), scl)
            if pupil:
                out.append(Shape([pupil], GRAPHITE, None, 0, 1, True, "eyes"))
            hl = clip_convex(ellipse(ex - 3, ey - 3, 2.4, 2.4, 10), scl)
            if hl:
                out.append(Shape([hl], "#ffffff", None, 0, 1, True, "eyes"))
        out += self.pencil(scl, "eyes", True, 2.0)
        lid = P().M(ex - w / 2 - 2, ey - 1).Q(ex, ey - h * 1.2 * o, ex + w / 2 + 4, ey - 3).done()[0]
        out += self.pencil(lid, "eyes", False, 2.8)
        for i in range(3):
            t = 0.55 + i * 0.18
            x = ex + side * (t - 0.5) * w
            yy = ey - h * 0.95 * o * (1 - (2 * t - 1) ** 2) - 1
            out += self.pencil([(x, yy), (x + side * 5, yy - 5)], "eyes", False, 1.3)
        return out

    def brow(self, ex, ey, side):
        w = 30 * self.ch.eyes.scale
        out = []
        for i in range(3):
            p = P().M(ex - side * w * 0.5, ey + 3 + i).Q(ex, ey - 6 + i * 1.5, ex + side * w * 0.55, ey + i).done()[0]
            out.append(Shape([jitter(p, 1.0, 7 + i * 5, False, 3)], None, shade(self.brow_c, 0.1), 2.0, 0.75, False,
                             "eyes"))
        return out

    def nose(self):
        ry = self.head_ry
        p = P().M(4, ry * 0.05).Q(-6, ry * 0.3, 2, ry * 0.36).done()[0]
        out = self.pencil(p, "head", False, 1.8)
        out.append(Shape([ellipse(-5, ry * 0.37, 2, 1.4, 8), ellipse(7, ry * 0.37, 2, 1.4, 8)], GRAPHITE, None, 0,
                         0.7, True, "head"))
        return out

    def mouth_fill(self, poly, h, w, interior, lips, v):
        out = super().mouth_fill(poly, h, w, mix(interior, PAPER, 0.15), lips, v)
        return out + self.pencil(poly, "mouth", True, 2.0)

    def hair_extras(self, front):
        rx, ry = self.head_rx, self.head_ry
        if self.ch.hair.variant in ("buzz", "curly"):
            return []
        out = []
        for i in range(7):
            x = -rx * 0.7 + i * rx * 0.23
            p = P().M(x * 0.4, -ry * 0.95).Q(x * 1.05, -ry * 0.8, x * 1.1, -ry * 0.5).done()[0]
            out.append(Shape([jitter(p, 1.2, 31 + i * 7, False, 2)], None, shade(self.hair_c, -0.5), 1.3, 0.55,
                             False, "hair"))
        return out

    def back_extras(self, polys):
        out = []
        if self.ch.hair.variant == "long":
            rx, ry = self.head_rx, self.head_ry
            for i in range(5):
                x = (rx + 30) * (-1 if i % 2 else 1) * (0.6 + i * 0.08)
                p = P().M(x * 0.9, ry * 0.4).Q(x * 1.05, ry * 1.4, x * 1.02, ry * 2.3).done()[0]
                out.append(Shape([jitter(p, 1.4, 51 + i * 3, False, 2)], None, shade(self.hair_c, -0.5), 1.3, 0.5,
                                 False, "hair"))
        return out


STYLE_CLASSES = {"flat": FlatStyle, "anime": AnimeStyle, "comic": ComicStyle, "sketch": SketchStyle}


def style_for(ch: Character) -> Style:
    return STYLE_CLASSES.get(ch.style, FlatStyle)(ch)
