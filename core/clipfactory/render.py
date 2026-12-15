"""Рендер: кадры Pillow -> ffmpeg (H.264, 1080x1920, 30 fps) + сведение звука."""
from __future__ import annotations

import io
import math
import os
import shutil
import subprocess
import sys
import tempfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import lru_cache
from threading import Lock
from pathlib import Path
from typing import Callable, Optional, Sequence

from PIL import Image, ImageColor, ImageDraw, ImageFilter

from .config import BrandSettings
from .script import Scene, Script, speech_text
from .textlayout import fit_text, get_font, wrap

W, H, FPS = 1080, 1920, 30
FADE_IN, FADE_OUT, WIPE = 0.3, 0.25, 0.4
DEFAULT_ANIM: dict[str, str] = {"title": "pop", "bullets": "slide", "bar_chart": "fade", "quote": "typewriter",
                "cta": "pop", "icon_text": "slide"}


def ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise RuntimeError("Не найден ffmpeg: установите его или пакет imageio-ffmpeg") from None


# ---------- видеокодек ----------
# (имя, параметры качества, pix_fmt). Аппаратные — по порядку предпочтения; libx264 — запасной.
SOFTWARE_ENCODER = ("libx264", ("-preset", "veryfast", "-crf", "20"), "yuv420p")
HW_ENCODERS = (
    ("h264_nvenc", ("-preset", "p4", "-rc", "vbr", "-cq", "21", "-b:v", "0"), "yuv420p"),       # NVIDIA
    ("h264_qsv", ("-preset", "faster", "-global_quality", "21"), "nv12"),                        # Intel
    ("h264_amf", ("-quality", "balanced", "-rc", "cqp", "-qp_i", "20", "-qp_p", "22"), "yuv420p"),  # AMD
    ("h264_videotoolbox", ("-q:v", "65"), "yuv420p"),                                            # macOS
)
_broken_encoders: set = set()


class EncoderError(RuntimeError):
    """ffmpeg не смог сжать видео (в отличие от отмены или ошибки рисования кадра)."""


def _probe_encoder(exe: str, enc: tuple) -> bool:
    """Кодек может быть в сборке ffmpeg, но без видеокарты/драйвера — пробуем сжать 3 кадра."""
    name, args, pix = enc
    cmd = [exe, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=black:s=256x256:r=30:d=0.2",
           "-frames:v", "3", "-c:v", name, *args, "-pix_fmt", pix, "-f", "null", "-"]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


@lru_cache(maxsize=4)
def _detect_encoder(exe: str, pref: str) -> tuple:
    try:
        raw = subprocess.run([exe, "-hide_banner", "-encoders"], capture_output=True, timeout=20).stdout
        listed = raw.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return SOFTWARE_ENCODER
    names = {ln.split()[1] for ln in listed.splitlines() if len(ln.split()) > 1}
    for enc in HW_ENCODERS:
        if pref not in ("auto", enc[0]) or enc[0] not in names:
            continue
        if _probe_encoder(exe, enc):
            return enc
    return SOFTWARE_ENCODER


def pick_encoder() -> tuple:
    """Видеокодек для рендера: аппаратный, если есть и работает, иначе libx264.

    CLIPFACTORY_ENCODER: auto (по умолчанию) | libx264 (только процессор) | h264_nvenc / h264_qsv / ..."""
    pref = os.environ.get("CLIPFACTORY_ENCODER", "auto").strip().lower() or "auto"
    if pref in ("libx264", "cpu", "software", "sw"):
        return SOFTWARE_ENCODER
    enc = _detect_encoder(ffmpeg_exe(), pref)
    return SOFTWARE_ENCODER if enc[0] in _broken_encoders else enc


# ---------- easing ----------
def clamp(x: float, a: float = 0.0, b: float = 1.0) -> float:
    return max(a, min(b, x))


def ease_out(x: float) -> float:
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_back(x: float) -> float:
    x = clamp(x)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def prog(t: float, start: float, dur: float) -> float:
    return clamp((t - start) / dur) if dur > 0 else 1.0


def rgb(c: str) -> tuple[int, int, int]:
    try:
        return ImageColor.getrgb(c)[:3]
    except Exception:
        return (255, 255, 255)


@dataclass
class Ctx:
    brand: BrandSettings
    scale: float = 1.0
    w: int = W
    h: int = H
    font_path: Optional[str] = None
    _bg: Optional[Image.Image] = field(default=None, repr=False)
    _blob: Optional[Image.Image] = field(default=None, repr=False)
    _logo: Optional[Image.Image] = field(default=None, repr=False)
    # устоявшиеся слои шаблонов сцен: ключ -> (обрезанный слой, левый верхний угол) или None (пустой)
    _layers: dict = field(default_factory=dict, repr=False)
    _layers_lock: Lock = field(default_factory=Lock, repr=False)
    # озвучка сцен для синхронизации макетов («Карта шагов»): id(сцены) -> (начало голоса от начала сцены, с;
    # длина голоса, с; время слов [(слово, начало, конец)] от начала голоса или None)
    speech: dict = field(default_factory=dict, repr=False)

    def u(self, v: float) -> int:
        return int(round(v * self.scale))

    @property
    def accent(self):
        return rgb(self.brand.accent)

    @property
    def text(self):
        return rgb(self.brand.text)

    @property
    def muted(self):
        return rgb(self.brand.muted)

    @property
    def dark(self):
        return rgb(self.brand.background)

    def background(self) -> Image.Image:
        if self._bg is None:
            c1, c2 = rgb(self.brand.background), rgb(self.brand.background2)
            grad = Image.new("RGB", (1, 256))
            for y in range(256):
                k = y / 255
                grad.putpixel((0, y), tuple(int(c1[i] + (c2[i] - c1[i]) * k) for i in range(3)))
            self._bg = grad.resize((self.w, self.h), Image.Resampling.BILINEAR).convert("RGBA")
            size = self.u(900)
            blob = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            ImageDraw.Draw(blob).ellipse((size * 0.2, size * 0.2, size * 0.8, size * 0.8), fill=self.accent + (38,))
            self._blob = blob.filter(ImageFilter.GaussianBlur(self.u(120)))
            if self.brand.logo_path and Path(self.brand.logo_path).is_file():
                try:
                    lg = Image.open(self.brand.logo_path).convert("RGBA")
                    lg.thumbnail((self.u(160), self.u(160)))
                    self._logo = lg
                except Exception:
                    self._logo = None
        return self._bg


