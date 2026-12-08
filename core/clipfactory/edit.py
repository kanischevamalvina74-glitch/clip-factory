"""Монтаж в редакторе: формат ролика, авто-субтитры, стикеры, синхронизация с битом.

Хранится в проекте (колонка edit, JSON ProjectEdit). Если формат не выбран (format=None),
ролик рендерится как раньше — сценами-шаблонами без раскладки формата.

Время слов субтитров. Распознавания речи тут нет: слова раскладываются по длине звучания
озвучки сцены (как в «Живых сценах» без Whisper). Отредактированные пользователем слова
хранятся в words с временем ОТ НАЧАЛА СЦЕНЫ, поэтому переживают перерендер с другой длиной.
"""
from __future__ import annotations

import re
import uuid
from typing import Literal, Optional, Sequence

from pydantic import BaseModel, Field, field_validator

from .broll import BrollClip
from .cover import CoverSettings
from .motion.model import ProjectMotion
from .script import ROLES, Scene, Script

FormatName = Literal["talking", "split", "list", "dialog", "tutorial"]

FORMATS: dict[str, dict] = {
    "talking": {"name": "Разговорный с персонажем", "short": "Персонаж в кадре, титры по голосу"},
    "split": {"name": "Сплит-экран", "short": "Сверху графика, снизу два персонажа"},
    "list": {"name": "Список", "short": "Топ‑N, пункты появляются по одному"},
    "dialog": {"name": "Диалог двух персонажей", "short": "Реплики по очереди, два голоса"},
    "tutorial": {"name": "Туториал", "short": "Шаги, скриншоты, стрелки"},
}

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _hex(v: str, default: str) -> str:
    v = (v or "").strip()
    return v.upper() if HEX.match(v) else default


class CaptionStyle(BaseModel):
    enabled: bool = True
    style: Literal["word", "karaoke", "two_lines", "plate"] = "word"
    case: Literal["upper", "title", "lower"] = "upper"
    position: Literal["auto", "top", "center", "bottom", "seam"] = "auto"
    font: Literal["montserrat", "montserrat_black", "system"] = "montserrat"
    size: float = Field(1.0, ge=0.6, le=1.6)
    color: str = "#FFFFFF"
    highlight: str = "#FFD43B"
    outline: int = Field(6, ge=0, le=16)
    shadow: bool = True
    animation: Literal["pop", "bounce", "fade", "none"] = "pop"
    keywords_auto: bool = True
    keywords: list[str] = Field(default_factory=list, max_length=40)

    @field_validator("color")
    @classmethod
    def _c(cls, v):
        return _hex(v, "#FFFFFF")

    @field_validator("highlight")
    @classmethod
    def _h(cls, v):
        return _hex(v, "#FFD43B")

    @field_validator("keywords")
    @classmethod
    def _k(cls, v):
        out = []
        for w in v:
            w = re.sub(r"\s+", " ", str(w)).strip()[:30]
            if w and w.lower() not in (x.lower() for x in out):
                out.append(w)
        return out


class Word(BaseModel):
    """Слово субтитров: время от начала своей сцены."""
    scene: int = Field(..., ge=0, le=40)
    text: str = Field(..., min_length=1, max_length=40)
    start: float = Field(..., ge=0, le=60)
    end: float = Field(..., ge=0, le=60)
    key: Optional[bool] = None  # None — по ключевым словам

    @field_validator("end")
    @classmethod
    def _end(cls, v, info):
        st = info.data.get("start", 0.0)
        return max(v, st + 0.05)


STICKER_PRESETS: list[dict] = [
    {"text": "ДА", "color": "#5BE38E", "fg": "#0B2414"},
    {"text": "LIVE", "color": "#5BE38E", "fg": "#0B2414"},
    {"text": "ВОН!", "color": "#FF5B6B", "fg": "#FFFFFF"},
    {"text": "0 %", "color": "#FF5B6B", "fg": "#FFFFFF"},
    {"text": "$ ?", "color": "#FFD43B", "fg": "#111111"},
    {"text": "WOW", "color": "#FFD43B", "fg": "#111111"},
    {"text": "?!", "color": "#4C7DFF", "fg": "#FFFFFF"},
    {"text": "НОВОЕ", "color": "#FFFFFF", "fg": "#111111"},
]


