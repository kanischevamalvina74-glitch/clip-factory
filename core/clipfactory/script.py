"""Сценарий ролика: схема, промпты, разбор и санитизация ответа модели."""
from __future__ import annotations

import json
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

from .llm import LLMClient, LLMError

TEMPLATES: dict[str, str] = {
    "title": "Крупный заголовок с подзаголовком — открытие ролика",
    "bullets": "Список из 2–5 коротких пунктов, появляются по очереди",
    "bar_chart": "Столбчатая диаграмма: пункты вида «Подпись: число»",
    "quote": "Цитата или яркий факт, печатается как на машинке",
    "cta": "Призыв к действию с кнопкой — финал ролика",
    "icon_text": "Простая фигура-иконка и короткий текст",
}
# Шаблоны сцен редактора (галерея «Шаблоны»): модель их не выбирает сама — их ставит шаблон ролика,
# поэтому в JSON-схеме генерации остаются только базовые TEMPLATES.
EXTRA_TEMPLATES: dict[str, str] = {
    "kinetic": "Кинетические титры: слова по одному крупно, ключевые — плашкой",
    "compare": "Сравнение в две колонки: subtext «А | Б», пункты «А: …» / «Б: …»",
    "before_after": "До / После со шторкой: subtext «До | После», items — два описания",
    "stat": "Статистика: большое число со счётчиком и растущий график",
    "timeline": "Таймлайн: пункты «год: событие» по очереди",
    "quiz": "Опрос / викторина: вопрос, 2–4 варианта, subtext — правильный ответ, таймер",
    "meme": "Мем: подпись сверху и снизу, в центре иконка или персонаж",
    "fact": "Факт дня: карточка «Знаете ли вы?»",
    "step": "Шаг туториала: окно терминала/экрана, строки печатаются, стрелка",
}
ALL_TEMPLATES: dict[str, str] = {**TEMPLATES, **EXTRA_TEMPLATES}
TemplateName = Literal["title", "bullets", "bar_chart", "quote", "cta", "icon_text", "kinetic", "compare",
                       "before_after", "stat", "timeline", "quiz", "meme", "fact", "step"]
# Роль сцены в драматургии ролика (чипы «Сцены от ИИ» на таймлайне)
ROLES: dict[str, str] = {"hook": "Хук", "problem": "Проблема", "demo": "Демонстрация", "twist": "Поворот",
                         "cta": "Призыв"}
RoleName = Literal["hook", "problem", "demo", "twist", "cta"]
# Движение камеры по кадру «Живой сцены» (раскадровка: «зум», «крупно», «таймлапс», «портрет»…)
CameraName = Literal["auto", "zoom_in", "zoom_out", "pan", "static"]
CAMERAS: dict[str, str] = {"auto": "Авто (лёгкий наезд)", "zoom_in": "Наезд / зум", "zoom_out": "Отъезд",
                           "pan": "Панорама / таймлапс", "static": "Статично"}
ICONS = ("circle", "square", "triangle", "star", "ring", "bolt")

MAX_SCENES = 12
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(s: str | None, limit: int) -> str:
    if not s:
        return ""
    s = _CTRL.sub("", str(s))
    s = re.sub(r"[*_`#]+", "", s)  # markdown-мусор
    s = re.sub(r"[ \t]+", " ", s).strip()
    return s[:limit].strip()


class Scene(BaseModel):
    template: TemplateName = "title"
    duration_s: float = Field(4.0, ge=1.5, le=15)
    text: str = Field(..., min_length=1, max_length=160)
    subtext: Optional[str] = Field(None, max_length=200)
    items: Optional[list[str]] = None
    voiceover: Optional[str] = Field(None, max_length=600)
    icon: Optional[str] = None
    animation: Literal["auto", "fade", "slide", "pop", "typewriter"] = "auto"
    role: Optional[RoleName] = None  # None — по положению сцены (см. edit.scene_roles)
    # поля раскадровки (storyboard/): у обычных сценариев — значения по умолчанию
    visual: Optional[str] = Field(None, max_length=600)   # что в кадре + действие персонажа (для «Живых сцен»)
    camera: CameraName = "auto"
    mute: bool = False            # сцена без голоса («—» в колонке озвучки)
    fixed: bool = False           # длина задана раскадровкой: голос ускоряется под окно сцены
    footnote: Optional[str] = Field(None, max_length=160)  # мелкая подпись внизу кадра (дисклеймер)

    @field_validator("items")
    @classmethod
    def _items(cls, v):
        if v is None:
            return v
        v = [clean_text(x, 60) for x in v if clean_text(x, 60)]
        return v[:6] or None