# ---------- примитивы ----------
def composite_layer(frame: Image.Image, layer: Image.Image) -> None:
    """alpha_composite только по непрозрачной области слоя.

    Слои титров/шторки почти целиком прозрачные; полный 1080x1920 alpha_composite —
    самая дорогая операция кадра. Прозрачный пиксель кадр не меняет, так что
    результат тот же, пиксель в пиксель."""
    bb = layer.getbbox(alpha_only=True)
    if bb:
        frame.alpha_composite(layer, bb[:2], bb)


def _a(alpha: float) -> int:
    return int(255 * clamp(alpha))


def draw_lines(d: ImageDraw.ImageDraw, ctx: Ctx, lines: list[str], font, line_h: float, cx: float, top: float,
               color, alpha: float, align: str = "center", chars: Optional[int] = None, x_left: float = 0):
    remaining = chars
    for i, ln in enumerate(lines):
        if remaining is not None:
            if remaining <= 0:
                break
            ln = ln[:remaining]
            remaining -= len(lines[i]) + 1
        y = top + i * line_h
        if align == "center":
            d.text((cx, y), ln, font=font, fill=color + (_a(alpha),), anchor="ma")
        else:
            d.text((x_left, y), ln, font=font, fill=color + (_a(alpha),), anchor="la")


def entrance(kind: str, t: float, start: float = 0.0, dur: float = 0.6) -> dict:
    p = prog(t, start, dur)
    e = ease_out(p)
    if kind == "pop":
        return {"alpha": clamp(p * 2), "scale": 0.6 + 0.4 * ease_back(p), "dx": 0, "dy": 0, "frac": 1.0}
    if kind == "slide":
        return {"alpha": e, "scale": 1.0, "dx": 0, "dy": (1 - e) * 90, "frac": 1.0}
    if kind == "typewriter":
        return {"alpha": 1.0 if p > 0 else 0.0, "scale": 1.0, "dx": 0, "dy": 0, "frac": clamp((t - start) / 1.6)}
    return {"alpha": e, "scale": 1.0, "dx": 0, "dy": 0, "frac": 1.0}


def main_text(d, ctx: Ctx, text: str, kind: str, t: float, top: float, max_w: float, max_h: float, start_size: int,
              color=None, start: float = 0.0, ga: float = 1.0) -> float:
    """Рисует главный текст сцены, возвращает нижнюю границу блока."""
    f, lines, lh = fit_text(text, ctx.u(max_w), ctx.u(max_h), ctx.u(start_size), min_size=ctx.u(34),
                            path=ctx.font_path)
    en = entrance(kind, t, start)
    size = max(6, int(f.size * en["scale"]))
    font = get_font(size, 800, ctx.font_path) if en["scale"] != 1.0 else f
    lh2 = lh * en["scale"]
    block_h = len(lines) * lh
    y0 = ctx.u(top) + (block_h - len(lines) * lh2) / 2 + ctx.u(en["dy"])
    chars = None
    if kind == "typewriter":
        total = sum(len(x) + 1 for x in lines)
        chars = int(total * en["frac"])
    draw_lines(d, ctx, lines, font, lh2, ctx.w / 2 + ctx.u(en["dx"]), y0, color or ctx.text, en["alpha"] * ga,
               chars=chars)
    return ctx.u(top) + block_h


def anim_kind(scene: Scene) -> str:
    return DEFAULT_ANIM[scene.template] if scene.animation == "auto" else scene.animation


# ---------- шаблоны ----------
def tpl_title(d, ctx: Ctx, s: Scene, t: float, ga: float):
    bottom = main_text(d, ctx, s.text, anim_kind(s), t, 640, 900, 600, 128, ga=ga)
    bw = ctx.u(360) * ease_out(prog(t, 0.35, 0.6))
    y = bottom + ctx.u(40)
    d.rounded_rectangle((ctx.w / 2 - bw / 2, y, ctx.w / 2 + bw / 2 + 1, y + ctx.u(14)), radius=ctx.u(7),
                        fill=ctx.accent + (_a(ga),))
    if s.subtext:
        p = ease_out(prog(t, 0.6, 0.6))
        f, lines, lh = fit_text(s.subtext, ctx.u(860), ctx.u(300), ctx.u(52), weight=500, path=ctx.font_path)
        draw_lines(d, ctx, lines, f, lh, ctx.w / 2, y + ctx.u(90) + ctx.u(40) * (1 - p), ctx.muted, p * ga)