class Sticker(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    text: str = Field(..., min_length=1, max_length=24)
    color: str = "#FFD43B"
    fg: str = "#111111"
    start: float = Field(..., ge=0, le=600)
    end: float = Field(..., ge=0, le=600)
    x: float = Field(0.72, ge=0, le=1)   # центр, доля ширины кадра
    y: float = Field(0.62, ge=0, le=1)   # центр, доля высоты кадра
    rot: float = Field(-6, ge=-30, le=30)

    @field_validator("color")
    @classmethod
    def _c(cls, v):
        return _hex(v, "#FFD43B")

    @field_validator("fg")
    @classmethod
    def _f(cls, v):
        return _hex(v, "#111111")

    @field_validator("end")
    @classmethod
    def _end(cls, v, info):
        return max(v, info.data.get("start", 0.0) + 0.2)


class BeatSync(BaseModel):
    enabled: bool = False
    strength: float = Field(0.6, ge=0, le=1)   # «Точность»: на какую долю доли можно сдвинуть склейку
    unit: Literal["half", "beat", "bar"] = "beat"


class Effects(BaseModel):
    transition: Literal["wipe", "fade", "cut"] = "wipe"
    progress_bar: bool = True
    beat_pulse: bool = False   # лёгкий «толчок» кадра на долях музыки
    hook_punch: bool = False   # «удар» в первые 0,6 с: вспышка и наезд камеры к обычному кадру


class ProjectEdit(BaseModel):
    format: Optional[FormatName] = None
    template_id: Optional[str] = None
    captions: CaptionStyle = Field(default_factory=CaptionStyle)
    words: Optional[list[Word]] = None          # None — авто из озвучки
    stickers: list[Sticker] = Field(default_factory=list, max_length=60)
    beat: BeatSync = Field(default_factory=BeatSync)
    effects: Effects = Field(default_factory=Effects)
    character2_id: Optional[str] = None          # второй персонаж (сплит/диалог); None — встроенный
    voice2_id: Optional[str] = None              # второй голос в диалоге; None — тот же голос
    platform: Optional[Literal["tiktok", "reels", "shorts", "all"]] = None  # безопасные зоны; None — не учитывать
    cover: CoverSettings = Field(default_factory=CoverSettings)  # обложка ролика
    broll: list[BrollClip] = Field(default_factory=list, max_length=100)  # стоковые вставки фоном сцен
    lang: str = Field("ru", pattern=r"^[a-z]{2}$")  # язык текста ролика: распознавание слов субтитров
    source_id: Optional[str] = None              # из какого ролика переведён
    motion: ProjectMotion = Field(default_factory=ProjectMotion)  # «Моушн»: титры/хук/концовка движком на Node
    rendered: Optional[dict] = None              # раскладка последнего рендера (длины сцен, голос)


# ---------- роли сцен ----------
def scene_roles(script: Script) -> list[str]:
    """Хук → Проблема → Демонстрация → Поворот → Призыв; явная роль сцены важнее положения."""
    n = len(script.scenes)
    out = []
    for i, s in enumerate(script.scenes):
        if s.role:
            out.append(s.role)
        elif i == 0:
            out.append("hook")
        elif i == n - 1 and n > 1:
            out.append("cta")
        elif i == 1:
            out.append("problem")
        elif i == n - 2 and n > 3:
            out.append("twist")
        else:
            out.append("demo")
    return out


def role_label(role: str) -> str:
    return ROLES.get(role, role)


# ---------- слова и ключевые слова ----------
_WORD = re.compile(r"[\wЁё%$€₽+#\-–]+[?!.,…]*", re.U)


def scene_speech(s: Scene) -> str:
    return (s.voiceover or " ".join([s.text] + (s.items or []))).strip()


def split_words(text: str) -> list[str]:
    raw = [w for w in re.split(r"\s+", text or "") if w.strip()]
    out: list[str] = []
    for w in raw:
        w = w.strip("«»\"“”()[]")
        if not w:
            continue
        # «1 тап»: число склеиваем со следующим словом — так читается одной плашкой
        if out and re.fullmatch(r"\d+([.,]\d+)?", out[-1]) and not re.match(r"\d", w):
            out[-1] = out[-1] + " " + w
            continue
        out.append(w)
    return out


def _norm(w: str) -> str:
    return re.sub(r"[^\wЁё%$ ]+", "", w.lower().replace("ё", "е")).strip()


def auto_keywords(script: Script, limit_per_scene: int = 2) -> list[str]:
    """Ключевые слова без модели: числа и самые длинные слова экранного текста, которые звучат в озвучке."""
    out: list[str] = []
    for s in script.scenes:
        speech = [_norm(w) for w in split_words(scene_speech(s))]
        screen = {_norm(w) for w in split_words(" ".join([s.text] + (s.items or [])))}
        cand: list[str] = [w for w in speech if re.search(r"\d", w)]
        long = sorted({w for w in speech if len(w) >= 6 and (w in screen or not screen)}, key=lambda w: -len(w))
        cand += long
        picked = 0
        for w in cand:
            if w and w not in out:
                out.append(w)
                picked += 1
            if picked >= limit_per_scene:
                break
    return out


def is_key(word: str, keywords: Sequence[str]) -> bool:
    nw = _norm(word)
    if not nw:
        return False
    for k in keywords:
        nk = _norm(k)
        if nk and (nw == nk or (len(nk) >= 5 and nw.startswith(nk[: max(5, len(nk) - 2)]))):
            return True
    return False


def even_words(text: str, dur: float) -> list[tuple[str, float, float]]:
    words = split_words(text)
    if not words or dur <= 0:
        return []
    weights = [len(w) + 2 for w in words]
    total = sum(weights)
    out, t = [], 0.0
    for w, k in zip(words, weights):
        d = dur * k / total
        out.append((w, t, t + d))
        t += d
    return out


# оценка длины речи без синтеза (для таймлайна и предпросмотра до рендера)
CHARS_PER_S = 14.0


def speech_estimate(s: Scene) -> float:
    return len(scene_speech(s)) / CHARS_PER_S


def estimate_layout(script: Script, has_voice: bool) -> tuple[list[float], list[tuple[int, float, float]]]:
    """Длины сцен и отрезки голоса (сцена, начало от старта ролика, длина) — как это сделает рендер."""
    durs, spans, st = [], [], 0.0
    for i, s in enumerate(script.scenes):
        d = s.duration_s
        if has_voice:
            sp = speech_estimate(s)
            d = max(d, sp + 0.4)
            spans.append((i, st + 0.15, sp))
        durs.append(d)
        st += d
    return durs, spans


def word_timeline(script: Script, edit: ProjectEdit, durations: Sequence[float],
                  spans: Sequence[tuple[int, float, float]],
                  timed: Optional[dict[int, list[tuple[str, float, float]]]] = None) -> list[dict]:
    """Слова субтитров с абсолютным временем: {scene, text, start, end, key}.

    timed — время слов сцены от начала её озвучки по распознаванию речи (asr.WordTimer);
    для сцен без него время оценивается по длине слов."""
    starts, st = [], 0.0
    for d in durations:
        starts.append(st)
        st += d
    keys = list(edit.captions.keywords)
    if edit.captions.keywords_auto:
        keys += [k for k in auto_keywords(script) if k not in keys]
    out: list[dict] = []
    if edit.words:
        for w in edit.words:
            if w.scene >= len(durations):
                continue
            a = starts[w.scene] + min(w.start, durations[w.scene])
            b = starts[w.scene] + min(w.end, durations[w.scene])
            if b - a < 0.04:
                continue
            out.append({"scene": w.scene, "text": w.text, "start": round(a, 3), "end": round(b, 3),
                        "key": is_key(w.text, keys) if w.key is None else bool(w.key)})
        return out
    by_scene = {i: (a, d) for i, a, d in spans}
    for i, s in enumerate(script.scenes):
        if i >= len(durations):
            break
        if i in by_scene:
            a, d = by_scene[i]
        else:  # без голоса — титры идут по длине сцены
            a, d = starts[i] + 0.2, max(0.5, durations[i] - 0.5)
        seq = (timed or {}).get(i) if i in by_scene else None
        for w, x, y in seq or even_words(scene_speech(s), d):
            out.append({"scene": i, "text": w, "start": round(a + x, 3), "end": round(a + y, 3),
                        "key": is_key(w, keys)})
    return out


def words_relative(words: Sequence[dict], durations: Sequence[float]) -> list[Word]:
    """Абсолютное время слов → время от начала сцены (для сохранения правок)."""
    starts, st = [], 0.0
    for d in durations:
        starts.append(st)
        st += d
    out = []
    for w in words:
        i = int(w["scene"])
        if 0 <= i < len(starts):
            out.append(Word(scene=i, text=str(w["text"])[:40], start=max(0.0, w["start"] - starts[i]),
                            end=max(0.05, w["end"] - starts[i]), key=w.get("key")))
    return out


# ---------- авто-стикеры ----------
_NUM = re.compile(r"(\$?\d+(?:[.,]\d+)?\s?(?:%|₽|\$|к|k)?(?:\s(?:год[а]?|лет|раз|тап|мин|сек|часа?|дней|дня))?)", re.I)


def auto_stickers(script: Script, durations: Sequence[float], fmt: Optional[str]) -> list[Sticker]:
    """Стикер с числом из экранного текста сцены; на призыве — «ДА». Позиция — под формат."""
    out, st = [], 0.0
    y = 0.62 if fmt == "split" else 0.3
    for i, (s, d) in enumerate(zip(script.scenes, durations)):
        m = _NUM.search(s.text or "") or _NUM.search(s.subtext or "")
        text = None
        preset = STICKER_PRESETS[4] if i % 2 else STICKER_PRESETS[2]
        if m:
            text = m.group(1).strip().upper()
            preset = {"color": "#FFD43B", "fg": "#111111"}
        elif s.template == "cta":
            text, preset = "ДА", STICKER_PRESETS[0]
        if text:
            out.append(Sticker(text=text[:24], color=preset["color"], fg=preset["fg"], start=round(st + min(0.4, d / 4), 2),
                               end=round(st + min(d, max(1.2, d * 0.8)), 2), x=0.72 if i % 2 == 0 else 0.3, y=y,
                               rot=-6 if i % 2 == 0 else 5))
        st += d
    return out