def speech_text(s: Scene) -> str:
    """Что произносит голос в сцене: voiceover, иначе экранный текст; у немой сцены — ничего."""
    if s.mute:
        return ""
    return (s.voiceover or " ".join([s.text] + (s.items or []))).strip()


STORY_FIELDS = ("visual", "camera", "mute", "fixed", "footnote")


def keep_story_fields(old: "Script", new: "Script") -> "Script":
    """После правки сценария моделью (она видит только базовые поля) возвращает поля раскадровки
    сценам на тех же местах, если число сцен не изменилось."""
    if len(old.scenes) != len(new.scenes):
        return new
    scenes = []
    for a, b in zip(old.scenes, new.scenes):
        upd = {k: getattr(a, k) for k in STORY_FIELDS}
        if a.fixed:
            upd["duration_s"] = a.duration_s
        scenes.append(b.model_copy(update=upd))
    return new.model_copy(update={"scenes": scenes})


class Script(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    scenes: list[Scene] = Field(..., min_length=1, max_length=MAX_SCENES)

    @property
    def total_s(self) -> float:
        return sum(s.duration_s for s in self.scenes)


_SCENE_KEYS = ("scenes", "сцены", "slides", "слайды", "frames", "кадры", "shots", "parts", "segments")
_TEXT_KEYS = ("text", "title", "heading", "headline", "header", "caption", "content", "заголовок", "текст",
              "message", "line", "voiceover", "subtext", "description")


def _find_scenes(data, depth: int = 0):
    """Список сцен из ответа модели, даже если она вложила его глубже или назвала иначе."""
    if isinstance(data, list):
        return data
    if not isinstance(data, dict) or depth > 2:
        return None
    low = {str(k).strip().lower(): v for k, v in data.items()}
    for k in _SCENE_KEYS:
        if isinstance(low.get(k), list):
            return low[k]
    for v in data.values():  # {"script": {"scenes": [...]}}
        if isinstance(v, dict):
            found = _find_scenes(v, depth + 1)
            if found:
                return found
    for v in data.values():  # любой список объектов
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            return v
    return None


def _scene_dict(raw) -> Optional[dict]:
    if isinstance(raw, str):
        return {"text": raw}
    if not isinstance(raw, dict):
        return None
    return {str(k).strip().lower(): v for k, v in raw.items()}


def sanitize_raw(data, theme: str = "") -> dict:
    """Чистит то, что вернула модель, до валидации pydantic."""
    if not isinstance(data, (dict, list)):
        raise ValueError("ожидался JSON-объект")
    scenes_in = _find_scenes(data)
    if scenes_in is None:
        scenes_in = []
    if not isinstance(scenes_in, list):
        raise ValueError("scenes должен быть списком")
    scenes = []
    for item in scenes_in[:MAX_SCENES]:
        raw = _scene_dict(item)
        if raw is None:
            continue
        tpl = str(raw.get("template") or raw.get("type") or "").strip().lower().replace("-", "_")
        if tpl not in ALL_TEMPLATES:
            tpl = "bullets" if isinstance(raw.get("items"), list) and raw.get("items") else "icon_text"
        try:
            dur = float(raw.get("duration_s", raw.get("duration", 4)))
        except (TypeError, ValueError):
            dur = 4.0
        items = raw.get("items") or raw.get("points") or raw.get("bullets")
        if isinstance(items, list):
            norm = []
            for it in items:
                if isinstance(it, dict):  # {"label":..,"value":..}
                    label = it.get("label") or it.get("name") or it.get("text") or ""
                    val = it.get("value")
                    it = f"{label}: {val}" if val is not None else str(label)
                norm.append(str(it))
            items = norm
        else:
            items = None
        text = ""
        for k in _TEXT_KEYS:
            if isinstance(raw.get(k), str) and clean_text(raw[k], 160):
                text = clean_text(raw[k], 160)
                break
        if not text:
            if items and clean_text(items[0], 160):
                text = clean_text(items[0], 160)
            else:
                continue
        if len(text) > 90 and tpl != "quote":  # слишком длинный текст — сокращаем экран, полный — в голос
            if not isinstance(raw.get("voiceover"), str) or not raw["voiceover"].strip():
                raw["voiceover"] = text
            text = shorten(text, 80)
        icon = str(raw.get("icon") or "").lower() or None
        role = str(raw.get("role") or "").strip().lower()
        scenes.append({
            **({"role": role} if role in ROLES else {}),
            "template": tpl,
            "duration_s": max(1.5, min(15.0, dur)),
            "text": text,
            "subtext": clean_text(raw.get("subtext") if isinstance(raw.get("subtext"), str) else None, 200) or None,
            "items": items,
            "voiceover": clean_text(raw.get("voiceover") if isinstance(raw.get("voiceover"), str) else None, 600)
            or None,
            "icon": icon if icon in ICONS else None,
        })
    title = clean_text(data.get("title") if isinstance(data, dict) else None, 120)
    if not title and isinstance(data, dict):
        title = clean_text(data.get("название") or data.get("name"), 120)
    return {"title": title or clean_text(theme, 120) or (scenes[0]["text"] if scenes else "Без названия"),
            "scenes": scenes}


def shorten(s: str, limit: int) -> str:
    s = s.strip()
    if len(s) <= limit:
        return s
    cut = s[:limit].rsplit(" ", 1)[0].rstrip(",.;:—- ")
    return (cut or s[:limit]) + "…"


def _close_truncated(text: str) -> str:
    """Дописывает закрывающие скобки, если модель оборвала JSON на полуслове."""
    stack, in_str, esc = [], False, False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack:
            stack.pop()
    out = text + ('"' if in_str else "")
    out = re.sub(r",\s*$", "", out.rstrip())
    out = re.sub(r':\s*$', ": null", out)
    return out + "".join(reversed(stack))


def _loads_lenient(chunk: str):
    try:
        return json.loads(chunk)
    except json.JSONDecodeError:
        pass
    fixed = re.sub(r",\s*([}\]])", r"\1", chunk)  # висячие запятые
    fixed = re.sub(r"^\s*//.*$", "", fixed, flags=re.M)  # комментарии
    try:
        return json.loads(fixed)
    except json.JSONDecodeError:
        pass
    try:
        return json.loads(_close_truncated(fixed))
    except json.JSONDecodeError:
        pass
    try:  # одинарные кавычки, True/False — как у Python
        import ast
        val = ast.literal_eval(fixed)
        if isinstance(val, (dict, list)):
            return val
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        pass
    raise ValueError("не удалось разобрать JSON")


def extract_json(text: str):
    text = (text or "").strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()  # рассуждения reasoning-моделей
    fence = re.search(r"```(?:json|JSON)?\s*(.*?)(```|$)", text, re.S)
    if fence and ("{" in fence.group(1) or "[" in fence.group(1)):
        text = fence.group(1).strip()
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if not starts:
        raise ValueError("в ответе нет JSON-объекта")
    start = min(starts)
    closer = "}" if text[start] == "{" else "]"
    end = text.rfind(closer)
    chunk = text[start:end + 1] if end > start else text[start:]
    try:
        return _loads_lenient(chunk)
    except ValueError:
        if end > start:
            return _loads_lenient(text[start:])
        raise


def parse_script(text: str, theme: str = "") -> Script:
    return Script.model_validate(sanitize_raw(extract_json(text), theme))


# ---------- запасной путь: сцены из обычного текста ----------
_JUNK = set(TEMPLATES) | set(ICONS) | {"auto", "fade", "slide", "pop", "typewriter", "null", "none"}


def _strings(data) -> list[str]:
    out: list[str] = []
    if isinstance(data, str):
        out.append(data)
    elif isinstance(data, dict):
        for k, v in data.items():
            if str(k).lower() in ("template", "type", "icon", "animation"):
                continue
            out += _strings(v)
    elif isinstance(data, list):
        for v in data:
            out += _strings(v)
    return out


def text_lines(raw: str) -> list[str]:
    """Осмысленные фразы из ответа модели: строки JSON или обычный текст."""
    raw = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S)
    try:
        chunks = _strings(extract_json(raw))
    except (ValueError, json.JSONDecodeError):
        chunks = [raw]
    lines: list[str] = []
    for chunk in chunks:
        for line in re.split(r"[\r\n]+", chunk):
            line = re.sub(r"^\s*(?:[-–—•*]|\d{1,2}[.)]|сцена\s*\d+[:.)]?)\s*", "", line, flags=re.I)
            line = re.sub(r'^[\s"\'{}\[\],:]+|[\s"\'{}\[\],]+$', "", line)
            if not line:
                continue
            for sent in re.split(r"(?<=[.!?…])\s+", line):
                sent = clean_text(sent, 300)
                if (len(sent) < 8 or len(sent.split()) < 2 or sent.lower() in _JUNK
                        or not re.search(r"[A-Za-zА-Яа-яЁё]{2}", sent)):
                    continue
                if re.fullmatch(r"[\w_]+\s*:\s*.*", sent) and sent.split(":")[0].strip().lower() in (
                        "title", "text", "subtext", "voiceover", "scenes", "duration_s", "items"):
                    continue
                if sent not in lines:
                    lines.append(sent)
    return lines