def tpl_bullets(d, ctx: Ctx, s: Scene, t: float, ga: float):
    bottom = main_text(d, ctx, s.text, "fade" if anim_kind(s) == "slide" else anim_kind(s), t, 300, 920, 330, 92,
                       ga=ga)
    items = s.items or ([s.subtext] if s.subtext else [])
    y = max(bottom + ctx.u(90), ctx.u(700))
    f = get_font(ctx.u(56), 600, ctx.font_path)
    for i, it in enumerate(items[:6]):
        p = ease_out(prog(t, 0.45 + i * 0.35, 0.55))
        if p <= 0:
            break
        x = ctx.u(110) - ctx.u(120) * (1 - p)
        lines = wrap(it, f, ctx.u(780))[:3]
        sq = ctx.u(26)
        d.rounded_rectangle((x, y + ctx.u(14), x + sq, y + ctx.u(14) + sq), radius=ctx.u(6),
                            fill=ctx.accent + (_a(p * ga),))
        draw_lines(d, ctx, lines, f, ctx.u(68), 0, y, ctx.text, p * ga, align="left", x_left=x + ctx.u(60))
        y += len(lines) * ctx.u(68) + ctx.u(46)


def parse_bar(item: str) -> tuple[str, float]:
    import re
    m = re.search(r"(-?\d+(?:[.,]\d+)?)\s*%?\s*$", item.strip())
    if not m:
        return item.strip(), 0.0
    label = item[:m.start()].strip(" :—-–=")
    return label or item.strip(), float(m.group(1).replace(",", "."))


def tpl_bar_chart(d, ctx: Ctx, s: Scene, t: float, ga: float):
    bottom = main_text(d, ctx, s.text, anim_kind(s), t, 280, 920, 330, 88, ga=ga)
    bars = [parse_bar(x) for x in (s.items or [])][:6] or [("—", 1.0)]
    vmax = max((abs(v) for _, v in bars), default=1) or 1
    y = max(bottom + ctx.u(100), ctx.u(660))
    lf = get_font(ctx.u(44), 600, ctx.font_path)
    vf = get_font(ctx.u(48), 800, ctx.font_path)
    full = ctx.u(820)
    for i, (label, v) in enumerate(bars):
        p = ease_out(prog(t, 0.4 + i * 0.22, 0.9))
        a = clamp(prog(t, 0.4 + i * 0.22, 0.3)) * ga
        d.text((ctx.u(110), y), wrap(label, lf, ctx.u(860))[0], font=lf, fill=ctx.muted + (_a(a),), anchor="la")
        by = y + ctx.u(62)
        bw = max(ctx.u(12), full * abs(v) / vmax * p)
        d.rounded_rectangle((ctx.u(110), by, ctx.u(110) + bw, by + ctx.u(56)), radius=ctx.u(14),
                            fill=ctx.accent + (_a(a),))
        shown = v * p
        txt = f"{shown:.0f}" if float(v).is_integer() else f"{shown:.1f}"
        d.text((ctx.u(110) + bw + ctx.u(22), by + ctx.u(28)), txt, font=vf, fill=ctx.text + (_a(a),), anchor="lm")
        y += ctx.u(170)


def tpl_quote(d, ctx: Ctx, s: Scene, t: float, ga: float):
    p = ease_back(prog(t, 0.0, 0.5))
    qf = get_font(max(6, int(ctx.u(360) * (0.5 + 0.5 * p))), 900, ctx.font_path)
    d.text((ctx.u(90), ctx.u(330)), "“", font=qf, fill=ctx.accent + (_a(clamp(p) * ga),), anchor="lt")
    bottom = main_text(d, ctx, s.text, anim_kind(s), t, 720, 900, 700, 90, start=0.25, ga=ga)
    if s.subtext:
        typing_end = 0.25 + (1.6 if anim_kind(s) == "typewriter" else 0.4)
        pa = ease_out(prog(t, typing_end, 0.5))
        f = get_font(ctx.u(48), 500, ctx.font_path)
        d.text((ctx.w / 2, bottom + ctx.u(70)), "— " + s.subtext, font=f, fill=ctx.muted + (_a(pa * ga),),
               anchor="ma")


def tpl_cta(d, ctx: Ctx, s: Scene, t: float, ga: float):
    bottom = main_text(d, ctx, s.text, anim_kind(s), t, 620, 900, 520, 110, ga=ga)
    p = ease_back(prog(t, 0.5, 0.6))
    if p <= 0:
        return
    pulse = 1 + 0.04 * math.sin(max(0.0, t - 1.1) * 5)
    label = s.subtext or "Подписывайся"
    f = get_font(max(6, int(ctx.u(54) * p * pulse)), 800, ctx.font_path)
    tw = f.getlength(label)
    bw, bh = tw + ctx.u(120) * p, ctx.u(130) * p * pulse
    cy = bottom + ctx.u(170)
    d.rounded_rectangle((ctx.w / 2 - bw / 2, cy - bh / 2, ctx.w / 2 + bw / 2, cy + bh / 2), radius=int(bh / 2),
                        fill=ctx.accent + (_a(clamp(p) * ga),))
    d.text((ctx.w / 2, cy), label, font=f, fill=ctx.dark + (_a(clamp(p) * ga),), anchor="mm")


