"""Макеты сцен «Карта шагов» (step_map) и «Сетка карточек» (card_grid).

Рисуются так же, как остальные шаблоны: функция (d, ctx, scene, t, ga) на прозрачном слое кадра
в единицах ctx.u(). Раскладка считается от ctx.w × ctx.h, поэтому макеты работают и в 9:16, и в
квадрате 1:1, и в 16:9 (и в уменьшенной области форматов «Разговорный», «Сплит-экран», «Туториал»).
Подключаются в render.TEMPLATE_DRAW (см. хвост модуля и try/except в render.py).

Синхронизация с озвучкой: шаги появляются, когда голос до них доходит. Время берётся из
ctx.speech (render_video кладёт туда начало и длину голоса сцены и, если есть, время слов по
распознаванию речи); без него — оценка по длине текста, как у субтитров без распознавания.
"""
from __future__ import annotations

import math
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

from .render import Ctx, _a, clamp, draw_icon, draw_lines, ease_back, ease_out, prog
from .script import ICONS, Scene, speech_text
from .textlayout import fit_text, get_font

INK = (17, 17, 17)
WHITE = (255, 255, 255)


# ---------- общие помощники ----------
def on_color(c: tuple[int, int, int]) -> tuple[int, int, int]:
    """Цвет текста поверх заливки c: тёмный на светлом, белый на тёмном (контраст по яркости)."""
    lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    return INK if lum > 150 else WHITE


