"""Галерея «Шаблоны» редактора: 14 готовых основ ролика.

Шаблон = формат ролика + стиль субтитров + шаблоны сцен. Применение к проекту меняет только
раскладку и стиль, тексты сценария остаются (по желанию ИИ-режиссёр переписывает их под шаблон).
У каждого шаблона есть пример сцены — из него рисуется настоящая миниатюра галереи.
"""
from __future__ import annotations

from typing import Optional

from .edit import ProjectEdit
from .script import Scene, Script

# middle — шаблон для «средних» сцен (между хуком и призывом); all — для всех, кроме призыва
GALLERY: list[dict] = [
    {"id": "kinetic", "name": "Кинетические титры", "short": "По слову · 10–30 с", "category": "kinetic",
     "format": "talking", "captions": {"style": "word", "enabled": False}, "all": "kinetic", "character": False,
     "sample": {"template": "kinetic", "text": "Это просто, если знать способ", "duration_s": 3}},
    {"id": "screen_chars", "name": "Экран + персонажи", "short": "Сплит · 2 персонажа · 15–40 с", "category": "split",
     "format": "split", "captions": {"style": "word", "position": "auto"}, "new": True,
     "sample": {"template": "bar_chart", "text": "Мой ПК · USB", "items": ["Нагрев: 66", "Память: 70", "Видеокарта: 82"]}},
    {"id": "top_list", "name": "Топ-N список", "short": "Пункты по одному · 20–45 с", "category": "lists",
     "format": "list", "captions": {"style": "karaoke", "position": "bottom"},
     "sample": {"template": "bullets", "text": "Топ-5 привычек", "items": ["Вставай без телефона", "Пиши код 20 минут",
                                                                           "Читай чужой код"]}},
    {"id": "quote", "name": "Цитата", "short": "Плавный текст · 8–15 с", "category": "quotes",
     "format": None, "captions": {"style": "two_lines", "position": "bottom"}, "all": "quote",
     "sample": {"template": "quote", "text": "Лучшее время начать было вчера. Следующее — сегодня.",
                "subtext": "Народная мудрость", "duration_s": 4}},
    {"id": "compare", "name": "Сравнение", "short": "Две колонки · 15–30 с", "category": "compare",
     "format": None, "captions": {"style": "plate", "position": "bottom"}, "middle": "compare",
     "sample": {"template": "compare", "text": "Что учить первым", "subtext": "Python | Java",
                "items": ["А: проще синтаксис", "А: быстрый старт", "Б: скорость", "Б: Android"]}},
    {"id": "before_after", "name": "До / После", "short": "Шторка · 8–20 с", "category": "compare",
     "format": None, "captions": {"style": "plate", "position": "bottom"}, "middle": "before_after",
     "sample": {"template": "before_after", "text": "Рабочий стол", "subtext": "До | После",
                "items": ["Хаос из окон", "Всё по полочкам"], "duration_s": 4}},
    {"id": "stats", "name": "Статистика", "short": "Счётчик + график · 10–20 с", "category": "stats",
     "format": None, "captions": {"style": "karaoke", "position": "bottom"}, "middle": "stat",
     "sample": {"template": "stat", "text": "87%", "subtext": "разработчиков пишут код с ИИ-подсказками"}},
    {"id": "tutorial_step", "name": "Шаг туториала", "short": "Скриншот + стрелки · 20–60 с", "category": "tutorials",
     "format": "tutorial", "captions": {"style": "two_lines", "position": "bottom"}, "middle": "step",
     "sample": {"template": "step", "text": "Открой терминал", "items": ["pip install clipfactory"], "duration_s": 4}},
    {"id": "meme", "name": "Мем", "short": "Подпись сверху/снизу · 5–12 с", "category": "memes",
     "format": None, "captions": {"enabled": False}, "all": "meme",
     "sample": {"template": "meme", "text": "Когда код заработал с первого раза", "subtext": "…и никто не видел",
                "duration_s": 4}},
    {"id": "talking", "name": "Говорящий персонаж", "short": "Губы под голос · 15–60 с", "category": "character",
     "format": "talking", "captions": {"style": "plate", "position": "auto"},
     "sample": {"template": "title", "text": "Зачем учить Python в 2026?"}},
    {"id": "dialog", "name": "Диалог двоих", "short": "Два голоса · 20–45 с", "category": "dialogs",
     "format": "dialog", "captions": {"style": "word", "position": "auto"},
     "sample": {"template": "icon_text", "text": "Ты правда выучил Python за месяц?"}},
    {"id": "fact", "name": "Факт дня", "short": "Карточка + маскот · 8–15 с", "category": "stats",
     "format": None, "captions": {"style": "karaoke", "position": "bottom"}, "middle": "fact",
     "sample": {"template": "fact", "text": "Python назван не в честь змеи",
                "subtext": "а в честь комедийного шоу «Монти Пайтон»"}},
    {"id": "timeline", "name": "Таймлайн", "short": "Даты по очереди · 20–40 с", "category": "lists",
     "format": None, "captions": {"style": "karaoke", "position": "bottom"}, "middle": "timeline",
     "sample": {"template": "timeline", "text": "История Python",
                "items": ["1991: первая версия", "2008: Python 3", "2020: бум ИИ", "2026: №1 язык"]}},
    {"id": "quiz", "name": "Опрос / Викторина", "short": "Таймер ответа · 10–20 с", "category": "polls",
     "format": None, "captions": {"style": "karaoke", "position": "top"}, "middle": "quiz",
     "sample": {"template": "quiz", "text": "Что выведет print(2**3)?", "items": ["6", "8", "9", "23"],
                "subtext": "8", "duration_s": 4}},
]