def scenes_from_text(lines: list[str], theme: str, n: int, title: str | None = None) -> Optional[Script]:
    """Собирает сценарий из фраз, если модель не смогла выдать сцены в JSON."""
    theme_c = clean_text(theme, 120)
    body = [ln for ln in lines if ln.lower() != theme_c.lower()]
    if not body:
        return None
    head = shorten(clean_text(title, 120) or theme_c or body[0], 80)
    mid_n = max(1, min(MAX_SCENES - 2, n - 2, len(body)))
    scenes = [{"template": "title", "duration_s": 3.5, "text": head, "voiceover": head}]
    for ln in body[:mid_n]:
        scenes.append({"template": "icon_text", "duration_s": 4.0, "text": shorten(ln, 70),
                       "icon": ICONS[(len(scenes) - 1) % len(ICONS)], "voiceover": clean_text(ln, 600)})
    scenes.append({"template": "cta", "duration_s": 3.0, "text": "Подпишись, чтобы не пропустить продолжение",
                   "voiceover": "Подпишись, чтобы не пропустить продолжение."})
    return Script.model_validate({"title": head, "scenes": scenes})


def fit_durations(script: Script, target_s: float | None) -> Script:
    if not target_s:
        return script
    total = script.total_s
    if total <= 0 or abs(total - target_s) / target_s < 0.2:
        return script
    k = target_s / total
    for s in script.scenes:
        s.duration_s = round(max(1.5, min(15.0, s.duration_s * k)), 2)
    return script