def _star(cx, cy, r_out, r_in, n=5, rot=-math.pi / 2):
    pts = []
    for i in range(n * 2):
        r = r_out if i % 2 == 0 else r_in
        a = rot + i * math.pi / n
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def draw_icon(d, ctx: Ctx, kind: str, cx: float, cy: float, r: float, alpha: float, rot: float = 0.0):
    fill = ctx.accent + (_a(alpha),)
    if kind == "square":
        pts = [(cx + r * math.cos(rot + math.pi / 4 + k * math.pi / 2), cy + r * math.sin(rot + math.pi / 4 + k * math.pi / 2))
               for k in range(4)]
        d.polygon(pts, fill=fill)
    elif kind == "triangle":
        d.polygon([(cx + r * math.cos(rot - math.pi / 2 + k * 2 * math.pi / 3),
                    cy + r * math.sin(rot - math.pi / 2 + k * 2 * math.pi / 3)) for k in range(3)], fill=fill)
    elif kind == "star":
        d.polygon(_star(cx, cy, r, r * 0.45, rot=rot - math.pi / 2), fill=fill)
    elif kind == "ring":
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=fill, width=max(2, int(r * 0.22)))
    elif kind == "bolt":
        pts = [(0.15, -1), (-0.55, 0.1), (-0.05, 0.1), (-0.2, 1), (0.55, -0.15), (0.05, -0.15)]
        d.polygon([(cx + x * r, cy + y * r) for x, y in pts], fill=fill)
    else:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)


def tpl_icon_text(d, ctx: Ctx, s: Scene, t: float, ga: float):
    p = ease_back(prog(t, 0.0, 0.7))
    kind = s.icon or ("star", "circle", "triangle", "bolt", "square", "ring")[len(s.text) % 6]
    r = ctx.u(170) * max(0.0, p)
    if r > 1:
        draw_icon(d, ctx, kind, ctx.w / 2, ctx.u(620), r, clamp(p) * ga, rot=0.15 * math.sin(t * 1.5))
    bottom = main_text(d, ctx, s.text, anim_kind(s), t, 930, 900, 480, 96, start=0.3, ga=ga)
    if s.subtext:
        pa = ease_out(prog(t, 0.8, 0.5))
        f, lines, lh = fit_text(s.subtext, ctx.u(860), ctx.u(300), ctx.u(48), weight=500, path=ctx.font_path)
        draw_lines(d, ctx, lines, f, lh, ctx.w / 2, bottom + ctx.u(50), ctx.muted, pa * ga)


TEMPLATE_DRAW: dict[str, Callable[..., None]] = {"title": tpl_title, "bullets": tpl_bullets, "bar_chart": tpl_bar_chart, "quote": tpl_quote,
                 "cta": tpl_cta, "icon_text": tpl_icon_text}
try:
    from .scenes_extra import EXTRA_ANIM, EXTRA_DRAW  # noqa: E402 — шаблоны галереи редактора (используют функции выше)
except ImportError:
    # Сюда попадаем, когда scenes_extra импортируют ПЕРВЫМ: он ещё не дошёл до
    # EXTRA_* и в этот момент импортирует нас. Свою часть регистрации он
    # доведёт в конце себя (см. хвост scenes_extra.py), поэтому пустые словари
    # здесь безопасны. Любую другую ошибку пробрасываем: иначе галерея шаблонов
    # молча исчезла бы из TEMPLATE_DRAW/DEFAULT_ANIM.
    if f"{__package__}.scenes_extra" not in sys.modules:
        raise
    EXTRA_ANIM, EXTRA_DRAW = {}, {}

TEMPLATE_DRAW.update(EXTRA_DRAW)
DEFAULT_ANIM.update(EXTRA_ANIM)
try:
    from .scenes_layouts import LAYOUT_ANIM, LAYOUT_DRAW  # noqa: E402 — «Карта шагов», «Сетка карточек»
except ImportError:
    # тот же разрыв цикла, что и у scenes_extra: модуль импортировали первым, он зарегистрируется сам
    if f"{__package__}.scenes_layouts" not in sys.modules:
        raise
    LAYOUT_ANIM, LAYOUT_DRAW = {}, {}

TEMPLATE_DRAW.update(LAYOUT_DRAW)
DEFAULT_ANIM.update(LAYOUT_ANIM)


def bind_speech(ctx: Ctx, script: Script, durations: Sequence[float], spans: Sequence[tuple[int, float, float]],
                timed: Optional[dict] = None) -> None:
    """Кладёт в ctx.speech, когда в каждой сцене звучит голос: по нему «Карта шагов» показывает шаги."""
    starts, st = [], 0.0
    for d in durations:
        starts.append(st)
        st += d
    ctx.speech.clear()
    for i, a, dur in spans:
        if 0 <= i < len(script.scenes):
            ctx.speech[id(script.scenes[i])] = (a - starts[i], dur, (timed or {}).get(i))


# ---------- кэш устоявшихся слоёв ----------
def _main_settle(kind: str, start: float = 0.0) -> float:
    """Когда главный текст сцены перестаёт меняться (см. entrance/main_text)."""
    return start + (1.6 if kind == "typewriter" else 0.6)


def settle_time(scene: Scene) -> Optional[float]:
    """Момент сцены, после которого её шаблон при ga=1 рисуется одинаково в каждом кадре.

    None — шаблон анимирован всю сцену (пульсация кнопки, вращение иконки) или неизвестен
    (галерея scenes_extra): такие сцены рисуются каждый кадр, как раньше."""
    tpl = scene.template
    if tpl not in DEFAULT_ANIM or tpl in ("cta", "icon_text") or tpl in EXTRA_DRAW:
        return None
    kind = anim_kind(scene)
    if tpl == "title":
        return max(_main_settle(kind), 0.95, 1.2)
    if tpl == "bullets":
        items = scene.items or ([scene.subtext] if scene.subtext else [])
        n = min(len(items), 6)
        return max(_main_settle("fade" if kind == "slide" else kind), 0.45 + (n - 1) * 0.35 + 0.55 if n else 0.0)
    if tpl == "bar_chart":
        n = max(1, min(len(scene.items or []), 6))
        return max(_main_settle(kind), 0.4 + (n - 1) * 0.22 + 0.9)
    if tpl == "quote":
        typing_end = 0.25 + (1.6 if kind == "typewriter" else 0.4)
        return max(0.5, _main_settle(kind, 0.25), typing_end + 0.5)
    return None


