"""Расширенный каталог человека: причёски, борода и усы, черты лица, одежда, обувь, головные уборы,
очки, украшения, сумки — и «Объём» (мягкие градиентные тени, блики, тень на земле).

Миксин к parts.Style: вся графика — собственная, из кривых, рисуется теми же поверхностями стиля
(surface/both/line), поэтому одинаково работает в четырёх стилях, в SVG-превью и в кадрах видео.
Координаты: голова — от центра головы (rx≈90, ry≈104), тело — холст 512×1024 (CX — середина).
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Optional

from .geom import P, Group, Poly, Shape, arc, bbox, capsule, clip_convex, ellipse, mat_mul, mix, rotate, rrect, scale, shade
from .paint import insert_after_fill

CX = 256.0
INK = "#141416"

DRESSES = ("dress", "sundress")
LONG_SLEEVES = ("hoodie", "shirt", "sweater", "longsleeve", "turtleneck", "formal", "blouse")
SLEEVELESS = ("tank", "jersey", "sundress")
# причёска → чёлка и волосы сзади «по причёске»
FRINGE_OF = {"pixie": "pixie", "undercut": "undercut", "sidepart": "sidepart", "spiky": "spiky", "mohawk": "mohawk",
             "afro": "curly", "wavy": "long", "braids": "long", "bun": "ponytail", "twinbuns": "short",
             "pigtails": "bob"}
BACK_OF = {"bob": "bob", "long": "long", "curly": "curly", "wavy": "wavy", "afro": "afro", "braids": "braids"}
NO_FOREHEAD_SHADOW = ("none", "buzz", "curly", "mohawk", "undercut")
NO_SHINE = ("none", "buzz", "curly", "mohawk")
# глаза: форма → (базовая форма стиля, масштаб, наклон °, сжатие по высоте)
EYE_BASE = {"big": ("round", 1.25, 0.0, 1.0), "narrow": ("almond", 1.0, 0.0, 0.62), "cat": ("almond", 1.0, -14.0, 1.0),
            "droopy": ("almond", 1.0, 12.0, 1.0), "lashes": ("round", 1.05, 0.0, 1.0)}
MOUTH_V3 = ("smirk", "open", "teeth", "tongue", "pout", "flat", "frown")
_SURFACE = "surface"
LEGACY_GLASSES = {"round": "glasses_round", "square": "glasses_square"}


class WardrobeMixin:
    """Методы, которыми Style рисует новые части. self — экземпляр Style."""

    if TYPE_CHECKING:  # остальное (ch, head_rx, surface, line, both…) — у parts.Style
        def __getattr__(self, name: str) -> Any: ...

    # ================= объём =================
    def _install_volume(self) -> None:
        if not getattr(self.ch, "volume", False):
            self.volume = False
            return
        self.volume = True
        base: Any = getattr(self, _SURFACE)

        def surface(polys, color, layer, depth=0.25, shadow=True):
            u, o = base(polys, color, layer, depth, shadow)
            if not shadow:
                return u, o
            extra = self.volume_shapes(polys, color, layer, depth)
            return (u, insert_after_fill(o, len(polys), extra)) if extra else (u, o)

        setattr(self, _SURFACE, surface)  # обёртка на экземпляре: подклассы стиля остаются как есть

    def volume_shapes(self, polys: list[Poly], color: str, layer: str, depth: float) -> list[Shape]:
        """Мягкий переход: ступени света слева сверху и полутень перед тенью стиля."""
        from .parts import shadow_clip
        c = self.tone(color)
        out: list[Shape] = []
        for p in polys:
            if len(p) < 3:
                continue
            x0, y0, x1, y1 = bbox([p])
            if x1 - x0 < 14 or y1 - y0 < 14:
                continue
            for frac, k in ((0.5, 0.035), (0.36, 0.07), (0.22, 0.11)):
                hl = shadow_clip(p, frac, -1.0, -0.7)
                if len(hl) > 2:
                    out.append(Shape([hl], mix(c, "#ffffff", k), None, 0, 1, True, layer))
            mid = shadow_clip(p, min(0.62, depth * 1.9))
            if len(mid) > 2:
                out.append(Shape([mid], shade(c, -0.06), None, 0, 1, True, layer))
        return out

    def hair_shine(self, front: list[Poly]) -> list[Shape]:
        """Блик на волосах (стили без своего блика)."""
        if not getattr(self, "volume", False) or self.fringe_v in NO_SHINE or not front:
            return []
        rx, ry = self.head_rx, self.head_ry
        pad = self.hair_pad()
        hl = mix(self.tone(self.hair_c), "#ffffff", 0.32)
        out = []
        for a0, a1 in ((214, 242), (252, 296)):
            outer = arc(0, -ry * 0.04, (rx + pad) * 0.82, (ry + pad) * 0.78, a0, a1, 10)
            inner = arc(0, -ry * 0.04, (rx + pad) * 0.82 - 9, (ry + pad) * 0.78 - 8, a1 - 3, a0 + 3, 10)
            out.append(Shape([outer + inner], hl, None, 0, 0.6, True, "hair"))
        return out

    # ================= причёски =================
    def fringe_edge_v3(self, variant: str) -> Optional[Poly]:
        rx, ry = self.head_rx, self.head_ry
        p = P()
        if variant == "pixie":
            p.M(rx * 0.98, ry * 0.05).Q(rx * 0.9, -ry * 0.45, rx * 0.45, -ry * 0.56)
            p.Q(-rx * 0.1, -ry * 0.5, -rx * 0.55, -ry * 0.14).Q(-rx * 0.85, ry * 0.0, -rx * 0.97, ry * 0.12)
        elif variant == "sidepart":
            p.M(rx * 0.98, ry * 0.15).Q(rx * 0.95, -ry * 0.3, rx * 0.6, -ry * 0.45)
            p.Q(0, -ry * 0.62, -rx * 0.4, -ry * 0.7).Q(-rx * 0.8, -ry * 0.6, -rx * 0.97, ry * 0.0)
        elif variant == "spiky":
            return self.fringe_edge("short")
        else:
            return None
        return p.done()[0]

    def hair_front_v3(self, v: str) -> Optional[list[Poly]]:
        rx, ry = self.head_rx, self.head_ry
        if v == "mohawk":
            w, top = rx * 0.26, -ry * 1.02
            pts = [(-w, -ry * 0.62), (-w, top)]
            for i in range(5):
                x = -w + 2 * w * (i + 0.5) / 5
                pts += [(x - w * 0.15, top - 52 + abs(i - 2) * 9), (-w + 2 * w * (i + 1) / 5, top - 8)]
            pts += [(w, top), (w, -ry * 0.62)]
            return [pts]
        if v == "undercut":
            quiff = P().M(-rx * 0.72, -ry * 0.62).Q(-rx * 0.62, -ry * 1.36, rx * 0.1, -ry * 1.3)
            quiff.Q(rx * 0.92, -ry * 1.22, rx * 0.78, -ry * 0.55).Q(0, -ry * 0.78, -rx * 0.72, -ry * 0.62)
            return self.front_dome("buzz") + [quiff.poly()]
        if v == "spiky":
            out = self.front_dome("spiky")
            pad = self.hair_pad()
            for i in range(7):
                a = math.radians(196 + i * 24.7)
                rr = (rx + pad, ry + pad)
                b0, b1 = a - math.radians(9), a + math.radians(9)
                p0 = (rr[0] * math.cos(b0), -ry * 0.04 + rr[1] * math.sin(b0))
                p1 = (rr[0] * math.cos(b1), -ry * 0.04 + rr[1] * math.sin(b1))
                tip = ((rr[0] + 30) * math.cos(a), -ry * 0.04 + (rr[1] + 34) * math.sin(a))
                inner = (rr[0] * 0.8 * math.cos(a), -ry * 0.04 + rr[1] * 0.8 * math.sin(a))
                out.append([p0, tip, p1, inner])
            return out
        return None

    def hair_back_v3(self, v: str) -> Optional[list[Poly]]:
        rx, ry = self.head_rx, self.head_ry
        pad = self.hair_pad()
        k = self.ch.hair.scale
        if v == "wavy":
            w = rx + pad + 10 * k
            b = ry * 2.45
            top = arc(0, -ry * 0.04, w, ry + pad + 6, 180, 360, 36)
            right = [(w + 14 * k + 12 * math.sin(t / 10 * 3 * math.pi), -ry * 0.04 + (b + ry * 0.04) * t / 10)
                     for t in range(1, 11)]
            bottom = [(right[-1][0] - (i / 6) * 2 * right[-1][0], b + (10 if i % 2 else 0)) for i in range(1, 6)]
            left = [(-x, y) for x, y in right[::-1]]
            return [top + right + bottom + left]
        if v == "afro":
            R = rx * 1.42 * k
            out = [ellipse(0, -ry * 0.22, R, R * 0.86, 48)]
            for i in range(13):
                a = math.radians(150 + i * 20)
                out.append(ellipse(R * 0.82 * math.cos(a), -ry * 0.22 + R * 0.74 * math.sin(a), R * 0.36, R * 0.34, 24))
            return out
        if v == "braids":
            w = rx + pad + 4
            return [arc(0, -ry * 0.04, w, ry + pad + 4, 180, 360, 30) + [(w, ry * 0.3), (-w, ry * 0.3)]]
        return None

    def hair_side_polys(self) -> list[Poly]:
        """Два хвостика и два пучка (сзади головы, по бокам)."""
        rx, ry = self.head_rx, self.head_ry
        v = self.ch.hair.variant
        out: list[Poly] = []
        if v == "pigtails":
            for s in (-1, 1):
                p = P().M(s * rx * 0.86, -ry * 0.4).C(s * rx * 1.62, -ry * 0.52, s * rx * 1.72, ry * 0.42,
                                                     s * rx * 1.44, ry * 1.12)
                p.Q(s * rx * 1.3, ry * 0.5, s * rx * 0.94, -ry * 0.06).Z()
                out.append(p.poly())
        elif v == "twinbuns":
            for s in (-1, 1):
                out.append(ellipse(s * rx * 0.74, -ry * 0.9, rx * 0.33, rx * 0.31, 28))
        return out

    def hair_locks_front(self) -> list[Poly]:
        """Косички спереди, поверх плеч."""
        if self.back_v != "braids":
            return []
        rx, ry = self.head_rx, self.head_ry
        out: list[Poly] = []
        for s in (-1, 1):
            for i in range(9):
                r = 18 - i * 0.8
                out.append(ellipse(s * (rx * 0.92 + (5 if i % 2 else -5)), ry * 0.48 + i * 22, r, r * 1.2, 18))
        return out

    def hair_ties_v3(self) -> list[Shape]:
        rx, ry = self.head_rx, self.head_ry
        v = self.ch.hair.variant
        tie = shade(self.hair_c, -0.4)
        at: list[tuple[float, float, float, float]] = []
        if v == "pigtails":
            at = [(s * rx * 0.96, -ry * 0.26, 11, 13) for s in (-1, 1)]
        elif v == "twinbuns":
            at = [(s * rx * 0.62, -ry * 0.68, 16, 7) for s in (-1, 1)]
        elif self.back_v == "braids":
            at = [(s * rx * 0.92, ry * 0.48 + 8 * 22 + 16, 10, 8) for s in (-1, 1)]
        if not at:
            return []
        return self.both([ellipse(x, y, a, b, 18) for x, y, a, b in at], tie, "hair", shadow=False)

    # ================= борода и усы =================
    def beard_shapes(self) -> list[Shape]:
        bp = self.ch.parts.get("beard")
        if not bp or not bp.on:
            return []
        rx, ry = self.head_rx, self.head_ry
        col = bp.color or shade(self.hair_c, -0.05)
        my = ry * self.mouth_y
        w = max(30.0, self.mouth_w * self.ch.mouth.scale)
        head = self.head_poly()
        big = [(x * 1.05, y * 1.12 if y > 0 else y) for x, y in head]
        v = bp.shape
        out: list[Shape] = []

        def region(top: float, poly: Poly = big) -> Poly:
            """Низ лица под линией бороды: от висков (выше) к усам (ниже), без прямого среза."""
            def edge(x: float) -> float:
                return top - (top - ry * 0.02) * min(1.0, abs(x) / (rx * 0.95)) ** 1.6

            n = len(poly)
            inside = [y > edge(x) for x, y in poly]
            if not any(inside):
                return []
            start = next(i for i in range(n) if inside[i] and not inside[i - 1])
            arc_pts: Poly = []
            i = start
            while inside[i % n] and len(arc_pts) < n:
                arc_pts.append(poly[i % n])
                i += 1
            xa, xb = arc_pts[-1][0], arc_pts[0][0]
            curve = [(xa + (xb - xa) * t / 16, edge(xa + (xb - xa) * t / 16)) for t in range(1, 16)]
            return arc_pts + curve

        def mustache(curl: bool = False) -> list[Shape]:
            res = []
            for s in (-1, 1):
                p = P().M(0, my - 9).Q(s * w * 0.35, my - 15, s * w * 0.62, my - 6)
                if curl:
                    p.Q(s * w * 0.9, my - 3, s * w * 1.0, my - 16).Q(s * w * 0.86, my - 2, s * w * 0.5, my - 1)
                else:
                    p.Q(s * w * 0.66, my - 1, s * w * 0.45, my - 2)
                p.Q(s * w * 0.2, my - 4, 0, my - 4).Z()
                res += self.both([p.poly()], col, "beard", shadow=False)
            return res

        if v == "stubble":
            r = region(ry * 0.28)
            if len(r) > 2:
                out.append(Shape([r], col, None, 0, 0.28, True, "beard"))
        elif v in ("short", "full"):
            r = region(ry * (0.36 if v == "short" else 0.22), big if v == "full" else head)
            if len(r) > 2:
                out += self.both([r], col, "beard", 0.25)
            out += mustache()
        elif v == "goatee":
            out += self.both([ellipse(0, ry * 0.84, rx * 0.24, ry * 0.2, 24)], col, "beard", 0.2)
            out += mustache()
        elif v == "chinstrap":
            pts = [(x, y) for x, y in big if y > ry * 0.2]
            out += self.line(pts, col, 11, "beard")
        elif v == "mustache":
            out += mustache()
        elif v == "handlebar":
            out += mustache(curl=True)
        return out

    # ================= глаза, рот, брови, нос =================
    def eye(self, ex: float, ey: float, side: int, o: float) -> list:
        e = self.ch.eyes
        v = e.variant
        if v == "dot":
            return self.dot_eye(ex, ey, o)
        base, k, tilt, sy = EYE_BASE.get(v, (v, 1.0, 0.0, 1.0))
        old_v, old_k = e.variant, e.scale
        e.variant, e.scale = base, old_k * k
        try:
            out = self.eye_base(ex, ey, side, o)
            r = self.eye_r() * e.scale
        finally:
            e.variant, e.scale = old_v, old_k
        if tilt or sy != 1.0:
            out = [Group(out, mat_mul(rotate(side * tilt, ex, ey), scale(1.0, sy, ex, ey)))]
        if v == "lashes" and o >= 0.2:
            lash = INK if self.id == "comic" else "#2a1d22"
            for a in (-62.0, -38.0, -14.0):
                t = math.radians(a)
                x0, y0 = ex + side * r * math.cos(t), ey + r * 0.9 * math.sin(t) * o
                out += self.line([(x0, y0), (x0 + side * 7 * math.cos(t), y0 + 7 * math.sin(t))], lash, 2.6, "eyes")
        return out

    def eye_r(self) -> float:
        """Примерный радиус глаза стиля (для ресниц)."""
        return 12.0

    def dot_eye(self, ex: float, ey: float, o: float) -> list[Shape]:
        k = self.ch.eyes.scale
        dark = INK if self.id == "comic" else mix("#25232b", self.ch.eyes.color, 0.3)
        if o < 0.2:
            return self.line([(ex - 7 * k, ey + 1), (ex + 7 * k, ey + 1)], dark, 3.5, "eyes")
        out = [Shape([ellipse(ex, ey, 5.5 * k, 6.5 * k * o, 18)], dark, None, 0, 1, True, "eyes")]
        out.append(Shape([ellipse(ex - 1.8 * k, ey - 2.2 * k, 1.6 * k, 1.6 * k, 8)], "#ffffff", None, 0, 1, True, "eyes"))
        return out

    def mouth_v3(self, variant: str, w: float, lips: str) -> list:
        lc = INK if self.id == "comic" else shade(lips, -0.35)
        lw = self.mouth_lw
        interior = mix(lips, "#2a0d14", 0.72)
        if variant == "smirk":
            return self.line(P().M(-w * 0.42, 2).Q(w * 0.05, 5, w * 0.46, -7).done()[0], lc, lw, "mouth") + \
                self.line([(w * 0.46, -7), (w * 0.52, -2)], lc, lw * 0.7, "mouth")
        if variant == "flat":
            return self.line([(-w * 0.4, 1), (w * 0.4, 1)], lc, lw, "mouth")
        if variant == "frown":
            return self.line(P().M(-w * 0.42, 5).Q(0, -w * 0.18, w * 0.42, 5).done()[0], lc, lw, "mouth")
        if variant == "pout":
            return [Shape([ellipse(0, 2, w * 0.2, w * 0.16, 20)], lips, None, 0, 1, True, "mouth"),
                    Shape([ellipse(-w * 0.05, -0.5, w * 0.07, w * 0.04, 10)], mix(lips, "#ffffff", 0.45), None, 0, 1,
                          True, "mouth")]
        if variant == "tongue":
            out = self.line(P().M(-w / 2, -2).Q(0, w * 0.34, w / 2, -2).done()[0], lc, lw, "mouth")
            tg = P().M(-w * 0.16, w * 0.12).Q(-w * 0.18, w * 0.5, 0, w * 0.5).Q(w * 0.18, w * 0.5, w * 0.16, w * 0.12)
            return [Shape([tg.Z().poly()], mix(lips, "#ff8a8a", 0.35), None, 0, 1, True, "mouth")] + out
        poly, h = self.mouth_geom(2 if variant == "open" else 3, w * (0.92 if variant == "open" else 1.05))
        if variant == "teeth":
            poly = [(x, y * 0.62) for x, y in poly]
            h *= 0.62
            out = [Shape([poly], interior, None, 0, 1, True, "mouth")]
            teeth = clip_convex(rrect(-w, -h, w, h * 0.86, 0), poly)
            if teeth:
                out.append(Shape([teeth], "#fbfaf7", None, 0, 1, True, "mouth"))
            for i in (-2, -1, 0, 1, 2):
                out += self.line([(i * w * 0.16, h * 0.05), (i * w * 0.16, h * 0.78)], shade("#fbfaf7", -0.25), 1.2,
                                 "mouth")
            return out
        return self.mouth_fill(poly, h, w, interior, lips, 2)

    def brow_v3(self, v: str, ex: float, ey: float, side: int, w: float) -> Optional[list[Shape]]:
        c = self.brow_c
        if v == "none":
            return []
        if v == "angled":
            return self.line([(ex - side * w * 0.55, ey + 3), (ex + side * w * 0.15, ey - 8),
                              (ex + side * w * 0.6, ey + 2)], c, 5.5, "eyes")
        if v == "bushy":
            p = P().M(ex - side * w * 0.62, ey + 6).Q(ex, ey - 12, ex + side * w * 0.62, ey + 1)
            p.L(ex + side * w * 0.56, ey + 9).Q(ex, ey + 1, ex - side * w * 0.58, ey + 12).Z()
            return self.both([p.poly()], c, "eyes", shadow=False)
        if v == "rounded":
            return self.line(P().M(ex - side * w * 0.5, ey + 5).Q(ex, ey - 13, ex + side * w * 0.5, ey + 5).done()[0], c,
                             5, "eyes")
        if v == "short":
            return self.line([(ex - side * w * 0.25, ey), (ex + side * w * 0.2, ey - 1)], c, 6.5, "eyes")
        if v == "worried":
            return self.line(P().M(ex - side * w * 0.5, ey - 6).Q(ex, ey - 4, ex + side * w * 0.52, ey + 4).done()[0],
                             c, 5, "eyes")
        return None

    def nose_v3(self, v: str) -> Optional[list[Shape]]:
        ry = self.head_ry
        c = shade(self.skin, -0.3)
        if v == "round":
            return self.both([ellipse(0, ry * 0.3, 11, 9, 20)], shade(self.skin, -0.08), "head", shadow=False) + \
                [Shape([ellipse(-5, ry * 0.36, 2.2, 1.6, 8), ellipse(5, ry * 0.36, 2.2, 1.6, 8)], c, None, 0, 1, True,
                       "head")]
        if v == "long":
            return self.line(P().M(2, ry * 0.0).L(-6, ry * 0.38).L(5, ry * 0.41).done()[0], c, 3, "head")
        if v == "small":
            return self.both([ellipse(0, ry * 0.32, 4.5, 3.4, 12)], shade(self.skin, -0.16), "head", shadow=False)
        if v == "hooked":
            return self.line(P().M(0, ry * 0.04).Q(12, ry * 0.18, -2, ry * 0.37).L(6, ry * 0.39).done()[0], c, 3, "head")
        if v == "snub":
            return self.line(P().M(-7, ry * 0.34).Q(0, ry * 0.22, 7, ry * 0.34).done()[0], c, 3, "head") + \
                [Shape([ellipse(-4, ry * 0.36, 2, 1.5, 8), ellipse(4, ry * 0.36, 2, 1.5, 8)], c, None, 0, 1, True, "head")]
        if v == "dots":
            return [Shape([ellipse(-5, ry * 0.34, 2.4, 1.8, 8), ellipse(5, ry * 0.34, 2.4, 1.8, 8)], c, None, 0, 1,
                          True, "head")]
        return None

    # ================= одежда: верх =================
    def top_details_v3(self, d: dict, v: str) -> list[Shape]:
        c = self.ch.clothes
        top = c.color
        sy, n, ww, waist, sw = d["sy"], d["neck"], d["ww"], d["waist"], d["sw"]
        out: list[Shape] = []
        torso = self.torso_poly(d)

        def neckline(depth: float = 46, wide: float = 12) -> list[Shape]:
            nl = P().M(CX - n - wide, sy - 1).Q(CX, sy + depth, CX + n + wide, sy - 1).Z().poly()
            rim = P().M(CX - n - wide - 1, sy).Q(CX, sy + depth + 2, CX + n + wide + 1, sy).done()[0]
            return self.both([nl], self.skin, "body", shadow=False) + self.line(rim, shade(top, -0.3), 5, "clothes")

        def shoulders_bare() -> list[Shape]:
            res: list[Shape] = []
            for s in (-1, 1):
                pc = clip_convex(ellipse(CX + s * (sw + 2), sy + 18, 30, 44, 24), torso)
                if len(pc) > 2:
                    res += self.both([pc], self.skin, "body", shadow=False)
            return res

        if v in ("longsleeve", "crop"):
            out += neckline()
        if v == "crop":
            band = clip_convex(rrect(CX - ww - 30, waist - 62, CX + ww + 30, waist + 20, 0), torso)
            if len(band) > 2:
                out += self.both([band], self.skin, "body", shadow=False)
                out.append(Shape([ellipse(CX, waist - 22, 2.5, 3.5, 10)], shade(self.skin, -0.3), None, 0, 1, True,
                                 "body"))
            out += self.line([(CX - ww - 6, waist - 64), (CX + ww + 6, waist - 64)], shade(top, -0.25), 4, "clothes")
        elif v in ("tank", "jersey"):
            out += shoulders_bare()
            out += neckline(64 if v == "tank" else 50, 22 if v == "tank" else 14)
            if v == "jersey":
                c2 = c.color2 or shade(top, 0.4)
                for s in (-1, 1):
                    stripe = clip_convex(rrect(CX + s * (ww + 4) - 9, sy + 40, CX + s * (ww + 4) + 9, waist + 10, 0),
                                         torso)
                    if len(stripe) > 2:
                        out += self.both([stripe], c2, "clothes", shadow=False)
                out += self.both([ellipse(CX, sy + 140, 30, 30, 28)], c2, "clothes", shadow=False)
                out += self.line([(CX - 6, sy + 126), (CX + 4, sy + 120), (CX + 4, sy + 160)], top, 6, "clothes")
        elif v == "polo":
            out += self.both([[(CX - n - 4, sy - 2), (CX + n + 4, sy - 2), (CX, sy + 30)]], self.skin, "body", shadow=False)
            for s in (-1, 1):
                flap = [(CX + s * (n + 10), sy - 8), (CX + s * 2, sy + 30), (CX + s * (n + 30), sy + 26)]
                out += self.both([flap], shade(top, 0.12), "clothes", shadow=False)
            out += self.line([(CX, sy + 30), (CX, sy + 78)], shade(top, -0.3), 2.5, "clothes")
            for i in range(2):
                out += self.both([ellipse(CX + 6, sy + 46 + i * 22, 3, 3, 10)], shade(top, -0.35), "clothes", shadow=False)
        elif v == "turtleneck":
            roll = rrect(CX - n - 10, sy - 56, CX + n + 10, sy + 12, 12)
            out += self.both([roll], shade(top, -0.08), "clothes", shadow=False)
            for i in range(-3, 4):
                x = CX + i * (n + 4) / 3.4
                out += self.line([(x, sy - 50), (x, sy + 6)], shade(top, -0.26), 2, "clothes")
        elif v == "formal":
            out += self.clothes_details_as(d, "shirt")
            tie = c.color2 or "#b8343c"
            out += self.both([[(CX - 8, sy + 6), (CX + 8, sy + 6), (CX + 6, sy + 22), (CX - 6, sy + 22)]], tie, "clothes",
                             shadow=False)
            blade = [(CX - 6, sy + 22), (CX + 6, sy + 22), (CX + 12, sy + 150), (CX, sy + 166), (CX - 12, sy + 150)]
            out += self.both([blade], tie, "clothes", 0.3)
        elif v == "blouse":
            out += neckline(36, 8)
            for s in (-1, 1):
                out += self.both([ellipse(CX + s * (n + 4), sy + 10, n * 0.9, 16, 24)], "#f7f5f0", "clothes", shadow=False)
            bow = c.color2 or shade(top, -0.3)
            out += self.both([[(CX, sy + 30), (CX - 16, sy + 20), (CX - 16, sy + 40)],
                              [(CX, sy + 30), (CX + 16, sy + 20), (CX + 16, sy + 40)]], bow, "clothes", shadow=False)
        elif v == "overalls":
            out += neckline()
            denim = c.color2 or "#3a5a8c"
            bib = clip_convex(rrect(CX - 52, sy + 96, CX + 52, waist + 14, 6), torso)
            if len(bib) > 2:
                out += self.both([bib], denim, "clothes", 0.25)
            for s in (-1, 1):
                out += self.line([(CX + s * 46, sy + 100), (CX + s * (sw - 22), sy - 2)], denim, 12, "clothes")
                out += self.both([ellipse(CX + s * 40, sy + 108, 5, 5, 12)], "#d9b45a", "clothes", shadow=False)
            out += self.line([(CX - 26, sy + 130), (CX + 26, sy + 130), (CX + 26, sy + 170), (CX - 26, sy + 170)],
                             shade(denim, -0.3), 2.5, "clothes", closed=True)
        elif v == "sundress":
            out += shoulders_bare()
            out += self.both([[(CX - n - 30, sy + 10), (CX + n + 30, sy + 10), (CX + n + 24, sy + 52),
                               (CX - n - 24, sy + 52)]], self.skin, "body", shadow=False)
            for s in (-1, 1):
                out += self.line([(CX + s * (n + 26), sy + 14), (CX + s * (sw - 12), sy - 4)], top, 8, "clothes")
            belt = rrect(CX - ww - 2, waist - 12, CX + ww + 2, waist + 6, 6)
            out += self.both([belt], c.color2 or shade(top, -0.3), "clothes", shadow=False)
        return out

    def clothes_details_as(self, d: dict, variant: str) -> list[Shape]:
        c = self.ch.clothes
        old = c.variant
        c.variant = variant
        try:
            return self.clothes_details(d)
        finally:
            c.variant = old

    # ================= одежда: низ и обувь =================
    def lower_v3(self, d: dict, bottom: str) -> Optional[tuple[list[Shape], list[Shape]]]:
        bv = self.bottom_v
        ww, w, ank, hw = d["ww"], d["waist"], d["ankle"], d["hw"]
        if bv in ("jeans", "joggers", "cargo"):
            u, o = self.painted(self.legs_polys(d), bottom, "clothes", None, 0.28)
            dark = shade(bottom, -0.25)
            for s in (-1, 1):
                x = CX + s * (hw * 0.5)
                if bv == "jeans":
                    o += self.line([(x, w + 40), (x + s * 3, ank - 4)], shade(bottom, 0.22), 2, "clothes")
                    o += self.line(P().M(CX + s * 10, w + 6).Q(CX + s * 40, w + 46, CX + s * (hw - 4), w + 30).done()[0],
                                   dark, 2.5, "clothes")
                    a, b = sorted((CX + s * 12, CX + s * (hw - 10)))
                    o += self.both([rrect(a, ank - 26, b, ank + 2, 4)], shade(bottom, 0.12), "clothes", shadow=False)
                elif bv == "joggers":
                    a, b = sorted((CX + s * 14, CX + s * (hw - 12)))
                    o += self.both([rrect(a, ank - 30, b, ank + 2, 8)], dark, "clothes", shadow=False)
                    o += self.line([(CX + s * 4, w + 10), (CX + s * 10, w + 110)], shade(bottom, 0.3), 3, "clothes")
                else:
                    a, b = sorted((CX + s * (hw - 2), CX + s * (hw - 42)))
                    o += self.both([rrect(a, w + 170, b, w + 250, 6)], shade(bottom, -0.1), "clothes", shadow=False)
                    o += self.line([(a, w + 186), (b, w + 186)], dark, 2.5, "clothes")
            return u, o
        if bv == "wide":
            polys = []
            for s in (-1, 1):
                a, b = sorted((CX + s * 4, CX + s * (hw + 4)))
                polys.append([(a, w - 6), (b, w - 6), (b + (26 if s > 0 else 8), ank + 14),
                              (a - (8 if s > 0 else 26), ank + 14)])
            return self.painted(polys, bottom, "clothes", None, 0.28)
        if bv == "leggings":
            legs = [capsule(CX - 30, w + 30, CX - 30, ank, 28, 15), capsule(CX + 30, w + 30, CX + 30, ank, 28, 15),
                    rrect(CX - 58, w - 8, CX + 58, w + 80, 24)]
            return self.painted(legs, bottom, "clothes", None, 0.24)
        if bv in ("pleated", "longskirt"):
            skin_legs = [capsule(CX - 30, w + 60, CX - 30, ank, 20, 14), capsule(CX + 30, w + 60, CX + 30, ank, 20, 14)]
            u0, o0 = self.surface(skin_legs, self.skin, "body", 0.2)
            L = 330 if bv == "longskirt" else 150
            p = P().M(CX - ww - 2, w - 8).Q(CX - ww - 20, w + L * 0.5, CX - ww - (34 if bv == "longskirt" else 46), w + L)
            p.Q(CX, w + L + 18, CX + ww + (34 if bv == "longskirt" else 46), w + L).Q(CX + ww + 20, w + L * 0.5,
                                                                                    CX + ww + 2, w - 8)
            u1, o1 = self.surface([p.poly()], bottom, "clothes", 0.3)
            if bv == "pleated":
                for i in range(-3, 4):
                    o1 += self.line([(CX + i * ww * 0.27, w + 4), (CX + i * (ww + 40) * 0.3, w + L)],
                                    shade(bottom, -0.25), 2.5, "clothes")
            return u0, o0 + u1 + o1
        return None

    def shoes_v3(self, d: dict) -> Optional[list[Poly]]:
        v = self.shoes_v
        ank = d["ankle"]
        base = self.shoes_polys(d)
        if v == "highboots":
            out = []
            for s in (-1, 1):
                a, b = sorted((CX + s * 10, CX + s * (d["hw"] - 2)))
                out.append(rrect(a - 2, ank - 170, b + 2, ank + 10, 10))
            return out + base
        if v in ("loafers", "heels"):
            return [[(x, y if y < ank + 20 else ank + 20 + (y - ank - 20) * 0.5) for x, y in p] for p in base]
        if v == "slippers":
            out = []
            for s in (-1, 1):
                x = CX + s * (d["hw"] * 0.55 + 2)
                out.append(ellipse(x + s * 4, ank + 18, d["hw"] * 0.5 + 6, 20, 26))
            return out
        if v in ("sandals", "barefoot"):
            return []
        return None

    def feet_skin(self, d: dict) -> list[Poly]:
        if self.shoes_v not in ("sandals", "barefoot", "heels"):
            return []
        return self.shoes_polys(d)

    def shoes_extras(self, d: dict) -> list[Shape]:
        v = self.shoes_v
        ank = d["ankle"]
        col = self.ch.body.color
        out: list[Shape] = []
        for s in (-1, 1):
            a, b = sorted((CX + s * 8, CX + s * (d["hw"] + 4)))
            if v == "sandals":
                for y in (ank + 6, ank + 22):
                    out += self.both([rrect(a - 2, y, b + 2, y + 7, 3)], col, "shoes", shadow=False)
            elif v == "barefoot":
                for i in range(4):
                    x = (a + 6 + i * 7) if s > 0 else (b - 6 - i * 7)
                    out += self.line([(x, ank + 30), (x, ank + 35)], shade(self.skin, -0.3), 1.6, "shoes")
            elif v == "heels":
                heel = rrect((b - 8) if s > 0 else a, ank + 22, (b + 2) if s > 0 else a + 10, ank + 48, 2)
                out += self.both([heel], shade(col, -0.2), "shoes", shadow=False)
            elif v == "loafers":
                out += self.line([((a + b) / 2 - 10, ank + 4), ((a + b) / 2 + 10, ank + 4)], shade(col, -0.3), 3, "shoes")
        return out

    # ================= верхняя одежда =================
    def jacket_v3(self, d: dict, torso: Poly, jk) -> list[Shape]:
        v = jk.shape
        n, sy, waist, sw = d["neck"], d["sy"], d["waist"], d["sw"]
        col = jk.color or "#3b4252"
        dark = shade(col, -0.2)
        out: list[Shape] = []
        gap = {"cardigan": 6, "puffer": 2, "leather": 6}.get(v, 10)
        for s in (-1, 1):
            x_edge = CX + s * (n + gap)
            clip = rrect(0 if s < 0 else x_edge, 0, x_edge if s < 0 else 512, 1024, 0)
            pc = clip_convex(torso, clip)
            if len(pc) > 2:
                out += self.both([pc], col, "clothes", 0.3)
            if v == "coat":
                a, b = sorted((x_edge, CX + s * (d["ww"] + 26)))
                out += self.both([[(a, waist - 10), (b, waist - 10), (b + (14 if s > 0 else 0), waist + 190),
                                   (a - (14 if s < 0 else 0), waist + 190)]], col, "clothes", 0.3)
        lapels = v in ("open", "blazer", "coat", "leather", "denim")
        for s in (-1, 1):
            if lapels:
                lapel = [(CX + s * (n + 4), sy - 4), (CX + s * (n + 34), sy + 4), (CX + s * (n + 12), sy + 96)]
                out += self.both([lapel], dark if v != "denim" else shade(col, 0.1), "clothes", shadow=False)
            if v == "blazer":
                out += self.both([ellipse(CX + s * 4 + (n + 16) * s, sy + 150, 4, 4, 10)], dark, "clothes", shadow=False)
            if v == "cardigan":
                for i in range(4):
                    out += self.both([ellipse(CX + (n + 2), sy + 60 + i * 52, 3.5, 3.5, 10)], dark, "clothes", shadow=False)
            if v == "denim":
                x = CX + s * (n + 44)
                out += self.line([(x - 20, sy + 70), (x + 20, sy + 70), (x + 20, sy + 104), (x - 20, sy + 104)],
                                 shade(col, -0.3), 2.5, "clothes", closed=True)
            if v == "puffer":
                for i in range(5):
                    y = sy + 30 + i * 52
                    a, b = sorted((CX + s * (n + 2), CX + s * (sw + 10)))
                    out += self.line([(a, y), (b, y)], dark, 3, "clothes")
        if v == "bomber":
            out += self.both([rrect(CX - d["ww"] - 6, waist - 30, CX + d["ww"] + 6, waist + 4, 8)], dark, "clothes",
                             shadow=False)
            out += self.both([rrect(CX - n - 14, sy - 14, CX + n + 14, sy + 8, 8)], dark, "clothes", shadow=False)
        if v == "leather":
            out += self.line([(CX + n + 4, sy + 6), (CX - 30, waist - 6)], "#c9ccd2", 3, "clothes")
        if v == "puffer":
            out += self.both([rrect(CX - n - 16, sy - 40, CX + n + 16, sy + 10, 16)], col, "clothes", 0.2)
        return out

    # ================= головные уборы =================
    def hat_v3(self, shape: str, color: Optional[str]) -> Optional[list[Shape]]:
        rx, ry = self.head_rx, self.head_ry
        pad = self.hair_pad()
        R = rx + pad
        top = -ry - pad
        out: list = []
        if shape == "fedora":
            c = color or "#5a4636"
            crown = P().M(-R * 0.78, -ry * 0.5).Q(-R * 0.82, top - 30, -R * 0.2, top - 34).Q(0, top - 20, R * 0.2, top - 34)
            crown.Q(R * 0.82, top - 30, R * 0.78, -ry * 0.5).Z()
            out += self.both([ellipse(0, -ry * 0.52, R * 1.5, 18, 36)], shade(c, -0.12), "accessories", shadow=False)
            out += self.both([crown.poly()], c, "accessories")
            out += self.both([rrect(-R * 0.8, -ry * 0.68, R * 0.8, -ry * 0.54, 3)], shade(c, -0.4), "accessories",
                             shadow=False)
        elif shape == "bucket":
            c = color or "#c9b48a"
            crown_b = [(-R * 0.72, -ry * 0.5), (-R * 0.62, top - 18), (R * 0.62, top - 18), (R * 0.72, -ry * 0.5)]
            brim_b = [(-R * 1.18, -ry * 0.3), (-R * 0.76, -ry * 0.56), (R * 0.76, -ry * 0.56), (R * 1.18, -ry * 0.3),
                    (R * 0.9, -ry * 0.22), (-R * 0.9, -ry * 0.22)]
            out += self.both([crown_b], c, "accessories") + self.both([brim_b], shade(c, -0.12), "accessories", shadow=False)
        elif shape == "beret":
            c = color or "#b8343c"
            out += [Group(self.both([ellipse(0, top + 8, R * 1.02, 34, 36)], c, "accessories"),
                          rotate(-9, 0, top + 8))]
            out += self.both([ellipse(R * 0.1, top - 26, 5, 8, 12)], shade(c, -0.25), "accessories", shadow=False)
        elif shape == "cowboy":
            c = color or "#8a5a32"
            brim_c = P().M(-R * 1.55, -ry * 0.72).Q(-R * 1.2, -ry * 0.34, 0, -ry * 0.4).Q(R * 1.2, -ry * 0.34, R * 1.55,
                                                                                          -ry * 0.72)
            brim_c.Q(R * 1.1, -ry * 0.46, 0, -ry * 0.52).Q(-R * 1.1, -ry * 0.46, -R * 1.55, -ry * 0.72)
            crown_c = P().M(-R * 0.68, -ry * 0.5).Q(-R * 0.75, top - 40, -R * 0.2, top - 36).Q(0, top - 18, R * 0.2,
                                                                                           top - 36)
            crown_c.Q(R * 0.75, top - 40, R * 0.68, -ry * 0.5).Z()
            out += self.both([crown_c.poly()], c, "accessories") + self.both([brim_c.poly()], shade(c, -0.12), "accessories",
                                                                          shadow=False)
        elif shape == "tophat":
            c = color or "#1f2023"
            out += self.both([ellipse(0, -ry * 0.58, R * 1.12, 14, 32)], c, "accessories", shadow=False)
            out += self.both([rrect(-R * 0.66, top - 96, R * 0.66, -ry * 0.56, 4)], c, "accessories")
            out += self.both([rrect(-R * 0.66, -ry * 0.82, R * 0.66, -ry * 0.64, 0)], "#b8343c", "accessories",
                             shadow=False)
        elif shape == "wizard":
            c = color or "#4b3b9a"
            cone = P().M(-R * 0.8, -ry * 0.58).Q(-R * 0.3, top - 60, R * 0.35, top - 150).Q(R * 0.3, top - 40, R * 0.8,
                                                                                          -ry * 0.58).Z()
            out += self.both([cone.poly()], c, "accessories")
            out += self.both([ellipse(0, -ry * 0.6, R * 1.2, 16, 32)], shade(c, -0.15), "accessories", shadow=False)
            star = [(R * 0.05 + 10 * math.cos(math.radians(-90 + i * 36)) * (1 if i % 2 == 0 else 0.45),
                     top - 50 + 10 * math.sin(math.radians(-90 + i * 36)) * (1 if i % 2 == 0 else 0.45)) for i in range(10)]
            out.append(Shape([star], "#f2c94c", None, 0, 1, True, "accessories"))
        elif shape == "headband":
            c = color or "#ff6b81"
            band = arc(0, -ry * 0.04, R - pad * 0.3, ry + pad * 0.7, 196, 344, 30)
            out += self.line(band, shade(c, -0.25), 13, "accessories") + self.line(band, c, 8, "accessories")
        elif shape == "bandana":
            c = color or "#c0392b"
            cap = arc(0, -ry * 0.04, R + 4, ry + pad + 4, 180, 360, 36) + [(R + 4, -ry * 0.3), (-R - 4, -ry * 0.3)]
            out += self.both([cap], c, "accessories")
            out += self.both([[(R * 0.9, -ry * 0.32), (R * 1.25, -ry * 0.12), (R * 1.0, -ry * 0.02)]], shade(c, -0.15),
                             "accessories", shadow=False)
            for i in range(5):
                out.append(Shape([ellipse(-R * 0.6 + i * R * 0.3, -ry * 0.7, 4, 4, 10)], "#ffffff", None, 0, 0.9, True,
                                 "accessories"))
        elif shape == "flower":
            c = color or "#ff8fb1"
            fx, fy = R * 0.7, -ry * 0.62
            for i in range(5):
                a = math.radians(i * 72 - 90)
                out += self.both([ellipse(fx + 12 * math.cos(a), fy + 12 * math.sin(a), 10, 10, 16)], c, "accessories",
                                 shadow=False)
            out += self.both([ellipse(fx, fy, 7, 7, 14)], "#f2c94c", "accessories", shadow=False)
        elif shape == "capback":
            c = color or "#2f6fb5"
            crown_k = arc(0, -ry * 0.04, R, ry + pad, 180, 360, 36) + [(R, -ry * 0.42), (-R, -ry * 0.42)]
            out += self.both([crown_k], c, "accessories")
            out += self.both([ellipse(0, -ry * 0.5, R * 0.34, 18, 24)], shade(c, -0.45), "accessories", shadow=False)
            out += self.both([rrect(-R * 0.4, -ry * 0.5, R * 0.4, -ry * 0.42, 3)], shade(c, -0.2), "accessories",
                             shadow=False)
        else:
            return None
        return out

    # ================= очки, серьги, наушники =================
    def glasses_any(self, shape: str, color: str, eyes: list[tuple[float, float]]) -> list[Shape]:
        if shape in LEGACY_GLASSES:
            return self.accessory(LEGACY_GLASSES[shape], color, eyes)
        rx, ry = self.head_rx, self.head_ry
        ew = 26 * self.ch.eyes.scale * self.eye_scale_k()
        lw = max(3.0, self.outline_w * 0.8) + 1
        out: list[Shape] = []
        tint, ta = "#ffffff", 0.14
        lenses: list[Poly] = []
        for (ex, ey), s in zip(eyes, (-1, 1)):
            if shape == "nerd":
                lenses.append(rrect(ex - ew * 1.1, ey - ew * 0.8, ex + ew * 1.1, ey + ew * 0.8, ew * 0.2))
            elif shape == "aviator":
                p = P().M(ex - ew * 1.05, ey - ew * 0.62).L(ex + ew * 1.05, ey - ew * 0.62)
                p.Q(ex + ew * 1.15, ey + ew * 0.95, ex, ey + ew * 0.95).Q(ex - ew * 1.15, ey + ew * 0.85, ex - ew * 1.05,
                                                                          ey - ew * 0.62)
                lenses.append(p.poly())
                tint, ta = "#3a3020", 0.45
            elif shape == "cateye":
                o = s  # внешний край вверх
                p = P().M(ex - o * ew * 0.95, ey - ew * 0.5).L(ex + o * ew * 1.25, ey - ew * 0.95)
                p.Q(ex + o * ew * 1.1, ey + ew * 0.75, ex, ey + ew * 0.72).Q(ex - o * ew * 1.05, ey + ew * 0.6,
                                                                             ex - o * ew * 0.95, ey - ew * 0.5)
                pts = p.poly()
                lenses.append(pts if o > 0 else pts[::-1])
            elif shape == "sun":
                lenses.append(rrect(ex - ew * 1.1, ey - ew * 0.7, ex + ew * 1.1, ey + ew * 0.75, ew * 0.45))
                tint, ta = "#111216", 0.88
            elif shape == "rimless":
                lenses.append(rrect(ex - ew, ey - ew * 0.68, ex + ew, ey + ew * 0.68, ew * 0.35))
            elif shape == "heart":
                h = P().M(ex, ey + ew * 0.85).C(ex - ew * 1.5, ey - ew * 0.1, ex - ew * 0.6, ey - ew * 1.1, ex, ey - ew * 0.4)
                h.C(ex + ew * 0.6, ey - ew * 1.1, ex + ew * 1.5, ey - ew * 0.1, ex, ey + ew * 0.85)
                lenses.append(h.poly())
                tint, ta = "#ff5c8a", 0.5
            elif shape == "monocle":
                if s > 0:
                    lenses.append(ellipse(ex, ey, ew * 1.0, ew * 1.0, 32))
        if not lenses:
            return []
        out.append(Shape(lenses, tint, None, 0, ta, True, "accessories"))
        if shape == "sun":
            for (ex, ey) in eyes:
                out += self.line([(ex - ew * 0.6, ey - ew * 0.2), (ex - ew * 0.2, ey - ew * 0.5)], "#ffffff", 2.2,
                                 "accessories", alpha=0.7)
        if shape == "rimless":
            for ln in lenses:
                out += self.line(ln, color, 1.5, "accessories", closed=True, alpha=0.5)
        else:
            width = lw * (2.0 if shape == "nerd" else 1.0)
            for ln in lenses:
                out += self.line(ln, color, width, "accessories", closed=True)
        if shape == "monocle":
            ex, ey = eyes[1]
            out += self.line(P().M(ex - ew * 0.3, ey + ew).Q(ex - ew * 0.6, ey + ew * 3, ex + ew * 1.2, ey + ew * 4.4)
                             .done()[0], color, 1.6, "accessories")
            return out
        (lx, ly), (rx2, ry2) = eyes
        gap = ew * 1.05
        out += self.line(P().M(lx + gap, ly - 2).Q((lx + rx2) / 2, ly - 9, rx2 - gap, ry2 - 2).done()[0], color, lw,
                         "accessories")
        if shape == "aviator":
            out += self.line([(lx + gap * 0.8, ly - ew * 0.62), (rx2 - gap * 0.8, ry2 - ew * 0.62)], color, lw * 0.7,
                             "accessories")
        for (ex, ey), s in zip(eyes, (-1, 1)):
            out += self.line([(ex + s * gap, ey - 3), (s * rx * 0.96, ry * 0.0)], color, lw * 0.85, "accessories")
        return out

    def earrings_v3(self, shape: str, color: str) -> list[Shape]:
        rx, ry = self.head_rx, self.head_ry
        out: list[Shape] = []
        for s in (-1, 1):
            x, y = s * rx * 0.99, ry * 0.31
            if shape == "hoops":
                out += self.line(ellipse(x, y + 12, 11, 12, 24), color, 3.5, "accessories", closed=True)
            elif shape == "drops":
                d = P().M(x, y).Q(x + 9, y + 18, x, y + 26).Q(x - 9, y + 18, x, y).Z()
                out += self.both([d.poly()], color, "accessories", shadow=False)
            elif shape == "pearls":
                out += self.both([ellipse(x, y + 4, 7, 7, 16)], "#f6f1e7", "accessories", shadow=False)
                out.append(Shape([ellipse(x - 2, y + 2, 2, 2, 8)], "#ffffff", None, 0, 1, True, "accessories"))
            elif shape == "stars":
                pts = [(x + 9 * math.cos(math.radians(-90 + i * 36)) * (1 if i % 2 == 0 else 0.45),
                        y + 6 + 9 * math.sin(math.radians(-90 + i * 36)) * (1 if i % 2 == 0 else 0.45)) for i in range(10)]
                out += self.both([pts], color, "accessories", shadow=False)
        return out

    def headphones_any(self, shape: str, color: str, eyes: list[tuple[float, float]]) -> list[Shape]:
        rx, ry = self.head_rx, self.head_ry
        if shape == "earbuds":
            out: list[Shape] = []
            for s in (-1, 1):
                out += self.both([ellipse(s * rx * 0.98, ry * 0.1, 8, 8, 14)], color, "accessories", shadow=False)
                out += self.line([(s * rx * 0.98, ry * 0.16), (s * rx * 0.96, ry * 0.42)], color, 4, "accessories")
            return out
        out = self.accessory("headphones", color, eyes)
        if shape == "gaming":
            boom = P().M(-(rx + 4), ry * 0.3).Q(-rx * 0.9, ry * 0.75, -rx * 0.32, ry * 0.62).done()[0]
            out += self.line(boom, shade(color, -0.2), 5, "accessories")
            out += self.both([ellipse(-rx * 0.3, ry * 0.62, 7, 6, 12)], shade(color, -0.35), "accessories", shadow=False)
        elif shape == "cat":
            pad = self.hair_pad() + 10
            for s in (-1, 1):
                bx = s * (rx + pad) * 0.62
                by = -ry * 0.04 - (ry + pad) * 0.78
                out += self.both([[(bx - s * 18, by + 8), (bx + s * 6, by - 30), (bx + s * 22, by + 14)]], color,
                                 "accessories", shadow=False)
        return out

    # ================= шея и сумки =================
    def neck_v3(self, d: dict) -> list[Shape]:
        part = self.ch.parts.get("neck")
        if not part or not part.on:
            return []
        sy, n = d["sy"], d["neck"]
        col = part.color or "#d9b45a"
        v = part.shape
        out: list[Shape] = []
        if v == "tie":
            out += self.both([[(CX - 9, sy + 2), (CX + 9, sy + 2), (CX + 7, sy + 20), (CX - 7, sy + 20)]], col, "neck",
                             shadow=False)
            out += self.both([[(CX - 7, sy + 20), (CX + 7, sy + 20), (CX + 13, sy + 160), (CX, sy + 176),
                               (CX - 13, sy + 160)]], col, "neck", 0.3)
        elif v == "bowtie":
            out += self.both([[(CX, sy + 6), (CX - 26, sy - 6), (CX - 26, sy + 20)],
                              [(CX, sy + 6), (CX + 26, sy - 6), (CX + 26, sy + 20)]], col, "neck", 0.2)
            out += self.both([ellipse(CX, sy + 6, 7, 8, 14)], shade(col, -0.2), "neck", shadow=False)
        elif v in ("necklace", "chain", "pendant"):
            curve = [(CX + (n + 14) * math.cos(math.radians(a)), sy - 4 + 44 * math.sin(math.radians(a)))
                     for a in range(10, 171, 8)]
            if v == "necklace":
                out += self.both([ellipse(x, y, 5, 5, 12) for x, y in curve], col, "neck", shadow=False)
            else:
                out += self.line(curve, col, 2.5, "neck")
                if v == "pendant":
                    out += self.both([P().M(CX, sy + 40).Q(CX + 10, sy + 54, CX, sy + 64).Q(CX - 10, sy + 54, CX, sy + 40)
                                      .Z().poly()], col, "neck", shadow=False)
        elif v == "choker":
            ny = self.head_cy + self.head_ry * 0.55 + (sy + 26 - self.head_cy - self.head_ry * 0.55) * 0.55
            out += self.both([rrect(CX - n - 1, ny - 6, CX + n + 1, ny + 6, 4)], col, "neck", shadow=False)
        return out

    def bag_v3(self, d: dict) -> list[Shape]:
        part = self.ch.parts.get("bag")
        if not part or not part.on:
            return []
        sy, waist, sw, ww = d["sy"], d["waist"], d["sw"], d["ww"]
        col = part.color or "#8a5a32"
        strap = shade(col, -0.25)
        v = part.shape
        out: list[Shape] = []
        if v in ("crossbody", "messenger"):
            out += self.line([(CX - sw + 26, sy + 2), (CX + ww + 10, waist - 20)], strap, 7 if v == "crossbody" else 10,
                             "bag")
            bw, bh = (34, 28) if v == "crossbody" else (56, 44)
            body = rrect(CX + ww + 10 - bw, waist - 34, CX + ww + 10 + bw, waist - 34 + bh * 2, 10)
            out += self.both([body], col, "bag", 0.3)
            out += self.both([rrect(CX + ww + 10 - bw, waist - 34, CX + ww + 10 + bw, waist - 34 + bh * 0.9, 10)],
                             shade(col, -0.1), "bag", shadow=False)
        elif v == "tote":
            x = CX - sw - 18
            out += self.line(P().M(x - 18, waist - 30).Q(x - 4, sy + 10, x + 22, waist - 30).done()[0], strap, 6, "bag")
            out += self.both([[(x - 40, waist - 30), (x + 44, waist - 30), (x + 52, waist + 70), (x - 48, waist + 70)]],
                             col, "bag", 0.3)
        elif v == "waist":
            out += self.line([(CX - ww - 4, waist - 26), (CX + ww + 4, waist - 26)], strap, 7, "bag")
            out += self.both([rrect(CX - 44, waist - 48, CX + 44, waist - 4, 20)], col, "bag", 0.3)
            out += self.line([(CX - 34, waist - 34), (CX + 34, waist - 34)], "#c9ccd2", 2.5, "bag")
        return out

    def scarf_v3(self, d: dict, part) -> Optional[list[Shape]]:
        if part.shape not in ("long", "snood"):
            return None
        col = part.color or "#d9a42e"
        sy, n = d["sy"], d["neck"] + 14
        out: list[Shape] = []
        if part.shape == "snood":
            band = rrect(CX - n - 16, sy - 40, CX + n + 16, sy + 22, 20)
            u, o = self.painted([band], col, "clothes", part, 0.25)
            out += u + o
            for i in range(-4, 5):
                x = CX + i * (n + 12) / 4.5
                out += self.line([(x, sy - 34), (x, sy + 16)], shade(col, -0.22), 2.2, "clothes")
            return out
        band = rrect(CX - n - 12, sy - 22, CX + n + 12, sy + 18, 18)
        tails = []
        for s, L in ((-1, 230), (1, 280)):
            x = CX + s * n * 0.5
            tails.append([(x - 18, sy + 4), (x + 18, sy + 4), (x + 22, sy + L), (x - 22, sy + L)])
        u, o = self.painted(tails + [band], col, "clothes", part, 0.25,
                            pattern="stripes" if part.pattern == "stripes" else "solid")
        out += u + o
        return out
