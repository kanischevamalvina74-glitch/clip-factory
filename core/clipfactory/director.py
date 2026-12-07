"""ИИ-режиссёр: быстрые правки сценария кнопками-чипами через ту же LLM, что и генерация
(Ollama, OpenAI-совместимый API, Groq, NVIDIA — см. llm.make_client)."""
from __future__ import annotations

from typing import Optional

from .edit import FORMATS, scene_roles
from .llm import LLMClient
from .script import ROLES, Script, clean_text, fit_durations, revise_script

ACTIONS: dict[str, dict] = {
    "hook": {"label": "Хук острее",
             "prompt": "Сделай первую сцену (хук) острее и интригующее: коротко, с конфликтом или вопросом, "
                       "чтобы зритель не пролистал в первые 1,5 секунды. Остальные сцены меняй минимально."},
    "shorter": {"label": "Короче",
                "prompt": "Сократи сценарий: убери воду, укороти тексты на экране и закадровый текст примерно на треть. "
                          "Смысл и порядок сцен сохрани."},
    "funnier": {"label": "Смешнее",
                "prompt": "Сделай сценарий смешнее: добавь лёгкий юмор, неожиданные сравнения и самоиронию, "
                          "но без грубости. Структуру сцен сохрани."},
    "numbers": {"label": "+ сцена с цифрами",
                "prompt": "Добавь одну сцену bar_chart с наглядными цифрами по теме (условные или общеизвестные значения, "
                          "не выдумывай точную статистику) перед финальной сценой."},
    "minus10": {"label": "Короче на 10 с",
                "prompt": "Сократи ролик примерно на 10 секунд: объедини или убери самые слабые сцены, "
                          "укороти закадровый текст."},
    "variant": {"label": "Ещё вариант",
                "prompt": "Предложи другой вариант этого сценария на ту же тему: новый хук, другой поворот, "
                          "та же длина. Сцены должны идти как Хук → Проблема → Демонстрация → Поворот → Призыв."},
    "format": {"label": "Разбить под формат",
               "prompt": "Перестрой сценарий под выбранный формат ролика. Сцены: Хук → Проблема → Демонстрация → "
                         "Поворот → Призыв; у каждой сцены поле role: hook, problem, demo, twist или cta."},
}

FORMAT_HINTS: dict[str, str] = {
    "talking": "персонаж говорит в кадре, на экране короткие тезисы, субтитры по словам — пиши разговорно",
    "split": "сверху моушн-графика и слова по одному, снизу два персонажа реагируют; короткие фразы по 3–6 слов",
    "list": "топ-N: каждая сцена — отдельный пункт списка, первая — заголовок топа, последняя — призыв",
    "dialog": "диалог двух персонажей: чётные сцены говорит первый, нечётные — второй; voiceover — реплика",
    "tutorial": "туториал по шагам: каждая сцена — шаг; в items — 1–3 строки команды или действия",
}


def instruction(action: str, fmt: Optional[str], extra: str = "") -> str:
    if action not in ACTIONS and action != "custom":
        raise KeyError(action)
    base = clean_text(extra, 800) if action == "custom" else ACTIONS[action]["prompt"]
    if not base:
        raise ValueError("Пустая просьба")
    if fmt in FORMAT_HINTS:
        base += f"\nФормат ролика: «{FORMATS[fmt]['name']}» — {FORMAT_HINTS[fmt]}."
    if extra and action != "custom":
        base += "\nДополнительно: " + clean_text(extra, 400)
    return base


def run(llm: LLMClient, script: Script, action: str, fmt: Optional[str] = None, extra: str = "",
        lang: str = "ru") -> tuple[Script, str]:
    before = script.total_s
    new = revise_script(llm, script, instruction(action, fmt, extra), lang)
    if action == "minus10":
        new = fit_durations(new, max(8.0, before - 10))
    roles = scene_roles(new)
    flow = " → ".join(ROLES[r] for r in roles)
    label = ACTIONS.get(action, {}).get("label", "Правка")
    return new, f"{label}: {len(new.scenes)} сцен, ~{round(new.total_s)} с. {flow}"