def template_layer(ctx: Ctx, scene: Scene, t: float, ga: float, key=None) -> Image.Image:
    """Слой шаблона сцены (прозрачный, во весь кадр).

    Когда анимации сцены доехали и прозрачность полная, слой больше не меняется:
    рисуем его один раз, храним обрезанным по непрозрачной области и дальше только
    копируем — вместо повторной вёрстки текста в каждом кадре. Результат тот же пиксель в пиксель."""
    st = settle_time(scene) if ga == 1.0 else None
    if st is None or t < st:
        lay = Image.new("RGBA", (ctx.w, ctx.h), (0, 0, 0, 0))
        TEMPLATE_DRAW[scene.template](ImageDraw.Draw(lay), ctx, scene, t, ga)
        return lay
    k = (key if key is not None else id(scene), ctx.w, ctx.h)
    with ctx._layers_lock:
        hit = ctx._layers.get(k, False)
    if hit is False:
        full = Image.new("RGBA", (ctx.w, ctx.h), (0, 0, 0, 0))
        TEMPLATE_DRAW[scene.template](ImageDraw.Draw(full), ctx, scene, st, 1.0)
        bb = full.getbbox(alpha_only=True)
        hit = (full.crop(bb), bb[:2]) if bb else None
        with ctx._layers_lock:
            ctx._layers[k] = hit
    lay = Image.new("RGBA", (ctx.w, ctx.h), (0, 0, 0, 0))
    if hit is not None:
        lay.paste(hit[0], hit[1])
    return lay


# ---------- кадр ----------
def draw_footnote(d, ctx: Ctx, text: str, ga: float) -> None:
    """Мелкая подпись внизу кадра (дисклеймер раскадровки «… — цифровой персонаж»): над нижней панелью
    приложений, на полупрозрачной плашке."""
    f, lines, lh = fit_text(text, ctx.u(860), ctx.u(120), ctx.u(34), min_size=ctx.u(22), weight=500,
                            path=ctx.font_path)
    bw = max(f.getlength(x) for x in lines) + ctx.u(32)
    bh = len(lines) * lh + ctx.u(16)
    top = ctx.h - ctx.u(300) - bh
    x0 = ctx.w / 2 - bw / 2
    d.rounded_rectangle((x0, top, x0 + bw, top + bh), radius=ctx.u(12), fill=ctx.dark + (_a(0.55 * ga),))
    for i, ln in enumerate(lines):
        d.text((ctx.w / 2, top + ctx.u(8) + i * lh), ln, font=f, fill=ctx.text + (_a(0.9 * ga),), anchor="ma")


