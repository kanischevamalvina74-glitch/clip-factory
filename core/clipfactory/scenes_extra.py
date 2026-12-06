"""Шаблоны сцен для галереи «Шаблоны» редактора: кинетические титры, сравнение, до/после,
статистика, таймлайн, викторина, мем, факт дня, шаг туториала.

Рисуются так же, как базовые шаблоны в render.py: функция (d, ctx, scene, t, ga) на прозрачном
слое 1080×1920 в единицах ctx.u(). Подключаются в render.TEMPLATE_DRAW.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path

from .render import (Ctx, _a, clamp, draw_icon, draw_lines, ease_back, ease_out, main_text, parse_bar, prog, rgb)
from .script import Scene
from .textlayout import fit_text, get_font, wrap

YELLOW = (255, 212, 59)
INK = (17, 17, 17)

_MONO = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", "C:/Windows/Fonts/consolab.ttf",
         "C:/Windows/Fonts/consola.ttf", "/System/Library/Fonts/Menlo.ttc"]


@lru_cache(maxsize=1)
def mono_path() -> str | None:
    return next((p for p in _MONO if Path(p).is_file()), None)


def mono_font(size: int):
    p = mono_path()
    return get_font(size, 600, p) if p else get_font(size, 600)


def _speech(s: Scene) -> str:
    return (s.voiceover or s.text or "").strip()


def _split_pair(s: str | None, default=("А", "Б")) -> tuple[str, str]:
    if s and "|" in s:
        a, b = s.split("|", 1)
        return a.strip()[:24] or default[0], b.strip()[:24] or default[1]
    if s and re.search(r"\s(vs|против|или)\s", s, re.I):
        a, b = re.split(r"\s(?:vs|против|или)\s", s, maxsplit=1, flags=re.I)
        return a.strip()[:24], b.strip()[:24]
    return default


# ---------- кинетические титры ----------
def tpl_kinetic(d, ctx: Ctx, s: Scene, t: float, ga: float):
    """Слова сцены по одному: текущее — крупно, ключевое (самое длинное) — на жёлтой плашке."""
    words = [w for w in re.split(r"\s+", s.text or "") if w]
    if not words:
        return
    key = max(words, key=len)
    per = max(0.28, (max(1.5, s.duration_s) - 0.3) / len(words))
    k = min(len(words) - 1, int(max(0.0, t - 0.1) / per))
    w = words[k].upper()
    p = prog(t, 0.1 + k * per, 0.22)
    sc = 0.7 + 0.3 * ease_back(p)
    size = max(8, int(ctx.u(150) * sc))
    f = get_font(size, 900, ctx.font_path)
    while f.getlength(w) > ctx.w * 0.86 and size > ctx.u(50):
        size = int(size * 0.9)
        f = get_font(size, 900, ctx.font_path)
    cy = ctx.h * 0.46
    tw = f.getlength(w)
    if words[k] == key:
        pad = ctx.u(26)
        d.rounded_rectangle((ctx.w / 2 - tw / 2 - pad, cy - size * 0.62, ctx.w / 2 + tw / 2 + pad, cy + size * 0.62),
                            radius=ctx.u(14), fill=YELLOW + (_a(ga * clamp(p * 2)),))
        d.text((ctx.w / 2, cy), w, font=f, fill=INK + (_a(ga),), anchor="mm")
    else:
        d.text((ctx.w / 2, cy), w, font=f, fill=ctx.text + (_a(ga * clamp(p * 2)),), anchor="mm",
               stroke_width=ctx.u(4), stroke_fill=(0, 0, 0, _a(0.6 * ga)))
    # предыдущее и следующее слово — мелко, для ритма
    small = get_font(ctx.u(48), 700, ctx.font_path)
    if k > 0:
        d.text((ctx.w / 2, cy - ctx.u(190)), words[k - 1].upper(), font=small, fill=ctx.muted + (_a(0.55 * ga),),
               anchor="mm")
    if s.subtext:
        f2, lines, lh = fit_text(s.subtext, ctx.u(860), ctx.u(200), ctx.u(44), weight=500, path=ctx.font_path)
        draw_lines(d, ctx, lines, f2, lh, ctx.w / 2, ctx.h * 0.62, ctx.muted, ga * ease_out(prog(t, 0.4, 0.5)))
    # точки-слова: «по одному слову»
    n = min(len(words), 14)
    r = ctx.u(7)
    x0 = ctx.w / 2 - (n - 1) * r * 1.6
    for i in range(n):
        col = ctx.accent if i == min(k, n - 1) else ctx.muted
        d.ellipse((x0 + i * r * 3.2 - r, ctx.h * 0.7 - r, x0 + i * r * 3.2 + r, ctx.h * 0.7 + r),
                  fill=col + (_a(ga * (1 if i <= k else 0.35)),))


# ---------- сравнение ----------
def tpl_compare(d, ctx: Ctx, s: Scene, t: float, ga: float):
    a_name, b_name = _split_pair(s.subtext, ("А", "Б"))
    items = s.items or []
    left = [re.sub(r"^\s*(а|a|1|л)\s*:\s*", "", x, flags=re.I) for x in items if re.match(r"^\s*(а|a|1|л)\s*:", x, re.I)]
    right = [re.sub(r"^\s*(б|b|2|п)\s*:\s*", "", x, flags=re.I) for x in items if re.match(r"^\s*(б|b|2|п)\s*:", x, re.I)]
    if not left and not right:
        half = (len(items) + 1) // 2
        left, right = items[:half], items[half:]
    bottom = main_text(d, ctx, s.text, "fade", t, 150, 940, 200, 72, ga=ga)
    top = max(bottom + ctx.u(40), ctx.u(360))
    colw = ctx.w / 2
    cols = [(0, (37, 54, 120), a_name, left), (colw, (120, 40, 36), b_name, right)]
    for ci, (x0, col, name, lst) in enumerate(cols):
        p = ease_out(prog(t, 0.2 + ci * 0.2, 0.5))
        d.rectangle((x0, top + ctx.u(60) * (1 - p), x0 + colw, ctx.h * 0.92), fill=col + (_a(0.85 * p * ga),))
        f = get_font(ctx.u(64), 900, ctx.font_path)
        d.text((x0 + colw / 2, top + ctx.u(70)), name.upper(), font=f, fill=(255, 255, 255, _a(p * ga)), anchor="mm")
        lf = get_font(ctx.u(40), 600, ctx.font_path)
        y = top + ctx.u(520)
        for i, it in enumerate(lst[:4]):
            pi = ease_out(prog(t, 0.8 + i * 0.3 + ci * 0.15, 0.4))
            for ln in wrap("• " + it, lf, colw - ctx.u(80))[:2]:
                d.text((x0 + ctx.u(40), y), ln, font=lf, fill=(240, 240, 245, _a(pi * ga)), anchor="la")
                y += ctx.u(52)
            y += ctx.u(26)
    # «VS»
    p = ease_back(prog(t, 0.5, 0.5))
    r = ctx.u(86) * max(0.0, p)
    cy = top + ctx.u(330)
    if r > 2:
        d.ellipse((ctx.w / 2 - r, cy - r, ctx.w / 2 + r, cy + r), fill=YELLOW + (_a(ga),))
        d.text((ctx.w / 2, cy), "VS", font=get_font(max(6, int(r * 0.8)), 900, ctx.font_path), fill=INK + (_a(ga),),
               anchor="mm")


# ---------- до / после ----------
def tpl_before_after(d, ctx: Ctx, s: Scene, t: float, ga: float):
    a_name, b_name = _split_pair(s.subtext, ("ДО", "ПОСЛЕ"))
    items = s.items or []
    before = items[0] if items else ""
    after = items[1] if len(items) > 1 else s.text
    main_text(d, ctx, s.text, "fade", t, 150, 940, 200, 72, ga=ga)
    y0, y1 = ctx.u(420), ctx.u(1560)
    k = 0.15 + 0.7 * ease_out(prog(t, 0.6, max(0.8, s.duration_s * 0.5)))
    split = y0 + (y1 - y0) * k
    d.rounded_rectangle((ctx.u(80), y0, ctx.w - ctx.u(80), y1), radius=ctx.u(28), fill=(70, 74, 84, _a(ga)))
    d.rounded_rectangle((ctx.u(80), y0, ctx.w - ctx.u(80), split), radius=ctx.u(28), fill=(46, 120, 130, _a(ga)))
    # «до» — серые блоки, «после» — тёплые
    if y1 - split > ctx.u(380):
        d.rounded_rectangle((ctx.u(170), split + ctx.u(90), ctx.u(620), min(y1 - ctx.u(40), split + ctx.u(330))),
                            radius=ctx.u(16), fill=(110, 112, 120, _a(ga)))
    if split - y0 > ctx.u(360):
        d.rounded_rectangle((ctx.u(200), y0 + ctx.u(150), ctx.u(640), min(split - ctx.u(60), y0 + ctx.u(420))),
                            radius=ctx.u(16), fill=(255, 205, 110, _a(ga)))
        d.rounded_rectangle((ctx.u(450), y0 + ctx.u(260), ctx.u(900), min(split - ctx.u(40), y0 + ctx.u(520))),
                            radius=ctx.u(16), fill=(255, 128, 100, _a(ga)))
    d.rectangle((ctx.u(80), split - ctx.u(5), ctx.w - ctx.u(80), split + ctx.u(5)), fill=(255, 255, 255, _a(ga)))
    r = ctx.u(30)
    d.ellipse((ctx.w / 2 - r, split - r, ctx.w / 2 + r, split + r), fill=(255, 255, 255, _a(ga)))
    tag = get_font(ctx.u(40), 800, ctx.font_path)
    for txt, y in ((b_name, y0 + ctx.u(30)), (a_name, y1 - ctx.u(90))):
        tw = tag.getlength(txt.upper())
        d.rounded_rectangle((ctx.u(110), y, ctx.u(110) + tw + ctx.u(40), y + ctx.u(62)), radius=ctx.u(8),
                            fill=(255, 255, 255, _a(ga)))
        d.text((ctx.u(130), y + ctx.u(31)), txt.upper(), font=tag, fill=INK + (_a(ga),), anchor="lm")
    f = get_font(ctx.u(44), 600, ctx.font_path)
    if after:
        draw_lines(d, ctx, wrap(after, f, ctx.u(820))[:2], f, ctx.u(54), ctx.w / 2, ctx.u(1610), ctx.text,
                   ga * ease_out(prog(t, 1.0, 0.5)))
    if before and k < 0.5:
        draw_lines(d, ctx, wrap(before, f, ctx.u(760))[:2], f, ctx.u(54), ctx.w / 2, y1 - ctx.u(300),
                   (230, 230, 235), ga * (1 - k * 1.6))


# ---------- статистика ----------
_NUMRX = re.compile(r"(-?\d+(?:[.,]\d+)?)\s*(%|₽|\$|к|k|млн|тыс)?", re.I)


def tpl_stat(d, ctx: Ctx, s: Scene, t: float, ga: float):
    src = f"{s.text} {s.subtext or ''}"
    m = _NUMRX.search(src)
    value = float(m.group(1).replace(",", ".")) if m else 0.0
    unit = (m.group(2) or "") if m else ""
    label = s.subtext if s.subtext and (not m or m.group(0) not in s.subtext) else s.text
    if m and label == s.text:
        label = (s.text.replace(m.group(0), "").strip(" :—-") or s.text)
    hf = get_font(ctx.u(40), 800, ctx.font_path)
    d.text((ctx.u(100), ctx.u(330)), "СТАТИСТИКА", font=hf, fill=YELLOW + (_a(ga),), anchor="la")
    p = ease_out(prog(t, 0.2, min(1.6, s.duration_s * 0.5)))
    shown = value * p
    txt = f"{shown:.0f}" if float(value).is_integer() else f"{shown:.1f}"
    bf = get_font(ctx.u(300), 900, ctx.font_path)
    d.text((ctx.u(90), ctx.u(400)), txt, font=bf, fill=(255, 255, 255, _a(ga)), anchor="la")
    if unit:
        uf = get_font(ctx.u(120), 900, ctx.font_path)
        d.text((ctx.u(100) + bf.getlength(txt), ctx.u(560)), unit, font=uf, fill=ctx.accent + (_a(ga),), anchor="la")
    lf, lines, lh = fit_text(label, ctx.u(860), ctx.u(260), ctx.u(54), weight=600, path=ctx.font_path)
    draw_lines(d, ctx, lines, lf, lh, 0, ctx.u(760), ctx.muted, ga * ease_out(prog(t, 0.5, 0.5)), align="left",
               x_left=ctx.u(100))
    # растущий график
    bars = [parse_bar(x)[1] for x in (s.items or [])] or [18, 26, 30, 42, 55, 70, 88]
    vmax = max(1.0, max(abs(b) for b in bars))
    n = len(bars[:8])
    bw = ctx.u(820) / (n * 1.4)
    base = ctx.u(1640)
    for i, b in enumerate(bars[:8]):
        pi = ease_out(prog(t, 0.4 + i * 0.12, 0.6))
        hgt = ctx.u(560) * abs(b) / vmax * pi
        x = ctx.u(110) + i * bw * 1.4
        col = (91, 227, 142) if i == n - 1 else (52, 92, 70)
        d.rounded_rectangle((x, base - hgt, x + bw, base), radius=ctx.u(6), fill=col + (_a(ga),))


# ---------- таймлайн ----------
def tpl_timeline(d, ctx: Ctx, s: Scene, t: float, ga: float):
    bottom = main_text(d, ctx, s.text.upper(), "fade", t, 220, 900, 200, 70, ga=ga)
    items = s.items or ([s.subtext] if s.subtext else [])
    top = max(bottom + ctx.u(80), ctx.u(420))
    x = ctx.u(170)
    n = max(1, min(6, len(items)))
    step = min(ctx.u(240), (ctx.u(1700) - top) / n)
    lp = ease_out(prog(t, 0.2, 0.4 + 0.35 * n))
    d.rectangle((x - ctx.u(4), top, x + ctx.u(4), top + (n - 0.5) * step * lp), fill=(90, 94, 104, _a(ga)))
    yf = get_font(ctx.u(64), 900, ctx.font_path)
    sf = get_font(ctx.u(40), 500, ctx.font_path)
    for i, it in enumerate(items[:6]):
        p = ease_out(prog(t, 0.35 + i * 0.35, 0.45))
        if p <= 0:
            break
        y = top + i * step
        m = re.match(r"^\s*([^:—–-]{1,14})\s*[:—–-]\s*(.+)$", it)
        year, desc = (m.group(1), m.group(2)) if m else (it, "")
        last = i == min(len(items), 6) - 1
        r = ctx.u(22)
        d.ellipse((x - r, y - r + ctx.u(36), x + r, y + r + ctx.u(36)),
                  fill=(YELLOW if last else (150, 154, 164)) + (_a(p * ga),))
        d.text((x + ctx.u(70) - ctx.u(40) * (1 - p), y), year, font=yf, fill=(255, 255, 255, _a(p * ga)), anchor="la")
        if desc:
            d.text((x + ctx.u(70), y + ctx.u(84)), wrap(desc, sf, ctx.u(760))[0], font=sf,
                   fill=ctx.muted + (_a(p * ga),), anchor="la")


# ---------- опрос / викторина ----------
def tpl_quiz(d, ctx: Ctx, s: Scene, t: float, ga: float):
    bottom = main_text(d, ctx, s.text, "pop", t, 260, 900, 380, 84, ga=ga)
    opts = (s.items or ["Да", "Нет"])[:4]
    ans = (s.subtext or "").strip().lower()
    correct = next((i for i, o in enumerate(opts) if ans and (o.lower() == ans or ans in ("abcd"[i], "абвг"[i],
                                                                                            str(i + 1)))), None)
    reveal_at = max(1.6, s.duration_s * 0.62)
    y = max(bottom + ctx.u(90), ctx.u(760))
    of = get_font(ctx.u(52), 700, ctx.font_path)
    for i, o in enumerate(opts):
        p = ease_out(prog(t, 0.3 + i * 0.18, 0.4))
        on = correct == i and t >= reveal_at
        col = (91, 227, 142) if on else (52, 58, 84)
        x0, x1 = ctx.u(110) + ctx.u(60) * (1 - p), ctx.w - ctx.u(110)
        d.rounded_rectangle((x0, y, x1, y + ctx.u(120)), radius=ctx.u(18), fill=col + (_a(p * ga),))
        d.text((x0 + ctx.u(44), y + ctx.u(60)), "ABCD"[i], font=of, fill=((17, 40, 20) if on else (150, 160, 200))
               + (_a(p * ga),), anchor="lm")
        d.text((x0 + ctx.u(120), y + ctx.u(60)), wrap(o, of, ctx.u(700))[0], font=of,
               fill=((10, 30, 15) if on else (240, 242, 248)) + (_a(p * ga),), anchor="lm")
        y += ctx.u(150)
    # таймер ответа
    left = reveal_at - t
    if left > 0:
        n = int(math.ceil(left))
        tf = get_font(ctx.u(150), 900, ctx.font_path)
        d.text((ctx.u(110), ctx.h - ctx.u(220)), str(min(9, n)), font=tf, fill=YELLOW + (_a(ga),), anchor="lm")
        frac = left - math.floor(left)
        r = ctx.u(70)
        cx, cy = ctx.u(330), ctx.h - ctx.u(220)
        d.arc((cx - r, cy - r, cx + r, cy + r), -90, -90 + 360 * frac, fill=YELLOW + (_a(ga),), width=ctx.u(12))


# ---------- мем ----------
def tpl_meme(d, ctx: Ctx, s: Scene, t: float, ga: float):
    band = ctx.u(330)
    d.rectangle((0, 0, ctx.w, band), fill=(10, 10, 12, _a(ga)))
    d.rectangle((0, ctx.h - band, ctx.w, ctx.h), fill=(10, 10, 12, _a(ga)))
    p = ease_out(prog(t, 0.0, 0.3))
    f, lines, lh = fit_text(s.text.upper(), ctx.u(960), band - ctx.u(80), ctx.u(84), min_size=ctx.u(36), weight=900,
                            path=ctx.font_path)
    top = (band - len(lines) * lh) / 2
    draw_lines(d, ctx, lines, f, lh, ctx.w / 2, top, (255, 255, 255), p * ga)
    if s.subtext:
        p2 = ease_out(prog(t, max(0.8, s.duration_s * 0.5), 0.3))
        f, lines, lh = fit_text(s.subtext.upper(), ctx.u(960), band - ctx.u(80), ctx.u(72), min_size=ctx.u(32),
                                weight=900, path=ctx.font_path)
        draw_lines(d, ctx, lines, f, lh, ctx.w / 2, ctx.h - band + (band - len(lines) * lh) / 2, (255, 255, 255),
                   p2 * ga)
    pi = ease_back(prog(t, 0.15, 0.6))
    if pi > 0:
        draw_icon(d, ctx, s.icon or "star", ctx.w / 2, ctx.h / 2, ctx.u(220) * pi, clamp(pi) * ga,
                  rot=0.2 * math.sin(t * 2.4))


# ---------- факт дня ----------
def tpl_fact(d, ctx: Ctx, s: Scene, t: float, ga: float):
    p = ease_out(prog(t, 0.0, 0.5))
    x0, y0, x1, y1 = ctx.u(70), ctx.u(260) + ctx.u(60) * (1 - p), ctx.w - ctx.u(70), ctx.u(1660)
    d.rounded_rectangle((x0, y0, x1, y1), radius=ctx.u(34), fill=YELLOW + (_a(p * ga),))
    hf = get_font(ctx.u(46), 800, ctx.font_path)
    d.text((x0 + ctx.u(60), y0 + ctx.u(80)), "ЗНАЕТЕ ЛИ ВЫ?", font=hf, fill=(90, 70, 0, _a(p * ga)), anchor="la")
    f, lines, lh = fit_text(s.text.upper(), ctx.u(820), ctx.u(560), ctx.u(104), min_size=ctx.u(40), weight=900,
                            path=ctx.font_path)
    pa = ease_out(prog(t, 0.25, 0.5))
    draw_lines(d, ctx, lines, f, lh, 0, y0 + ctx.u(180), INK, pa * ga, align="left", x_left=x0 + ctx.u(60))
    if s.subtext:
        sf, sl, slh = fit_text(s.subtext, ctx.u(820), ctx.u(260), ctx.u(46), weight=500, path=ctx.font_path)
        draw_lines(d, ctx, sl, sf, slh, 0, y0 + ctx.u(200) + len(lines) * lh + ctx.u(40), (60, 50, 10),
                   ga * ease_out(prog(t, 0.7, 0.5)), align="left", x_left=x0 + ctx.u(60))
    pi = ease_back(prog(t, 0.5, 0.6))
    if pi > 0:
        draw_icon(d, ctx, s.icon or "bolt", x1 - ctx.u(190), y1 - ctx.u(210), ctx.u(120) * pi, clamp(pi) * ga)


# ---------- шаг туториала ----------
def step_lines(s: Scene) -> list[str]:
    if s.items:
        return s.items[:5]
    if s.subtext:
        return [s.subtext]
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+", s.voiceover or "") if x.strip()][:3] or [s.text]


def draw_window(d, ctx: Ctx, box, lines: list[str], t: float, ga: float, start: float = 0.3, cps: float = 26.0):
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=ctx.u(22), fill=(24, 26, 32, _a(ga)), outline=(58, 62, 74, _a(ga)),
                        width=max(1, ctx.u(2)))
    for i, c in enumerate(((255, 95, 87), (254, 188, 46), (40, 200, 64))):
        r = ctx.u(11)
        cx = x0 + ctx.u(40) + i * ctx.u(36)
        d.ellipse((cx - r, y0 + ctx.u(34) - r, cx + r, y0 + ctx.u(34) + r), fill=c + (_a(ga),))
    f = mono_font(ctx.u(40))
    lh = ctx.u(58)
    y = y0 + ctx.u(90)
    budget = int(max(0.0, t - start) * cps)
    for i, ln in enumerate(lines):
        prefix = "$ " if i == 0 else "  "
        txt = prefix + ln
        shown = txt[:max(0, budget)]
        budget -= len(txt)
        col = (127, 209, 160) if i == 0 else (200, 204, 214)
        for wl in wrap(shown, f, (x1 - x0) - ctx.u(80))[:3] if shown else []:
            if y > y1 - lh:
                break
            d.text((x0 + ctx.u(40), y), wl, font=f, fill=col + (_a(ga),), anchor="la")
            y += lh
        if budget < 0:
            if int(t * 2) % 2 == 0:  # мигающий курсор
                d.rectangle((x0 + ctx.u(40), y, x0 + ctx.u(62), y + ctx.u(44)), fill=(200, 204, 214, _a(ga)))
            break
    else:
        d.text((x0 + ctx.u(40), y + ctx.u(6)), "✓ готово", font=f, fill=(120, 124, 136, _a(ga)), anchor="la")


def draw_arrow(d, ctx: Ctx, start, end, p: float, color, ga: float):
    """Изогнутая стрелка, «прорисовывается» за p∈[0,1]."""
    (sx, sy), (ex, ey) = start, end
    cx, cy = (sx + ex) / 2 + (ey - sy) * 0.35, (sy + ey) / 2 - (ex - sx) * 0.35
    pts = []
    n = 24
    for k in range(int(n * clamp(p)) + 1):
        u = k / n
        pts.append(((1 - u) ** 2 * sx + 2 * (1 - u) * u * cx + u * u * ex,
                    (1 - u) ** 2 * sy + 2 * (1 - u) * u * cy + u * u * ey))
    if len(pts) >= 2:
        d.line(pts, fill=color + (_a(ga),), width=ctx.u(12), joint="curve")
    if p >= 0.98:
        ang = math.atan2(ey - pts[-2][1], ex - pts[-2][0])
        L = ctx.u(46)
        for da in (2.6, -2.6):
            d.line([(ex, ey), (ex + L * math.cos(ang + da), ey + L * math.sin(ang + da))], fill=color + (_a(ga),),
                   width=ctx.u(12))


def tpl_step(d, ctx: Ctx, s: Scene, t: float, ga: float):
    f = get_font(ctx.u(64), 900, ctx.font_path)
    lines = wrap(s.text.upper(), f, ctx.u(760))[:3]
    p = ease_out(prog(t, 0, 0.4))
    draw_lines(d, ctx, lines, f, ctx.u(74), 0, ctx.u(230), ctx.text, p * ga, align="left", x_left=ctx.u(220))
    r = ctx.u(48)
    d.ellipse((ctx.u(100), ctx.u(236), ctx.u(100) + 2 * r, ctx.u(236) + 2 * r), fill=ctx.accent + (_a(p * ga),))
    d.text((ctx.u(100) + r, ctx.u(236) + r), "›", font=get_font(ctx.u(60), 900, ctx.font_path),
           fill=(255, 255, 255, _a(p * ga)), anchor="mm")
    top = ctx.u(260) + len(lines) * ctx.u(74) + ctx.u(60)
    box = (ctx.u(80), top, ctx.w - ctx.u(80), top + ctx.u(560))
    draw_window(d, ctx, box, step_lines(s), t, ga)
    draw_arrow(d, ctx, (ctx.w * 0.78, box[3] + ctx.u(330)), (ctx.w * 0.62, box[3] + ctx.u(40)),
               ease_out(prog(t, 1.0, 0.5)), (255, 98, 70), ga)


EXTRA_DRAW = {"kinetic": tpl_kinetic, "compare": tpl_compare, "before_after": tpl_before_after, "stat": tpl_stat,
              "timeline": tpl_timeline, "quiz": tpl_quiz, "meme": tpl_meme, "fact": tpl_fact, "step": tpl_step}
EXTRA_ANIM = {k: "fade" for k in EXTRA_DRAW}

__all__ = ["EXTRA_DRAW", "EXTRA_ANIM", "draw_window", "draw_arrow", "mono_font", "step_lines", "YELLOW", "INK", "rgb"]

# Регистрация галереи в render. Нужна, когда ЭТОТ модуль импортируют первым:
# render в этот момент не смог забрать EXTRA_* (он импортирует нас в середине
# себя, см. try/except у render.py) и оставил словари пустыми. При обычном
# порядке импорта render уже сделал то же самое, а dict.update идемпотентен.
from . import render as _render  # noqa: E402 — импорт в хвосте и есть точка разрыва цикла

_render.TEMPLATE_DRAW.update(EXTRA_DRAW)
_render.DEFAULT_ANIM.update(EXTRA_ANIM)