def mix(a: tuple[int, int, int], b: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    k = clamp(k)
    return (int(a[0] + (b[0] - a[0]) * k), int(a[1] + (b[1] - a[1]) * k), int(a[2] + (b[2] - a[2]) * k))


def fit_block(text: str, max_w: float, max_h: float, start: int, min_size: int, weight: int,
              path: Optional[str]) -> tuple[ImageFont.FreeTypeFont, list[str], float]:
    """fit_text + обрезка: если даже на минимальном размере не влезло — лишние строки убираются,
    последняя заканчивается многоточием. Текст никогда не вылезает за рамку."""
    f, lines, lh = fit_text(text, max_w, max_h, max(min_size, start), min_size=min_size, weight=weight,
                            path=path)
    fit_n = max(1, int(max_h // lh)) if lh > 0 else 1
    if len(lines) > fit_n:
        lines = lines[:fit_n]
        last = lines[-1].rstrip(" ,.;:—-")
        while last and f.getlength(last + "…") > max_w:
            last = last[:-1].rstrip()
        lines[-1] = last + "…"
    return f, lines, lh


def _block_h(lines: list[str], lh: float) -> float:
    return len(lines) * lh


Block = tuple[ImageFont.FreeTypeFont, list[str], float]


def fit_group(entries: list[tuple[str, Optional[str], float, float]], ctx: Ctx, title: tuple[int, int],
              sub: tuple[int, int], title_share: float = 0.58, gap: float = 0.0) -> list[tuple[Block, Optional[Block]]]:
    """Заголовки и подписи нескольких пунктов одним размером шрифта, чтобы шаги/карточки не прыгали по
    размеру. Общий размер — по самому длинному пункту, но не мельче 80 % стартового: пункт-исключение
    уменьшается сам, а не тянет за собой остальные. entries: (заголовок, подпись, ширина, высота)."""
    t_start, t_min = title
    s_start, s_min = sub

    def t_box(e):
        return e[3] * (title_share if e[1] else 1.0)

    t_size = min(int(fit_block(e[0], e[2], t_box(e), t_start, t_min, 800, ctx.font_path)[0].size) for e in entries)
    t_size = max(t_size, min(t_start, int(t_start * 0.8)))
    titles = [fit_block(e[0], e[2], t_box(e), t_size, t_min, 800, ctx.font_path) for e in entries]
    rest = [e[3] - _block_h(tb[1], tb[2]) - gap for e, tb in zip(entries, titles)]
    subs_ok = [bool(e[1]) and r >= s_min * 1.1 for e, r in zip(entries, rest)]
    sizes = [int(fit_block(e[1] or "", e[2], r, s_start, s_min, 500, ctx.font_path)[0].size)
             for e, r, ok in zip(entries, rest, subs_ok) if ok]
    s_size = max(min(sizes), int(s_start * 0.8)) if sizes else s_start
    out: list[tuple[Block, Optional[Block]]] = []
    for e, tb, r, ok in zip(entries, titles, rest, subs_ok):
        sb = fit_block(e[1] or "", e[2], r, s_size, s_min, 500, ctx.font_path) if ok else None
        out.append((tb, sb))
    return out


def header(d, ctx: Ctx, s: Scene, t: float, ga: float, box: tuple[float, float, float, float],
           align: str = "left") -> float:
    """Заголовок сцены (s.text) и подпись (s.subtext) в рамке box. Возвращает нижнюю границу."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    p = ease_out(prog(t, 0.0, 0.45))
    tf, tl, tlh = fit_block(s.text, w, h * (0.68 if s.subtext else 1.0), ctx.u(84), ctx.u(34), 900, ctx.font_path)
    dy = ctx.u(30) * (1 - p)
    cx = (x0 + x1) / 2
    draw_lines(d, ctx, tl, tf, tlh, cx, y0 + dy, ctx.text, p * ga, align=align, x_left=x0)
    bottom = y0 + _block_h(tl, tlh)
    if s.subtext:
        pa = ease_out(prog(t, 0.25, 0.45))
        sf, sl, slh = fit_block(s.subtext, w, max(ctx.u(40), y1 - bottom - ctx.u(12)), ctx.u(44), ctx.u(26), 500,
                                ctx.font_path)
        draw_lines(d, ctx, sl, sf, slh, cx, bottom + ctx.u(12), ctx.muted, pa * ga, align=align, x_left=x0)
        bottom += ctx.u(12) + _block_h(sl, slh)
    return bottom


def layout_scale(w: float, h: float) -> float:
    """Масштаб единиц ctx.u() для области w×h: вертикальная 9:16 — по ширине (1080 = 1),
    квадрат и горизонталь — по короткой стороне."""
    return w / 1080 if w <= h * 0.6 else min(w, h) / 1080


def margins(ctx: Ctx) -> tuple[float, float]:
    """Поля по бокам и сверху: доля короткой стороны кадра."""
    short = min(ctx.w, ctx.h)
    return short * 0.075, short * 0.09


# ---------- время шагов по озвучке ----------
def _norm(w: str) -> str:
    w = re.sub(r"[^\wЁё]", "", w.lower()).replace("ё", "е")
    return w[:5] if len(w) > 5 else w   # основа: «установи» / «установите» → «устан»


def step_times(ctx: Ctx, s: Scene, n: int, labels: list[str]) -> list[float]:
    """Когда в сцене появляется каждый из n пунктов (с начала сцены, секунды).

    1) Есть время слов (распознавание речи) — момент первого слова пункта в озвучке.
    2) Нет — позиция пункта в тексте озвучки, пересчитанная во время голоса (как субтитры без распознавания).
    3) Пункт в озвучке не найден — равные доли окна голоса. Порядок всегда по возрастанию."""
    info = ctx.speech.get(id(s)) if ctx.speech else None
    if info is not None:
        v0, vdur, words = info
    else:
        v0, vdur, words = 0.15, max(0.6, s.duration_s - 0.55), None
    v0 = max(0.0, v0)
    vdur = max(0.3, vdur)
    speech = speech_text(s)
    even = [v0 + 0.2 + vdur * 0.85 * i / max(1, n) for i in range(n)]
    found: list[Optional[float]] = []
    if words:
        keys = [_norm(w) for w, _a0, _b0 in words]
        pos = 0
        for lab in labels:
            hit = None
            for lw in (_norm(x) for x in lab.split() if len(_norm(x)) >= 3):
                if lw in keys[pos:]:
                    k = keys.index(lw, pos)
                    hit, pos = v0 + words[k][1], k + 1
                    break
            found.append(hit)
    elif speech:
        low = speech.lower().replace("ё", "е")
        pos = 0
        for lab in labels:
            hit = None
            for lw in (_norm(x) for x in lab.split() if len(_norm(x)) >= 3):
                k = low.find(lw, pos)
                if k >= 0:
                    hit, pos = v0 + vdur * k / max(1, len(low)), k + len(lw)
                    break
            found.append(hit)
    else:
        found = [None] * n
    out: list[float] = []
    for i in range(n):
        x = found[i] if i < len(found) and found[i] is not None else even[i]
        assert x is not None
        if out:
            x = max(x, out[-1] + 0.25)  # не раньше предыдущего и не слипаются
        out.append(min(max(x, 0.35 if i == 0 else 0.0), max(0.4, s.duration_s - 0.3)))
    return out


# ---------- эмодзи и картинки ----------
_EMOJI_FONTS = ["C:/Windows/Fonts/seguiemj.ttf", "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
                "/usr/share/fonts/noto/NotoColorEmoji.ttf", "/usr/share/fonts/google-noto-emoji/NotoColorEmoji.ttf",
                "/System/Library/Fonts/Apple Color Emoji.ttc"]


@lru_cache(maxsize=1)
def emoji_font_path() -> Optional[str]:
    env = os.environ.get("CLIPFACTORY_EMOJI_FONT", "").strip()
    cand = ([env] if env else []) + _EMOJI_FONTS
    return next((p for p in cand if Path(p).is_file()), None)


@lru_cache(maxsize=128)
def emoji_image(ch: str, size: int) -> Optional[Image.Image]:
    """Цветной эмодзи картинкой size×size или None (нет шрифта эмодзи или в нём нет такого знака).

    Растровые шрифты (Noto Color Emoji, Apple) открываются только своим размером — пробуем несколько."""
    path = emoji_font_path()
    if not path or size < 4:
        return None
    for fs in (109, 160, 96, 128, 64, size):
        try:
            f = ImageFont.truetype(path, fs)
        except OSError:
            continue
        im = Image.new("RGBA", (fs * 2, fs * 2), (0, 0, 0, 0))
        try:
            ImageDraw.Draw(im).text((fs // 2, fs // 2), ch, font=f, embedded_color=True)
        except (OSError, ValueError):
            continue
        bb = im.getbbox()
        if not bb:
            return None
        im = im.crop(bb)
        k = size / max(im.width, im.height)
        return im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.Resampling.LANCZOS)
    return None


@lru_cache(maxsize=32)
def _image_cover(path: str, mtime: float, w: int, h: int, radius: int) -> Optional[Image.Image]:
    try:
        src = Image.open(path).convert("RGBA")
    except (OSError, ValueError):
        return None
    k = max(w / src.width, h / src.height)
    src = src.resize((max(w, int(src.width * k + 0.5)), max(h, int(src.height * k + 0.5))),
                     Image.Resampling.LANCZOS)
    x, y = (src.width - w) // 2, (src.height - h) // 2
    src = src.crop((x, y, x + w, y + h))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(src, (0, 0), mask)
    return out


# Папки, откуда можно читать картинки карточек (ядро регистрирует свою uploads/). Пусто — без ограничений
# (тесты, рендер вне ядра). Так путь в сценарии не может указать на чужой файл на сервере веб-версии.
IMAGE_DIRS: list[Path] = []


def allow_image_dir(p: Path) -> None:
    rp = Path(p).resolve()
    if rp not in IMAGE_DIRS:
        IMAGE_DIRS.append(rp)


def image_allowed(p: Path) -> bool:
    if not IMAGE_DIRS:
        return True
    rp = p.resolve()
    return any(rp.is_relative_to(d) for d in IMAGE_DIRS)


def card_image(path: Optional[str], w: int, h: int, radius: int) -> Optional[Image.Image]:
    """Картинка карточки, обрезанная «по заполнению» в скруглённую рамку; None — нет файла или не картинка."""
    if not path or w < 2 or h < 2:
        return None
    p = Path(path)
    try:
        if not p.is_file() or not image_allowed(p):
            return None
        return _image_cover(str(p), p.stat().st_mtime, int(w), int(h), int(radius))
    except OSError:
        return None


def _paste_alpha(d: ImageDraw.ImageDraw, im: Image.Image, x: float, y: float, alpha: float) -> None:
    """Вклеивает RGBA-картинку в слой, на котором рисует d, с общей прозрачностью alpha."""
    layer: Image.Image = d._image  # слой, на котором рисует ImageDraw
    if alpha < 1:
        im = im.copy()
        im.putalpha(im.getchannel("A").point(lambda v: int(v * clamp(alpha))))
    layer.alpha_composite(im, (int(x), int(y)))


def draw_badge(d, ctx: Ctx, icon: Optional[str], title: str, cx: float, cy: float, size: float, alpha: float) -> None:
    """Значок карточки: фигура из ICONS, цветной эмодзи или первая буква заголовка в кружке."""
    r = size / 2
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=ctx.accent + (_a(0.18 * alpha),))
    if icon and icon in ICONS:
        draw_icon(d, ctx, icon, cx, cy, r * 0.55, alpha)
        return
    if icon:
        em = emoji_image(icon, int(size * 0.62))
        if em is not None:
            _paste_alpha(d, em, cx - em.width / 2, cy - em.height / 2, alpha)
            return
    letter = (re.sub(r"[^\wЁё]", "", icon or "") or re.sub(r"[^\wЁё]", "", title) or "•")[:1].upper()
    d.ellipse((cx - r * 0.78, cy - r * 0.78, cx + r * 0.78, cy + r * 0.78), fill=ctx.accent + (_a(alpha),))
    d.text((cx, cy), letter, font=get_font(max(6, int(size * 0.42)), 900, ctx.font_path),
           fill=on_color(ctx.accent) + (_a(alpha),), anchor="mm")


# ---------- «Карта шагов» ----------
def tpl_step_map(d, ctx: Ctx, s: Scene, t: float, ga: float):
    """3–6 пронумерованных шагов на дорожке. Шаг появляется, когда озвучка до него доходит;
    текущий — крупнее, с акцентной плашкой; пройденные остаются приглушёнными, дорожка заполняется."""
    steps = list(s.steps or [])[:6]
    if not steps:
        return
    n = len(steps)
    mx, my = margins(ctx)
    landscape = ctx.w > ctx.h * 1.5   # шаги в ряд — только в явно горизонтальной области (16:9)
    head_h = ctx.h * (0.2 if landscape else 0.17)
    bottom = header(d, ctx, s, t, ga, (mx, my, ctx.w - mx, my + head_h))
    times = step_times(ctx, s, n, [p.title for p in steps])
    cur = max((i for i in range(n) if t >= times[i]), default=-1)
    track_w = max(2, ctx.u(10) if not landscape else int(min(ctx.w, ctx.h) * 0.01))
    if landscape:
        _step_map_row(d, ctx, steps, times, cur, t, ga, (mx, bottom + my * 0.8, ctx.w - mx, ctx.h - my), track_w)
    else:
        _step_map_column(d, ctx, steps, times, cur, t, ga, (mx, bottom + my * 0.7, ctx.w - mx, ctx.h - my * 1.2),
                         track_w)


def _node(d, ctx: Ctx, i: int, cx: float, cy: float, r: float, state: str, p: float, ga: float) -> None:
    """Кружок с номером шага. state: current / done / next."""
    if state == "current":
        glow = r * (1.35 + 0.06 * math.sin(p * 6.0))
        d.ellipse((cx - glow, cy - glow, cx + glow, cy + glow), fill=ctx.accent + (_a(0.25 * ga * p),))
        fill = ctx.accent
    elif state == "done":
        fill = mix(ctx.accent, ctx.dark, 0.45)
    else:
        fill = mix(ctx.muted, ctx.dark, 0.55)
    rr = r * (0.6 + 0.4 * ease_back(p)) if state != "next" else r
    d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=fill + (_a(ga * (p if state != "next" else 0.9)),))
    nf = get_font(max(6, int(rr * 1.05)), 900, ctx.font_path)
    d.text((cx, cy), str(i + 1), font=nf, fill=on_color(fill) + (_a(ga * (p if state != "next" else 0.9)),),
           anchor="mm")


def _step_map_column(d, ctx: Ctx, steps, times, cur: int, t: float, ga: float, box, track_w: int) -> None:
    x0, y0, x1, y1 = box
    n = len(steps)
    row = (y1 - y0) / n
    r = min(ctx.u(46), row * 0.3)
    cx = x0 + r * 1.3
    tx = cx + r * 1.6
    tw = x1 - tx
    ys = [y0 + row * (i + 0.5) for i in range(n)]
    # дорожка: пунктир на весь путь, поверх — сплошная акцентная до текущего шага
    for k in range(int((ys[-1] - ys[0]) // (track_w * 3)) + 1):
        yy = ys[0] + k * track_w * 3
        d.rectangle((cx - track_w / 2, yy, cx + track_w / 2, yy + track_w * 1.6),
                    fill=ctx.muted + (_a(0.35 * ga),))
    if cur >= 0:
        p = ease_out(prog(t, times[cur], 0.45))
        y_to = ys[cur - 1] + (ys[cur] - ys[cur - 1]) * p if cur > 0 else ys[0]
        d.rounded_rectangle((cx - track_w / 2, ys[0], cx + track_w / 2, y_to), radius=track_w // 2,
                            fill=ctx.accent + (_a(ga),))
    pad = row * 0.08
    inner_w = tw - r * 0.6
    text_h = row - pad * 2 - row * 0.12
    gap = row * 0.03
    blocks = fit_group([(st.title, st.subtitle, inner_w, text_h) for st in steps], ctx,
                       (int(min(ctx.u(60), row * 0.3)), max(6, ctx.u(32))),
                       (int(min(ctx.u(42), row * 0.2)), max(6, ctx.u(26))), gap=gap)
    for i in range(n):
        if i > cur + 1:
            break
        state = "current" if i == cur else ("done" if i < cur else "next")
        p = ease_out(prog(t, times[i], 0.45)) if i <= cur else 1.0
        if state == "next":  # следующий шаг — только пустой кружок-ориентир
            d.ellipse((cx - r * 0.45, ys[i] - r * 0.45, cx + r * 0.45, ys[i] + r * 0.45),
                      outline=ctx.muted + (_a(0.6 * ga),), width=max(1, track_w // 2))
            continue
        dim = 1.0 if state == "current" else 0.62
        if state == "current":  # плашка текущего шага
            d.rounded_rectangle((tx - r * 0.6, ys[i] - row / 2 + pad, x1, ys[i] + row / 2 - pad), radius=int(r * 0.6),
                                fill=ctx.accent + (_a(0.16 * ga * p),), outline=ctx.accent + (_a(0.55 * ga * p),),
                                width=max(1, track_w // 3))
        _node(d, ctx, i, cx, ys[i], r, state, p, ga)
        (tf, tl, tlh), sb = blocks[i]
        total = _block_h(tl, tlh) + (gap + _block_h(sb[1], sb[2]) if sb else 0)
        top = ys[i] - total / 2
        dx = ctx.u(50) * (1 - p)
        draw_lines(d, ctx, tl, tf, tlh, 0, top, ctx.text, ga * p * dim, align="left", x_left=tx + dx)
        if sb:
            draw_lines(d, ctx, sb[1], sb[0], sb[2], 0, top + _block_h(tl, tlh) + gap, ctx.muted, ga * p * dim,
                       align="left", x_left=tx + dx)


def _step_map_row(d, ctx: Ctx, steps, times, cur: int, t: float, ga: float, box, track_w: int) -> None:
    x0, y0, x1, y1 = box
    n = len(steps)
    col = (x1 - x0) / n
    r = min(col * 0.14, (y1 - y0) * 0.09)
    cy = y0 + r * 1.4
    xs = [x0 + col * (i + 0.5) for i in range(n)]
    for k in range(int((xs[-1] - xs[0]) // (track_w * 3)) + 1):
        xx = xs[0] + k * track_w * 3
        d.rectangle((xx, cy - track_w / 2, xx + track_w * 1.6, cy + track_w / 2), fill=ctx.muted + (_a(0.35 * ga),))
    if cur >= 0:
        p = ease_out(prog(t, times[cur], 0.45))
        x_to = xs[cur - 1] + (xs[cur] - xs[cur - 1]) * p if cur > 0 else xs[0]
        d.rounded_rectangle((xs[0], cy - track_w / 2, x_to, cy + track_w / 2), radius=track_w // 2,
                            fill=ctx.accent + (_a(ga),))
    pad = col * 0.06
    top = cy + r * 1.6
    inner_w = col - pad * 2 - col * 0.08
    gap = ctx.u(10)
    blocks = fit_group([(st.title, st.subtitle, inner_w, y1 - top - pad) for st in steps], ctx,
                       (int(min(ctx.u(56), col * 0.16)), max(6, ctx.u(28))),
                       (int(min(ctx.u(40), col * 0.11)), max(6, ctx.u(24))), title_share=0.5, gap=gap)
    for i in range(n):
        if i > cur + 1:
            break
        state = "current" if i == cur else ("done" if i < cur else "next")
        if state == "next":
            d.ellipse((xs[i] - r * 0.45, cy - r * 0.45, xs[i] + r * 0.45, cy + r * 0.45),
                      outline=ctx.muted + (_a(0.6 * ga),), width=max(1, track_w // 2))
            continue
        p = ease_out(prog(t, times[i], 0.45))
        dim = 1.0 if state == "current" else 0.62
        if state == "current":
            d.rounded_rectangle((xs[i] - col / 2 + pad, cy + r * 1.25, xs[i] + col / 2 - pad, y1),
                                radius=int(r * 0.5), fill=ctx.accent + (_a(0.16 * ga * p),),
                                outline=ctx.accent + (_a(0.55 * ga * p),), width=max(1, track_w // 3))
        _node(d, ctx, i, xs[i], cy, r, state, p, ga)
        (tf, tl, tlh), sb = blocks[i]
        dy = ctx.u(40) * (1 - p)
        draw_lines(d, ctx, tl, tf, tlh, xs[i], top + dy, ctx.text, ga * p * dim)
        if sb:
            draw_lines(d, ctx, sb[1], sb[0], sb[2], xs[i], top + _block_h(tl, tlh) + gap + dy, ctx.muted,
                       ga * p * dim)


# ---------- «Сетка карточек» ----------
def grid_shape(n: int, w: float, h: float) -> tuple[int, int]:
    """(колонки, ряды) для n карточек в области w×h: самая крупная карточка по короткой стороне."""
    best, best_score = (1, n), -1.0
    for cols in range(1, n + 1):
        rows = math.ceil(n / cols)
        if cols * rows - n >= cols:  # пустой целый ряд — не то
            continue
        cw, ch = w / cols, h / rows
        score = min(cw, ch * 1.15)
        if score > best_score + 1e-6:
            best, best_score = (cols, rows), score
    return best


def card_boxes(n: int, box: tuple[float, float, float, float], gap: float) -> list[tuple[float, float, float, float]]:
    """Рамки карточек; неполный последний ряд — по центру."""
    x0, y0, x1, y1 = box
    cols, rows = grid_shape(n, x1 - x0, y1 - y0)
    cw = (x1 - x0 - gap * (cols - 1)) / cols
    ch = (y1 - y0 - gap * (rows - 1)) / rows
    out = []
    for i in range(n):
        r, c = divmod(i, cols)
        in_row = min(cols, n - r * cols)
        shift = (cols - in_row) * (cw + gap) / 2
        x = x0 + shift + c * (cw + gap)
        y = y0 + r * (ch + gap)
        out.append((x, y, x + cw, y + ch))
    return out


def card_times(s: Scene, n: int) -> list[float]:
    """Карточки выходят «лесенкой»: первая после заголовка, дальше с шагом до 0,35 с."""
    stagger = min(0.35, max(0.12, (s.duration_s * 0.45) / max(1, n)))
    return [0.35 + i * stagger for i in range(n)]


def tpl_card_grid(d, ctx: Ctx, s: Scene, t: float, ga: float):
    """2–6 карточек (эмодзи/иконка или картинка, заголовок, короткий текст) сеткой под форму кадра."""
    cards = list(s.cards or [])[:6]
    if not cards:
        return
    n = len(cards)
    mx, my = margins(ctx)
    landscape = ctx.w > ctx.h * 1.25
    head_h = ctx.h * (0.2 if landscape else 0.16)
    bottom = header(d, ctx, s, t, ga, (mx, my, ctx.w - mx, my + head_h), align="center")
    gap = min(ctx.w, ctx.h) * 0.03
    area = (mx, bottom + my * 0.6, ctx.w - mx, ctx.h - my * (1.0 if landscape else 1.5))
    geo = [card_geometry(c, bx) for c, bx in zip(cards, card_boxes(n, area, gap))]
    ch = geo[0]["box"][3] - geo[0]["box"][1]
    cw = geo[0]["box"][2] - geo[0]["box"][0]
    tgap = ch * 0.04
    blocks = fit_group([(c.title, c.text, g["text"][2] - g["text"][0], g["text"][3] - g["text"][1])
                        for c, g in zip(cards, geo)], ctx,
                       (int(min(ctx.u(60), ch * 0.2, cw * 0.15)), max(6, ctx.u(28))),
                       (int(min(ctx.u(44), ch * 0.13, cw * 0.11)), max(6, ctx.u(24))), title_share=0.6, gap=tgap)
    times = card_times(s, n)
    for i, (c, g) in enumerate(zip(cards, geo)):
        p = prog(t, times[i], 0.45)
        if p <= 0:
            continue
        # «лесенка»: карточка подлетает снизу с лёгким перелётом и проявляется
        dy = (1 - ease_back(p)) * ch * 0.18
        _card(d, ctx, c, g, blocks[i], dy, clamp(p * 1.6) * ga, tgap)


def card_geometry(c, box) -> dict:
    """Рамки частей карточки: значок/картинка и текст. Широкая карточка — значок слева, иначе сверху."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    pad = min(w, h) * 0.09
    wide = w > h * 1.45
    if wide:
        ms = min(h - pad * 2, w * 0.3)
        media = (x0 + pad, y0 + (h - ms) / 2, x0 + pad + ms, y0 + (h + ms) / 2)
        text = (media[2] + pad, y0 + pad, x1 - pad, y1 - pad)
    else:
        ms = min(w - pad * 2, h * 0.27)
        mw = ms
        if c.image:  # картинка шире значка: на всю ширину карточки
            ms, mw = min(w - pad * 2, h * 0.34), w - pad * 2
        media = ((x0 + x1 - mw) / 2, y0 + pad, (x0 + x1 + mw) / 2, y0 + pad + ms)
        text = (x0 + pad, media[3] + pad * 0.7, x1 - pad, y1 - pad)
    return {"box": box, "media": media, "text": text, "wide": wide, "radius": int(min(w, h) * 0.09)}