SCRIPT_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "scenes": {
            "type": "array", "minItems": 1, "maxItems": MAX_SCENES,
            "items": {
                "type": "object",
                "properties": {
                    "template": {"type": "string", "enum": list(TEMPLATES)},
                    "duration_s": {"type": "number"},
                    "text": {"type": "string"},
                    "subtext": {"type": "string"},
                    "items": {"type": "array", "items": {"type": "string"}},
                    "icon": {"type": "string", "enum": list(ICONS)},
                    "voiceover": {"type": "string"},
                },
                "required": ["template", "duration_s", "text", "voiceover"],
            },
        },
    },
    "required": ["title", "scenes"],
}

EXAMPLE = {"title": "3 привычки для сна", "scenes": [
    {"template": "title", "duration_s": 3, "text": "3 привычки для крепкого сна", "voiceover": "Три привычки, которые улучшат сон."},
    {"template": "bullets", "duration_s": 6, "text": "Что помогает", "items": ["Режим", "Тёмная комната", "Без экрана"],
     "voiceover": "Ложитесь в одно время, затемните комнату и уберите телефон."},
    {"template": "cta", "duration_s": 3, "text": "Подпишись", "subtext": "Завтра — ещё советы", "voiceover": "Подпишитесь, чтобы не пропустить."},
]}

