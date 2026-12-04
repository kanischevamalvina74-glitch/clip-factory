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
TemplateName = Literal["title", "bullets", "bar_chart", "quote", "cta", "icon_text"]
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

    @field_validator("items")
    @classmethod
    def _items(cls, v):
        if v is None:
            return v
        v = [clean_text(x, 60) for x in v if clean_text(x, 60)]
        return v[:6] or None


class Script(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    scenes: list[Scene] = Field(..., min_length=1, max_length=MAX_SCENES)

    @property
    def total_s(self) -> float:
        return sum(s.duration_s for s in self.scenes)


def sanitize_raw(data: dict) -> dict:
    """Чистит то, что вернула модель, до валидации pydantic."""
    if not isinstance(data, dict):
        raise ValueError("ожидался JSON-объект")
    scenes_in = data.get("scenes") or []
    if not isinstance(scenes_in, list):
        raise ValueError("scenes должен быть списком")
    scenes = []
    for raw in scenes_in[:MAX_SCENES]:
        if not isinstance(raw, dict):
            continue
        tpl = str(raw.get("template", "")).strip().lower().replace("-", "_")
        if tpl not in TEMPLATES:
            tpl = "bullets" if raw.get("items") else "icon_text"
        try:
            dur = float(raw.get("duration_s", raw.get("duration", 4)))
        except (TypeError, ValueError):
            dur = 4.0
        items = raw.get("items")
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
        text = clean_text(raw.get("text") or raw.get("title") or "", 160)
        if not text:
            if items:
                text = clean_text(items[0], 160)
            else:
                continue
        icon = str(raw.get("icon") or "").lower() or None
        scenes.append({
            "template": tpl,
            "duration_s": max(1.5, min(15.0, dur)),
            "text": text,
            "subtext": clean_text(raw.get("subtext"), 200) or None,
            "items": items,
            "voiceover": clean_text(raw.get("voiceover"), 600) or None,
            "icon": icon if icon in ICONS else None,
        })
    return {"title": clean_text(data.get("title"), 120) or (scenes[0]["text"] if scenes else "Без названия"),
            "scenes": scenes}


def extract_json(text: str) -> dict:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("в ответе нет JSON-объекта")
    return json.loads(text[start:end + 1])


def parse_script(text: str) -> Script:
    return Script.model_validate(sanitize_raw(extract_json(text)))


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


SYSTEM_PROMPT = """Ты сценарист коротких вертикальных роликов (Reels/Shorts/TikTok) с моушн-графикой.
Отвечай ТОЛЬКО одним JSON-объектом без пояснений и без markdown.
Схема:
{"title": "строка",
 "scenes": [{"template": "title|bullets|bar_chart|quote|cta|icon_text",
             "duration_s": число от 2 до 8,
             "text": "главный текст сцены, до 60 символов",
             "subtext": "необязательная подпись, до 90 символов",
             "items": ["для bullets — 2–5 коротких пунктов", "для bar_chart — «Подпись: число»"],
             "icon": "для icon_text: circle|square|triangle|star|ring|bolt",
             "voiceover": "текст закадрового голоса для этой сцены"}]}
Правила: первая сцена — title (цепляющий хук), последняя — cta. Пиши на русском, коротко и ёмко.
Не выдумывай точные статистические данные: в bar_chart используй условные или общеизвестные значения."""


def build_messages(theme: str, length_s: int, scenes_hint: int | None = None, variant: int | None = None,
                   total: int | None = None) -> list[dict]:
    n = scenes_hint or max(3, min(8, round(length_s / 4)))
    extra = ""
    if variant and total and total > 1:
        extra = (f"\nЭто ролик №{variant} из серии в {total} роликов на одну тему. "
                 f"Раскрой отдельный, не повторяющийся аспект темы.")
    user = (f"Тема: {theme}\nДлительность ролика: около {length_s} секунд, примерно {n} сцен."
            f"{extra}\nВерни JSON.")
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def _ask(llm: LLMClient, messages: list[dict]) -> Script:
    raw = llm.chat(messages)
    try:
        return parse_script(raw)
    except (ValueError, ValidationError, json.JSONDecodeError) as e:
        retry = messages + [
            {"role": "assistant", "content": raw[:4000]},
            {"role": "user", "content": f"Ответ не прошёл проверку ({str(e)[:200]}). "
                                        "Верни только корректный JSON по схеме, без текста вокруг."},
        ]
        raw2 = llm.chat(retry, temperature=0.2)
        try:
            return parse_script(raw2)
        except (ValueError, ValidationError, json.JSONDecodeError) as e2:
            raise LLMError(f"Модель дважды вернула некорректный сценарий: {str(e2)[:200]}") from None


def generate_script(llm: LLMClient, theme: str, length_s: int = 30, variant: int | None = None,
                    total: int | None = None) -> Script:
    theme = clean_text(theme, 500)
    if not theme:
        raise ValueError("Пустая тема")
    return fit_durations(_ask(llm, build_messages(theme, length_s, variant=variant, total=total)), length_s)


def revise_script(llm: LLMClient, script: Script, instruction: str) -> Script:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "Текущий сценарий:\n" + script.model_dump_json(exclude_none=True)
         + f"\n\nИзмени его по просьбе: {clean_text(instruction, 1000)}\nВерни весь сценарий целиком в JSON."},
    ]
    return _ask(llm, messages)