def _card(d, ctx: Ctx, c, g: dict, blocks: tuple[Block, Optional[Block]], dy: float, alpha: float,
          tgap: float) -> None:
    x0, y0, x1, y1 = g["box"]
    y0, y1 = y0 + dy, y1 + dy
    w, h = x1 - x0, y1 - y0
    rad = g["radius"]
    d.rounded_rectangle((x0, y0, x1, y1), radius=rad, fill=mix(ctx.dark, ctx.text, 0.09) + (_a(0.92 * alpha),),
                        outline=ctx.accent + (_a(0.45 * alpha),), width=max(1, int(min(w, h) * 0.008)))
    mx0, my0, mx1, my1 = g["media"]
    my0, my1 = my0 + dy, my1 + dy
    tx0, ty0, tx1, ty1 = g["text"]
    ty0, ty1 = ty0 + dy, ty1 + dy
    th = ty1 - ty0
    (tf, tl, tlh), sb = blocks
    total = _block_h(tl, tlh) + (tgap + _block_h(sb[1], sb[2]) if sb else 0)
    y = ty0 + ((th - total) / 2 if g["wide"] else 0)
    if not g["wide"]:
        # значок и текст — одной группой по центру карточки, без пустоты снизу
        shift = max(0.0, (th - total) / 2)
        my0, my1, y = my0 + shift, my1 + shift, y + shift
    img = card_image(c.image, int(mx1 - mx0), int(my1 - my0), int(rad * 0.7)) if c.image else None
    if img is not None:
        _paste_alpha(d, img, mx0, my0, alpha)
    else:
        bs = min(mx1 - mx0, my1 - my0)
        draw_badge(d, ctx, c.icon, c.title, (mx0 + mx1) / 2, (my0 + my1) / 2, bs, alpha)
    align = "left" if g["wide"] else "center"
    cx = (tx0 + tx1) / 2
    draw_lines(d, ctx, tl, tf, tlh, cx, y, ctx.text, alpha, align=align, x_left=tx0)
    if sb:
        draw_lines(d, ctx, sb[1], sb[0], sb[2], cx, y + _block_h(tl, tlh) + tgap, ctx.muted, alpha, align=align,
                   x_left=tx0)


LAYOUT_DRAW = {"step_map": tpl_step_map, "card_grid": tpl_card_grid}
LAYOUT_ANIM = {k: "fade" for k in LAYOUT_DRAW}

__all__ = ["LAYOUT_DRAW", "LAYOUT_ANIM", "layout_scale", "allow_image_dir", "step_times", "card_times", "grid_shape", "card_boxes", "fit_block",
           "emoji_image", "card_image", "on_color"]

# Регистрация в render — на случай, когда ЭТОТ модуль импортируют первым (см. такой же хвост scenes_extra.py).
from . import render as _render  # noqa: E402 — импорт в хвосте и есть точка разрыва цикла

_render.TEMPLATE_DRAW.update(LAYOUT_DRAW)
_render.DEFAULT_ANIM.update(LAYOUT_ANIM)