SYSTEM_PROMPT = """Ты сценарист коротких вертикальных роликов (Reels/Shorts/TikTok) с моушн-графикой.
Отвечай ТОЛЬКО одним JSON-объектом без пояснений и без markdown.
Поля объекта: "title" (строка) и "scenes" (массив сцен, НЕ пустой).
Поля сцены:
- "template": одно из title, bullets, bar_chart, quote, cta, icon_text
- "duration_s": число секунд от 2 до 8
- "text": главный текст сцены, до 60 символов (обязательно)
- "subtext": необязательная подпись, до 90 символов
- "items": для bullets — 2–5 коротких пунктов; для bar_chart — строки «Подпись: число»
- "icon": для icon_text — circle, square, triangle, star, ring или bolt
- "voiceover": текст закадрового голоса для этой сцены (обязательно)
Правила: первая сцена — title с хуком на первые 3 секунды: voiceover начинается сразу с главного (до 45 символов
в первой фразе), без приветствий и «сегодня расскажу»; приём — вопрос, неожиданная цифра, запрет («Не делай…»)
или интрига. Последняя сцена — cta. Пиши на русском, коротко и ёмко.
Не выдумывай точные статистические данные: в bar_chart используй условные или общеизвестные значения.
Пример ответа:
""" + json.dumps(EXAMPLE, ensure_ascii=False)


def scene_count(length_s: int) -> int:
    return max(3, min(8, round(length_s / 4)))


def build_messages(theme: str, length_s: int, scenes_hint: int | None = None, variant: int | None = None,
                   total: int | None = None, hint: str | None = None) -> list[dict]:
    n = scenes_hint or scene_count(length_s)
    extra = ""
    if variant and total and total > 1:
        extra = (f"\nЭто ролик №{variant} из серии в {total} роликов на одну тему. "
                 f"Раскрой отдельный, не повторяющийся аспект темы.")
    if hint:
        extra += f"\nПожелание автора: {clean_text(hint, 300)}"
    user = (f"Тема: {theme}\nДлительность ролика: около {length_s} секунд. "
            f"В массиве scenes должно быть {n} сцен (не меньше 3)."
            f"{extra}\nВерни только JSON.")
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


class ScriptError(LLMError):
    """Модель так и не выдала годный сценарий. Сообщение — человеческое, для карточки."""


FAIL_MESSAGE = ("Модель не справилась со сценарием. Нажмите «Перегенерировать» "
                "или выберите модель покрупнее в «Настройках».")


def _why(e: Exception) -> str:
    """Короткая причина для повторного запроса к модели (без дампа pydantic)."""
    if isinstance(e, ValidationError):
        errs = e.errors()
        if any(err.get("loc", ())[:1] == ("scenes",) and err.get("type") == "too_short" for err in errs):
            return "в массиве scenes нет ни одной сцены"
        err = errs[0]
        return f"поле {'.'.join(str(x) for x in err.get('loc', ()))}: {err.get('msg', '')}"[:160]
    return str(e)[:160]


def _chat(llm: LLMClient, messages: list[dict], temperature: float | None = None, schema: dict | None = None) -> str:
    if schema is not None:
        try:
            return llm.chat(messages, temperature=temperature, schema=schema)
        except TypeError:  # клиент без поддержки схемы
            pass
    return llm.chat(messages, temperature=temperature)