CATEGORIES = {"kinetic": "Кинетические титры", "character": "С персонажем", "split": "Сплит-экран",
              "dialogs": "Диалоги", "lists": "Списки", "quotes": "Цитаты", "compare": "Сравнения",
              "stats": "Статистика", "tutorials": "Туториалы", "memes": "Мемы", "polls": "Опросы"}

REWRITE_HINTS: dict[str, str] = {
    "compare": "в средних сценах template compare: subtext «А | Б» (что сравниваем), items «А: …» и «Б: …»",
    "before_after": "в средних сценах template before_after: subtext «До | После», items — два коротких описания",
    "stat": "в средних сценах template stat: в text — одно число с единицей (например «87%»), в subtext — пояснение",
    "timeline": "в средних сценах template timeline: items «год: событие», 3–5 штук",
    "quiz": "в средних сценах template quiz: text — вопрос, items — 3–4 варианта, subtext — правильный вариант",
    "fact": "в средних сценах template fact: text — удивительный факт до 50 символов, subtext — пояснение",
    "step": "в средних сценах template step: text — название шага, items — 1–3 строки команды или действия",
    "kinetic": "все сцены template kinetic: text — короткая фраза 3–7 слов, которую видно по одному слову",
    "meme": "все сцены template meme: text — подпись сверху, subtext — неожиданная подпись снизу",
    "quote": "сцены template quote: text — цитата, subtext — автор",
}


def get(tid: str) -> Optional[dict]:
    return next((g for g in GALLERY if g["id"] == tid), None)


def public() -> list[dict]:
    return [{"id": g["id"], "name": g["name"], "short": g["short"], "category": g["category"],
             "category_name": CATEGORIES[g["category"]], "format": g["format"], "new": bool(g.get("new"))}
            for g in GALLERY]


def apply_to_script(g: dict, script: Script) -> Script:
    scenes = []
    n = len(script.scenes)
    for i, s in enumerate(script.scenes):
        tpl = s.template
        last_cta = i == n - 1 and n > 1
        if g.get("all") and not last_cta:
            tpl = g["all"]
        elif g.get("middle") and 0 < i < n - 1:
            tpl = g["middle"]
        scenes.append(s.model_copy(update={"template": tpl}))
    return script.model_copy(update={"scenes": scenes})


def apply_to_edit(g: dict, edit: ProjectEdit) -> ProjectEdit:
    caps = edit.captions.model_copy(update={"enabled": True, "position": "auto", **g.get("captions", {})})
    return edit.model_copy(update={"format": g["format"], "template_id": g["id"], "captions": caps})


def sample_script(g: dict) -> Script:
    sc = {"duration_s": 3.5, **g["sample"]}
    return Script(title=g["name"], scenes=[Scene.model_validate(sc)])


def rewrite_instruction(g: dict) -> str:
    key = g.get("all") or g.get("middle") or ""
    hint = REWRITE_HINTS.get(key, "")
    return (f"Перепиши сценарий под шаблон «{g['name']}» ({g['short']}). " + (hint + ". " if hint else "")
            + "Первая сцена — хук (title), последняя — призыв (cta).")
