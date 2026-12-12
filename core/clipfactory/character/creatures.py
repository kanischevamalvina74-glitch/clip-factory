"""Не только люди: животные, маскоты, предметы и фэнтези-существа во всех четырёх стилях.

Каждая часть строится кодом из кривых и красится обработкой поверхностей стиля
(контур аниме, тени плоского рисунка, штриховка скетча, растр комикса), поэтому
кот в «Комиксе» и кот в «Скетче» — один и тот же кот. Слой фигуры = id части:
по нему интерфейс ставит метки и обводит выбранную часть.

Три «скелета»:
  animal — голова + туловище + лапы + хвост (кот, лиса, собака, заяц, панда, медведь, дракон);
  robot  — голова-экран + корпус + суставы + ноги/колёса;
  mono   — одно тело с лицом (чашка, книга, телефон, капля, дух, монстрик).
Руки во всех скелетах поворачиваются так же, как у человека, поэтому жесты ролика
(«привет», «показать на текст», кивок) работают для любого персонажа.
"""
from __future__ import annotations

import math
from typing import Optional, overload

from . import kinds as K
from .geom import (P, Group, Poly, Shape, bbox, capsule, clip_convex, ellipse, mat_mul, mix, rotate, rrect, scale,
                   shade, tag, translate)
from .model import Arm, Character, Part, Pose
from .paint import gradient, smooth, spots, tabby

CX = 256.0
GROUND = 972.0


def mirror(poly: Poly, cx: float = 0.0) -> Poly:
    return [(2 * cx - x, y) for x, y in poly][::-1]


def strip_poly(center: list[tuple[float, float]], widths: list[float], a: float = 0.0, b: float = 1.0) -> Poly:
    """Полоса вдоль осевой линии от доли a до доли b (хвосты, рога, шипы)."""
    n = len(center) - 1
    i0, i1 = int(round(a * n)), int(round(b * n))
    i1 = max(i1, i0 + 1)
    left, right = [], []
    for i in range(i0, i1 + 1):
        x, y = center[i]
        if i < n:
            dx, dy = center[i + 1][0] - x, center[i + 1][1] - y
        else:
            dx, dy = x - center[i - 1][0], y - center[i - 1][1]
        ln = math.hypot(dx, dy) or 1
        nx, ny = -dy / ln, dx / ln
        w = widths[i]
        left.append((x + nx * w, y + ny * w))
        right.append((x - nx * w, y - ny * w))
    return left + right[::-1]