def _ask(llm: LLMClient, messages: list[dict], theme: str = "", n: int = 5, fallback: bool = True) -> Script:
    """До трёх попыток получить JSON-сценарий, затем запасной путь через простой список тезисов."""
    answers: list[str] = []
    raw = _chat(llm, messages, schema=SCRIPT_SCHEMA)
    answers.append(raw)
    try:
        return parse_script(raw, theme)
    except (ValueError, ValidationError) as e:
        why = _why(e)
    # 2) просим исправить свой ответ
    repair = messages + [
        {"role": "assistant", "content": raw[:4000]},
        {"role": "user", "content": f"Ответ не прошёл проверку: {why}. Верни только корректный JSON: "
                                    f"объект с полями title и scenes, где scenes — массив из {n} сцен "
                                    "с полями template, duration_s, text, voiceover. Без текста вокруг."},
    ]
    raw = _chat(llm, repair, temperature=0.2, schema=SCRIPT_SCHEMA)
    answers.append(raw)
    try:
        return parse_script(raw, theme)
    except (ValueError, ValidationError) as e:
        why = _why(e)
    # 3) новая попытка с нуля, строже
    fresh = [messages[0], {**messages[-1], "content": messages[-1]["content"]
                           + f"\nВажно: scenes не может быть пустым, нужно {n} сцен. Ответ начни с символа {{."}]
    raw = _chat(llm, fresh, temperature=0.4, schema=SCRIPT_SCHEMA)
    answers.append(raw)
    try:
        return parse_script(raw, theme)
    except (ValueError, ValidationError) as e:
        why = _why(e)
    if not fallback:
        raise ScriptError(FAIL_MESSAGE) from None
    # 4) запасной путь: тезисы обычным текстом — с этим справляются даже маленькие модели
    plain = [{"role": "user", "content": f"Тема короткого ролика: {theme}\nНапиши {max(1, n - 2)} коротких "
                                         "тезисов на русском, каждый с новой строки, без нумерации, без JSON."}]
    try:
        raw = llm.chat(plain, temperature=0.5)
        answers.insert(0, raw)
    except LLMError:
        pass
    for ans in answers:
        script = scenes_from_text(text_lines(ans), theme, n)
        if script:
            return script
    raise ScriptError(FAIL_MESSAGE) from None


def generate_script(llm: LLMClient, theme: str, length_s: int = 30, variant: int | None = None,
                    total: int | None = None, hint: str | None = None) -> Script:
    theme = clean_text(theme, 500)
    if not theme:
        raise ValueError("Пустая тема")
    n = scene_count(length_s)
    messages = build_messages(theme, length_s, variant=variant, total=total, hint=hint)
    return fit_durations(_ask(llm, messages, theme, n), length_s)


def lang_rule(lang: str) -> str:
    """Для переведённых роликов: правки остаются на языке ролика."""
    if not lang or lang == "ru":
        return ""
    from .translate import LANGS  # translate импортирует script — поэтому здесь
    name = LANGS[lang][1] if lang in LANGS else lang
    return (f"\nВажно: тексты сценария на языке {name}. Все новые и изменённые тексты (text, subtext, items, "
            f"voiceover, title) пиши на этом же языке, не переводи на русский.")


def revise_script(llm: LLMClient, script: Script, instruction: str, lang: str = "ru") -> Script:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "Текущий сценарий:\n"
         + script.model_dump_json(exclude_none=True, exclude={"scenes": {"__all__": set(STORY_FIELDS)}})
         + f"\n\nИзмени его по просьбе: {clean_text(instruction, 1000)}\nВерни весь сценарий целиком в JSON."
         + lang_rule(lang)},
    ]
    return keep_story_fields(script, _ask(llm, messages, script.title, len(script.scenes), fallback=False))


def human_error(e: Exception) -> str:
    """Короткое русское сообщение для карточки вместо технического текста."""
    msg = str(e)
    if isinstance(e, ScriptError):
        return msg
    if isinstance(e, ValidationError) or "validation error" in msg:
        return FAIL_MESSAGE
    if isinstance(e, LLMError):
        if "Timeout" in msg:
            return "Модель не ответила вовремя. Попробуйте ещё раз или увеличьте тайм-аут в «Настройках»."
        if msg.startswith("Нет связи"):
            return "Нет связи с моделью. Проверьте, что Ollama запущена, или настройки API в «Настройках»."
        m = re.match(r"Модель ответила (\d{3})", msg)
        if m:
            code = int(m.group(1))
            if code == 404:
                return "Модель не найдена. Выберите установленную модель в «Настройках»."
            if code in (401, 403):
                return "Доступ к модели запрещён: проверьте API-ключ в «Настройках»."
            if code == 429:
                return "Слишком много запросов к модели. Подождите минуту и нажмите «Перегенерировать»."
            return f"Модель вернула ошибку {code}. Нажмите «Перегенерировать» или выберите другую модель."
        return msg[:200]
    if isinstance(e, ValueError):
        return msg[:200]
    return f"Ошибка генерации: {type(e).__name__}"