def render_frame(ctx: Ctx, scene: Scene, t: float, dur: float, global_t: float, total: float,
                 index: int = 0, transitions: bool = True, character=None, backdrop=None,
                 overlay=None, composer=None) -> Image.Image:
    """backdrop(index, t, dur) -> RGBA кадр сцены («Живые сцены») или None — обычный фон.
    overlay(d, ctx, index, scene, t, ga) рисует титры вместо шаблона сцены.
    composer — формат ролика из редактора (formats.Composer): рисует кадр целиком."""
    if composer is not None:
        return composer.frame(ctx, scene, index, t, dur, global_t)
    draw_titles = overlay
    bg = backdrop(index, t, dur) if backdrop is not None else None
    if bg is not None:
        frame = bg
    else:
        frame = ctx.background().copy()
        blob = ctx._blob
        assert blob is not None  # background() создаёт пятно вместе с фоном
        bx = int(ctx.w * 0.55 + ctx.u(160) * math.sin(global_t * 0.35) - blob.width / 2)
        by = int(ctx.h * 0.3 + ctx.u(220) * math.cos(global_t * 0.27) - blob.height / 2)
        sx, sy = max(0, -bx), max(0, -by)
        frame.alpha_composite(blob, (max(0, bx), max(0, by)), (sx, sy))
    if character is not None:
        # персонаж под текстом: титры всегда читаются, даже если заходят на персонажа
        character.draw(frame, global_t)
    ga = 1.0
    if transitions:
        ga = clamp(t / FADE_IN) if index > 0 else 1.0
        ga *= clamp((dur - t) / FADE_OUT)
    if draw_titles is not None and bg is not None:
        overlay = Image.new("RGBA", (ctx.w, ctx.h), (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        draw_titles(d, ctx, index, scene, t, ga)
    else:
        overlay = template_layer(ctx, scene, t, ga, key=("scene", index, id(scene)))
        d = ImageDraw.Draw(overlay)
    if scene.footnote:
        draw_footnote(d, ctx, scene.footnote, ga)
    # прогресс ролика
    d.rectangle((0, 0, int(ctx.w * clamp(global_t / total if total else 0)), ctx.u(10)), fill=ctx.accent + (200,))
    if ctx._logo is not None:
        overlay.alpha_composite(ctx._logo, (ctx.w - ctx._logo.width - ctx.u(50), ctx.u(60)))
    composite_layer(frame, overlay)
    if transitions and index > 0 and t < WIPE:
        # акцентная «шторка» между сценами
        p = t / WIPE
        wipe = Image.new("RGBA", (ctx.w, ctx.h), (0, 0, 0, 0))
        wd = ImageDraw.Draw(wipe)
        x = -ctx.w * 0.6 + (ctx.w * 2.2) * ease_out(p)
        band = ctx.u(260)
        wd.polygon([(x, 0), (x + band, 0), (x + band - ctx.u(500), ctx.h), (x - ctx.u(500), ctx.h)],
                   fill=ctx.accent + (_a(0.9 * (1 - p)),))
        composite_layer(frame, wipe)
    return frame.convert("RGB")


def make_character_layer(character, ctx: "Ctx", script: Script, durations: list[float], fps: int,
                         voice: Sequence = (), still: bool = False):
    """character = (Character, CharacterUse) или None."""
    if character is None:
        return None
    from .character.animate import layer_for
    ch, use = character
    scenes, st = [], 0.0
    for s, d in zip(script.scenes, durations):
        scenes.append((s.template, st, d))
        st += d
    if still:
        use = use.model_copy(update={"gestures": False})
    return layer_for(ch, use, ctx.w, ctx.h, fps, scenes, st, voice=voice)


def preview_png(scene: Scene, brand: BrandSettings, scale: float = 0.5, at: float | None = None,
                character=None, backdrop=None, overlay=None, index: int = 0) -> bytes:
    ctx = Ctx(brand=brand, scale=scale, w=int(W * scale) // 2 * 2, h=int(H * scale) // 2 * 2)
    t = at if at is not None else min(scene.duration_s - 0.01, max(2.2, scene.duration_s * 0.8))
    layer = make_character_layer(character, ctx, Script(title="p", scenes=[scene]), [scene.duration_s], FPS,
                                 still=True)
    if backdrop is not None:
        layer = None
        bd = backdrop
        backdrop = lambda _i, tt, dd: bd(index, tt, dd)  # noqa: E731
        ov = overlay
        overlay = (lambda d, c, _i, sc, tt, ga: ov(d, c, index, sc, tt, ga)) if ov else None  # noqa: E731
    img = render_frame(ctx, scene, t, scene.duration_s + 10, t, scene.duration_s, 0, transitions=False,
                       character=layer, backdrop=backdrop, overlay=overlay)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


# ---------- видео ----------
ProgressCb = Callable[[float], None]


def render_threads() -> int:
    """Сколько потоков рисуют кадры. CLIPFACTORY_RENDER_THREADS=1 — по-старому, в одном потоке.

    По умолчанию — ядра минус одно (его оставляем ffmpeg), не больше 8: дальше упираемся
    в GIL (часть операций Pillow его не отпускает) и только тратим память на очередь кадров."""
    env = os.environ.get("CLIPFACTORY_RENDER_THREADS", "").strip()
    if env:
        try:
            return max(1, int(env))
        except ValueError:
            pass
    return max(1, min(8, (os.cpu_count() or 2) - 1))


def _frame_times(durations: list[float], fps: int):
    """(индекс сцены, t в сцене, t с начала ролика) для каждого кадра — по порядку."""
    start_t = 0.0
    for idx, dur in enumerate(durations):
        n = int(round((start_t + dur) * fps)) - int(round(start_t * fps))
        for k in range(n):
            t = k / fps
            yield idx, t, start_t + t
        start_t += dur


def _encode(ctx: Ctx, script: Script, durations: list[float], out: Path, fps: int, cb: Optional[ProgressCb],
            character=None, backdrop=None, overlay=None, composer=None, threads: Optional[int] = None,
            encoder: tuple = SOFTWARE_ENCODER):
    total = sum(durations)
    n_total = max(1, int(round(total * fps)))
    ctx.background()  # ленивый кэш фона заполняем до потоков, чтобы они не гонялись за ним
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{ctx.w}x{ctx.h}", "-r", str(fps), "-i", "-",
           "-c:v", encoder[0], *encoder[1], "-pix_fmt", encoder[2],
           "-movflags", "+faststart", str(out)]

    def draw(job) -> bytes:
        idx, t, gt = job
        return render_frame(ctx, script.scenes[idx], t, durations[idx], gt, total, idx, character=character,
                            backdrop=backdrop, overlay=overlay, composer=composer).tobytes()

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    stdin, stderr = proc.stdin, proc.stderr
    assert stdin is not None and stderr is not None  # оба открыты как PIPE
    done = 0

    def write(data: bytes) -> None:
        nonlocal done
        stdin.write(data)
        done += 1
        if cb and done % 10 == 0:
            cb(min(0.95, done / n_total * 0.95))

    workers = threads if threads is not None else render_threads()
    try:
        if workers <= 1:
            for job in _frame_times(durations, fps):
                write(draw(job))
        else:
            # кадры рисуются параллельно, а в ffmpeg уходят строго по порядку;
            # очередь ограничена, чтобы не держать в памяти весь ролик
            with ThreadPoolExecutor(workers, thread_name_prefix="cf-render") as pool:
                pending: deque = deque()
                try:
                    for job in _frame_times(durations, fps):
                        pending.append(pool.submit(draw, job))
                        if len(pending) >= workers * 2:
                            write(pending.popleft().result())
                    while pending:
                        write(pending.popleft().result())
                except BaseException:
                    for f in pending:
                        f.cancel()
                    raise
        stdin.close()
    except BrokenPipeError:
        pass
    except BaseException:  # отмена или ошибка кадра: не оставляем ffmpeg висеть
        proc.kill()
        proc.wait()
        raise
    err = stderr.read().decode("utf-8", "replace")
    if proc.wait() != 0:
        raise EncoderError("ffmpeg: " + err[-400:])


DUCK_FILTER = "sidechaincompress=threshold=0.015:ratio=10:attack=15:release=450:makeup=1"


def music_chain(idx: str, total: float, volume: float, fade_s: float, start_s: float) -> str:
    """Музыка: обрезка начала, зацикливание (через -stream_loop), громкость, fade in/out, длина = видео."""
    fade = max(0.0, min(fade_s, total / 3))
    parts = [f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo"]
    if start_s > 0:
        parts.append(f"atrim=start={start_s:.3f}")
    parts += ["asetpts=PTS-STARTPTS", f"atrim=0:{total:.3f}", f"volume={volume:.3f}"]
    if fade > 0:
        parts += [f"afade=t=in:st=0:d={fade:.3f}", f"afade=t=out:st={max(0.0, total - fade):.3f}:d={fade:.3f}"]
    return ",".join(parts)


def _mix_audio(video: Path, out: Path, voice: list[tuple[float, Path]], music: Optional[Path], total: float,
               music_volume: float, ducking: bool = True, fade_s: float = 1.5, start_s: float = 0.0):
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(video)]
    filters, vlabels = [], []
    for i, (start, wav) in enumerate(voice, start=1):
        cmd += ["-i", str(wav)]
        ms = int(start * 1000)
        filters.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms}[v{i}]")
        vlabels.append(f"[v{i}]")
    final: list[str] = []
    if vlabels:
        filters.append("".join(vlabels) + f"amix=inputs={len(vlabels)}:normalize=0:duration=longest,"
                                          f"apad,atrim=0:{total:.3f}[vo]")
    if music:
        mi = len(voice) + 1
        cmd += ["-stream_loop", "-1", "-i", str(music)]
        filters.append(music_chain(str(mi), total, music_volume, fade_s, start_s) + "[m]")
        if vlabels and ducking:
            # приглушение музыки под голосом: сайдчейн-компрессор управляется дорожкой голоса
            filters.append("[vo]asplit=2[vo1][vo2]")
            filters.append(f"[m][vo2]{DUCK_FILTER}[md]")
            final = ["[vo1]", "[md]"]
        else:
            final = (["[vo]"] if vlabels else []) + ["[m]"]
    else:
        final = ["[vo]"]
    filters.append("".join(final) + f"amix=inputs={len(final)}:normalize=0:duration=longest,"
                                    f"atrim=0:{total:.3f}[aout]")
    cmd += ["-filter_complex", ";".join(filters), "-map", "0:v", "-map", "[aout]", "-c:v", "copy",
            "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg (звук): " + r.stderr.decode("utf-8", "replace")[-400:])


def _wav_or_any_duration(path: Path) -> float:
    try:
        from .tts import wav_duration
        return wav_duration(path)
    except Exception:  # noqa: BLE001 — не WAV: спрашиваем ffmpeg
        r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(path), "-f", "null", "-"], capture_output=True)
        import re
        t = re.findall(r"time=(\d+):(\d+):([\d.]+)", r.stderr.decode("utf-8", "replace"))
        if not t:
            raise RuntimeError(f"Не удалось прочитать запись {path.name}") from None
        h, m, sec = t[-1]
        return int(h) * 3600 + int(m) * 60 + float(sec)


