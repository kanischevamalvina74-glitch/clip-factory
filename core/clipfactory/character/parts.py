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
                   mat_mul, mix, rotate, rrect, scale, shade, tag, translate)
from .model import Arm, Character, Part, Pose
from .paint import insert_after_fill, overlay
from .wardrobe import (BACK_OF, DRESSES, FRINGE_OF, LEGACY_GLASSES, LONG_SLEEVES, MOUTH_V3, NO_FOREHEAD_SHADOW,
                       SLEEVELESS, WardrobeMixin)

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
class Style(WardrobeMixin):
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
        self.emotion = ch.emotion
        self._human_parts()
        self._install_volume()

    def _human_parts(self) -> None:
        """v2: чёлка, волосы сзади и хвост отдельно; брови, нос, пропорции, слои одежды."""
        ch = self.ch
        v = ch.hair.variant
        hp = ch.parts.get("hair")
        in_sync = hp is not None and hp.shape == v  # слои v1 правили напрямую — части не главнее
        fr = ch.parts.get("hair_fringe")
        bk = ch.parts.get("hair_back")
        auto_back = BACK_OF.get(v, "none")
        self.fringe_v = fr.shape if (in_sync and fr and fr.shape != "auto") else FRINGE_OF.get(v, v)
        if self.fringe_v == "curly" and v not in ("curly", "afro"):
            self.fringe_v = "short"
        self.back_v = bk.shape if (in_sync and bk and bk.shape != "auto") else auto_back
        pt = ch.parts.get("ponytail")
        auto_pony = "high" if v == "ponytail" else ("bun" if v == "bun" else None)
        self.pony: Optional[str] = (pt.shape if (in_sync and pt and pt.on) else auto_pony)
        self.pony_len = (pt.val("length", 100) / 100) if (in_sync and pt and pt.on) else 1.0
        self.hair_part = hp if in_sync else None
        br = ch.parts.get("brows")
        if br and br.color:
            self.brow_c = br.color
        self.brows_p = br
        self.nose_p = ch.parts.get("nose")
        self.skin_p = ch.parts.get("skin")
        bd = ch.parts.get("body")
        self.legs_k = (bd.val("legs", 100) / 100) if bd else 1.0
        self.head_k = (bd.val("head", 100) / 100) if bd else 1.0
        self.top_p = ch.parts.get("top")
        self.bottom_v = ch.parts["bottom"].shape if "bottom" in ch.parts else "pants"
        self.shoes_v = ch.parts["shoes"].shape if "shoes" in ch.parts else "sneakers"
        jk = ch.parts.get("jacket")
        self.jacket = jk if (jk and jk.on) else None

    def tone(self, color: str) -> str:
        """Цвет заливки так, как его кладёт стиль (скетч — бледнее, «по бумаге»)."""
        return color

    def painted(self, polys: list[Poly], color: str, layer: str, part: Optional[Part] = None, depth: float = 0.25,
                shadow: bool = True, pattern: Optional[str] = None, c2: Optional[str] = None,
                seed: int = 1) -> tuple[list[Shape], list[Shape]]:
        """surface() + окрас части (градиент, полосы, горошек, пятна) под тенями стиля."""
        u, o = self.surface(polys, color, layer, depth, shadow)
        if part is None and pattern is None:
            return u, o
        pat = pattern if pattern is not None else (part.pattern if part else "solid")
        grad = bool(part and part.grad)
        extra = overlay(self, polys, color, layer, pat, c2 if c2 is not None else (part.color2 if part else None),
                        grad, part.grad_at if part else 60.0, seed)
        if not extra:
            return u, o
        return u, insert_after_fill(o, len(polys), extra)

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
                            "long": (0.94, 0.80, 0.55, 0.70), "diamond": (0.92, 0.72, 0.38, 0.60),
                            "triangle": (1.08, 0.70, 0.45, 0.55), "chubby": (1.08, 1.0, 0.9, 0.6)}.get(
            v, (1.0, 0.76, 0.55, 0.62))
        if v == "long":
            ry *= 1.1
        if v in ("round", "chubby"):
            ry *= 0.95
        if v == "diamond":
            ry *= 1.04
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

    def eye_base(self, ex: float, ey: float, side: int, o: float) -> list[Shape]:
        """Глаз базовой формы (round / almond / sleepy); остальные формы — WardrobeMixin.eye."""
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
        if v == 0 and variant in MOUTH_V3:
            return self.mouth_v3(variant, w, lips)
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
        v = self.fringe_v
        return {"buzz": 3.0, "undercut": 4.0, "mohawk": 2.0}.get(v, 11.0) * self.ch.hair.scale

    def dome(self, pad: float, a0: float = 166, a1: float = 374) -> Poly:
        rx, ry = self.head_rx, self.head_ry
        return arc(0, -ry * 0.04, rx + pad, ry + pad * 1.05, a0, a1, 40)

    def fringe_edge(self, variant: str) -> Poly:
        """Нижний край чёлки справа налево (координаты головы)."""
        v3 = self.fringe_edge_v3(variant)
        if v3 is not None:
            return v3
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
        v = self.fringe_v
        if v in ("none",):
            return []
        if v == "curly":
            return self.curls_front()
        v3 = self.hair_front_v3(v)
        if v3 is not None:
            return v3
        return self.front_dome(v)

    def front_dome(self, v: str) -> list[Poly]:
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
        out = self._hair_back(self.back_v) + self.hair_side_polys()
        if self.pony:
            out += self.ponytail_polys()
        return out

    def ponytail_polys(self) -> list[Poly]:
        rx, ry = self.head_rx, self.head_ry
        L = self.pony_len
        if self.pony == "bun":
            r = rx * 0.34 * (0.8 + 0.2 * L)
            return [ellipse(0, -ry * 1.02 - r * 0.45, r, r * 0.9, 30)]
        if self.pony == "low":
            p = P().M(rx * 0.5, ry * 0.3).C(rx * 1.25, ry * 0.35, rx * 1.2, ry * (0.9 + 0.5 * L), rx * 0.95,
                                            ry * (1.2 + 0.9 * L))
            p.Q(rx * 0.85, ry * 0.9, rx * 0.62, ry * 0.62).Z()
            return [p.poly()]
        p = P().M(rx * 0.35, -ry * 0.95).C(rx * 1.5, -ry * 1.05, rx * 1.55, ry * 0.4 * L, rx * 1.12, ry * (0.2 + 1.35 * L))
        p.Q(rx * 1.05, ry * 0.9 * L, rx * 0.82, ry * 0.3).Q(rx * 0.9, -ry * 0.4, rx * 0.2, -ry * 0.75)
        return [p.poly()]

    def _hair_back(self, v: str) -> list[Poly]:
        v3 = self.hair_back_v3(v)
        if v3 is not None:
            return v3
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
        if not self.pony:
            return []
        at = {"high": (rx * 1.02, -ry * 0.55), "low": (rx * 0.78, ry * 0.5), "bun": (0, -ry * 1.0)}[self.pony]
        return self.both([ellipse(at[0], at[1], 11, 13, 20) if self.pony != "bun" else ellipse(at[0], at[1], 22, 8, 20)],
                         shade(self.hair_c, -0.4), "hair", shadow=False)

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
        long_sleeve = clothes.variant in LONG_SLEEVES
        sleeveless = clothes.variant in SLEEVELESS
        top = clothes.color
        jk = getattr(self, "jacket", None)
        if jk and jk.shape != "vest":
            long_sleeve, sleeveless, top = True, False, jk.color or "#3b4252"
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
            if not sleeveless:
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
        return out + self.top_details_v3(d, v)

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

    # ---------- v2: эмоции, брови, нос, кожа ----------
    mouth_lw = 3.4

    def mouth_emo(self, v: int, emo: str) -> list:
        """Рот с учётом эмоции; во время речи форму задаёт звук."""
        m = self.ch.mouth
        w = self.mouth_w * m.scale
        lc = INK if self.id == "comic" else shade(m.color, -0.35)
        if v > 0:
            return self.mouth(v)
        if emo == "happy" or emo == "wink":
            old = m.variant
            m.variant = "grin" if emo == "happy" else "smile"
            try:
                return self.mouth(0)
            finally:
                m.variant = old
        if emo == "sad":
            p = P().M(-w * 0.45, 5).Q(0, -w * 0.28, w * 0.45, 5).done()[0]
            return self.line(p, lc, self.mouth_lw, "mouth")
        if emo == "angry":
            p = P().M(-w * 0.42, 3).Q(0, -3, w * 0.42, 3).done()[0]
            return self.line(p, lc, self.mouth_lw * 1.15, "mouth")
        if emo == "surprised":
            return [Group(self.mouth(4), scale(0.72, 0.8))]
        if emo == "thinking":
            p = P().M(-w * 0.2, 2).Q(w * 0.15, 4, w * 0.45, -2).done()[0]
            return self.line(p, lc, self.mouth_lw, "mouth")
        return self.mouth(0)

    def brow_shapes(self, ex: float, ey: float, side: int) -> list[Shape]:
        bp = self.brows_p
        v = bp.shape if bp else "style"
        w = 28 * self.ch.eyes.scale
        v3 = self.brow_v3(v, ex, ey, side, w)
        if v3 is not None:
            out = v3
        elif v == "style":
            out = self.brow(ex, ey, side)
        elif v == "straight":
            out = self.line([(ex - side * w * 0.5, ey), (ex + side * w * 0.5, ey - 1)], self.brow_c, 6, "eyes")
        elif v == "arched":
            p = P().M(ex - side * w * 0.55, ey + 5).Q(ex - side * w * 0.05, ey - 11, ex + side * w * 0.6, ey + 2)
            out = self.line(p.done()[0], self.brow_c, 5.5, "eyes")
        elif v == "thick":
            p = P().M(ex - side * w * 0.55, ey + 4).Q(ex, ey - 8, ex + side * w * 0.55, ey).L(
                ex + side * w * 0.5, ey + 6).Q(ex, ey - 1, ex - side * w * 0.5, ey + 9).Z()
            out = self.both([p.poly()], self.brow_c, "eyes", shadow=False)
        else:  # thin
            pts = P().M(ex - side * w * 0.5, ey + 3).Q(ex, ey - 6, ex + side * w * 0.55, ey + 1).done()[0]
            out = self.line(pts, self.brow_c, 3, "eyes")
        k = (bp.val("thick", 100) / 100) if bp else 1.0
        if abs(k - 1) > 0.01:
            for sh in out:
                if sh.stroke and not sh.fill:
                    sh.width *= k
        return out

    def brow_group(self, ex: float, ey: float, side: int, emo: str) -> Group:
        bp = self.brows_p
        tilt = bp.val("tilt") if bp else 0.0   # + — внутренний край выше
        dy = bp.val("y") if bp else 0.0
        e_tilt, e_dy = {"sad": (14, -2), "angry": (-16, 3), "surprised": (0, -9), "happy": (3, -3),
                        "thinking": (0, -7 if side > 0 else 2), "wink": (0, 0)}.get(emo, (0, 0))
        m = mat_mul(translate(0, dy + e_dy), rotate(side * (tilt + e_tilt), ex, ey))
        return Group(tag(self.brow_shapes(ex, ey, side), "brows"), m)

    def nose_shapes(self) -> list:
        np_ = self.nose_p
        v = np_.shape if np_ else "style"
        if v == "none":
            return []
        ry = self.head_ry
        v3 = self.nose_v3(v)
        if v3 is not None:
            out = v3
        elif v == "style":
            out = self.nose()
        else:
            c = shade(self.skin, -0.3)
            if v == "button":
                out = self.both([ellipse(0, ry * 0.3, 7, 5.5, 18)], shade(self.skin, -0.12), "head", shadow=False)
            elif v == "pointy":
                out = self.line(P().M(2, ry * 0.08).L(-7, ry * 0.32).L(3, ry * 0.36).done()[0], c, 3, "head")
            else:  # wide
                p = P().M(-12, ry * 0.3).Q(-8, ry * 0.4, 0, ry * 0.37).Q(8, ry * 0.4, 12, ry * 0.3).done()[0]
                out = self.line(p, c, 3.2, "head")
        if np_:
            k = np_.val("size", 100) / 100
            dy = np_.val("y")
            return [Group(tag(out, "nose"), mat_mul(translate(0, dy * 0.5), scale(k, k, 0, ry * 0.3)))]
        return tag(out, "nose")

    def skin_extras(self) -> list[Shape]:
        sp = self.skin_p
        pat = sp.pattern if sp else "blush"
        if pat == "plain":
            return []
        out = self.blush()
        k = (sp.val("blush", 40) / 40) if sp else 1.0
        if pat == "rosy":
            k *= 1.9
        for sh in out:
            sh.alpha = max(0.0, min(0.9, sh.alpha * k))
        if pat == "freckles":
            rx, ry = self.head_rx, self.head_ry
            dots = []
            for s in (-1, 1):
                for fx, fy in ((0.42, 0.28), (0.52, 0.22), (0.6, 0.31), (0.48, 0.36), (0.36, 0.33),
                               (0.57, 0.4)):
                    dots.append(ellipse(s * rx * fx, ry * fy, 2.1, 2.1, 8))
            out.append(Shape(dots, shade(self.skin, -0.32), None, 0, 0.75, True, "head"))
        if pat == "mole":
            rx, ry = self.head_rx, self.head_ry
            out.append(Shape([ellipse(rx * 0.32, ry * 0.5, 2.6, 2.6, 10)], shade(self.skin, -0.55), None, 0, 1, True,
                             "head"))
        return out

    # ---------- v2: одежда слоями ----------
    def lower_body(self, d: dict) -> tuple[list[Shape], list[Shape]]:
        """Ноги/низ одежды (под торсом)."""
        ch = self.ch
        top_v = ch.clothes.variant
        bottom = ch.clothes.color2 or "#3a3d44"
        skin_legs = [capsule(CX - 30, d["waist"] + 60, CX - 30, d["ankle"], 20, 14),
                     capsule(CX + 30, d["waist"] + 60, CX + 30, d["ankle"], 20, 14)]
        if top_v in DRESSES:
            return self.surface(skin_legs, self.skin, "body", 0.2)
        v3 = self.lower_v3(d, bottom)
        if v3 is not None:
            return v3
        if self.bottom_v == "pants":
            return self.painted(self.legs_polys(d), bottom, "clothes", None, 0.28)
        u0, o0 = self.surface(skin_legs, self.skin, "body", 0.2)
        if self.bottom_v == "shorts":
            leg = self.legs_polys(d)[0]
            cut = rrect(0, d["waist"] - 40, 512, d["waist"] + 150 + (d["ankle"] - 948) * 0.3, 0)
            sh = clip_convex(leg, cut)
            u1, o1 = self.surface([sh] if len(sh) > 2 else [], bottom, "clothes", 0.28)
            return u0 + u1, o0 + o1
        ww, w = d["ww"], d["waist"]
        p = P().M(CX - ww - 2, w - 8).Q(CX - ww - 24, w + 70, CX - ww - 42, w + 150)
        p.Q(CX, w + 170, CX + ww + 42, w + 150).Q(CX + ww + 24, w + 70, CX + ww + 2, w - 8)
        u1, o1 = self.surface([p.poly()], bottom, "clothes", 0.3)
        return u0, o0 + u1 + o1

    def shoes_v2(self, d: dict) -> list[Poly]:
        v3 = self.shoes_v3(d)
        if v3 is not None:
            return v3
        polys = self.shoes_polys(d)
        if self.shoes_v != "boots":
            return polys
        ank = d["ankle"]
        out = []
        for s in (-1, 1):
            x_in, x_out = CX + s * 10, CX + s * (d["hw"] - 2)
            a, b = min(x_in, x_out), max(x_in, x_out)
            out.append(rrect(a, ank - 52, b, ank + 10, 9))
        return out + polys

    def jacket_shapes(self, d: dict, torso: Poly) -> list[Shape]:
        jk = self.jacket
        if not jk:
            return []
        if jk.shape not in ("open", "vest"):
            return self.jacket_v3(d, torso, jk)
        n = d["neck"]
        col = jk.color or "#3b4252"
        out: list[Shape] = []
        for s in (-1, 1):
            x_edge = CX + s * (n + 10)
            clip = rrect(0 if s < 0 else x_edge, 0, x_edge if s < 0 else 512, 1024, 0)
            pc = clip_convex(torso, clip)
            if len(pc) > 2:
                out += self.both([pc], col, "clothes", 0.3)
            lapel = [(CX + s * (n + 4), d["sy"] - 4), (CX + s * (n + 30), d["sy"] + 4), (CX + s * (n + 12), d["sy"] + 90)]
            out += self.both([lapel], shade(col, -0.18 if jk.shape == "open" else -0.08), "clothes", shadow=False)
        return out

    def scarf_shapes(self, d: dict, part: Optional[Part]) -> list[Shape]:
        if not part or not part.on:
            return []
        v3 = self.scarf_v3(d, part)
        if v3 is not None:
            return v3
        col = part.color or "#d9a42e"
        sy, n = d["sy"], d["neck"] + 14
        out: list[Shape] = []
        if part.shape == "bow":
            out += self.both([P().M(CX, sy + 8).L(CX - 34, sy - 10).L(CX - 34, sy + 26).Z().poly(),
                              P().M(CX, sy + 8).L(CX + 34, sy - 10).L(CX + 34, sy + 26).Z().poly()], col, "clothes", 0.2)
            out += self.both([ellipse(CX, sy + 8, 9, 10, 16)], shade(col, -0.2), "clothes", shadow=False)
            return out
        if part.shape == "bandana":
            tri = [(CX - n - 16, sy - 6), (CX + n + 16, sy - 6), (CX, sy + 70)]
            u, o = self.painted([tri], col, "clothes", part, 0.25)
            return u + o
        band = rrect(CX - n - 12, sy - 22, CX + n + 12, sy + 18, 18)
        tail = P().M(CX + n * 0.2, sy + 4).Q(CX + n * 0.5, sy + 70, CX + n * 0.3, sy + 140).L(
            CX + n * 0.9, sy + 140).Q(CX + n * 1.0, sy + 70, CX + n * 0.9, sy + 4).Z().poly()
        u, o = self.painted([tail, band], col, "clothes", part, 0.25, pattern="stripes" if part.pattern == "stripes" else "solid")
        out += u + o
        for i in range(3):
            x = CX + n * (0.35 + 0.18 * i)
            out += self.line([(x, sy + 132), (x, sy + 152)], shade(col, -0.25), 3, "clothes")
        return out

    def backpack_back(self, d: dict, part: Optional[Part]) -> list[Shape]:
        if not part or not part.on:
            return []
        col = part.color or "#2f8f86"
        k = 0.8 if part.shape == "mini" else 1.0
        sw = d["sw"]
        if part.shape == "sport":  # выше и уже, верх виден над плечами
            body = rrect(CX - sw - 8, d["sy"] - 26, CX + sw + 8, d["sy"] + 250, 34)
            return self.both([body], col, "clothes", 0.35)
        body = rrect(CX - sw - 22 * k, d["sy"] + 30, CX + sw + 22 * k, d["sy"] + 30 + 250 * k, 40)
        out = self.both([body], col, "clothes", 0.35)
        if part.shape == "hiking":  # скатка сверху
            out += self.both([rrect(CX - sw - 34, d["sy"] - 40, CX + sw + 34, d["sy"] + 6, 22)], shade(col, -0.25),
                             "clothes", 0.3)
        return out

    def backpack_front(self, d: dict, part: Optional[Part]) -> list[Shape]:
        if not part or not part.on:
            return []
        col = shade(part.color or "#2f8f86", -0.15)
        out: list[Shape] = []
        for s in (-1, 1):
            x = CX + s * (d["sw"] - 30)
            out += self.line([(x, d["sy"] - 2), (x + s * 6, d["sy"] + 170)], col, 11, "clothes")
        return out

    def hat_extra(self, shape: str, color: Optional[str]) -> list[Shape]:
        """Головные уборы без аналога в v1 (корона, бант и каталог WardrobeMixin.hat_v3)."""
        v3 = self.hat_v3(shape, color)
        if v3 is not None:
            return v3
        rx, ry = self.head_rx, self.head_ry
        pad = self.hair_pad()
        if shape == "crown":
            y0 = -ry - pad + 6
            pts = [(-rx * 0.55, y0 + 10)]
            for i in range(5):
                x = -rx * 0.55 + rx * 1.1 * (i + 0.5) / 5
                pts += [(x, y0 - 34), (-rx * 0.55 + rx * 1.1 * (i + 1) / 5, y0 - 8)]
            pts[-1] = (rx * 0.55, y0 + 10)
            out = self.both([pts], color or "#f2c94c", "accessories", 0.2)
            out += self.both([ellipse(0, y0 - 6, 6, 6, 12)], "#e74c3c", "accessories", shadow=False)
            return out
        if shape == "bow":
            cx, cy = rx * 0.55, -ry * 0.82
            c = color or "#ff6b81"
            out = self.both([[(cx, cy), (cx - 30, cy - 22), (cx - 34, cy + 16)], [(cx, cy), (cx + 30, cy - 22),
                             (cx + 34, cy + 16)]], c, "accessories", 0.2)
            return out + self.both([ellipse(cx, cy, 8, 9, 14)], shade(c, -0.2), "accessories", shadow=False)
        return []

    # ---------- сборка ----------
    def build(self, pose: Pose) -> list:
        ch = self.ch
        emo = pose.emotion or self.emotion
        d = self.body_dims()
        hl = ch.head
        hcy = self.head_cy
        neck_y = hcy + self.head_ry * 0.75
        leg_len = d["ankle"] - d["waist"]
        drop = leg_len * (1 - self.legs_k) + pose.crouch * leg_len * 0.42
        d_legs = dict(d, waist=d["waist"] + drop)
        m_all = translate(0, -pose.lift)
        m_head = mat_mul(m_all, mat_mul(translate(CX + hl.dx, hcy + hl.dy + pose.head_dy + pose.body_dy + drop),
                                        mat_mul(rotate(pose.head_rot, 0, neck_y - hcy), scale(hl.scale * self.head_k))))
        m_hair = mat_mul(m_head, translate(ch.hair.dx, ch.hair.dy))
        m_body = mat_mul(m_all, translate(ch.body.dx, ch.body.dy))
        m_upper = mat_mul(m_body, translate(0, pose.body_dy + drop))

        nodes: list = []
        hp = self.hair_part
        # 1. волосы сзади
        back = self.hair_back_polys()
        if back:
            bc = shade(self.hair_c, -0.12)
            u, o = self.painted(back, bc, "hair", hp if hp and hp.grad else None, 0.2,
                                c2=hp.color2 if hp else None)
            nodes.append(Group(u + o + self.back_extras(back), m_hair))
        # 2. рюкзак за спиной, ноги, обувь, шея, торс
        bag = ch.parts.get("backpack")
        if bag and bag.on:
            nodes.append(Group(tag(self.backpack_back(d, bag), "backpack"), m_upper))
        v = ch.clothes.variant
        u1, o1 = self.lower_body(d_legs)
        if v not in DRESSES:
            tag([s for s in u1 + o1 if s.layer == "clothes"], "bottom")
        uf, of = self.surface(self.feet_skin(d), self.skin, "shoes", 0.2)
        u2, o2 = self.surface(self.shoes_v2(d), ch.body.color, "shoes", 0.3)
        body_nodes: list = u1 + uf + u2 + o1 + of + o2 + self.shoes_extras(d)
        v = ch.clothes.variant
        un, on = self.surface(self.neck_polys(d), self.skin, "body", 0.15, shadow=False)
        upper_nodes = un + on
        chin_shadow = clip_convex(ellipse(CX, hcy + self.head_ry * 0.85, self.head_rx * 0.5, 30, 30),
                                  self.neck_polys(d)[0])
        if chin_shadow:
            upper_nodes.append(Shape([chin_shadow], shade(self.skin, -0.2), None, 0, 1, True, "body"))
        torso = self.torso_poly(d)
        tp = self.top_p
        ut, ot = self.painted([torso], ch.clothes.color, "clothes", tp, 0.26)
        upper_nodes += ut + ot
        if v in DRESSES:
            sk = self.skirt_poly(d)
            us, os_ = self.painted([sk], ch.clothes.color, "clothes", tp, 0.3)
            upper_nodes += us + os_ + self.skirt_extras(sk)
        upper_nodes += self.clothes_details(d)
        upper_nodes += tag(self.jacket_shapes(d, torso), "jacket")
        upper_nodes += tag(self.backpack_front(d, bag), "backpack")
        upper_nodes += tag(self.scarf_shapes(d, ch.parts.get("scarf")), "scarf")
        upper_nodes += self.neck_v3(d) + self.bag_v3(d)
        nodes.append(Group(body_nodes, m_body))
        nodes.append(Group(upper_nodes, m_upper))
        # 3. руки
        nodes.append(Group([self.arm_group(d, -1, pose.arm_l), self.arm_group(d, 1, pose.arm_r)], m_upper))
        locks = self.hair_locks_front()
        if locks:
            ul, ol = self.painted(locks, self.hair_c, "hair", None, 0.2)
            nodes.append(Group(ul + ol, m_hair))
        # 4. голова
        head: list = []
        ue, oe = self.surface(self.ears(), self.skin, "head", 0.3)
        uh, oh = self.surface([self.head_poly()], self.skin, "head", 0.22)
        head += ue + uh + oe + oh
        head += self.forehead_shadow()
        head += self.nose_shapes()
        head += self.skin_extras()
        beard = self.beard_shapes()
        m = ch.mouth
        mouth_y = self.head_ry * self.mouth_y
        stubble = [b for b in beard if b.alpha < 0.999]
        head += stubble + [b for b in beard if b.alpha >= 0.999 and not self._is_mustache(b, mouth_y)]
        head.append(Group(self.mouth_emo(pose.mouth, emo), translate(m.dx, mouth_y + m.dy * 0.6)))
        head += [b for b in beard if b.alpha >= 0.999 and self._is_mustache(b, mouth_y)]
        eyes = self.eye_positions()
        e = ch.eyes
        eo = max(0.0, min(1.0, pose.eye_open))
        for (ex, ey), side in zip(eyes, (-1, 1)):
            oo = eo
            if emo == "wink" and side > 0:
                oo = 0.0
            elif emo == "angry":
                oo = min(eo, 0.75)
            eye = self.eye(ex, ey, side, oo)
            if emo == "surprised":
                eye = [Group(eye, scale(1.12, 1.12, ex, ey))]
            head += eye
            head.append(self.brow_group(ex, ey + self.head_ry * self.brow_y * (1 + (e.scale - 1) * 0.6) - 6, side, emo))
        nodes.append(Group(head, m_head))
        front = self.hair_front_polys()
        hair_nodes: list = []
        if front:
            u, o2_ = self.painted(front, self.hair_c, "hair", hp if hp and hp.grad else None, 0.18,
                                  c2=hp.color2 if hp else None)
            hair_nodes += u + o2_ + self.hair_extras(front) + self.hair_shine(front)
        hair_nodes += self.ponytail_tie() + self.hair_ties_v3()
        if hair_nodes:
            nodes.append(Group(hair_nodes, m_hair))
        acc: list = []
        order = {"earrings": 0, "glasses_round": 1, "glasses_square": 1, "headphones": 2, "beanie": 3, "cap": 3}
        for a in sorted(ch.accessories, key=lambda a: order.get(a.id, 9)):
            acc += self.accessory(a.id, a.color, eyes)
        gl = ch.parts.get("glasses")
        if gl and gl.on and gl.shape not in LEGACY_GLASSES:
            acc += self.glasses_any(gl.shape, gl.color or "#2a2b2f", eyes)
        er = ch.parts.get("earrings")
        if er and er.on and er.shape != "stud":
            acc += self.earrings_v3(er.shape, er.color or "#d9b45a")
        hph = ch.parts.get("headphones")
        if hph and hph.on and hph.shape != "over":
            acc += self.headphones_any(hph.shape, hph.color or "#2a2b2f", eyes)
        hat = ch.parts.get("hat")
        if hat and hat.on and hat.shape not in ("beanie", "cap"):
            acc += tag(self.hat_extra(hat.shape, hat.color), "accessories")
        if acc:
            nodes.append(Group(acc, m_head))
        return nodes

    def back_extras(self, polys: list[Poly]) -> list[Shape]:
        return []

    def _is_mustache(self, sh: Shape, mouth_y: float) -> bool:
        """Усы рисуются поверх рта (рот под ними двигается при речи), борода — под ним."""
        if not sh.polys or not sh.polys[0]:
            return False
        ys = [y for p in sh.polys for _, y in p]
        return max(ys) < mouth_y + 4 and min(ys) > mouth_y - 24

    def forehead_shadow(self) -> list[Shape]:
        v = self.fringe_v
        if v in NO_FOREHEAD_SHADOW:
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

    def eye_base(self, ex, ey, side, o):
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
            if getattr(self, "volume", False):
                out.append(Shape([ellipse(ex + 3 * k, ey + 4 * k, 1.5 * k, 1.5 * k, 8)], "#ffffff", None, 0, 0.8, True,
                                 "eyes"))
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

    def eye_r(self):
        return 26.0

    def hair_shine(self, front):
        return []  # у аниме свой блик (hair_extras)

    def eye_base(self, ex, ey, side, o):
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
        if self.fringe_v in ("none", "buzz", "curly", "mohawk"):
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
    mouth_lw = 5.0

    def eye_r(self):
        return 18.0

    def hair_shine(self, front):
        return []  # у комикса свои блики (hair_extras)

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

    def eye_base(self, ex, ey, side, o):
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
        if v == 0 and m.variant in MOUTH_V3:
            return self.mouth_v3(m.variant, w, m.color)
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
        if self.fringe_v in ("none", "curly", "mohawk"):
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

    def eye_r(self):
        return 17.0

    def pale(self, color):
        return mix(color, PAPER, 0.42)

    def tone(self, color):
        return self.pale(color)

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

    def eye_base(self, ex, ey, side, o):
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
        if self.fringe_v in ("none", "buzz", "curly", "mohawk"):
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
        if self.back_v in ("long", "wavy"):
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
