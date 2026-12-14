"""Галерея «Шаблоны» редактора: 16 готовых основ ролика.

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
    {"id": "kinetic", "name": "Кинетические титры", "description": "Фраза появляется крупно по одному слову, ключевые слова — на плашке. Цепляет с первой секунды.",
     "short": "По слову · 10–30 с", "category": "kinetic",
     "format": "talking", "captions": {"style": "word", "enabled": False}, "all": "kinetic", "character": False,
     "sample": {"template": "kinetic", "text": "Это просто, если знать способ", "duration_s": 3}},
    {"id": "screen_chars", "name": "Экран + персонажи", "description": "Экран сверху, два персонажа снизу обсуждают, что на нём происходит.",
     "short": "Сплит · 2 персонажа · 15–40 с", "category": "split",
     "format": "split", "captions": {"style": "word", "position": "auto"}, "new": True,
     "sample": {"template": "bar_chart", "text": "Мой ПК · USB", "items": ["Нагрев: 66", "Память: 70", "Видеокарта: 82"]}},
    {"id": "top_list", "name": "Топ-N список", "description": "Пункты списка выходят по одному под караоке-субтитры — классика «Топ-5».",
     "short": "Пункты по одному · 20–45 с", "category": "lists",
     "format": "list", "captions": {"style": "karaoke", "position": "bottom"},
     "sample": {"template": "bullets", "text": "Топ-5 привычек", "items": ["Вставай без телефона", "Пиши код 20 минут",
                                                                           "Читай чужой код"]}},
    {"id": "quote", "name": "Цитата", "description": "Цитата печатается плавно, внизу — автор. Для коротких вдохновляющих роликов.",
     "short": "Плавный текст · 8–15 с", "category": "quotes",
     "format": None, "captions": {"style": "two_lines", "position": "bottom"}, "all": "quote",
     "sample": {"template": "quote", "text": "Лучшее время начать было вчера. Следующее — сегодня.",
                "subtext": "Народная мудрость", "duration_s": 4}},
    {"id": "compare", "name": "Сравнение", "description": "Две колонки «А против Б»: плюсы и минусы рядом, удобно сравнивать.",
     "short": "Две колонки · 15–30 с", "category": "compare",
     "format": None, "captions": {"style": "plate", "position": "bottom"}, "middle": "compare",
     "sample": {"template": "compare", "text": "Что учить первым", "subtext": "Python | Java",
                "items": ["А: проще синтаксис", "А: быстрый старт", "Б: скорость", "Б: Android"]}},
    {"id": "before_after", "name": "До / После", "description": "Шторка открывает «до» и «после» — для преображений и результатов.",
     "short": "Шторка · 8–20 с", "category": "compare",
     "format": None, "captions": {"style": "plate", "position": "bottom"}, "middle": "before_after",
     "sample": {"template": "before_after", "text": "Рабочий стол", "subtext": "До | После",
                "items": ["Хаос из окон", "Всё по полочкам"], "duration_s": 4}},
    {"id": "stats", "name": "Статистика", "description": "Большое число со счётчиком и растущий график: факт, который запоминается.",
     "short": "Счётчик + график · 10–20 с", "category": "stats",
     "format": None, "captions": {"style": "karaoke", "position": "bottom"}, "middle": "stat",
     "sample": {"template": "stat", "text": "87%", "subtext": "разработчиков пишут код с ИИ-подсказками"}},
    {"id": "tutorial_step", "name": "Шаг туториала", "description": "Окно терминала или экрана, строки печатаются, стрелка показывает, куда смотреть.",
     "short": "Скриншот + стрелки · 20–60 с", "category": "tutorials",
     "format": "tutorial", "captions": {"style": "two_lines", "position": "bottom"}, "middle": "step",
     "sample": {"template": "step", "text": "Открой терминал", "items": ["pip install clipfactory"], "duration_s": 4}},
    {"id": "meme", "name": "Мем", "description": "Подпись сверху и неожиданная развязка снизу — формат мема.",
     "short": "Подпись сверху/снизу · 5–12 с", "category": "memes",
     "format": None, "captions": {"enabled": False}, "all": "meme",
     "sample": {"template": "meme", "text": "Когда код заработал с первого раза", "subtext": "…и никто не видел",
                "duration_s": 4}},
    {"id": "talking", "name": "Говорящий персонаж", "description": "Персонаж говорит в кадр, губы двигаются под голос.",
     "short": "Губы под голос · 15–60 с", "category": "character",
     "format": "talking", "captions": {"style": "plate", "position": "auto"},
     "sample": {"template": "title", "text": "Зачем учить Python в 2026?"}},
    {"id": "dialog", "name": "Диалог двоих", "description": "Два персонажа спорят или объясняют друг другу — двумя голосами.",
     "short": "Два голоса · 20–45 с", "category": "dialogs",
     "format": "dialog", "captions": {"style": "word", "position": "auto"},
     "sample": {"template": "icon_text", "text": "Ты правда выучил Python за месяц?"}},
    {"id": "fact", "name": "Факт дня", "description": "Карточка «Знаете ли вы?» с маскотом: один удивительный факт.",
     "short": "Карточка + маскот · 8–15 с", "category": "stats",
     "format": None, "captions": {"style": "karaoke", "position": "bottom"}, "middle": "fact",
     "sample": {"template": "fact", "text": "Python назван не в честь змеи",
                "subtext": "а в честь комедийного шоу «Монти Пайтон»"}},
    {"id": "timeline", "name": "Таймлайн", "description": "Даты и события появляются по очереди на линии времени.",
     "short": "Даты по очереди · 20–40 с", "category": "lists",
     "format": None, "captions": {"style": "karaoke", "position": "bottom"}, "middle": "timeline",
     "sample": {"template": "timeline", "text": "История Python",
                "items": ["1991: первая версия", "2008: Python 3", "2020: бум ИИ", "2026: №1 язык"]}},
    {"id": "step_map", "name": "Карта шагов", "description": "Пронумерованные шаги на дорожке появляются по ходу озвучки, текущий подсвечен. Для инструкций и планов.",
     "short": "Шаги по озвучке · 15–40 с", "category": "tutorials",
     "format": None, "captions": {"style": "two_lines", "position": "bottom"}, "middle": "step_map", "new": True,
     "sample": {"template": "step_map", "text": "Как начать бегать", "duration_s": 6,
                "steps": [{"title": "Купи кроссовки", "subtitle": "Удобные, по размеру"},
                          {"title": "Начни с ходьбы", "subtitle": "20 минут в день"},
                          {"title": "Добавь пробежки", "subtitle": "Минута бега, две ходьбы"},
                          {"title": "Беги 5 км"}],
                "voiceover": "Купи удобные кроссовки. Начни с ходьбы. Добавь пробежки. И через месяц беги пять километров."}},
    {"id": "card_grid", "name": "Сетка карточек", "description": "Карточки с эмодзи или картинкой выходят лесенкой: варианты, идеи, инструменты на одном экране.",
     "short": "2–6 карточек · 10–30 с", "category": "lists",
     "format": None, "captions": {"style": "plate", "position": "bottom"}, "middle": "card_grid", "new": True,
     "sample": {"template": "card_grid", "text": "Чем заменить кофе", "duration_s": 4,
                "cards": [{"icon": "🍵", "title": "Зелёный чай", "text": "Мягкий кофеин"},
                          {"icon": "💧", "title": "Вода с лимоном", "text": "Сразу после сна"},
                          {"icon": "🏃", "title": "Зарядка", "text": "Пять минут"},
                          {"icon": "☀", "title": "Солнце", "text": "Прогулка утром"}]}},
    {"id": "quiz", "name": "Опрос / Викторина", "description": "Вопрос, варианты ответа и таймер — зритель отвечает в комментариях.",
     "short": "Таймер ответа · 10–20 с", "category": "polls",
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
    "step_map": "в средних сценах template step_map: text — о чём шаги, steps — 3–6 шагов {title до 28 символов, "
                "subtitle до 50}, voiceover называет шаги по порядку",
    "card_grid": "в средних сценах template card_grid: text — общий заголовок, cards — 2–6 карточек {icon — один "
                 "эмодзи, title до 24 символов, text до 60}",
}


def get(tid: str) -> Optional[dict]:
    return next((g for g in GALLERY if g["id"] == tid), None)


def public() -> list[dict]:
    return [{"id": g["id"], "name": g["name"], "short": g["short"], "category": g["category"],
             "category_name": CATEGORIES[g["category"]], "format": g["format"], "new": bool(g.get("new")),
             "description": g["description"]}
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
        scenes.append(retemplate(s, tpl))
    return script.model_copy(update={"scenes": scenes})


def retemplate(s: Scene, tpl: str) -> Scene:
    """Сцена с другим макетом. «Карте шагов» и «Сетке карточек» нужны свои поля: берём их из items
    (или из того, что уже есть). Если пунктов не хватает — сцена остаётся со своим макетом."""
    if tpl == s.template:
        return s
    if tpl in ("step_map", "card_grid"):
        try:
            return Scene.model_validate({**s.model_dump(), "template": tpl})
        except ValueError:
            return s
    return s.model_copy(update={"template": tpl})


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


def generation_hint(g: dict) -> str:
    """Подсказка генерации нового ролика по шаблону («Шаблоны» → «Создать ролик по шаблону»)."""
    key = g.get("all") or g.get("middle") or ""
    hint = REWRITE_HINTS.get(key, "")
    return (f"Ролик строится по шаблону «{g['name']}» ({g['short']}): {g['description']} "
            + (hint + ". " if hint else ""))


# ---------- «Макеты сцен» (страница «Шаблоны»): пример сцены для каждого из ALL_TEMPLATES ----------
SCENE_NAMES: dict[str, str] = {
    "title": "Заголовок", "bullets": "Список", "bar_chart": "Диаграмма", "quote": "Цитата", "cta": "Призыв",
    "icon_text": "Иконка + текст", "kinetic": "Кинетические титры", "compare": "Сравнение",
    "before_after": "До / После", "stat": "Статистика", "timeline": "Таймлайн", "quiz": "Опрос / Викторина",
    "meme": "Мем", "fact": "Факт дня", "step": "Шаг туториала", "step_map": "Карта шагов",
    "card_grid": "Сетка карточек",
}
_SCENE_EXTRA: dict[str, dict] = {
    "title": {"template": "title", "text": "Зачем учить Python в 2026?", "subtext": "Разбираем за 30 секунд"},
    "cta": {"template": "cta", "text": "Подпишись, чтобы не пропустить", "subtext": "Новый ролик каждый день"},
    "icon_text": {"template": "icon_text", "text": "Сохрани, чтобы не потерять", "icon": "star"},
}


def scene_sample(tpl: str) -> Optional[Scene]:
    """Пример сцены макета: из галереи шаблонов роликов, для недостающих — свой."""
    from .script import ALL_TEMPLATES
    if tpl not in ALL_TEMPLATES:
        return None
    sc = _SCENE_EXTRA.get(tpl) or next((g["sample"] for g in GALLERY if g["sample"]["template"] == tpl), None)
    if sc is None:
        return None
    return Scene.model_validate({"duration_s": 3.5, **sc})


def scene_layouts() -> list[dict]:
    from .script import ALL_TEMPLATES, TEMPLATES
    return [{"id": k, "name": SCENE_NAMES.get(k, k), "description": v, "base": k in TEMPLATES}
            for k, v in ALL_TEMPLATES.items()]
