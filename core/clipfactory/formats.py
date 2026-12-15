"""Форматы ролика редактора: раскладка кадра, авто-субтитры, стикеры, бит.

Composer рисует кадр целиком вместо render.render_frame, когда в проекте выбран формат
(ProjectEdit.format). Каждый формат меняет именно рендер, а не подпись:

- talking  — «Разговорный с персонажем»: графика сцены сверху, персонаж крупно снизу, титры по голосу;
- split    — «Сплит-экран»: сверху моушн-графика + кинетические слова с жёлтым ключевым словом,
             снизу неподвижная сцена (комната со столом) с двумя персонажами и стикерами;
- list     — «Список»: шапка с названием и пункты топа, которые копятся по одному;
- dialog   — «Диалог двух персонажей»: два персонажа, реплики-пузыри по очереди, рот у говорящего;
- tutorial — «Туториал»: «Шаг N», окно терминала с печатающимися строками, стрелка, точки шагов.
"""
from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Optional, Sequence

from PIL import Image, ImageDraw, ImageFilter

from . import safezones
from .edit import ProjectEdit, scene_roles, scene_speech, word_timeline
from .render import (FADE_IN, FADE_OUT, TEMPLATE_DRAW, WIPE, Ctx, _a, clamp, composite_layer, draw_lines,
                     ease_back, ease_out, prog, rgb, template_layer)
from .scenes_layouts import layout_scale
from .scenes_extra import INK, YELLOW, draw_arrow, draw_window, step_lines
from .script import Scene, Script
from .textlayout import fit_text, get_font, wrap

log = logging.getLogger("clipfactory")

SYSTEM_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf",
                "C:/Windows/Fonts/segoeuib.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"]


def caption_font(edit: ProjectEdit, size: int, ctx: Ctx):
    c = edit.captions
    if c.font == "system":
        p = next((x for x in SYSTEM_FONTS if Path(x).is_file()), None)
        return get_font(size, 700, p)
    return get_font(size, 900 if c.font == "montserrat_black" else 800, ctx.font_path)


def default_characters():
    """Два встроенных персонажа, если в проекте свои не выбраны."""
    from .character.model import Character
    a = Character.model_validate({
        "name": "Лёша", "style": "flat",
        "head": {"variant": "oval", "color": "#E8B48F"}, "hair": {"variant": "short", "color": "#3B2A20"},
        "clothes": {"variant": "hoodie", "color": "#26272B", "color2": "#3A3D44"},
        "accessories": [{"id": "beanie", "color": "#C9A27A"}]})
    b = Character.model_validate({
        "name": "Ника", "style": "flat",
        "head": {"variant": "round", "color": "#F1C7A8"}, "hair": {"variant": "curly", "color": "#7A3E1E"},
        "clothes": {"variant": "sweater", "color": "#F28C28", "color2": "#3A3D44"}})
    return a, b


def _text_case(w: str, case: str) -> str:
    if case == "upper":
        return w.upper()
    if case == "lower":
        return w.lower()
    return w[:1].upper() + w[1:].lower() if w else w


PUNCH_S = 0.6
# макеты, которые в «Туториале» рисуются целиком, а не окном терминала
SELF_CONTAINED = ("step_map", "card_grid")


def hook_punch(img: Image.Image, t: float) -> Image.Image:
    """Первые 0,6 с ролика: кадр «въезжает» с 115 % до 100 % и гаснет белая вспышка."""
    p = clamp(t / PUNCH_S)
    k = 1 + 0.15 * (1 - ease_out(p))
    w, h = img.size
    if k > 1.002:
        nw, nh = int(w * k) // 2 * 2, int(h * k) // 2 * 2
        big = img.resize((nw, nh), Image.Resampling.BILINEAR)
        x, y = (nw - w) // 2, (nh - h) // 2
        img = big.crop((x, y, x + w, y + h))
    flash = 0.55 * max(0.0, 1 - t / 0.15)
    if flash > 0.01:
        img = Image.blend(img, Image.new("RGB", (w, h), (255, 255, 255)), flash)
    return img