class Creature:
    """Сборка не-человека в заданном стиле."""

    def __init__(self, style, ch: Character):
        self.st = style
        self.ch = ch
        self.sp = ch.species
        self.spec = K.SPECIES.get(ch.species, K.SPECIES["fox"])
        self.skel = self.spec.get("build", "animal")
        # build у всех видов — animal, robot или mono (см. kinds.SPECIES), так что id главной части есть всегда
        main_pid: str = {"animal": "head", "robot": "chassis"}.get(self.skel, "")
        if self.skel == "mono":
            main_pid = next(p for p in ("vessel", "book", "phone", "ghost", "blob") if p in ch.parts)
        self.main_pid = main_pid
        self.main = self.col(main_pid) or "#e0622a"
        if self.skel == "animal":
            fur = self.must("fur")
            self.body_c = fur.color or self.main
        else:
            self.body_c = self.main
        style.skin = self.main
        br = self.part("brows")
        style.brow_c = br.color if (br and br.color) else shade(self.main, -0.5)
        style.fringe_v = "none"
        style.brows_p = br if br else None
        self.emo = ch.emotion
        self.o = 1.0

    # ---------- данные ----------
    def part(self, pid: str) -> Optional[Part]:
        return self.ch.parts.get(pid)

    def must(self, pid: str) -> Part:
        """Часть, которая точно есть: основная часть скелета или уже проверенная через on()."""
        p = self.ch.parts.get(pid)
        assert p is not None, pid
        return p

    def on(self, pid: str) -> bool:
        p = self.ch.parts.get(pid)
        return bool(p and p.on and p.shape != "none")

    @overload
    def col(self, pid: str, key: str = "color", default: None = None) -> Optional[str]: ...

    @overload
    def col(self, pid: str, key: str = "color", *, default: str) -> str: ...

    @overload
    def col(self, pid: str, key: str, default: str) -> str: ...

    def col(self, pid: str, key: str = "color", default: Optional[str] = None) -> Optional[str]:
        p = self.ch.parts.get(pid)
        v = getattr(p, key) if p else None
        return v or default

    def v(self, pid: str, key: str, default: float) -> float:
        p = self.ch.parts.get(pid)
        return p.val(key, default) if p else default

    # ---------- общие помощники ----------
    def paint(self, polys, color, pid, part: Optional[Part] = None, depth=0.25, shadow=True, pattern=None, c2=None):
        u, o = self.st.painted(polys, color, pid, part, depth, shadow, pattern, c2)
        return u + o

    def surf(self, polys, color, pid, depth=0.25, shadow=True):
        return self.st.both(polys, color, pid, depth, shadow)

    def face(self, pose: Pose, emo: str, k: float = 1.0, eye_gap: float = 34.0, eye_y: float = -8.0,
             mouth_y: float = 46.0, brows: bool = True, glow: bool = False) -> list:
        """Глаза, брови и рот (координаты лица, номинальная голова ~ 95 px)."""
        st, ch = self.st, self.ch
        e = ch.eyes
        out: list = []
        gap = eye_gap + e.dx * 0.5
        ey = eye_y + e.dy * 0.6
        o = max(0.0, min(1.0, pose.eye_open))
        eyes = [(-gap, ey), (gap, ey)]
        for (ex, yy), side in zip(eyes, (-1, 1)):
            oo = 0.0 if (emo == "wink" and side > 0) else (min(o, 0.75) if emo == "angry" else o)
            if glow:
                out += self.screen_eye(ex, yy, side, oo, emo)
            else:
                eye = st.eye(ex, yy, side, oo)
                if emo == "surprised":
                    eye = [Group(eye, scale(1.12, 1.12, ex, yy))]
                out += tag(eye, "eyes")
            if brows and self.on("brows"):
                out.append(tag(st.brow_group(ex, yy - 34 * e.scale - 4, side, emo), "brows"))
        if glow:
            out += self.screen_mouth(pose.mouth, emo, mouth_y)
        else:
            m = ch.mouth
            out.append(tag(Group(st.mouth_emo(pose.mouth, emo), mat_mul(translate(m.dx, mouth_y + m.dy * 0.6),
                                                                          scale(0.85))), "mouth"))
            if self.on("fangs") and pose.mouth == 0 and emo not in ("surprised",):
                big = self.must("fangs").shape == "big"
                fw = 6 if big else 4.5
                fh = 12 if big else 8
                fy = mouth_y + 1
                for s in (-1, 1):
                    fx = s * 9
                    out += tag(self.surf([[(fx - fw, fy), (fx + fw, fy), (fx, fy + fh)]], "#ffffff", "fangs",
                                         shadow=False), "fangs")
        return [Group(out, scale(k))]

    def screen_eye(self, ex, ey, side, o, emo):
        c = self.ch.eyes.color
        k = self.ch.eyes.scale
        lw = 7 * k
        if o < 0.2 or emo == "happy":
            p = P().M(ex - 14 * k, ey + 5).Q(ex, ey - 12 * k, ex + 14 * k, ey + 5).done()[0]
            return [Shape([p], None, c, lw, 1, False, "eyes")]
        if emo == "sad":
            return [Shape([rrect(ex - 12 * k, ey - 10 * k * o, ex + 12 * k, ey + 10 * k * o, 9 * k)], c, None, 0, 1, True,
                          "eyes"),
                    Shape([[(ex - side * 16 * k, ey - 20 * k), (ex + side * 12 * k, ey - 12 * k)]], None, c, 4, 1, False,
                          "eyes")]
        if emo == "angry":
            poly = [(ex - 13 * k, ey - 8 * k + side * 4 * k), (ex + 13 * k, ey - 8 * k - side * 4 * k),
                    (ex + 13 * k, ey + 9 * k), (ex - 13 * k, ey + 9 * k)]
            return [Shape([poly], c, None, 0, 1, True, "eyes")]
        r = (15 if emo == "surprised" else 12) * k
        v = self.ch.eyes.variant
        if v == "almond":
            sh = rrect(ex - r * 1.2, ey - r * 0.7 * o, ex + r * 1.2, ey + r * 0.7 * o, r * 0.6)
        elif v == "sleepy":
            sh = rrect(ex - r * 1.1, ey - r * 0.45 * o, ex + r * 1.1, ey + r * 0.45 * o, r * 0.4)
        else:
            sh = ellipse(ex, ey, r, r * 1.15 * o, 24)
        return [Shape([ellipse(ex, ey, r * 1.7, r * 1.7 * max(0.3, o), 24)], c, None, 0, 0.18, True, "eyes"),
                Shape([sh], c, None, 0, 1, True, "eyes"),
                Shape([ellipse(ex - r * 0.35, ey - r * 0.4 * o, r * 0.3, r * 0.3, 10)], "#ffffff", None, 0, 0.8, True,
                      "eyes")]

    def screen_mouth(self, v, emo, my):
        c = self.ch.mouth.color or self.ch.eyes.color
        w = 34 * self.ch.mouth.scale
        if v > 0:
            h = [0, 8, 13, 19, 16][v]
            ww = w * [1, 0.8, 0.9, 1, 0.55][v]
            return [Shape([rrect(-ww / 2, my - h / 2, ww / 2, my + h / 2, min(h, ww) / 2)], c, None, 0, 1, True, "mouth")]
        if emo in ("sad", "angry"):
            p = P().M(-w / 2, my + 6).Q(0, my - 10, w / 2, my + 6).done()[0]
        elif emo == "surprised":
            return [Shape([ellipse(0, my, 8, 10, 16)], None, c, 5, 1, True, "mouth")]
        elif emo == "neutral" and self.ch.mouth.variant == "neutral" or emo == "thinking":
            p = [(-w * 0.35, my), (w * 0.35, my)]
        else:
            p = P().M(-w / 2, my - 4).Q(0, my + (16 if self.ch.mouth.variant == "grin" or emo == "happy" else 10),
                                        w / 2, my - 4).done()[0]
        return [Shape([p], None, c, 6, 1, False, "mouth")]

    def limb(self, px, py, side, arm: Arm, L1, L2, r0, r1, color, hand_c, hand_r, pid, hand="mitten", stick=False,
             depth=0.22, rest_out=13.0):
        """Рука, поворачивается как у человека. side=-1 — слева на картинке.
        rest_out — руки в покое чуть разведены, чтобы не сливаться с круглым телом."""
        th_up = -side * (arm.upper + rest_out * max(0.0, 1 - abs(arm.upper - 7) / 40))
        th_fore = -side * arm.fore
        m_up = mat_mul(translate(px, py), rotate(th_up))
        m_fore = mat_mul(m_up, mat_mul(translate(0, L1), rotate(th_fore)))
        m_hand = mat_mul(m_fore, translate(0, L2))
        st = self.st
        if stick:
            lc = color
            seg1 = Group(st.line([(0, 0), (0, L1)], lc, r0, pid), m_up)
            seg2 = Group(st.line([(0, 0), (0, L2)], lc, r0, pid), m_fore)
            hp = self.hand_polys(arm.hand, hand_r, -side)
            hnd = Group(self.surf(hp, hand_c, pid, 0.2), m_hand)
            return Group([seg1, seg2, hnd])
        parts = [(m_up, [capsule(0, 0, 0, L1, r0, (r0 + r1) / 2)], color),
                 (m_fore, [capsule(0, 0, 0, L2, (r0 + r1) / 2, r1)], color),
                 (m_hand, self.hand_polys(arm.hand, hand_r, -side), hand_c)]
        unders, overs = [], []
        for m, polys, c in parts:
            u, o = st.surface(polys, c, pid, depth)
            unders.append(Group(u, m))
            overs.append(Group(o, m))
        out = Group(unders + overs)
        if hand == "claws":
            cl = []
            for i in (-1, 0, 1):
                cl.append([(i * hand_r * 0.45 - 3, hand_r * 0.75), (i * hand_r * 0.45 + 3, hand_r * 0.75),
                           (i * hand_r * 0.45, hand_r * 1.2)])
            out.children.append(Group(self.surf(cl, "#fbf7ef", pid, shadow=False), m_hand))
        return tag(out, pid)

    def hand_polys(self, hand: str, r: float, inward: int) -> list[Poly]:
        if hand == "point":
            return [ellipse(0, r * 0.4, r * 0.95, r * 0.9, 22), capsule(0, r * 0.8, inward * 2, r * 2.6, r * 0.38, r * 0.32)]
        if hand == "open":
            out = [ellipse(0, r * 0.5, r, r * 0.95, 22)]
            for a in (-30, -10, 10, 30):
                ra = math.radians(a)
                out.append(capsule(math.sin(ra) * r * 0.5, r * 0.9, math.sin(ra) * r * 1.5, r * 0.9 + math.cos(ra) * r * 1.0,
                                   r * 0.3, r * 0.26))
            return out
        return [ellipse(0, r * 0.45, r, r * 1.05, 22)]

    def accessories(self, eyes_local, head_rx, head_ry) -> list:
        """Очки, наушники, шапка на голове существа (в координатах лица)."""
        st = self.st
        st.head_rx, st.head_ry = head_rx, head_ry
        out: list = []
        if self.on("headphones"):
            out += tag(st.headphones_any(self.must("headphones").shape, self.col("headphones", default="#2a2b2f"),
                                         eyes_local), "headphones")
        if self.on("glasses"):
            out += tag(st.glasses_any(self.must("glasses").shape, self.col("glasses", default="#2a2b2f"), eyes_local),
                       "glasses")
        if self.on("hat"):
            h = self.must("hat")
            if h.shape in ("beanie", "cap"):
                out += tag(st.accessory(h.shape, h.color or "#b8483a", eyes_local), "hat")
            else:
                out += tag(st.hat_extra(h.shape, h.color), "hat")
        return out

    def scarf(self, cx, y, half_w) -> list:
        if not self.on("scarf"):
            return []
        p = self.must("scarf")
        c = p.color or "#d9a42e"
        st = self.st
        if p.shape == "bow":
            out = self.surf([[(cx, y + 6), (cx - 34, y - 12), (cx - 34, y + 24)], [(cx, y + 6), (cx + 34, y - 12),
                                                                                 (cx + 34, y + 24)]], c, "scarf")
            return out + self.surf([ellipse(cx, y + 6, 9, 10, 16)], shade(c, -0.2), "scarf", shadow=False)
        if p.shape == "bandana":
            return self.paint([[(cx - half_w, y - 10), (cx + half_w, y - 10), (cx, y + 70)]], c, "scarf", p)
        band = rrect(cx - half_w - 6, y - 24, cx + half_w + 6, y + 18, 20)
        tail = P().M(cx - half_w * 0.15, y).Q(cx - half_w * 0.05, y + 70, cx - half_w * 0.2, y + 130).L(
            cx + half_w * 0.35, y + 132).Q(cx + half_w * 0.4, y + 70, cx + half_w * 0.45, y).Z().poly()
        pat = "stripes" if p.pattern == "stripes" else "solid"
        u, o = st.painted([tail, band], c, "scarf", p, 0.25, pattern=pat)
        out = u + o
        for i in range(3):
            x = cx - half_w * 0.1 + half_w * 0.2 * i
            out += st.line([(x, y + 126), (x, y + 146)], shade(c, -0.25), 3, "scarf")
        return out

    def backpack(self, cx, top, half_w, front: bool) -> list:
        if not self.on("backpack"):
            return []
        p = self.must("backpack")
        c = p.color or "#2f8f86"
        k = 0.8 if p.shape == "mini" else 1.0
        if not front:
            return self.surf([rrect(cx - half_w - 20 * k, top + 10, cx + half_w + 20 * k, top + 10 + 230 * k, 40)], c,
                             "backpack", 0.35)
        out = []
        for s in (-1, 1):
            x = cx + s * (half_w - 22)
            out += self.st.line([(x, top - 6), (x + s * 8, top + 160)], shade(c, -0.15), 11, "backpack")
        return out

    def shirt(self, polys) -> list:
        """Кофточка на туловище: тот же силуэт, вырезанный по плечи и бёдра."""
        if not self.on("shirt"):
            return []
        p = self.must("shirt")
        x0, y0, x1, y1 = bbox(polys)
        cut = rrect(x0 - 4, y0 + (y1 - y0) * 0.02, x1 + 4, y0 + (y1 - y0) * 0.62, 0)
        pcs = [q for q in (clip_convex(poly, cut) for poly in polys) if len(q) > 2]
        if not pcs:
            return []
        out = self.paint(pcs, p.color or "#4c7dff", "shirt", p, 0.28)
        if p.shape == "vest":
            cx = (x0 + x1) / 2
            out += self.surf([[(cx - 26, y0), (cx + 26, y0), (cx, y0 + (y1 - y0) * 0.45)]], self.body_c, "shirt",
                             shadow=False)
        elif p.shape == "hoodie":
            cx = (x0 + x1) / 2
            for s in (-1, 1):
                out += self.st.line([(cx + s * 12, y0 + 18), (cx + s * 15, y0 + 80)], shade(p.color or "#4c7dff", 0.4), 4,
                                    "shirt")
        return out

    def glow(self, cx, cy, rx, ry, pose: Pose, pid: str = "glow") -> list:
        if not self.on(pid):
            return []
        p = self.must(pid)
        c = p.color or "#9fe3ff"
        pw = p.val("power", 55) / 100
        puls = (0.75 + 0.25 * math.sin(2 * math.pi * pose.phase)) if p.on_anim("pulse", 1) else 1.0
        if p.shape == "sparks":
            out = []
            for i in range(9):
                a = 2 * math.pi * i / 9 + 0.4
                x, y = cx + math.cos(a) * rx * 1.05, cy + math.sin(a) * ry * 1.02
                r = 9 + 5 * ((i * 7) % 3)
                star = [(x, y - r), (x + r * 0.25, y - r * 0.25), (x + r, y), (x + r * 0.25, y + r * 0.25), (x, y + r),
                        (x - r * 0.25, y + r * 0.25), (x - r, y), (x - r * 0.25, y - r * 0.25)]
                out.append(Shape([star], c, None, 0, min(1.0, 0.5 + 0.5 * pw) * puls, True, pid))
            return out
        out = []
        for kk in (1.28, 1.14, 1.02):
            out.append(Shape([ellipse(cx, cy, rx * kk, ry * kk, 60)], c, None, 0, (0.08 + 0.1 * pw) * puls, True, pid))
        return out

    def wings(self, cx, y, spread_base, pose: Pose) -> list:
        if not self.on("wings"):
            return []
        p = self.must("wings")
        c = p.color or shade(self.main, -0.2)
        c2 = p.color2 or mix(c, "#ffffff", 0.4)
        k = p.val("size", 100) / 100
        spread = 0.6 + p.val("spread", 60) / 100 * 0.8
        flap = pose.wings if p.on_anim("flap", 1) else 0.0
        out: list = []
        for s in (-1, 1):
            m = mat_mul(translate(cx + s * spread_base, y), mat_mul(rotate(-s * (flap - 8)), scale(s * k, k)))
            shp: list = []
            if p.shape == "bat":
                W, H = 150 * spread, 110
                outer = P().M(0, 0).Q(W * 0.35, -H * 0.9, W, -H).Q(W * 0.95, -H * 0.3, W * 0.9, H * 0.25)
                outer.Q(W * 0.78, H * 0.05, W * 0.62, H * 0.32).Q(W * 0.5, H * 0.1, W * 0.34, H * 0.36)
                outer.Q(W * 0.22, H * 0.12, 0, H * 0.3).Z()
                poly = outer.poly()
                shp += self.surf([poly], c2, "wings", 0.3)
                for t in (0.34, 0.62, 0.9):
                    shp += self.st.line([(0, 0), (W * t, -H * (0.2 if t < 0.9 else 0.95) + (H * 0.3 if t < 0.9 else 0))],
                                        shade(c, -0.1), 6, "wings")
                shp += self.st.line(P().M(0, 0).Q(W * 0.35, -H * 0.9, W, -H).done()[0], c, 10, "wings")
            elif p.shape == "feather":
                W, H = 135 * spread, 120
                body = P().M(0, 0).Q(W * 0.5, -H, W, -H * 0.8).Q(W * 1.05, -H * 0.1, W * 0.8, H * 0.35)
                for i in range(4):
                    x1 = W * (0.8 - 0.2 * (i + 1))
                    body.Q(W * (0.8 - 0.2 * i) - W * 0.05, H * 0.55, x1, H * 0.3)
                body.Z()
                shp += self.paint([body.poly()], c, "wings", p, 0.3, pattern="solid")
                for i in range(3):
                    shp += self.st.line([(W * (0.25 + 0.2 * i), -H * 0.2), (W * (0.15 + 0.2 * i), H * 0.25)],
                                        shade(c, -0.25), 2.5, "wings")
            elif p.shape == "fairy":
                for (rx, ry, a, yy) in ((70 * spread, 46, -30, -40), (52 * spread, 34, 25, 30)):
                    e = [(x + rx * 0.9, y2 + yy) for x, y2 in ellipse(0, 0, rx, ry, 30)]
                    e = [(px * math.cos(math.radians(a)) - (py - yy) * math.sin(math.radians(a)),
                          px * math.sin(math.radians(a)) + (py - yy) * math.cos(math.radians(a)) + yy) for px, py in e]
                    shp.append(Shape([e], c2, None, 0, 0.55, True, "wings"))
                    shp += self.st.line(e + [e[0]], c, 2.5, "wings")
            else:  # small
                W, H = 70 * spread, 60
                poly = P().M(0, 0).Q(W * 0.6, -H, W, -H * 0.6).Q(W * 0.8, 0, W * 0.6, H * 0.3).Q(W * 0.3, H * 0.1, 0,
                                                                                                H * 0.25).Z().poly()
                shp += self.paint([poly], c, "wings", p, 0.3, pattern="solid")
            out.append(Group(shp, m))
        return out

    def horns(self, hr: float) -> list:
        if not self.on("horns"):
            return []
        p = self.must("horns")
        c = p.color or "#f2e2b8"
        k = p.val("size", 100) / 100
        tilt = p.val("tilt")
        out: list = []
        for s in (-1, 1):
            base = (s * hr * 0.42, -hr * 0.78)
            m = mat_mul(translate(*base), mat_mul(rotate(s * (18 + tilt)), scale(s * k, k)))
            if p.shape == "antlers":
                br = []
                br += self.st.line([(0, 0), (6, -50), (20, -95)], c, 9, "horns")
                br += self.st.line([(4, -38), (30, -55)], c, 7, "horns")
                br += self.st.line([(12, -72), (-8, -98)], c, 7, "horns")
                out.append(Group(br, m))
                continue
            n = 14
            if p.shape == "curved":
                cen = [(28 * (i / n) ** 1.6, -64 * i / n) for i in range(n + 1)]
                wid = [12 * (1 - i / n) + 1.2 for i in range(n + 1)]
            elif p.shape == "straight":
                cen = [(6 * i / n, -58 * i / n) for i in range(n + 1)]
                wid = [10 * (1 - i / n) + 1.2 for i in range(n + 1)]
            elif p.shape == "ram":
                cen = []
                for i in range(n + 1):
                    a = math.radians(-90 + 330 * i / n)
                    r = 34 * (1 - 0.55 * i / n)
                    cen.append((22 + r * math.cos(a) + 8, 12 + r * math.sin(a) + 14))
                wid = [13 * (1 - 0.7 * i / n) for i in range(n + 1)]
            else:  # nubs
                cen = [(2 * i / n, -24 * i / n) for i in range(n + 1)]
                wid = [11 * (1 - (i / n) ** 2) + 2 for i in range(n + 1)]
            poly = strip_poly(cen, wid)
            u, o = self.st.painted([poly], c, "horns", p, 0.3)
            ridge = []
            if p.shape in ("curved", "ram"):
                for t in (0.3, 0.55):
                    ridge += self.st.line([strip_poly(cen, wid, t, t + 0.01)[0], strip_poly(cen, wid, t, t + 0.01)[-1]],
                                          shade(c, -0.25), 2, "horns")
            out.append(Group(u + o + ridge, m))
        return out

    def crest(self, hr: float) -> list:
        if not self.on("crest"):
            return []
        p = self.must("crest")
        c = p.color or shade(self.main, -0.25)
        k = p.val("size", 100) / 100
        n = int(p.val("count", 5))
        polys = []
        for i in range(n):
            a = math.radians(-90 + (i - (n - 1) / 2) * 15)
            r0 = hr * 0.86
            x, y = math.cos(a) * r0 * 1.05, math.sin(a) * r0
            h = (26 if p.shape != "fin" else 20) * k * (1.2 - abs(i - (n - 1) / 2) / max(1, n) * 0.8)
            ux, uy = math.cos(a), math.sin(a)
            tx, ty = -uy, ux
            w = 10 * k
            if p.shape == "flame":
                polys.append([(x - tx * w, y - ty * w), (x + ux * h * 1.2 + tx * 4, y + uy * h * 1.2 + ty * 4),
                              (x + tx * w, y + ty * w)])
            else:
                polys.append([(x - tx * w, y - ty * w), (x + ux * h, y + uy * h), (x + tx * w, y + ty * w)])
        return self.surf(polys, c, "crest", shadow=False)

    # =================================================================================
    def build(self, pose: Pose) -> list:
        self.emo = pose.emotion or self.ch.emotion
        if self.skel == "robot":
            return self.build_robot(pose)
        if self.skel == "mono":
            return self.build_mono(pose)
        return self.build_animal(pose)

    # ---------------------------- животные и дракон ----------------------------
    def head_poly(self, shape: str, cheeks: float) -> tuple[Poly, float, float]:
        if shape == "wide":
            rx, ry = 112.0, 86.0
            p = P().M(0, -ry).C(rx * 0.7, -ry, rx, -ry * 0.55, rx, ry * 0.05).C(rx, ry * 0.6, rx * 0.6, ry, 0, ry)
            p.C(-rx * 0.6, ry, -rx, ry * 0.6, -rx, ry * 0.05).C(-rx, -ry * 0.55, -rx * 0.7, -ry, 0, -ry)
            poly = p.poly()
        elif shape == "pointy":
            rx, ry = 104.0, 90.0
            c = 0.25 + cheeks / 100 * 0.35
            p = P().M(0, -ry).C(rx * 0.65, -ry, rx * 0.95, -ry * 0.55, rx * 0.97, -ry * 0.05)
            p.L(rx * (1 + c), ry * 0.32).L(rx * 0.86, ry * 0.4).L(rx * (0.95 + c * 0.6), ry * 0.6)
            p.Q(rx * 0.5, ry * 1.02, 0, ry * 0.98)
            p.Q(-rx * 0.5, ry * 1.02, -rx * (0.95 + c * 0.6), ry * 0.6).L(-rx * 0.86, ry * 0.4).L(-rx * (1 + c), ry * 0.32)
            p.L(-rx * 0.97, -ry * 0.05).C(-rx * 0.95, -ry * 0.55, -rx * 0.65, -ry, 0, -ry)
            poly = p.poly()
        else:
            rx, ry = 100.0, 90.0
            c = cheeks / 100 * 0.12
            p = P().M(0, -ry).C(rx * 0.68, -ry, rx, -ry * 0.6, rx, 0).C(rx * (1 + c), ry * 0.55, rx * 0.62, ry, 0, ry)
            p.C(-rx * 0.62, ry, -rx * (1 + c), ry * 0.55, -rx, 0).C(-rx, -ry * 0.6, -rx * 0.68, -ry, 0, -ry)
            poly = p.poly()
        return poly, rx, ry

    def ears(self, rx, ry, pose: Pose) -> tuple[list, list]:
        """(позади головы, спереди головы)."""
        if not self.on("ears"):
            return [], []
        p = self.must("ears")
        c = p.color or self.main
        c2 = p.color2 or mix(c, "#ffd6dc", 0.6)
        k = p.val("size", 100) / 100
        tilt = p.val("tilt")
        spread = p.val("spread")
        tw = pose.ears if p.on_anim("twitch", 1) else 0.0
        if self.emo == "sad" or (self.emo == "thinking"):
            tilt += 14
        back, front = [], []
        for s in (-1, 1):
            a = math.radians(-90 + s * (38 + spread))
            bx, by = math.cos(a) * rx * 0.86, math.sin(a) * ry * 0.9
            ang = s * (22 + tilt + spread * 0.5) + (tw if s > 0 else 0)
            sh = p.shape
            if sh == "floppy":
                m = mat_mul(translate(s * rx * 0.86, -ry * 0.45), mat_mul(rotate(s * (8 + tilt * 0.5) + (tw if s > 0 else 0)),
                                                                        scale(s * k, k)))
                ear = P().M(-10, -6).C(30, -24, 52, 10, 44, 92).Q(34, 120, 14, 104).Q(-4, 60, -10, -6).Z().poly()
                front.append(Group(self.paint([ear], c, "ears", None, 0.3), m))
                continue
            m = mat_mul(translate(bx, by), mat_mul(rotate(ang), scale(s * k, k)))
            if sh == "round":
                outer, inner = ellipse(0, -18, 34, 32, 28), ellipse(0, -16, 20, 18, 22)
            elif sh == "long":
                outer = P().M(-20, 10).C(-34, -80, -20, -160, 4, -176).C(28, -160, 34, -80, 20, 10).Z().poly()
                inner = P().M(-10, 0).C(-20, -70, -10, -140, 4, -150).C(18, -140, 20, -70, 10, 0).Z().poly()
            else:
                hgt = {"pointed": 74, "tall": 96, "tufted": 84}.get(sh, 74)
                outer = P().M(-34, 14).Q(-28, -hgt * 0.5, -2, -hgt).Q(4, -hgt - 4, 8, -hgt + 4).Q(30, -hgt * 0.45, 36,
                                                                                                 14).Z().poly()
                inner = P().M(-20, 8).Q(-16, -hgt * 0.45, -1, -hgt * 0.78).Q(18, -hgt * 0.4, 22, 8).Z().poly()
            shapes = self.surf([outer], c, "ears", 0.35)
            shapes += self.st.both([inner], c2, "ears", 0.2, shadow=False)[len(self.st.surface([inner], c2, "ears")[0]):]
            if sh == "tufted":
                shapes += self.st.line([(2, -80), (6, -112)], shade(c, -0.5), 5, "ears")
                shapes += self.st.line([(2, -80), (-6, -106)], shade(c, -0.5), 4, "ears")
            back.append(Group(shapes, m))
        return back, front

    def muzzle(self, rx, ry) -> list:
        out: list = []
        p = self.part("muzzle")
        if p is None:
            return out
        shape = p.shape if p.on else "none"
        c = p.color or mix(self.main, "#ffffff", 0.6)
        nc = p.color2 or "#2b2224"
        k = p.val("size", 100) / 100
        nk = p.val("nose", 100) / 100
        my = ry * 0.34
        if shape == "round":
            out += self.st.both([ellipse(0, my + 6, 46 * k, 34 * k, 32)], c, "muzzle", 0.2, shadow=False)
        elif shape == "snout":
            poly = P().M(-46 * k, my - 6).C(-50 * k, my + 30 * k, -20 * k, my + 44 * k, 0, my + 44 * k).C(
                20 * k, my + 44 * k, 50 * k, my + 30 * k, 46 * k, my - 6).Q(0, my - 26 * k, -46 * k, my - 6).Z().poly()
            out += self.st.both([poly], c, "muzzle", 0.2, shadow=False)
        elif shape == "flat":
            out += self.st.both([ellipse(-15 * k, my + 10, 20 * k, 16 * k, 22), ellipse(15 * k, my + 10, 20 * k, 16 * k, 22)],
                                c, "muzzle", 0.15, shadow=False)
        ny = my - (4 if shape != "snout" else 6)
        if self.sp in ("dog", "bear", "panda"):
            nose = [ellipse(0, ny, 15 * nk, 10 * nk, 20)]
        elif self.sp == "dragon":
            nose = [ellipse(-9 * nk, ny + 2, 4 * nk, 3 * nk, 10), ellipse(9 * nk, ny + 2, 4 * nk, 3 * nk, 10)]
        else:
            nose = [P().M(-11 * nk, ny - 5 * nk).Q(0, ny - 9 * nk, 11 * nk, ny - 5 * nk).Q(6 * nk, ny + 5 * nk, 0,
                                                                                      ny + 7 * nk).Q(-6 * nk, ny + 5 * nk,
                                                                                                     -11 * nk,
                                                                                                     ny - 5 * nk).Z().poly()]
        out += self.st.both(nose, nc, "muzzle", 0.2, shadow=False)
        if self.sp != "dragon":
            out.append(Shape([ellipse(-3 * nk, ny - 3 * nk, 3.2 * nk, 2.2 * nk, 10)], "#ffffff", None, 0, 0.7, True, "muzzle"))
        return out

    def whiskers(self, rx, ry) -> list:
        if not self.on("whiskers"):
            return []
        p = self.must("whiskers")
        c = p.color or "#ffffff"
        L = 56 * p.val("length", 100) / 100
        n = int(p.val("count", 3))
        out = []
        my = ry * 0.4
        for s in (-1, 1):
            for i in range(n):
                y = my + (i - (n - 1) / 2) * 9
                x0 = s * 36
                if p.shape == "curly":
                    pl = P().M(x0, y).Q(x0 + s * L * 0.6, y - 10 + i * 6, x0 + s * L, y + 4 + i * 4).done()[0]
                else:
                    pl = [(x0, y), (x0 + s * L, y - 6 + i * 6)]
                out += self.st.line(pl, c, 2.2, "whiskers")
        return out

    def head_pattern(self, poly, rx, ry) -> list:
        p = self.must("head")
        c2 = p.color2 or mix(self.main, "#ffffff", 0.6)
        out: list = []
        if p.pattern == "mask":
            if self.sp == "panda":
                for s in (-1, 1):
                    gap = 34 + self.ch.eyes.dx * 0.5
                    e = ellipse(s * gap, -6, 24, 30, 26)
                    e = [(s * gap + (x - s * gap) * math.cos(0.5 * s) - (y + 6) * math.sin(0.5 * s),
                          -6 + (x - s * gap) * math.sin(0.5 * s) + (y + 6) * math.cos(0.5 * s)) for x, y in e]
                    out.append(Shape([e], self.st.tone(c2), None, 0, 1, True, "head"))
            else:
                band = P().M(-rx * 1.6, ry * 0.08).Q(-rx * 0.3, ry * 0.05, 0, ry * 0.5).Q(rx * 0.3, ry * 0.05, rx * 1.6,
                                                                                       ry * 0.08).L(rx * 1.6, ry * 1.5).L(
                    -rx * 1.6, ry * 1.5).Z().poly()
                # нижняя светлая часть морды: пересечение головы с «чашей»
                for half in (rrect(-rx * 2, -ry * 2, 0.5, ry * 2, 0), rrect(-0.5, -ry * 2, rx * 2, ry * 2, 0)):
                    bowl = clip_convex(band, half)
                    pc = clip_convex(poly, bowl) if len(bowl) > 2 else []
                    if len(pc) > 2:
                        out.append(Shape([pc], self.st.tone(c2), None, 0, 1, True, "head"))
        elif p.pattern == "stripes":
            sc = shade(self.main, -0.32)
            for i, x in enumerate((-22, 0, 22)):
                h = 34 if i == 1 else 26
                out.append(Shape([[(x - 7, -ry * 0.98 + 6), (x + 7, -ry * 0.98 + 6), (x, -ry + h + 10)]], self.st.tone(sc),
                                 None, 0, 1, True, "head"))
            out += tabby([poly], self.st.tone(sc), "head", n=2, depth=0.16, seed=7)
        return out

    def tail(self, pose: Pose, base: tuple[float, float]) -> list:
        if not self.on("tail"):
            return []
        p = self.must("tail")
        c = p.color or self.body_c
        c2 = p.color2 or mix(c, "#ffffff", 0.75)
        L = 90 + 3.2 * p.val("length", 70)
        fluff = p.val("fluff", 85) / 100
        bend = p.val("bend", 18)
        bw = 8 + p.val("base", 40) * 0.22
        side_v = p.val("side")
        sgn = -1 if side_v < -30 else 1
        sway = pose.tail
        ang0 = 52 + sway
        if p.on_anim("droop", 0) and self.emo == "sad":
            ang0 += 70
        shape = p.shape
        if shape == "short":
            L *= 0.45
        tails = [0.0] if shape != "three" else [-26.0, 0.0, 26.0]
        out: list = []
        for off in tails:
            n = 28
            cen, wid = [], []
            x = y = 0.0
            a = math.radians(-90)
            step = L / n
            for i in range(n + 1):
                t = i / n
                cen.append((x, y))
                if shape in ("thin", "tuft"):
                    w = bw * 0.55 * (1 - 0.6 * t) + 2
                elif shape == "short":
                    w = bw * 0.6 + (22 + 30 * fluff) * math.sin(math.pi * min(1, t * 0.95)) ** 0.8
                else:
                    w = bw * (1 - t) * 0.6 + (10 + 46 * fluff) * math.sin(math.pi * t ** 0.85) ** 0.9 + 1
                wid.append(w)
                curv = math.radians(bend) * (2.2 if shape == "thin" else 1.6) * (0.4 + t)
                a += curv / n * 2.2
                x += math.cos(a) * step
                y += math.sin(a) * step
            m = mat_mul(translate(*base), mat_mul(scale(sgn, 1), rotate(ang0 + off)))
            full = strip_poly(cen, wid)
            under, over = self.st.surface([full], c, "tail", 0.3)
            n_fill = 1
            extra: list[Shape] = []
            tone = self.st.tone
            pat = p.pattern if shape != "ringed" else "rings"
            if p.grad:
                for j in range(8):
                    a0, a1 = p.grad_at / 100 - 0.25 + j * 0.0625, p.grad_at / 100 - 0.25 + (j + 1) * 0.0625
                    if a1 <= 0:
                        continue
                    extra.append(Shape([strip_poly(cen, wid, max(0, a0), 1.0)], tone(mix(c, c2, smooth((j + 1) / 8))),
                                       None, 0, 1, True, "tail"))
            if pat == "tip":
                extra.append(Shape([strip_poly(cen, wid, p.grad_at / 100 if p.grad_at > 5 else 0.66, 1.0)], tone(c2),
                                   None, 0, 1, True, "tail"))
            elif pat in ("rings", "stripes"):
                k = 5 if pat == "rings" else 7
                for j in range(1, k):
                    a0 = j / k
                    extra.append(Shape([strip_poly(cen, wid, a0, a0 + (0.5 if pat == "rings" else 0.35) / k)],
                                       tone(c2 if p.color2 else shade(c, -0.35)), None, 0, 1, True, "tail"))
            over = over[:n_fill] + extra + over[n_fill:]
            nodes = under + over
            if shape == "tuft":
                tx, ty = cen[-1]
                tuft = ellipse(tx, ty, 18 + 12 * fluff, 24 + 14 * fluff, 22)
                nodes += self.surf([tuft], c2 if pat == "tip" else shade(c, -0.25), "tail", 0.3)
            if self.on("crest") and self.sp == "dragon":
                spk = []
                for j in range(2, 8):
                    t = j / 9
                    i = int(t * n)
                    (x0, y0), (x1, y1) = cen[i], cen[min(n, i + 1)]
                    dx, dy = x1 - x0, y1 - y0
                    ln = math.hypot(dx, dy) or 1
                    nx, ny = -dy / ln, dx / ln
                    w = wid[i]
                    spk.append([(x0 + nx * w - dx * 0.6, y0 + ny * w - dy * 0.6), (x0 + nx * (w + 16), y0 + ny * (w + 16)),
                                (x0 + nx * w + dx * 0.6, y0 + ny * w + dy * 0.6)])
                nodes = self.surf(spk, self.col("crest", default=shade(c, -0.25)), "tail", shadow=False) + nodes
            if self.sp == "dragon" and shape in ("thin", "tuft"):
                tx, ty = cen[-1]
                (px, py) = cen[-3]
                ang = math.degrees(math.atan2(ty - py, tx - px)) + 90
                spade = [(-16, 6), (0, -26), (16, 6), (0, -2)]
                nodes += [Group(self.surf([spade], self.col("crest", default=shade(c, -0.25)), "tail", 0.2),
                                mat_mul(translate(tx, ty), rotate(ang)))]
            out.append(Group(nodes, m))
        return out

    def body_poly(self, shape: str, W: float, top: float, bot: float) -> Poly:
        h = bot - top
        if shape == "pear":
            sh, mid, hip = 0.55, 0.92, 1.05
        elif shape == "slim":
            sh, mid, hip = 0.66, 0.72, 0.8
        else:
            sh, mid, hip = 0.7, 1.0, 0.95
        p = P().M(CX - W * sh, top).C(CX - W * (sh + 0.2), top + h * 0.15, CX - W * mid, top + h * 0.35, CX - W * mid,
                                      top + h * 0.55)
        p.C(CX - W * hip, top + h * 0.85, CX - W * 0.6, bot, CX, bot)
        p.C(CX + W * 0.6, bot, CX + W * hip, top + h * 0.85, CX + W * mid, top + h * 0.55)
        p.C(CX + W * mid, top + h * 0.35, CX + W * (sh + 0.2), top + h * 0.15, CX + W * sh, top)
        p.Q(CX, top - h * 0.06, CX - W * sh, top)
        return p.poly()

    def build_animal(self, pose: Pose) -> list:
        st, ch = self.st, self.ch
        emo = self.emo
        hp = self.must("head")
        fur = self.must("fur")
        hk = 1.36 * hp.val("size", 100) / 100
        W = 100 * fur.val("width", 100) / 100
        legk = fur.val("legs", 100) / 100
        crouch = pose.crouch
        leg_len = 112 * legk * (1 - 0.45 * crouch)
        lift = -pose.lift
        body_bot = GROUND - 22 - leg_len + 34
        body_top = body_bot - 290
        hcy = body_top - 92
        m_all = translate(0, lift)
        m_up = mat_mul(m_all, translate(0, pose.body_dy * 0.6))
        nodes: list = []
        # свечение и крылья — позади всего
        nodes.append(Group(self.glow(CX, (hcy + GROUND) / 2, 230, 470, pose), m_all))
        nodes.append(Group(self.wings(CX, body_top + 40, W * 0.45, pose), m_up))
        nodes.append(Group(self.backpack(CX, body_top, W * 0.8, False), m_up))
        # хвост за телом
        side_v = self.v("tail", "side", 0)
        base = (CX + 30 + side_v * 0.25 * (1 if side_v >= -30 else -1) - (60 if side_v < -30 else 0), body_bot - 50)
        nodes.append(Group(self.tail(pose, base), m_up))
        # ноги
        paws = self.part("paws")
        pc = (paws.color if paws else None) or self.body_c
        pk = (paws.val("size", 100) / 100) if paws else 1.0
        legs, feet = [], []
        for s in (-1, 1):
            x = CX + s * W * 0.45
            top = body_bot - 50
            legs.append(capsule(x, top, x + s * (2 + 10 * crouch), GROUND - 26, 32, 27))
            feet.append(ellipse(x + s * 6, GROUND - 18, 38 * pk, 22 * pk, 28))
        lu, lo = st.surface(legs, self.body_c, "paws", 0.3)
        fu, fo = st.surface(feet, pc, "paws", 0.3)
        leg_nodes = lu + fu + lo + fo
        if paws and paws.shape in ("pads", "claws"):
            for f in feet:
                x0, y0, x1, y1 = bbox([f])
                cx_, cy_ = (x0 + x1) / 2, (y0 + y1) / 2
                for i in (-1, 0, 1):
                    if paws.shape == "pads":
                        leg_nodes += st.line([(cx_ + i * 12, cy_ - 4), (cx_ + i * 12, cy_ + 10)], shade(pc, -0.35), 2.5,
                                             "paws")
                    else:
                        leg_nodes.append(Shape([[(cx_ + i * 12 - 4, y1 - 4), (cx_ + i * 12 + 4, y1 - 4),
                                                 (cx_ + i * 12, y1 + 6)]], "#fbf7ef", None, 0, 1, True, "paws"))
        nodes.append(Group(leg_nodes, m_all))
        # туловище
        body = self.body_poly(fur.shape, W, body_top, body_bot)
        bu, bo = st.surface([body], self.body_c, "fur", 0.28)
        extra: list[Shape] = []
        c2 = fur.color2 or mix(self.body_c, "#ffffff", 0.6)
        if fur.grad:
            extra += gradient([body], st.tone(self.body_c), st.tone(c2), fur.grad_at / 100, "fur")
        if fur.pattern == "belly":
            belly = ellipse(CX, body_top + (body_bot - body_top) * 0.58, W * 0.55, (body_bot - body_top) * 0.38, 40)
            extra.append(Shape([belly], st.tone(c2), None, 0, 1, True, "fur"))
        elif fur.pattern == "stripes":
            extra += tabby([body], st.tone(shade(self.body_c, -0.32)), "fur", n=4, depth=0.3, seed=11)
        elif fur.pattern == "spots":
            extra += spots([body], st.tone(c2), "fur", W * 0.16, 6, seed=13)
        elif fur.pattern == "patches":
            band = clip_convex(body, rrect(0, body_top - 20, 512, body_top + (body_bot - body_top) * 0.36, 0))
            if len(band) > 2:
                extra.append(Shape([band], st.tone(c2), None, 0, 1, True, "fur"))
        if self.on("scales"):
            sp = self.must("scales")
            scol = sp.color or mix(c2, "#ffffff", 0.2)
            dens = sp.val("density", 60) / 100
            if sp.shape == "belly":
                y = body_top + (body_bot - body_top) * 0.32
                step = 26 - dens * 10
                while y < body_bot - 30:
                    hw = W * 0.42 * math.sin(math.pi * (y - body_top) / (body_bot - body_top)) ** 0.5
                    extra += st.line(P().M(CX - hw, y).Q(CX, y + 8, CX + hw, y).done()[0], shade(scol, -0.3), 2.2,
                                     "scales")
                    y += step
            else:
                extra += spots([body], st.tone(scol), "scales", 5 + 5 * (1 - dens), 0, seed=3, regular=True)
        bo = bo[:1] + extra + bo[1:]
        torso_nodes = bu + bo + self.shirt([body]) + self.backpack(CX, body_top, W * 0.8, True)
        nodes.append(Group(torso_nodes, m_up))
        # руки
        sh_y = body_top + 46
        arm_nodes = []
        for side, arm in ((-1, pose.arm_l), (1, pose.arm_r)):
            arm_nodes.append(self.limb(CX + side * (W * 0.62), sh_y, side, arm, 84, 76, 21, 18, self.body_c, pc,
                                       21 * pk, "paws", hand=paws.shape if paws else "mitten"))
        nodes.append(Group(arm_nodes, m_up))
        # голова
        neck_y = hcy + 92
        m_head = mat_mul(m_up, mat_mul(translate(CX, hcy + pose.head_dy), mat_mul(rotate(pose.head_rot, 0, neck_y - hcy),
                                                                                  scale(hk))))
        hpoly, rx, ry = self.head_poly(hp.shape, hp.val("cheeks", 50))
        back_ears, front_ears = self.ears(rx, ry, pose)
        head: list = list(back_ears)
        hu, ho = st.surface([hpoly], self.main, "head", 0.22)
        pat = self.head_pattern(hpoly, rx, ry)
        grad = gradient([hpoly], st.tone(self.main), st.tone(hp.color2 or shade(self.main, -0.2)), hp.grad_at / 100,
                        "head") if hp.grad else []
        head += self.horns(ry) + hu + ho[:1] + grad + pat + ho[1:]
        head += self.crest(ry)
        head += front_ears
        head += self.muzzle(rx, ry)
        head += self.whiskers(rx, ry)
        if self.sp not in ("dragon",):
            head += [Shape([ellipse(s * rx * 0.6, ry * 0.3, 15, 9, 20) for s in (-1, 1)], "#ff7d7d", None, 0, 0.2, True,
                           "head")]
        head += self.face(pose, emo, 1.0, eye_gap=38, eye_y=-10, mouth_y=ry * 0.34 + 34, brows=True)
        eyes_local = [(-(38 + ch.eyes.dx * 0.5), -10 + ch.eyes.dy * 0.6), (38 + ch.eyes.dx * 0.5, -10 + ch.eyes.dy * 0.6)]
        head += self.accessories(eyes_local, rx * 0.95, ry * 1.02)
        nodes.append(Group(head, m_head))
        nodes.append(Group(self.scarf(CX, body_top + 4, W * 0.62), m_up))
        return nodes

    # ---------------------------- робот ----------------------------
    def build_robot(self, pose: Pose) -> list:
        st = self.st
        emo = self.emo
        cp = self.must("chassis")
        sp = self.must("screen")
        lg = self.must("legs")
        jt = self.part("joints")
        metal = cp.color or "#cfd5dd"
        acc = cp.color2 or "#4c7dff"
        jc = (jt.color if jt else None) or shade(metal, -0.3)
        legk = lg.val("length", 100) / 100 if lg else 1.0
        leg_shape = lg.shape if lg else "legs"
        Wb = 104 * cp.val("width", 100) / 100
        Hb = 250 * cp.val("height", 100) / 100
        leg_len = {"legs": 150 * legk, "wheels": 70, "hover": 90, "tracks": 70}[leg_shape]
        hover_dy = 10 * math.sin(2 * math.pi * pose.phase) if leg_shape == "hover" else 0
        body_bot = GROUND - leg_len - pose.crouch * 50 + hover_dy
        body_top = body_bot - Hb
        hcy = body_top - 105
        m_all = translate(0, -pose.lift)
        m_up = mat_mul(m_all, translate(0, pose.body_dy * 0.5))
        nodes: list = [Group(self.wings(CX, body_top + 40, Wb * 0.6, pose), m_up),
                       Group(self.backpack(CX, body_top, Wb * 0.85, False), m_up)]
        # ноги / колёса
        low: list = []
        if leg_shape == "legs":
            segs, feet = [], []
            for s in (-1, 1):
                x = CX + s * Wb * 0.45
                segs.append(rrect(x - 17, body_bot - 10, x + 17, GROUND - 30, 12))
                feet.append(rrect(x - 36 + s * 6, GROUND - 40, x + 36 + s * 6, GROUND - 2, 14))
            u1, o1 = st.surface(segs, jc, "legs", 0.3)
            u2, o2 = st.surface(feet, lg.color or shade(metal, -0.15), "legs", 0.3)
            low += u1 + u2 + o1 + o2
            for s in (-1, 1):
                x = CX + s * Wb * 0.45
                low += self.surf([ellipse(x, (body_bot + GROUND) / 2 - 10, 22, 16, 20)], metal, "legs", shadow=False)
        elif leg_shape == "wheels":
            for s in (-1, 1):
                x = CX + s * Wb * 0.5
                low += self.surf([ellipse(x, GROUND - 40, 40, 40, 36)], lg.color or "#2f3640", "legs", 0.3)
                low += self.surf([ellipse(x, GROUND - 40, 16, 16, 20)], metal, "legs", shadow=False)
            low += self.surf([rrect(CX - Wb * 0.55, body_bot - 6, CX + Wb * 0.55, GROUND - 48, 10)], jc, "legs", 0.3)
        elif leg_shape == "tracks":
            low += self.surf([rrect(CX - Wb * 0.95, GROUND - 70, CX + Wb * 0.95, GROUND - 4, 32)], lg.color or "#2f3640",
                             "legs", 0.3)
            for i in range(5):
                x = CX - Wb * 0.7 + i * Wb * 0.35
                low += self.surf([ellipse(x, GROUND - 37, 18, 18, 18)], metal, "legs", shadow=False)
        else:  # hover
            c = self.col("lights", default="#5fe0ff")
            low.append(Shape([ellipse(CX, GROUND - 20, Wb * 0.9, 18, 30)], c, None, 0, 0.25, True, "legs"))
            low += self.surf([P().M(CX - Wb * 0.5, body_bot - 4).L(CX + Wb * 0.5, body_bot - 4).L(CX + Wb * 0.25, body_bot + 46)
                              .L(CX - Wb * 0.25, body_bot + 46).Z().poly()], jc, "legs", 0.3)
        nodes.append(Group(low, m_all))
        # корпус
        sh = cp.shape
        if sh == "box":
            body = rrect(CX - Wb, body_top, CX + Wb, body_bot, 16)
        elif sh == "capsule":
            body = rrect(CX - Wb * 0.85, body_top, CX + Wb * 0.85, body_bot, Wb * 0.85)
        elif sh == "barrel":
            body = P().M(CX - Wb * 0.8, body_top).Q(CX - Wb * 1.15, (body_top + body_bot) / 2, CX - Wb * 0.8, body_bot).L(
                CX + Wb * 0.8, body_bot).Q(CX + Wb * 1.15, (body_top + body_bot) / 2, CX + Wb * 0.8, body_top).Z().poly()
        else:
            body = rrect(CX - Wb, body_top, CX + Wb, body_bot, 46)
        tor = list(self.paint([body], metal, "chassis", cp, 0.28, pattern="stripes" if cp.pattern == "stripes" else "solid",
                              c2=acc))
        if cp.pattern == "panel":
            panel = rrect(CX - Wb * 0.55, body_top + Hb * 0.18, CX + Wb * 0.55, body_top + Hb * 0.62, 14)
            tor += self.surf([panel], shade(metal, -0.12), "chassis", shadow=False)
            for i, cc in enumerate(("#ff6b5a", "#f2c94c", acc)):
                tor += self.surf([ellipse(CX - Wb * 0.3 + i * Wb * 0.3, body_top + Hb * 0.52, 8, 8, 14)], cc, "chassis",
                                 shadow=False)
            tor += st.line([(CX - Wb * 0.4, body_top + Hb * 0.3), (CX + Wb * 0.1, body_top + Hb * 0.3)],
                           shade(metal, -0.4), 4, "chassis")
        elif cp.pattern == "rivets":
            for x in (CX - Wb * 0.8, CX + Wb * 0.8):
                for y in (body_top + 20, body_bot - 20):
                    tor.append(Shape([ellipse(x, y, 5, 5, 10)], shade(metal, -0.35), None, 0, 1, True, "chassis"))
        # подсветка
        if self.on("lights"):
            lp = self.must("lights")
            lc = lp.color or "#5fe0ff"
            pw = lp.val("power", 70) / 100
            puls = (0.6 + 0.4 * math.sin(2 * math.pi * pose.phase)) if lp.on_anim("pulse", 1) else 1.0
            if lp.shape == "chest":
                cxy = (CX, body_top + Hb * 0.4 if cp.pattern != "panel" else body_top + Hb * 0.4)
                tor.append(Shape([ellipse(cxy[0], cxy[1], 30, 30, 30)], lc, None, 0, 0.25 * pw * puls, True, "lights"))
                tor += self.surf([ellipse(cxy[0], cxy[1], 15, 15, 20)], mix(lc, "#ffffff", 0.3 * puls), "lights",
                                 shadow=False)
            elif lp.shape == "stripe":
                tor += self.surf([rrect(CX - Wb * 0.7, body_top + Hb * 0.72, CX + Wb * 0.7, body_top + Hb * 0.8, 6)],
                                 mix(lc, "#ffffff", 0.3 * puls), "lights", shadow=False)
        nodes.append(Group(tor + self.shirt([body]) + self.backpack(CX, body_top, Wb * 0.85, True), m_up))
        # руки
        thick = (jt.val("thick", 100) / 100) if jt else 1.0
        arm_nodes = []
        for side, arm in ((-1, pose.arm_l), (1, pose.arm_r)):
            px = CX + side * (Wb * (0.95 if sh != "capsule" else 0.82))
            g = self.limb(px, body_top + 34, side, arm, 80, 74, 13 * thick, 12 * thick, jc, metal, 20, "joints",
                          stick=(jt and jt.shape == "spring"))
            arm_nodes.append(g)
            arm_nodes.append(tag(Group(self.surf([ellipse(0, 0, 20, 20, 20)], shade(metal, -0.1), "joints", shadow=False),
                                       translate(px, body_top + 34)), "joints"))
        nodes.append(Group(arm_nodes, m_up))
        # шея и голова
        neck = rrect(CX - 22, hcy + 60, CX + 22, body_top + 8, 6)
        nodes.append(Group(self.surf([neck], jc, "joints", 0.2, shadow=False), m_up))
        hk = sp.val("size", 100) / 100
        m_head = mat_mul(m_up, mat_mul(translate(CX, hcy + pose.head_dy), mat_mul(rotate(pose.head_rot, 0, 70), scale(hk))))
        head: list = []
        ssh = sp.shape
        hc = sp.color or mix(metal, "#ffffff", 0.2)
        scr = sp.color2 or "#1d2a38"
        if ssh == "round":
            outer, inner, rx, ry = ellipse(0, 0, 100, 96, 48), ellipse(0, 4, 76, 66, 40), 100, 96
        elif ssh == "visor":
            outer, inner, rx, ry = rrect(-110, -86, 110, 86, 70), rrect(-92, -36, 92, 40, 36), 110, 86
        elif ssh == "tv":
            outer, inner, rx, ry = rrect(-118, -84, 118, 84, 22), rrect(-92, -62, 92, 62, 18), 118, 84
        else:
            outer, inner, rx, ry = rrect(-118, -82, 118, 82, 40), rrect(-96, -60, 96, 62, 28), 118, 82
        # антенна
        if self.on("antenna"):
            ap = self.must("antenna")
            alen = 70 * ap.val("length", 100) / 100
            bob = 10 * math.sin(2 * math.pi * pose.phase) if ap.on_anim("bob", 1) else 0
            ac = ap.color or "#ff5a4e"
            xs = (-30, 30) if ap.shape == "double" else (0,)
            for x in xs:
                m = mat_mul(translate(x, -ry + 4), rotate(bob + x * 0.3))
                if ap.shape == "zigzag":
                    zz = [(0, 0)] + [((8 if i % 2 else -8), -alen * (i + 1) / 5) for i in range(5)]
                    ant = st.line(zz, jc, 5, "antenna")
                else:
                    ant = st.line([(0, 0), (0, -alen)], jc, 6, "antenna")
                r = 13 if ap.shape != "bulb" else 17
                ant += self.surf([ellipse(0, -alen - r * 0.7, r, r, 20)], ac, "antenna", 0.25)
                if ap.shape == "bulb":
                    ant.append(Shape([ellipse(0, -alen - r * 0.7, r * 1.9, r * 1.9, 24)], ac, None, 0, 0.2, True, "antenna"))
                head.append(Group(ant, m))
        head += self.horns(ry)
        if ssh == "tv":
            for s in (-1, 1):
                head += self.surf([rrect(s * rx - 12, -20, s * rx + 12, 20, 6)], shade(hc, -0.2), "screen", shadow=False)
        else:
            for s in (-1, 1):
                head += self.surf([ellipse(s * rx, 0, 16, 26, 20)], acc, "screen", 0.2)
        head += self.paint([outer], hc, "screen", sp, 0.22, pattern="solid", c2=sp.color2)
        head += self.surf([inner], scr, "screen", 0.12, shadow=False)
        head.append(Shape([P().M(-rx * 0.6, -ry * 0.55).Q(-rx * 0.2, -ry * 0.75, rx * 0.25, -ry * 0.6).done()[0]], None,
                          "#ffffff", 4, 0.35, False, "screen"))
        if self.on("lights") and self.must("lights").shape == "ears":
            lc = self.must("lights").color or "#5fe0ff"
            for s in (-1, 1):
                head.append(Shape([ellipse(s * rx, 0, 10, 16, 16)], lc, None, 0, 0.95, True, "lights"))
        head += self.face(pose, emo, 1.0, eye_gap=40, eye_y=-6, mouth_y=30, brows=False, glow=True)
        head += self.accessories([(-40, -6), (40, -6)], rx * 0.92, ry)
        nodes.append(Group(head, m_head))
        nodes.append(Group(self.scarf(CX, body_top + 4, Wb * 0.62), m_up))
        return nodes

    # ---------------------------- одно тело с лицом ----------------------------
    def mono_shape(self) -> tuple[list[Poly], float, float, float, float, list]:
        """(полигоны тела, центр лица x/y, полуширина, низ тела, детали поверх)."""
        pid = self.main_pid
        p = self.must(pid)
        wk = p.val("width", 100) / 100
        hk = p.val("height", 100) / 100
        top = 300.0 + (1 - hk) * 260
        bot = 840.0
        H = bot - top
        W = 120 * wk
        extras: list = []
        if pid == "vessel":
            sh = p.shape
            if sh == "takeaway":
                poly = [(CX - W * 1.05, top), (CX + W * 1.05, top), (CX + W * 0.8, bot), (CX - W * 0.8, bot)]
                poly = rrect_like(poly, 14)
            elif sh == "mug":
                poly = rrect(CX - W, top + 40, CX + W, bot, 34)
            elif sh == "glass":
                poly = rrect(CX - W * 0.82, top - 20, CX + W * 0.82, bot, 18)
            else:
                poly = rrect(CX - W * 1.05, top + 50, CX + W * 1.05, bot, 70)
            face_y = top + H * (0.27 if p.pattern == "sleeve" else 0.42)
            return [poly], CX, face_y, W, bot, extras
        if pid == "book":
            sh = p.shape
            th = {"hard": 26, "soft": 10, "thick": 48}[sh]
            poly = rrect(CX - W, top, CX + W, bot, 12 if sh != "soft" else 6)
            pages = rrect(CX - W + 10, top + 10, CX + W + th * 0.6, bot + th * 0.35, 8)
            return [poly], CX + 6, top + H * 0.45, W, bot, [("pages", pages, th)]
        if pid == "phone":
            sh = p.shape
            poly = rrect(CX - W * 0.9, top - 30, CX + W * 0.9, bot, 46 if sh == "modern" else 30)
            return [poly], CX, top + H * 0.42, W * 0.9, bot, extras
        if pid == "ghost":
            sh = p.shape
            W = 118 * wk
            if sh == "sheet":
                pp = P().M(CX - W, top + W).C(CX - W, top - 20, CX + W, top - 20, CX + W, top + W).L(CX + W * 1.08, bot - 30)
                for i in range(4):
                    x1 = CX + W * 1.08 - (i + 1) * W * 2.16 / 4
                    pp.Q(x1 + W * 0.27, bot + 20, x1, bot - 30)
                pp.Z()
            elif sh == "flame":
                pp = P().M(CX, top - 60).C(CX + W * 0.5, top + 40, CX + W * 1.1, top + H * 0.45, CX + W * 0.9, bot - 80)
                pp.Q(CX + W * 0.5, bot + 10, CX, bot).Q(CX - W * 0.5, bot + 10, CX - W * 0.9, bot - 80)
                pp.C(CX - W * 1.1, top + H * 0.45, CX - W * 0.2, top + 80, CX - W * 0.15, top + 30).Q(CX - W * 0.05, top - 20, CX,
                                                                                                    top - 60).Z()
            else:  # wisp
                pp = P().M(CX - W, top + W).C(CX - W, top - 20, CX + W, top - 20, CX + W, top + W)
                pp.C(CX + W * 1.05, top + H * 0.7, CX + W * 0.6, bot - 20, CX + W * 0.95, bot + 40)
                pp.Q(CX + W * 0.2, bot + 10, CX - W * 0.2, bot - 30).Q(CX - W * 0.6, bot + 10, CX - W * 0.9, bot - 40)
                pp.C(CX - W * 1.05, top + H * 0.6, CX - W, top + H * 0.4, CX - W, top + W).Z()
            return [pp.poly()], CX, top + W * 0.95, W, bot, extras
        # blob
        sh = p.shape
        fluff = p.val("fluff", 40) / 100
        W = 130 * wk
        cy = (top + bot) / 2
        ry = H / 2
        pts = []
        n = 120
        for i in range(n):
            a = 2 * math.pi * i / n
            ca, sa = math.cos(a), math.sin(a)
            if sh == "tall":
                rx_, ry_ = W * 0.85, ry
            elif sh == "wide":
                rx_, ry_ = W * 1.2, ry * 0.8
            else:
                rx_, ry_ = W, ry * 0.92
            x, y = rx_ * ca, ry_ * sa
            if sh == "drop" and sa < 0:
                x *= 1 + sa * 0.75
                y *= 1.15
            if sh == "cloud":
                y += 0
                bump = 0.08 * abs(math.sin(a * 4))
                x *= 1 + bump
                y *= 1 + bump
            if fluff > 0.05:
                f = 1 + fluff * 0.045 * math.sin(a * 22)
                x *= f
                y *= f
            pts.append((CX + x, cy + y + (ry - ry_)))
        return [pts], CX, cy - ry * 0.12, W, bot, extras

    def build_mono(self, pose: Pose) -> list:
        st = self.st
        emo = self.emo
        pid = self.main_pid
        mp = self.must(pid)
        polys, fx, fy, W, bot, extras = self.mono_shape()
        lp = self.part("limbs")
        limb_shape = lp.shape if lp else "sticks"
        floating = pid == "ghost"
        legk = lp.val("length", 100) / 100 if lp else 1.0
        leg_len = 0.0 if floating else 110 * legk
        thick = (lp.val("thick", 100) / 100) if lp else 1.0
        # тело стоит на ногах: поднимаем всё на (рост ног - 130) от исходного низа
        float_dy = 14 * math.sin(2 * math.pi * pose.phase) if floating and mp.on_anim("float", 1) else 0
        y_shift = (GROUND - leg_len - 20) - bot - pose.crouch * 40 + float_dy - (30 if floating else 0)
        m_all = translate(0, -pose.lift)
        breath = 1 + pose.body_dy * 0.004
        m_body = mat_mul(m_all, mat_mul(translate(0, y_shift), scale(1.0, breath, CX, bot)))
        nodes: list = []
        _, _, _, by1 = bbox(polys)
        x0, y0, x1, y1 = bbox(polys)
        nodes.append(Group(self.glow(CX, (y0 + y1) / 2, (x1 - x0) * 0.75, (y1 - y0) * 0.65, pose), m_body))
        nodes.append(Group(self.wings(CX, y0 + (y1 - y0) * 0.3, W * 0.6, pose), m_body))
        nodes.append(Group(self.backpack(CX, y0 + (y1 - y0) * 0.25, W * 0.8, False), m_body))
        # ноги
        lc = (lp.color if lp else None) or shade(self.main, -0.45)
        gc = (lp.color2 if lp else None) or "#ffffff"
        if not floating and limb_shape != "none":
            low: list = []
            for s in (-1, 1):
                x = CX + s * W * 0.42
                if limb_shape == "noodle":
                    low += self.surf([capsule(x, bot - 20, x + s * 4, GROUND - 22, 14 * thick, 12 * thick)], lc, "limbs", 0.3)
                else:
                    low += st.line([(x, bot - 6), (x + s * 3, GROUND - 22)], lc, 9 * thick, "limbs")
                shoe_c = gc if limb_shape == "gloves" else shade(lc, -0.1)
                low += self.surf([ellipse(x + s * 12, GROUND - 16, 30, 17, 24)], shoe_c, "limbs", 0.3)
            nodes.append(Group(low, mat_mul(m_all, translate(0, y_shift - ((GROUND - leg_len - 20) - bot)))))
        # ручка кружки — позади
        body_nodes: list = []
        if pid == "vessel" and self.on("handle"):
            hp_ = self.must("handle")
            hkk = hp_.val("size", 100) / 100
            hcx = CX + W * (0.95 if mp.shape != "takeaway" else 0.92)
            ring = ellipse(hcx + 20 * hkk, fy + 10, 46 * hkk, 64 * hkk, 40) if hp_.shape == "round" else \
                rrect(hcx - 10, fy - 56 * hkk, hcx + 64 * hkk, fy + 76 * hkk, 26)
            ring = ring + ring[:2]
            ow = getattr(st, "outline_w", 0.0)
            if ow:
                body_nodes += st.line(ring, st.line_color(self.main) if st.id != "comic" else "#141416", 26 + ow * 2,
                                      "handle")
            body_nodes += st.line(ring, st.tone(shade(self.main, -0.12)), 26, "handle")
        for kind, poly, th in extras:
            if kind == "pages":
                body_nodes += self.surf([poly], self.col("book", "color2", "#fbf6ea"), "book", 0.2)
                for i in range(3):
                    body_nodes += st.line([(x1 + 4 + i * th * 0.18, y0 + 18), (x1 + 4 + i * th * 0.18, y1 + th * 0.28)],
                                          shade(self.col("book", "color2", "#fbf6ea"), -0.18), 1.6, "book")
        # тело
        pat = mp.pattern
        c2 = mp.color2
        if pid == "vessel" and pat == "sleeve":
            u, o = st.surface(polys, self.main, pid, 0.26)
            band = [q for q in (clip_convex(pp, rrect(0, y0 + (y1 - y0) * 0.5, 512, y0 + (y1 - y0) * 0.8, 0)) for pp in polys)
                    if len(q) > 2]
            ex = [Shape(band, st.tone(c2 or "#8a5a3a"), None, 0, 1, True, pid)] if band else []
            if mp.grad:
                ex = gradient(polys, st.tone(self.main), st.tone(c2 or "#8a5a3a"), mp.grad_at / 100, pid) + ex
            body_nodes += u + o[:len(polys)] + ex + o[len(polys):]
        elif pid == "book" and pat == "band":
            u, o = st.surface(polys, self.main, pid, 0.26)
            band = [q for q in (clip_convex(pp, rrect(0, y0 + (y1 - y0) * 0.72, 512, y0 + (y1 - y0) * 0.8, 0)) for pp in polys)
                    if len(q) > 2]
            spine = [q for q in (clip_convex(pp, rrect(0, 0, x0 + 26, 1024, 0)) for pp in polys) if len(q) > 2]
            ex = [Shape(spine, st.tone(shade(self.main, -0.25)), None, 0, 1, True, pid)]
            if band:
                ex.append(Shape(band, st.tone("#f2c94c"), None, 0, 1, True, pid))
            if mp.grad:
                ex = gradient(polys, st.tone(self.main), st.tone(c2 or shade(self.main, 0.3)), mp.grad_at / 100, pid) + ex
            body_nodes += u + o[:len(polys)] + ex + o[len(polys):]
        elif pid in ("blob",) and pat == "belly":
            u, o = st.surface(polys, self.main, pid, 0.26)
            belly = ellipse(CX, y0 + (y1 - y0) * 0.68, W * 0.6, (y1 - y0) * 0.26, 36)
            ex = [Shape([belly], st.tone(c2 or mix(self.main, "#ffffff", 0.5)), None, 0, 1, True, pid)]
            if mp.grad:
                ex = gradient(polys, st.tone(self.main), st.tone(c2 or "#ffffff"), mp.grad_at / 100, pid) + ex
            body_nodes += u + o[:len(polys)] + ex + o[len(polys):]
        else:
            body_nodes += self.paint(polys, self.main, pid, mp, 0.26,
                                     pattern=pat if pat in ("stripes", "dots", "spots") else "solid",
                                     c2=c2 if pat in ("stripes", "dots", "spots") else (c2 if mp.grad else None))
        if pid == "phone":
            sh = mp.shape
            scr = rrect(x0 + 14, y0 + 30, x1 - 14, y1 - (60 if sh == "classic" else 24), 34 if sh == "modern" else 10)
            body_nodes += self.surf([scr], self.col("phone", "color2", "#4c7dff"), "phone", 0.15, shadow=False)
            body_nodes += st.line([(CX - 26, y0 + 15), (CX + 26, y0 + 15)], shade(self.main, -0.5), 5, "phone")
            if sh == "classic":
                body_nodes += self.surf([ellipse(CX, y1 - 30, 16, 16, 18)], shade(self.main, 0.15), "phone", shadow=False)
            if sh == "fold":
                body_nodes += st.line([(x0, (y0 + y1) / 2 + 60), (x1, (y0 + y1) / 2 + 60)], shade(self.main, -0.4), 4,
                                      "phone")
        if pid == "vessel" and mp.shape == "glass":
            body_nodes.append(Shape([P().M(x0 + 18, y0 + 30).L(x0 + 30, y1 - 40).done()[0]], None, "#ffffff", 6, 0.5, False,
                                    pid))
        # крышка и пар
        top_nodes: list = []
        if pid == "vessel" and self.on("lid"):
            lpp = self.must("lid")
            lcol = lpp.color or "#3b2a22"
            if mp.shape == "takeaway" or mp.shape == "jar":
                if lpp.shape == "dome":
                    top_nodes += self.surf([P().M(x0 - 6, y0 + 2).C(x0 + 10, y0 - 70, x1 - 10, y0 - 70, x1 + 6, y0 + 2).Z().poly()],
                                           lcol, "lid", 0.25)
                elif lpp.shape == "cream":
                    blobs = [ellipse(CX + dx, y0 - 10 - dy, r, r * 0.85, 22) for dx, dy, r in
                             ((-60, 0, 38), (0, 6, 46), (60, 0, 38), (-28, 40, 32), (28, 40, 32), (0, 70, 24))]
                    top_nodes += self.surf(blobs, lcol, "lid", 0.25)
                top_nodes += self.surf([rrect(x0 - 12, y0 - 26, x1 + 12, y0 + 8, 12)], lcol, "lid", 0.25)
                top_nodes += self.surf([rrect(x0 + 8, y0 - 40, x1 - 8, y0 - 20, 8)], shade(lcol, 0.15), "lid", shadow=False)
            else:
                # кружка/стакан без «с собой» — крышка показывает напиток
                drink = ellipse(CX, y0 + (40 if mp.shape == "mug" else -20) + 6, W * 0.86, 18, 30)
                top_nodes += self.surf([drink], lcol, "lid", 0.2, shadow=False)
        if pid == "vessel" and self.on("steam"):
            spp = self.must("steam")
            scol = spp.color or "#ffffff"
            sk = spp.val("size", 100) / 100
            drift = 8 * math.sin(2 * math.pi * pose.phase) if spp.on_anim("drift", 1) else 0
            ytop = y0 - (40 if self.on("lid") else 0)
            xs = (0,) if spp.shape in ("swirl", "heart") else (-40, 0, 40)
            for x in xs:
                if spp.shape == "heart":
                    hy = ytop - 90 * sk
                    hrt = P().M(CX, hy + 22).C(CX - 40, hy - 6, CX - 18, hy - 36, CX, hy - 16).C(CX + 18, hy - 36, CX + 40, hy - 6,
                                                                                            CX, hy + 22).Z().poly()
                    top_nodes += st.line(hrt + [hrt[0]], scol, 6, "steam", alpha=0.85)
                    continue
                pl = P().M(CX + x, ytop - 12).C(CX + x + 26 + drift, ytop - 40 * sk, CX + x - 26 - drift, ytop - 70 * sk,
                                                CX + x + drift * 0.5, ytop - 110 * sk).done()[0]
                top_nodes += st.line(pl, scol, 11, "steam", alpha=0.9)
        nodes.append(Group(body_nodes + top_nodes + self.shirt(polys) + self.backpack(CX, y0 + (y1 - y0) * 0.25, W * 0.8, True),
                           m_body))
        # руки
        if limb_shape != "none":
            arm_nodes = []
            ay = y0 + (y1 - y0) * (0.5 if pid not in ("ghost",) else 0.45)
            for side, arm in ((-1, pose.arm_l), (1, pose.arm_r)):
                px = self.edge_x(polys, ay, side)
                if limb_shape == "noodle":
                    arm_nodes.append(self.limb(px, ay, side, arm, 74, 66, 13 * thick, 11 * thick, lc, lc if pid != "ghost"
                                               else self.main, 15, "limbs"))
                else:
                    arm_nodes.append(self.limb(px, ay, side, arm, 72, 64, 8 * thick, 8 * thick, lc,
                                               gc if limb_shape == "gloves" else lc, 15 if limb_shape == "gloves" else 11,
                                               "limbs", stick=True))
            nodes.append(Group(arm_nodes, m_body))
        # лицо
        stp = self.part("sticker")
        fk = (stp.val("size", 100) / 100) if stp else 1.0
        fdy = (stp.val("y") if stp else 0.0)
        face_k = {"vessel": 1.4, "book": 1.4, "phone": 1.3, "ghost": 1.3, "blob": 1.35}.get(pid, 1.2) * fk
        m_face = mat_mul(m_body, mat_mul(translate(fx, fy + fdy + pose.head_dy), mat_mul(rotate(pose.head_rot * 0.6),
                                                                                         scale(face_k))))
        face: list = []
        if stp and stp.shape in ("circle", "label"):
            sc = stp.color or "#ffffff"
            pad = ellipse(0, 12, 92, 84, 40) if stp.shape == "circle" else rrect(-100, -50, 100, 78, 18)
            face += self.surf([pad], sc, "sticker", 0.15, shadow=False)
        face += self.horns(100 if pid in ("blob", "ghost") else 90) if pid in ("blob", "ghost") else []
        face += tag([Shape([ellipse(s * 58, 30, 14, 8, 18) for s in (-1, 1)], "#ff7d7d", None, 0, 0.22, True, "sticker")],
                    "sticker")
        face += self.face(pose, emo, 1.0, eye_gap=34, eye_y=-4, mouth_y=34, brows=True)
        face += self.accessories([(-34, -4), (34, -4)], 96, 96)
        if pid in ("blob", "ghost"):
            nodes.append(Group(face, m_face))
        else:
            nodes.append(Group(face, m_face))
        nodes.append(Group(self.scarf(CX, y0 + (y1 - y0) * (0.72 if pid != "blob" else 0.62), W * 0.7), m_body))
        if pid in ("vessel", "book", "phone"):
            pass
        return nodes

    def edge_x(self, polys: list[Poly], y: float, side: int) -> float:
        from .paint import _scan
        xs = []
        for p in polys:
            xs += _scan(p, y)
        if not xs:
            return CX + side * 100
        return (min(xs) + 4) if side < 0 else (max(xs) - 4)


def rrect_like(poly: Poly, r: float) -> Poly:
    """Скруглить углы четырёхугольника."""
    out: Poly = []
    n = len(poly)
    for i in range(n):
        p0, p1, p2 = poly[i - 1], poly[i], poly[(i + 1) % n]
        d1 = math.dist(p0, p1) or 1
        d2 = math.dist(p1, p2) or 1
        a = (p1[0] + (p0[0] - p1[0]) * r / d1, p1[1] + (p0[1] - p1[1]) * r / d1)
        b = (p1[0] + (p2[0] - p1[0]) * r / d2, p1[1] + (p2[1] - p1[1]) * r / d2)
        for k in range(6):
            t = k / 5
            out.append(((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * p1[0] + t * t * b[0],
                        (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * p1[1] + t * t * b[1]))
    return out