def fit_full_recording(script: Script, durations: list[float], rec_s: float, min_scene: float = 1.2) -> list[float]:
    """Делит длину записи на весь ролик между сценами пропорционально длине их текста."""
    texts = [len(speech_text(s)) or 1 for s in script.scenes]
    total = rec_s + 0.6
    out = [max(min_scene, total * n / sum(texts)) for n in texts]
    return out


def render_video(script: Script, brand: BrandSettings, out: Path, *, tts=None, music: Optional[Path] = None,
                 music_volume: float = 0.18, music_ducking: bool = True, music_fade: float = 1.5,
                 music_start: float = 0.0, fps: int = FPS, scale: float = 1.0,
                 progress: Optional[ProgressCb] = None, character=None,
                 recording: Optional[dict] = None, backdrop=None, overlay=None, composer=None,
                 tts2=None, word_timer=None, voice_fit_max: float = 1.0,
                 notices: Optional[list[str]] = None) -> Path:
    """character — (Character, CharacterUse): анимированный персонаж поверх сцен, рот — под голос.
    recording — своя запись голоса вместо TTS: {"full": wav} на весь ролик или
    {"scenes": {индекс: wav}} по сценам. Сцены растягиваются под запись, как под TTS.
    backdrop/overlay — кадры и титры «Живых сцен» (см. live/compose.py); персонаж тогда не рисуется.
    composer — формат ролика из редактора (formats.Composer): раскладка, субтитры, стикеры, бит;
    tts2 — второй голос для реплик второго персонажа (формат «Диалог»);
    word_timer — asr.WordTimer: точное время слов субтитров по озвучке сцен (иначе оценка по длине слов).
    voice_fit_max — во сколько раз можно ускорить голос сцены с fixed=True (раскадровка), чтобы он поместился
    в её окно (storyboard/timing.py); notices — сюда пишутся пояснения для карточки рендера."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    ctx = Ctx(brand=brand, scale=scale, w=int(W * scale) // 2 * 2, h=int(H * scale) // 2 * 2)
    if backdrop is not None:
        composer = None  # «Живые сцены» рисуют кадр сами
    with tempfile.TemporaryDirectory(prefix="cf_") as tmp:
        tmpd = Path(tmp)
        minimum = [s.duration_s for s in script.scenes]
        clips: dict[int, tuple[Path, float]] = {}
        full: Optional[Path] = None
        if recording and recording.get("full"):
            full = Path(recording["full"])
            minimum = fit_full_recording(script, minimum, _wav_or_any_duration(full))
        elif recording and recording.get("scenes"):
            for i in range(len(script.scenes)):
                wav = recording["scenes"].get(i)
                if wav and Path(wav).is_file():
                    clips[i] = (Path(wav), _wav_or_any_duration(Path(wav)))
        elif tts is not None and getattr(tts, "name", "none") != "none":
            for i, s in enumerate(script.scenes):
                text = speech_text(s)
                if not text:  # немая сцена раскадровки
                    continue
                wav = tmpd / f"vo_{i}.wav"
                eng = tts2 if (tts2 is not None and composer is not None and composer.speaker(i) == 1) else tts
                clips[i] = (wav, eng.synthesize(text, wav))
            long_ones = []
            for i, (wav, dur) in list(clips.items()):
                sc = script.scenes[i]
                if not sc.fixed:
                    continue
                from .storyboard.timing import fit_wav
                fitted, fdur, why = fit_wav(wav, dur, sc.duration_s, voice_fit_max, tmpd / f"vo_{i}_fit.wav")
                clips[i] = (fitted, fdur)
                if why:
                    long_ones.append(i + 1)
            if long_ones and notices is not None:
                notices.append(f"Голос в сценах {', '.join(map(str, long_ones))} не поместился в окно раскадровки "
                               "даже с ускорением — эти сцены стали длиннее.")
        for i, (_wav, dur) in clips.items():
            minimum[i] = max(minimum[i], dur + 0.4)
        durations = list(minimum)
        if composer is not None:
            durations = composer.adjust_durations(durations, minimum)
        voice: list[tuple[float, Path]] = []
        spans: list[tuple[int, float, float]] = []
        st = 0.0
        if full is not None:
            voice.append((0.15, full))
        for i, d in enumerate(durations):
            if i in clips:
                voice.append((st + 0.15, clips[i][0]))
                spans.append((i, st + 0.15, clips[i][1]))
            elif full is not None:
                spans.append((i, st + 0.15, max(0.5, d - 0.3)))
            st += d
        has_audio = bool(voice) or (music is not None and Path(music).is_file())
        video_only = tmpd / "video.mp4" if has_audio else out
        layer = None
        timed: dict = {}
        if composer is not None and word_timer is not None and composer.edit.captions.enabled \
                and not composer.edit.words:
            from .edit import scene_speech, split_words
            for i, (wav, dur) in clips.items():
                got = word_timer.scene(wav, split_words(scene_speech(script.scenes[i])), dur)
                if got:
                    timed[i] = got
        if word_timer is not None:
            # «Карта шагов» показывает шаг по точному времени слова, даже когда субтитры выключены
            from .edit import scene_speech, split_words
            for i, (wav, dur) in clips.items():
                if i not in timed and script.scenes[i].template == "step_map":
                    got = word_timer.scene(wav, split_words(scene_speech(script.scenes[i])), dur)
                    if got:
                        timed[i] = got
        from .motion.layout import report as motion_layout  # «Моушн»: раскладка для слоя поверх ролика
        motion_layout(durations, spans, timed)
        bind_speech(ctx, script, durations, spans, timed)
        if composer is not None:
            composer.bind(ctx, durations, voice, spans, fps, timed)
            if getattr(composer, "broll", None):
                composer.prepare_broll(ctx, fps, tmpd)
        elif backdrop is None:
            layer = make_character_layer(character, ctx, script, durations, fps, voice)
        if backdrop is not None and hasattr(backdrop, "bind"):
            backdrop.bind(ctx.w, ctx.h, durations)
        enc = pick_encoder()
        try:
            _encode(ctx, script, durations, video_only, fps, progress, layer, backdrop, overlay, composer,
                    encoder=enc)
        except EncoderError:
            if enc == SOFTWARE_ENCODER:
                raise
            # аппаратный кодек сломался посреди ролика (драйвер, память видеокарты) —
            # больше его не берём и пересобираем на процессоре
            _broken_encoders.add(enc[0])
            _encode(ctx, script, durations, video_only, fps, progress, layer, backdrop, overlay, composer,
                    encoder=SOFTWARE_ENCODER)
        if has_audio:
            _mix_audio(video_only, out, voice, Path(music) if music and Path(music).is_file() else None,
                       sum(durations), music_volume, ducking=music_ducking, fade_s=music_fade,
                       start_s=music_start)
    if progress:
        progress(1.0)
    return out


def composer_frame_png(composer, script: Script, brand: BrandSettings, t: float, scale: float = 0.4,
                       durations: Optional[list[float]] = None, spans=None) -> bytes:
    """Кадр ролика с форматом редактора в момент t (с начала ролика) — для плеера до рендера."""
    ctx = Ctx(brand=brand, scale=scale, w=int(W * scale) // 2 * 2, h=int(H * scale) // 2 * 2)
    durations = durations or [s.duration_s for s in script.scenes]
    composer.bind(ctx, durations, [], spans or [], FPS)
    bind_speech(ctx, script, durations, spans or [])
    total = sum(durations)
    t = max(0.0, min(total - 0.01, t))
    st, idx = 0.0, 0
    for i, d in enumerate(durations):
        if t < st + d or i == len(durations) - 1:
            idx = i
            break
        st += d
    img = render_frame(ctx, script.scenes[idx], t - st, durations[idx], t, total, idx, composer=composer)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