class Composer:
    def __init__(self, edit: ProjectEdit, script: Script, character=None, character2=None,
                 beat_info: Optional[dict] = None, music_start: float = 0.0, first_speaker: Optional[str] = None,
                 stock=None):
        """character — (Character, CharacterUse) из проекта или None; character2 — Character или None.

        Второй персонаж — один источник правды: CharacterUse.partner_id (подставлен в use.partner);
        character2 — запасной путь для старых проектов (ProjectEdit.character2_id).
        first_speaker — кто начинает диалог ("main"/"partner"); по умолчанию берётся из CharacterUse."""
        self.edit, self.script = edit, script
        self.fmt = edit.format
        # стоковые вставки: stock — broll.StockVideo; без него вставки не рисуются
        self.stock = stock
        self.broll = {c.scene: c for c in edit.broll if c.scene < len(script.scenes)} if stock is not None else {}
        self.broll_frames: dict[int, tuple[Path, int]] = {}
        self.character = character
        use = character[1] if character else None
        partner = getattr(use, "partner", None) if use is not None else None
        self.character2 = partner if partner is not None else character2
        if first_speaker is None:
            first_speaker = getattr(use, "first_speaker", "main") if use is not None else "main"
        self.first_speaker = first_speaker if first_speaker in ("main", "partner") else "main"
        self.beat_info, self.music_start = beat_info, music_start
        self.durations: list[float] = [s.duration_s for s in script.scenes]
        self.starts: list[float] = []
        self.words: list[dict] = []
        self.grid: list[float] = []
        self.voice: list = []
        self.layers: dict = {}
        self._cache: dict = {}
        self.roles = scene_roles(script)

    # ---------- раскладка во времени ----------
    def beat_grid(self, total: float) -> list[float]:
        if not self.beat_info:
            return []
        from .beats import video_grid
        return video_grid(self.beat_info, total, self.music_start, self.edit.beat.unit)

    def adjust_durations(self, durations: Sequence[float], minimum: Optional[Sequence[float]] = None) -> list[float]:
        """«Синхронизация с битом»: склейки сцен встают на доли (сцены только удлиняются)."""
        if not (self.edit.beat.enabled and self.beat_info):
            return list(durations)
        from .beats import snap_durations
        grid = self.beat_grid(sum(durations) + 8)
        return snap_durations(durations, grid, self.edit.beat.strength, minimum)

    def bind(self, ctx: Ctx, durations: Sequence[float], voice: Sequence[tuple[float, Path]],
             spans: Sequence[tuple[int, float, float]], fps: int,
             timed: Optional[dict] = None) -> None:
        self.ctx_size = (ctx.w, ctx.h)
        self.durations = list(durations)
        self.starts, st = [], 0.0
        for d in self.durations:
            self.starts.append(st)
            st += d
        self.total = st
        self.voice = list(voice)
        self.spans = list(spans)
        self.words = word_timeline(self.script, self.edit, self.durations, self.spans, timed) if self.edit.captions.enabled \
            else []
        self.grid = self.beat_grid(self.total)
        self.stickers = sorted(self.edit.stickers, key=lambda s: s.start)
        if self.edit.beat.enabled and self.grid:
            from .beats import snap_time
            self.stickers = [s.model_copy(update={"start": snap_time(s.start, self.grid, self.edit.beat.strength),
                                                  "end": snap_time(s.end, self.grid, self.edit.beat.strength)})
                             for s in self.stickers]
        self._build_layers(ctx, fps)

    def timeline(self) -> dict:
        return {"durations": [round(d, 3) for d in self.durations],
                "spans": [[i, round(a, 3), round(d, 3)] for i, a, d in self.spans], "total": round(self.total, 3)}

    def speaker(self, index: int) -> int:
        """Кто говорит в сцене: 0 — главный персонаж, 1 — второй (только «Диалог», реплики по очереди)."""
        if self.fmt != "dialog":
            return 0
        return (index + (1 if self.first_speaker == "partner" else 0)) % 2

    # ---------- персонажи ----------
    def _chars(self):
        a, b = default_characters()
        ch1 = self.character[0] if self.character else a
        use1 = self.character[1] if self.character else None
        ch2 = self.character2 or b
        return ch1, use1, ch2

    def _layer(self, ch, ctx_w: int, ctx_h: int, fps: int, placement: str, size: str, framing: str, voice,
               gestures: bool = True):
        from .character.animate import CharacterLayer, CharacterUse
        use = CharacterUse(character_id=None, placement=placement, size=size, framing=framing, gestures=gestures)
        scenes = [(s.template, st, d) for s, st, d in zip(self.script.scenes, self.starts, self.durations)]
        return CharacterLayer(ch, use, ctx_w, ctx_h, fps, scenes, self.total, voice=voice)

    def _build_layers(self, ctx: Ctx, fps: int) -> None:
        self.layers = {}
        ch1, use1, ch2 = self._chars()
        fmt = self.fmt
        voice_all = self.voice
        if fmt == "talking":
            self.layers["a"] = self._layer(ch1, ctx.w, ctx.h, fps, "bottom", "l", "half", voice_all,
                                           use1.gestures if use1 else True)
        elif fmt == "split":
            self._split_ch = int((ctx.h - ctx.h // 2) * 1.46)
            self.layers["a"] = self._layer(ch1, ctx.w, self._split_ch, fps, "left", "l", "half", voice_all)
            self.layers["b"] = self._layer(ch2, ctx.w, self._split_ch, fps, "right", "l", "half", [], gestures=True)
        elif fmt == "dialog":
            va, vb = self._split_voice()
            self.layers["a"] = self._layer(ch1, ctx.w, ctx.h, fps, "left", "m", "full", va)
            self.layers["b"] = self._layer(ch2, ctx.w, ctx.h, fps, "right", "m", "full", vb)
        elif fmt in ("tutorial", "list") and self.character:
            self.layers["a"] = self._layer(ch1, ctx.w, ctx.h, fps, "right", "s", "full", voice_all)

    def _split_voice(self):
        """Голос по сценам: чётные — первому персонажу, нечётные — второму."""
        if not self.voice:
            return [], []
        a, b = [], []
        for (start, wav) in self.voice:
            idx = next((i for i in range(len(self.starts)) if self.starts[i] <= start - 0.1 < self.starts[i]
                        + self.durations[i]), 0)
            (a if self.speaker(idx) == 0 else b).append((start, wav))
        return a, b

    # ---------- кадр ----------
    def frame(self, ctx: Ctx, scene: Scene, index: int, t: float, dur: float, global_t: float) -> Image.Image:
        ga = 1.0
        tr = self.edit.effects.transition
        if tr != "cut":
            ga = clamp(t / FADE_IN) if index > 0 else 1.0
            ga *= clamp((dur - t) / FADE_OUT) if index < len(self.durations) - 1 else 1.0
        b = self._broll(ctx, index, t)
        self._broll_on = b is not None  # split: верхняя половина показывает вставку вместо своего фона
        frame = b if b is not None else self._background(ctx, global_t)
        # Composer создают только для проекта с выбранным форматом (см. editor_api.composer_for)
        assert self.fmt is not None
        draw = {"talking": self._talking, "split": self._split, "list": self._list, "dialog": self._dialog,
                "tutorial": self._tutorial}[self.fmt]
        # векторная графика формата рисуется на отдельном слое: ImageDraw не смешивает полупрозрачное с фоном
        fg = Image.new("RGBA", (ctx.w, ctx.h), (0, 0, 0, 0))
        draw(frame, ImageDraw.Draw(fg), ctx, scene, index, t, dur, global_t, ga)
        composite_layer(frame, fg)
        ov = Image.new("RGBA", (ctx.w, ctx.h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        self._stickers(ov, ctx, global_t)
        if self.words and not (self.fmt == "dialog" and self.edit.captions.position == "auto"):
            self._captions(d, ctx, global_t)
        if self.edit.effects.progress_bar:
            d.rectangle((0, 0, int(ctx.w * clamp(global_t / self.total if self.total else 0)), ctx.u(10)),
                        fill=ctx.accent + (200,))
        if ctx._logo is not None:
            ov.alpha_composite(ctx._logo, safezones.logo_xy(self.edit.platform, ctx.w, ctx.h, ctx._logo.width,
                                                            ctx._logo.height, ctx.u(50), ctx.u(60)))
        composite_layer(frame, ov)
        if tr == "wipe" and index > 0 and t < WIPE:
            p = t / WIPE
            wipe = Image.new("RGBA", (ctx.w, ctx.h), (0, 0, 0, 0))
            wd = ImageDraw.Draw(wipe)
            x = -ctx.w * 0.6 + (ctx.w * 2.2) * ease_out(p)
            band = ctx.u(260)
            wd.polygon([(x, 0), (x + band, 0), (x + band - ctx.u(500), ctx.h), (x - ctx.u(500), ctx.h)],
                       fill=ctx.accent + (_a(0.9 * (1 - p)),))
            composite_layer(frame, wipe)
        out = frame.convert("RGB")
        if self.edit.effects.beat_pulse and self.grid:
            out = self._pulse(out, global_t)
        if self.edit.effects.hook_punch and global_t < PUNCH_S:
            out = hook_punch(out, global_t)
        return out

    def prepare_broll(self, ctx: Ctx, fps: int, workdir: Path) -> None:
        """Перед рендером: раскладывает вставки сцен на кадры (произвольный доступ из потоков рендера)."""
        for i, clip in list(self.broll.items()):
            dur = self.durations[i] if i < len(self.durations) else 0
            if dur <= 0:
                continue
            d = workdir / f"broll_{i}"
            try:
                n = self.stock.prepare(clip, dur, ctx.w, ctx.h, fps, d)
            except Exception as e:  # noqa: BLE001 — нет файла или ffmpeg не справился: сцена с обычным фоном
                log.warning("broll scene %s skipped: %s", i, e)
                n = 0
            if n:
                self.broll_frames[i] = (d, n)
            else:
                self.broll.pop(i, None)
        self._fps = fps

    def _broll(self, ctx: Ctx, index: int, t: float) -> Optional[Image.Image]:
        clip = self.broll.get(index)
        if clip is None:
            return None
        from .broll import BrollError, darken
        try:
            pre = self.broll_frames.get(index)
            if pre is not None:
                d, n = pre
                k = min(n, max(1, int(t * getattr(self, "_fps", 30)) + 1))
                img = Image.open(d / f"{k:05d}.jpg").convert("RGB")
                if img.size != (ctx.w, ctx.h):
                    img = img.resize((ctx.w, ctx.h))
            else:
                img = self.stock.frame(clip, t, ctx.w, ctx.h)
        except (BrollError, OSError) as e:
            log.warning("broll scene %s: %s", index, e)
            return None
        return darken(img, clip.dim)

    def _background(self, ctx: Ctx, global_t: float) -> Image.Image:
        frame = ctx.background().copy()
        blob = ctx._blob
        assert blob is not None  # background() создаёт пятно вместе с фоном
        bx = int(ctx.w * 0.55 + ctx.u(160) * math.sin(global_t * 0.35) - blob.width / 2)
        by = int(ctx.h * 0.3 + ctx.u(220) * math.cos(global_t * 0.27) - blob.height / 2)
        sx, sy = max(0, -bx), max(0, -by)
        frame.alpha_composite(blob, (max(0, bx), max(0, by)), (sx, sy))
        return frame

    def _pulse(self, img: Image.Image, t: float) -> Image.Image:
        import bisect
        k = bisect.bisect_right(self.grid, t) - 1
        if k < 0:
            return img
        dt = t - self.grid[k]
        amp = 0.03 * math.exp(-dt / 0.12)
        if amp < 0.002:
            return img
        w, h = img.size
        nw, nh = int(w * (1 + amp)) // 2 * 2, int(h * (1 + amp)) // 2 * 2
        big = img.resize((nw, nh), Image.Resampling.BILINEAR)
        x, y = (nw - w) // 2, (nh - h) // 2
        return big.crop((x, y, x + w, y + h))

    # ---------- графика сцены в области ----------
    def _scene_layer(self, ctx: Ctx, scene: Scene, t: float, ga: float) -> Image.Image:
        return template_layer(ctx, scene, t, ga)

    def _content_box(self, ctx: Ctx, scene: Scene, index: int):
        """Рамка содержимого сцены в «устоявшемся» кадре — одна на сцену, чтобы не дрожал масштаб."""
        key = ("box", index, ctx.w, scene.template, scene.text, tuple(scene.items or ()), scene.subtext)
        if key not in self._cache:
            lay = self._scene_layer(ctx, scene, min(scene.duration_s, max(2.5, scene.duration_s * 0.85)) + 2.0, 1.0)
            bb = lay.getchannel("A").getbbox() or (0, 0, ctx.w, ctx.h)
            pad = ctx.u(30)
            self._cache[key] = (max(0, bb[0] - pad), max(0, bb[1] - pad), min(ctx.w, bb[2] + pad),
                                min(ctx.h, bb[3] + pad))
        return self._cache[key]

    def _paste_fit(self, frame: Image.Image, ctx: Ctx, scene: Scene, index: int, t: float, ga: float,
                   box: tuple[int, int, int, int], max_scale: float = 1.0) -> None:
        if scene.template in SELF_CONTAINED:
            self._paste_native(frame, ctx, scene, t, ga, box)
            return
        lay = self._scene_layer(ctx, scene, t, ga)
        sx0, sy0, sx1, sy1 = self._content_box(ctx, scene, index)
        bw, bh = box[2] - box[0], box[3] - box[1]
        k = min(max_scale, bw / max(1, sx1 - sx0), bh / max(1, sy1 - sy0))
        crop = lay.crop((sx0, sy0, sx1, sy1))
        nw, nh = max(1, int((sx1 - sx0) * k)), max(1, int((sy1 - sy0) * k))
        crop = crop.resize((nw, nh), Image.Resampling.BILINEAR)
        x = box[0] + (bw - nw) // 2
        y = box[1] + (bh - nh) // 2
        _paste(frame, crop, x, y)

    def _paste_native(self, frame: Image.Image, ctx: Ctx, scene: Scene, t: float, ga: float,
                      box: tuple[int, int, int, int]) -> None:
        """Макет, который сам раскладывается под форму области («Карта шагов», «Сетка карточек»), рисуется
        прямо в размер области, а не уменьшенной копией кадра 9:16: текст остаётся крупным."""
        bw, bh = max(2, box[2] - box[0]), max(2, box[3] - box[1])
        sub = Ctx(brand=ctx.brand, scale=layout_scale(bw, bh), w=bw, h=bh, font_path=ctx.font_path,
                  speech=ctx.speech)
        lay = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        TEMPLATE_DRAW[scene.template](ImageDraw.Draw(lay), sub, scene, t, ga)
        _paste(frame, lay, box[0], box[1])

    # ---------- форматы ----------
    def _talking(self, frame, d, ctx, scene, index, t, dur, gt, ga):
        top = ctx.u(70)
        self._paste_fit(frame, ctx, scene, index, t, ga, (ctx.u(40), top, ctx.w - ctx.u(40), int(ctx.h * 0.42)))
        lay = self.layers.get("a")
        if lay is not None:
            lay.draw(frame, gt)

    def _room(self, w: int, h: int) -> Image.Image:
        key = ("room", w, h)
        if key in self._cache:
            return self._cache[key]
        im = Image.new("RGBA", (w, h), (22, 32, 61, 255))
        d = ImageDraw.Draw(im)
        for y in range(h):  # стена: сверху темнее
            k = y / h
            d.line([(0, y), (w, y)], fill=(int(18 + 12 * k), int(26 + 16 * k), int(52 + 22 * k), 255))
        u = w / 1080
        # окно с ночным городом
        wx0, wy0, wx1, wy1 = int(70 * u), int(90 * u), int(330 * u), int(330 * u)
        d.rounded_rectangle((wx0, wy0, wx1, wy1), radius=int(10 * u), fill=(30, 44, 86, 255),
                            outline=(70, 84, 130, 255), width=max(1, int(6 * u)))
        d.line([((wx0 + wx1) // 2, wy0), ((wx0 + wx1) // 2, wy1)], fill=(70, 84, 130, 255), width=max(1, int(5 * u)))
        for i in range(7):
            bx = wx0 + int((20 + i * 34) * u)
            d.rectangle((bx, wy1 - int((40 + (i * 37) % 90) * u), bx + int(24 * u), wy1), fill=(20, 28, 56, 255))
        # полка с растением и лампа
        d.rectangle((int(760 * u), int(150 * u), int(1010 * u), int(166 * u)), fill=(92, 64, 44, 255))
        d.rounded_rectangle((int(900 * u), int(96 * u), int(950 * u), int(150 * u)), radius=int(8 * u),
                            fill=(176, 92, 60, 255))
        for k in range(5):
            a = -1.2 + k * 0.6
            d.ellipse((int((925 + 40 * math.sin(a)) * u) - int(16 * u), int((80 - 30 * math.cos(a)) * u) - int(10 * u),
                       int((925 + 40 * math.sin(a)) * u) + int(16 * u), int((80 - 30 * math.cos(a)) * u) + int(10 * u)),
                      fill=(80, 170, 110, 255))
        glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse((int(80 * u), int(400 * u), int(520 * u), int(900 * u)), fill=(255, 190, 110, 60))
        im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(int(60 * u) or 1)))
        self._cache[key] = im
        return im

    def _desk(self, w: int, h: int) -> Image.Image:
        key = ("desk", w, h)
        if key in self._cache:
            return self._cache[key]
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        u = w / 1080
        top = int(h * 0.74)
        d.rectangle((0, top, w, h), fill=(107, 74, 46, 255))
        d.rectangle((0, top, w, top + int(18 * u)), fill=(140, 100, 64, 255))
        d.rectangle((0, top + int(18 * u), w, top + int(26 * u)), fill=(80, 54, 34, 255))
        # ноутбук и кружка
        d.polygon([(int(430 * u), top), (int(650 * u), top), (int(620 * u), top - int(130 * u)),
                   (int(460 * u), top - int(130 * u))], fill=(60, 64, 76, 255))
        d.ellipse((int(530 * u), top - int(80 * u), int(550 * u), top - int(60 * u)), fill=(140, 150, 170, 255))
        d.rounded_rectangle((int(160 * u), top - int(70 * u), int(220 * u), top + int(4 * u)), radius=int(8 * u),
                            fill=(230, 230, 236, 255))
        self._cache[key] = im
        return im

    def _split(self, frame, d, ctx, scene, index, t, dur, gt, ga):
        hh = ctx.h // 2
        # верх: моушн-графика на своём фоне
        top = Image.new("RGBA", (ctx.w, hh), (0, 0, 0, 0))
        tb = Image.new("RGBA", (ctx.w, hh), rgb("#0B0D16") + (255,))
        glow = Image.new("RGBA", (ctx.w, hh), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse((ctx.w * 0.15, -hh * 0.3, ctx.w * 1.05, hh * 0.8), fill=(26, 33, 64, 255))
        tb.alpha_composite(glow.filter(ImageFilter.GaussianBlur(ctx.u(80) or 1)))
        top.alpha_composite(tb)
        if not getattr(self, "_broll_on", False):
            frame.alpha_composite(top, (0, 0))
        cap_h = int(ctx.h * 0.13) if self.words and self._cap_pos(ctx) < hh * 0.3 else ctx.u(40)
        self._paste_fit(frame, ctx, scene, index, t, ga, (ctx.u(30), cap_h, ctx.w - ctx.u(30), hh - ctx.u(30)), 0.8)
        # низ: неподвижная сцена с двумя персонажами за столом
        bottom = self._room(ctx.w, ctx.h - hh).copy()
        chars = Image.new("RGBA", (ctx.w, self._split_ch), (0, 0, 0, 0))
        for key in ("a", "b"):
            lay = self.layers.get(key)
            if lay is not None:
                lay.draw(chars, gt)
        # пояс персонажей — за столом (стол на 0.74 высоты нижней половины)
        _paste(bottom, chars, 0, int((ctx.h - hh) * 0.86) - self._split_ch)
        bottom.alpha_composite(self._desk(ctx.w, ctx.h - hh))
        frame.alpha_composite(bottom, (0, hh))
        d.rectangle((0, hh - ctx.u(2), ctx.w, hh + ctx.u(2)), fill=(0, 0, 0, 150))

    def _list(self, frame, d, ctx, scene, index, t, dur, gt, ga):
        n = len(self.script.scenes)
        if scene.template in ("cta",) or (index == 0 and n > 2):
            self._paste_fit(frame, ctx, scene, index, t, ga, (0, ctx.u(120), ctx.w, ctx.h - ctx.u(120)))
            return
        title = self.script.title
        f, lines, lh = fit_text(title.upper(), ctx.u(900), ctx.u(240), ctx.u(84), min_size=ctx.u(40), weight=900,
                                path=ctx.font_path)
        draw_lines(d, ctx, lines, f, lh, 0, ctx.u(170), ctx.text, 1.0, align="left", x_left=ctx.u(90))
        y = ctx.u(170) + len(lines) * lh + ctx.u(70)
        items = [i for i, s in enumerate(self.script.scenes) if not (i == 0 and n > 2) and s.template != "cta"]
        cur = items.index(index) if index in items else 0
        avail = ctx.h - y - ctx.u(220)
        row = min(ctx.u(190), avail / max(1, len(items)))
        nf = get_font(int(row * 0.36), 900, ctx.font_path)
        for k, si in enumerate(items):
            if k > cur:
                break
            s = self.script.scenes[si]
            on = k == cur
            p = ease_out(prog(t, 0.05, 0.45)) if on else 1.0
            a = (1.0 if on else 0.42) * (ga if on else 1.0)
            r = row * 0.3
            cx, cy = ctx.u(90) + r, y + row / 2
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(YELLOW if on else (90, 94, 104)) + (_a(a * p),))
            d.text((cx, cy), str(k + 1), font=nf, fill=INK + (_a(a * p),), anchor="mm")
            size = int(row * (0.34 if on else 0.26))
            tf = get_font(size, 800 if on else 600, ctx.font_path)
            txt = wrap(s.text, tf, ctx.w - ctx.u(300))[0]
            d.text((cx + r + ctx.u(36) - ctx.u(60) * (1 - p), cy), txt, font=tf, fill=ctx.text + (_a(a * p),),
                   anchor="lm")
            y += row
        lay = self.layers.get("a")
        if lay is not None:
            lay.draw(frame, gt)

    def _bubble(self, d, ctx, text: str, left: bool, t: float, ga: float, y: float, faded: bool = False):
        f = get_font(ctx.u(54), 700, ctx.font_path)
        lines = wrap(text, f, ctx.u(620))[:4]
        p = ease_back(prog(t, 0.05, 0.35)) if not faded else 1.0
        chars = None if faded else int(sum(len(x) + 1 for x in lines) * clamp((t - 0.1) / 1.2))
        bw = max(f.getlength(x) for x in lines) + ctx.u(80)
        bh = len(lines) * ctx.u(66) + ctx.u(60)
        x0 = ctx.u(70) if left else ctx.w - ctx.u(70) - bw
        fill = (244, 245, 247) if left else ctx.accent
        txt = INK if left else (255, 255, 255)
        a = (0.45 if faded else 1.0) * ga * clamp(p)
        y0 = y - bh * (0.2 * (1 - clamp(p)))
        d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), radius=ctx.u(30), fill=fill + (_a(a),))
        tx = x0 + (ctx.u(70) if left else bw - ctx.u(70))
        d.polygon([(tx - ctx.u(20), y0 + bh - 2), (tx + ctx.u(20), y0 + bh - 2), (tx, y0 + bh + ctx.u(36))],
                  fill=fill + (_a(a),))
        remaining = chars
        for i, ln in enumerate(lines):
            if remaining is not None:
                if remaining <= 0:
                    break
                ln = ln[:remaining]
                remaining -= len(lines[i]) + 1
            d.text((x0 + ctx.u(40), y0 + ctx.u(30) + i * ctx.u(66)), ln, font=f, fill=txt + (_a(a),), anchor="la")

    def _dialog(self, frame, d, ctx, scene, index, t, dur, gt, ga):
        f = get_font(ctx.u(44), 800, ctx.font_path)
        title = self.script.title.upper()
        tw = f.getlength(title)
        d.rounded_rectangle((ctx.w / 2 - tw / 2 - ctx.u(30), ctx.u(110), ctx.w / 2 + tw / 2 + ctx.u(30), ctx.u(190)),
                            radius=ctx.u(40), fill=(255, 255, 255, 30))
        d.text((ctx.w / 2, ctx.u(150)), title, font=f, fill=ctx.text + (255,), anchor="mm")
        for key in ("a", "b"):
            lay = self.layers.get(key)
            if lay is not None:
                lay.draw(frame, gt)
        if index > 0:
            prev = self.script.scenes[index - 1]
            self._bubble(d, ctx, prev.text, self.speaker(index - 1) == 0, 9.0, 1.0, ctx.u(300), faded=True)
        self._bubble(d, ctx, scene.text, self.speaker(index) == 0, t, ga, ctx.u(300) + (ctx.u(330) if index > 0 else 0))

    def _tutorial(self, frame, d, ctx, scene, index, t, dur, gt, ga):
        n = len(self.script.scenes)
        if scene.template in ("title", "cta") and (index == 0 or index == n - 1):
            self._paste_fit(frame, ctx, scene, index, t, ga, (0, ctx.u(140), ctx.w, int(ctx.h * 0.8)))
        elif scene.template in SELF_CONTAINED:
            # «Карта шагов» и «Сетка карточек» сами показывают шаги — вместо окна терминала рисуем макет
            self._paste_fit(frame, ctx, scene, index, t, ga, (0, ctx.u(110), ctx.w, int(ctx.h * 0.76)))
        else:
            step = index if n > 2 else index + 1
            p = ease_out(prog(t, 0, 0.4))
            bf = get_font(ctx.u(40), 800, ctx.font_path)
            label = f"ШАГ {step}"
            lw = bf.getlength(label) + ctx.u(48)
            d.rounded_rectangle((ctx.u(90), ctx.u(150), ctx.u(90) + lw, ctx.u(214)), radius=ctx.u(32),
                                fill=ctx.accent + (_a(p * ga),))
            d.text((ctx.u(90) + lw / 2, ctx.u(182)), label, font=bf, fill=(255, 255, 255, _a(p * ga)), anchor="mm")
            tf, lines, lh = fit_text(scene.text.upper(), ctx.u(900), ctx.u(260), ctx.u(76), min_size=ctx.u(40),
                                     weight=900, path=ctx.font_path)
            draw_lines(d, ctx, lines, tf, lh, 0, ctx.u(250), ctx.text, p * ga, align="left", x_left=ctx.u(90))
            top = ctx.u(270) + len(lines) * lh + ctx.u(50)
            box = (ctx.u(70), top, ctx.w - ctx.u(70), top + ctx.u(620))
            draw_window(d, ctx, box, step_lines(scene) if scene.template != "step" else step_lines(scene), t, ga)
            draw_arrow(d, ctx, (ctx.w * 0.3, box[3] + ctx.u(320)), (ctx.w * 0.44, box[3] + ctx.u(30)),
                       ease_out(prog(t, 1.0, 0.5)), (255, 98, 70), ga)
        # точки шагов
        r = ctx.u(9)
        x0 = ctx.w / 2 - (n - 1) * r * 2
        for i in range(n):
            col = ctx.accent if i == index else (90, 94, 104)
            w = r * (3 if i == index else 1)
            d.rounded_rectangle((x0 + i * r * 4 - w, ctx.h - ctx.u(120) - r, x0 + i * r * 4 + w, ctx.h - ctx.u(120) + r),
                                radius=r, fill=col + (255,))
        lay = self.layers.get("a")
        if lay is not None:
            lay.draw(frame, gt)

    # ---------- стикеры ----------
    def _stickers(self, ov: Image.Image, ctx: Ctx, gt: float):
        for st in self.stickers:
            if not (st.start <= gt <= st.end):
                continue
            p = ease_back(prog(gt, st.start, 0.3))
            out = clamp((st.end - gt) / 0.2)
            sc = max(0.0, p) * (0.85 + 0.15 * out)
            if sc <= 0.02:
                continue
            f = get_font(max(6, int(ctx.u(64) * sc)), 900, ctx.font_path)
            tw = f.getlength(st.text)
            w, h = tw + ctx.u(48) * sc, ctx.u(96) * sc
            cx, cy = st.x * ctx.w, st.y * ctx.h
            img = Image.new("RGBA", (int(w + 8), int(h + 8)), (0, 0, 0, 0))
            id_ = ImageDraw.Draw(img)
            id_.rounded_rectangle((4, 4, w + 4, h + 4), radius=int(h * 0.18), fill=rgb(st.color) + (_a(out),))
            id_.text(((w + 8) / 2, (h + 8) / 2), st.text, font=f, fill=rgb(st.fg) + (_a(out),), anchor="mm")
            wob = st.rot + 3 * math.sin((gt - st.start) * 6) * math.exp(-(gt - st.start) * 2)
            img = img.rotate(wob, resample=Image.Resampling.BICUBIC, expand=True)
            _paste(ov, img, int(cx - img.width / 2), int(cy - img.height / 2))

    # ---------- субтитры ----------
    def _cap_pos(self, ctx: Ctx) -> float:
        pos: str = self.edit.captions.position
        if pos == "auto":
            # без формата (None) — как у неизвестного: снизу
            pos = {"split": "top_split", "talking": "talk", "tutorial": "bottom", "list": "bottom"}.get(
                self.fmt or "", "bottom")
        y = {"top": 0.16, "center": 0.5, "bottom": 0.8, "seam": 0.5, "top_split": 0.075,
             "talk": 0.465}[pos] * ctx.h
        if self.edit.platform:
            c = self.edit.captions
            base = ctx.u(96) * c.size
            down = base * (1.5 if c.style in ("two_lines", "plate") else 0.95)
            y = safezones.clamp_caption_y(self.edit.platform, y, ctx.w, ctx.h, base * 0.95, down)
        return y

    def _cap_maxw(self, ctx: Ctx) -> float:
        return safezones.caption_max_width(self.edit.platform, ctx.w, ctx.h, ctx.w * 0.86)

    def _captions(self, d, ctx: Ctx, gt: float):
        c = self.edit.captions
        import bisect
        starts = [w["start"] for w in self.words]
        k = bisect.bisect_right(starts, gt) - 1
        if k < 0:
            return
        cur = self.words[k]
        if gt > cur["end"] + 0.35:
            return
        y = self._cap_pos(ctx)
        base = int(ctx.u(96) * c.size)
        col, hl = rgb(c.color), rgb(c.highlight)
        stroke = ctx.u(c.outline) if c.outline else 0
        p = prog(gt, cur["start"], 0.18)
        dy: float
        if c.animation == "pop":
            sc, dy, al = 0.75 + 0.25 * ease_back(p), 0, clamp(p * 2)
        elif c.animation == "bounce":
            sc, dy, al = 1.0, -ctx.u(40) * math.sin(math.pi * clamp(p)) * (1 - clamp(p)), clamp(p * 3)
        elif c.animation == "fade":
            sc, dy, al = 1.0, 0, clamp(p)
        else:
            sc, dy, al = 1.0, 0, 1.0
        if c.style == "word":
            w = _text_case(cur["text"].rstrip(".,;:…"), c.case)
            size = max(8, int(base * 1.25 * sc))
            f = caption_font(self.edit, size, ctx)
            while f.getlength(w) > self._cap_maxw(ctx) and size > ctx.u(40):
                size = int(size * 0.9)
                f = caption_font(self.edit, size, ctx)
            tw = f.getlength(w)
            yy = y + dy
            if cur["key"]:
                pad = ctx.u(22)
                box = (ctx.w / 2 - tw / 2 - pad, yy - size * 0.62, ctx.w / 2 + tw / 2 + pad, yy + size * 0.62)
                if c.shadow:
                    d.rounded_rectangle((box[0] + ctx.u(8), box[1] + ctx.u(10), box[2] + ctx.u(8), box[3] + ctx.u(10)),
                                        radius=ctx.u(12), fill=(0, 0, 0, _a(0.45 * al)))
                d.rounded_rectangle(box, radius=ctx.u(12), fill=hl + (_a(al),))
                d.text((ctx.w / 2, yy), w, font=f, fill=INK + (_a(al),), anchor="mm")
            else:
                if c.shadow:
                    d.text((ctx.w / 2 + ctx.u(6), yy + ctx.u(8)), w, font=f, fill=(0, 0, 0, _a(0.5 * al)), anchor="mm")
                d.text((ctx.w / 2, yy), w, font=f, fill=col + (_a(al),), anchor="mm", stroke_width=stroke,
                       stroke_fill=(0, 0, 0, _a(al)))
            return
        # группы слов: караоке (≤4), две строки (≤8), плашка (≤5)
        limit = {"karaoke": 4, "two_lines": 8, "plate": 5}[c.style]
        group = self._group(k, limit)
        f = caption_font(self.edit, int(base * (0.8 if c.style == "two_lines" else 0.9)), ctx)
        words = [_text_case(w["text"], c.case) for w in group]
        maxw = self._cap_maxw(ctx)
        lines: list[list[int]] = []
        cur_line: list[int] = []
        widths: list[float] = []
        space = f.getlength(" ")
        for i, w in enumerate(words):
            ww = f.getlength(w)
            lw = sum(widths[j] for j in cur_line) + space * len(cur_line)
            if cur_line and lw + ww > maxw:
                lines.append(cur_line)
                cur_line = []
            cur_line.append(i)
            widths.append(ww)
        if cur_line:
            lines.append(cur_line)
        lh = f.size * 1.2
        y0 = y - len(lines) * lh / 2 + dy
        g0 = prog(gt, group[0]["start"], 0.18)
        ga2 = clamp(g0 * 2) if c.animation != "none" else 1.0
        if c.style == "plate":
            tw_max = max(sum(widths[j] for j in ln) + space * (len(ln) - 1) for ln in lines)
            pad = ctx.u(28)
            d.rounded_rectangle((ctx.w / 2 - tw_max / 2 - pad, y0 - pad * 0.6, ctx.w / 2 + tw_max / 2 + pad,
                                 y0 + len(lines) * lh + pad * 0.4), radius=ctx.u(18), fill=(255, 255, 255, _a(ga2)))
        for li, ln in enumerate(lines):
            tw = sum(widths[j] for j in ln) + space * (len(ln) - 1)
            x = ctx.w / 2 - tw / 2
            yy = y0 + li * lh
            for j in ln:
                gw = group[j]
                on = gw["start"] <= gt <= gw["end"] + 0.05
                if c.style == "plate":
                    light = sum(hl) / 3 > 170
                    fill: tuple[int, ...] = ((44, 92, 220) if light else hl) if (gw["key"] or on) else INK
                    d.text((x, yy), words[j], font=f, fill=fill + (_a(ga2),), anchor="la")
                else:
                    fill = hl if on else col
                    if gw["key"] and not on:
                        fill = tuple(int(0.55 * a + 0.45 * b) for a, b in zip(hl, col))
                    if c.shadow:
                        d.text((x + ctx.u(5), yy + ctx.u(6)), words[j], font=f, fill=(0, 0, 0, _a(0.5 * ga2)),
                               anchor="la")
                    d.text((x, yy), words[j], font=f, fill=fill + (_a(ga2),), anchor="la", stroke_width=stroke,
                           stroke_fill=(0, 0, 0, _a(ga2)))
                x += widths[j] + space

    def _group(self, k: int, limit: int) -> list[dict]:
        """Группа слов вокруг k: внутри одной сцены, рвётся на точке."""
        sc = self.words[k]["scene"]
        start = k
        groups, cur = [], []
        i = k
        while i > 0 and self.words[i - 1]["scene"] == sc:
            i -= 1
        while i < len(self.words) and self.words[i]["scene"] == sc:
            cur.append(i)
            if len(cur) >= limit or self.words[i]["text"][-1:] in ".!?…":
                groups.append(cur)
                cur = []
            i += 1
        if cur:
            groups.append(cur)
        g = next((g for g in groups if start in g), [start])
        return [self.words[j] for j in g]


def _paste(frame: Image.Image, im: Image.Image, x: int, y: int) -> None:
    sx, sy = max(0, -x), max(0, -y)
    dx, dy = max(0, x), max(0, y)
    w = min(im.width - sx, frame.width - dx)
    h = min(im.height - sy, frame.height - dy)
    if w > 0 and h > 0:
        frame.alpha_composite(im, (dx, dy), (sx, sy, sx + w, sy + h))


def speech_of(scene: Scene) -> str:
    return scene_speech(scene)
