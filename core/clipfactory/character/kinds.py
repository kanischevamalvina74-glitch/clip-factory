"""Типы персонажей (человек, животное, маскот, предмет, фэнтези), их виды и каталог частей.

Каталог — единственный источник правды для редактора: какие части есть у вида, к какой группе
дерева они относятся, какие у них формы (пресеты), ползунки, цвета, окрасы и анимации.
Значения ползунков хранятся в «единицах интерфейса» (как видит пользователь), отрисовка
переводит их в геометрию сама.
"""
from __future__ import annotations

import copy
from typing import Optional

KINDS = [
    {"id": "human", "name": "Человек", "icon": "user"},
    {"id": "animal", "name": "Животное", "icon": "paw"},
    {"id": "mascot", "name": "Маскот", "icon": "bot"},
    {"id": "object", "name": "Предмет", "icon": "cup"},
    {"id": "fantasy", "name": "Фэнтези", "icon": "dragon"},
]
KIND_IDS = [k["id"] for k in KINDS]
BADGE = {"animal": "животное", "mascot": "маскот", "object": "предмет", "fantasy": "фэнтези"}

GROUPS = [
    {"id": "head", "name": "Голова"},
    {"id": "body", "name": "Тело"},
    {"id": "thing", "name": "Предмет"},
    {"id": "clothes", "name": "Одежда"},
    {"id": "accessories", "name": "Аксессуары"},
]

EMOTIONS = [
    {"id": "neutral", "name": "Спокойно"},
    {"id": "happy", "name": "Радость"},
    {"id": "sad", "name": "Грусть"},
    {"id": "surprised", "name": "Удивление"},
    {"id": "angry", "name": "Злость"},
    {"id": "thinking", "name": "Задумчиво"},
    {"id": "wink", "name": "Подмигивает"},
]
EMOTION_IDS = [e["id"] for e in EMOTIONS]

POSES = [
    {"id": "stand", "name": "Стоит"},
    {"id": "wave", "name": "Машет"},
    {"id": "point", "name": "Указывает"},
    {"id": "think", "name": "Думает"},
    {"id": "hips", "name": "Руки в бока"},
    {"id": "shrug", "name": "Пожимает"},
    {"id": "jump", "name": "Прыжок"},
    {"id": "sit", "name": "Сидит"},
]
POSE_IDS = [p["id"] for p in POSES]


def S(id: str, label: str, lo: float, hi: float, d: float, unit: str = "", fmt: str = "") -> dict:
    return {"id": id, "label": label, "min": lo, "max": hi, "default": d, "unit": unit, "fmt": fmt}


def T(id: str, label: str, d: bool) -> dict:
    return {"id": id, "label": label, "type": "toggle", "default": 1.0 if d else 0.0}


def A(id: str, label: str, lo: float, hi: float, d: float) -> dict:
    return {"id": id, "label": label, "type": "slider", "min": lo, "max": hi, "default": d}


SIZE = S("size", "Размер", 60, 160, 100, "%")
POS_X = S("x", "Положение X", -80, 80, 0)
POS_Y = S("y", "Положение Y", -80, 80, 0)

# ---------- определения частей ----------
# shapes: id → подпись; colors: список (ключ, подпись); patterns: id → подпись;
# legacy: какой слой модели v1 повторяет часть (для совместимости видео и старых данных).
PARTS: dict[str, dict] = {
    # ===== человек =====
    "face": {"name": "Лицо", "group": "head", "icon": "head", "legacy": "head",
             "shapes": {"oval": "Овал", "round": "Круглое", "square": "Квадратное", "heart": "Сердечко",
                        "long": "Вытянутое", "diamond": "Ромб", "triangle": "Широкие скулы", "chubby": "Пухлые щёки"},
             "sliders": [SIZE, POS_X, POS_Y], "colors": []},
    "skin": {"name": "Кожа", "group": "head", "icon": "drop",
             "shapes": {}, "colors": [("color", "Тон кожи", "skin")],
             "patterns": {"blush": "Румянец", "plain": "Без румянца", "freckles": "Веснушки", "mole": "Родинка",
                          "rosy": "Яркий румянец"},
             "sliders": [S("blush", "Румянец", 0, 100, 40)]},
    "eyes": {"name": "Глаза", "group": "head", "icon": "eyes", "legacy": "eyes",
             "shapes": {"round": "Круглые", "almond": "Миндалевидные", "sleepy": "Прищур", "big": "Большие",
                        "narrow": "Узкие", "cat": "Кошачьи", "droopy": "Опущенные уголки", "lashes": "С ресницами",
                        "dot": "Точки"},
             "sliders": [SIZE, S("x", "Расстояние", -80, 80, 0), S("y", "Высота", -80, 80, 0)],
             "colors": [("color", "Радужка", "eyes")]},
    "brows": {"name": "Брови", "group": "head", "icon": "brow",
              "shapes": {"style": "Как в стиле", "straight": "Прямые", "arched": "Дугой", "thick": "Густые",
                         "thin": "Тонкие", "angled": "Изломом", "bushy": "Кустистые", "rounded": "Округлые",
                         "short": "Короткие", "worried": "Домиком", "none": "Без бровей"},
              "sliders": [S("thick", "Толщина", 40, 200, 100, "%"), S("tilt", "Наклон", -25, 25, 0, "°"),
                          S("y", "Высота", -20, 20, 0)],
              "colors": [("color", "Цвет", "hair")]},
    "nose": {"name": "Нос", "group": "head", "icon": "nose",
             "shapes": {"style": "Как в стиле", "button": "Кнопка", "pointy": "Острый", "wide": "Широкий",
                        "round": "Картошкой", "long": "Длинный", "small": "Маленький", "hooked": "С горбинкой",
                        "snub": "Курносый", "dots": "Ноздри-точки", "none": "Без носа"},
             "sliders": [SIZE, POS_Y], "colors": []},
    "mouth": {"name": "Рот", "group": "head", "icon": "mouth", "legacy": "mouth",
              "shapes": {"smile": "Улыбка", "neutral": "Спокойный", "grin": "Широкая улыбка", "smirk": "Ухмылка",
                         "open": "Открытая улыбка", "teeth": "Зубастая", "tongue": "С языком", "pout": "Бантиком",
                         "flat": "Ровная линия", "frown": "Недовольный"},
              "sliders": [S("size", "Ширина", 60, 160, 100, "%"), S("x", "Положение X", -80, 80, 0),
                          S("y", "Высота", -80, 80, 0)],
              "colors": [("color", "Губы")]},
    "hair": {"name": "Причёска", "group": "head", "icon": "hair", "legacy": "hair",
             "shapes": {"none": "Лысый", "buzz": "Ёжик", "short": "Короткие", "pixie": "Пикси",
                        "undercut": "Андеркат", "sidepart": "С косым пробором", "spiky": "Торчком",
                        "mohawk": "Ирокез", "bob": "Каре", "long": "Длинные", "wavy": "Волнистые",
                        "curly": "Кудрявые", "afro": "Афро", "ponytail": "Хвост", "pigtails": "Два хвостика",
                        "braids": "Косички", "bun": "Пучок", "twinbuns": "Два пучка"},
             "sliders": [S("size", "Объём", 60, 160, 100, "%"), POS_X, POS_Y],
             "colors": [("color", "Цвет", "hair"), ("color2", "Кончики", "hair")], "gradient": True},
    "hair_fringe": {"name": "Чёлка", "group": "head", "icon": "hair",
                    "shapes": {"auto": "По причёске", "none": "Без чёлки", "short": "Короткая", "bob": "Прямая",
                               "long": "На пробор", "ponytail": "Набок", "buzz": "Ёжик", "pixie": "Косая рваная",
                               "sidepart": "Зачёс набок", "spiky": "Торчком"},
                    "sliders": [], "colors": []},
    "hair_back": {"name": "Волосы сзади", "group": "head", "icon": "hair",
                  "shapes": {"auto": "По причёске", "none": "Нет", "bob": "До плеч", "long": "Длинные",
                             "curly": "Кудри", "wavy": "Волнами", "afro": "Пышное облако", "braids": "Косички"},
                  "sliders": [], "colors": []},
    "ponytail": {"name": "Хвост / пучок", "group": "head", "icon": "hair", "optional": True,
                 "shapes": {"high": "Высокий", "low": "Низкий", "bun": "Пучок"},
                 "sliders": [S("length", "Длина", 40, 160, 100, "%")], "colors": []},
    "beard": {"name": "Борода и усы", "group": "head", "icon": "head", "optional": True,
              "shapes": {"stubble": "Щетина", "mustache": "Усы", "handlebar": "Подкрученные усы",
                         "goatee": "Эспаньолка", "short": "Короткая борода", "full": "Густая борода",
                         "chinstrap": "Шкиперская"},
              "sliders": [], "colors": [("color", "Цвет", "hair")]},
    "body": {"name": "Тело и пропорции", "group": "body", "icon": "body", "legacy": "body",
             "shapes": {"slim": "Стройное", "regular": "Обычное", "broad": "Крепкое"},
             "sliders": [S("size", "Плечи", 60, 160, 100, "%"), S("legs", "Длина ног", 70, 100, 100, "%"),
                         S("head", "Голова", 80, 130, 100, "%"), POS_X, POS_Y],
             "colors": []},
    "top": {"name": "Верх", "group": "clothes", "icon": "clothes", "legacy": "clothes",
            "shapes": {"tshirt": "Футболка", "tank": "Майка", "crop": "Топ", "polo": "Поло",
                       "longsleeve": "Лонгслив", "turtleneck": "Водолазка", "hoodie": "Худи", "shirt": "Рубашка",
                       "formal": "Рубашка с галстуком", "blouse": "Блузка", "sweater": "Свитер",
                       "jersey": "Спортивная майка", "overalls": "Комбинезон", "dress": "Платье",
                       "sundress": "Сарафан"},
            "sliders": [], "colors": [("color", "Цвет"), ("color2", "Узор")],
            "patterns": {"solid": "Однотонный", "stripes": "Полоски", "dots": "Горошек"}, "gradient": True},
    "bottom": {"name": "Низ", "group": "clothes", "icon": "clothes",
               "shapes": {"pants": "Брюки", "jeans": "Джинсы", "joggers": "Джоггеры", "wide": "Широкие брюки",
                          "cargo": "Карго", "leggings": "Леггинсы", "shorts": "Шорты", "skirt": "Юбка",
                          "pleated": "Юбка в складку", "longskirt": "Длинная юбка"},
               "sliders": [], "colors": [("color", "Цвет")]},
    "shoes": {"name": "Обувь", "group": "clothes", "icon": "shoe",
              "shapes": {"sneakers": "Кеды", "boots": "Ботинки", "highboots": "Сапоги", "loafers": "Туфли",
                         "heels": "Туфли на каблуке", "sandals": "Сандалии", "slippers": "Тапочки",
                         "barefoot": "Босиком"},
              "sliders": [], "colors": [("color", "Цвет")]},
    "jacket": {"name": "Куртка", "group": "clothes", "icon": "jacket", "optional": True,
               "shapes": {"open": "Нараспашку", "vest": "Жилет", "bomber": "Бомбер", "blazer": "Пиджак",
                          "cardigan": "Кардиган", "denim": "Джинсовка", "leather": "Косуха", "puffer": "Пуховик",
                          "coat": "Пальто"},
               "sliders": [], "colors": [("color", "Цвет")]},
    # ===== животные =====
    "head": {"name": "Голова и мех", "group": "head", "icon": "head",
             "shapes": {"round": "Круглая", "wide": "Широкая", "pointy": "Скуластая"},
             "sliders": [SIZE, S("cheeks", "Щёчки", 0, 100, 50)],
             "colors": [("color", "Мех"), ("color2", "Светлый мех")], "gradient": True,
             "patterns": {"solid": "Однотонный", "stripes": "Полоски", "mask": "Маска"}},
    "ears": {"name": "Уши", "group": "head", "icon": "ear", "badge": True,
             "shapes": {"pointed": "Острые", "tall": "Высокие", "floppy": "Висячие", "long": "Длинные",
                        "round": "Круглые", "tufted": "С кисточками"},
             "sliders": [SIZE, S("tilt", "Наклон", -30, 30, 0, "°"), S("spread", "Расстав", -30, 30, 0)],
             "colors": [("color", "Снаружи"), ("color2", "Внутри")],
             "anim": [T("twitch", "Подёргиваются", True)]},
    "muzzle": {"name": "Морда и нос", "group": "head", "icon": "muzzle", "badge": True,
               "shapes": {"round": "Круглая", "snout": "Вытянутая", "flat": "Плоская", "none": "Без морды"},
               "sliders": [SIZE, S("nose", "Нос", 50, 160, 100, "%")],
               "colors": [("color", "Морда"), ("color2", "Нос")]},
    "whiskers": {"name": "Усы", "group": "head", "icon": "whisker", "badge": True, "optional": True,
                 "shapes": {"straight": "Прямые", "curly": "Завитками"},
                 "sliders": [S("length", "Длина", 40, 160, 100, "%"), S("count", "Сколько", 1, 4, 3)],
                 "colors": [("color", "Цвет")]},
    "fangs": {"name": "Клыки", "group": "head", "icon": "mouth", "badge": True, "optional": True,
              "shapes": {"small": "Маленькие", "big": "Большие"}, "sliders": [], "colors": []},
    "fur": {"name": "Туловище и мех", "group": "body", "icon": "body",
            "shapes": {"round": "Круглое", "pear": "Грушей", "slim": "Стройное"},
            "sliders": [S("width", "Ширина", 70, 140, 100, "%"), S("legs", "Лапки", 60, 140, 100, "%")],
            "colors": [("color", "Мех"), ("color2", "Живот")], "gradient": True,
            "patterns": {"belly": "Светлый живот", "solid": "Однотонный", "stripes": "Полосы",
                         "spots": "Пятна", "patches": "Пятна-панда"}},
    "paws": {"name": "Лапы", "group": "body", "icon": "paw", "badge": True,
             "shapes": {"mitten": "Варежки", "pads": "С подушечками", "claws": "С коготками"},
             "sliders": [SIZE], "colors": [("color", "Носочки")]},
    "tail": {"name": "Хвост", "group": "body", "icon": "tail", "badge": True,
             "shapes": {"fluffy": "Пушистый", "thin": "Тонкий", "short": "Короткий", "ringed": "Кольцами",
                        "tuft": "Кисточкой", "three": "Три хвоста"},
             "sliders": [S("length", "Длина", 20, 100, 70), S("fluff", "Пушистость", 0, 100, 85),
                         S("bend", "Изгиб", -40, 40, 18, "°"), S("base", "У основания", 0, 100, 40),
                         S("side", "Положение", -100, 100, 0, "", "side")],
             "colors": [("color", "Основной"), ("color2", "Кончик")], "gradient": True,
             "patterns": {"solid": "Однотонный", "tip": "Светлый кончик", "stripes": "Полосы", "rings": "Кольца"},
             "anim": [T("idle", "Покачивание в покое", True), A("amp", "Амплитуда", 0, 100, 35),
                      T("wag", "Виляет при радости", True), T("droop", "Опускается при грусти", False)]},
    "wings": {"name": "Крылья", "group": "body", "icon": "wing", "optional": True,
              "shapes": {"bat": "Перепончатые", "feather": "Пёрышки", "small": "Маленькие", "fairy": "Феи"},
              "sliders": [SIZE, S("spread", "Размах", 0, 100, 60)],
              "colors": [("color", "Крыло"), ("color2", "Перепонка")], "gradient": True,
              "anim": [T("flap", "Взмахи", True), A("amp", "Амплитуда", 0, 100, 40)]},
    # ===== фэнтези =====
    "horns": {"name": "Рога", "group": "head", "icon": "horn", "badge": True,
              "shapes": {"curved": "Изогнутые", "straight": "Прямые", "ram": "Бараньи", "nubs": "Рожки",
                         "antlers": "Ветвистые"},
              "sliders": [SIZE, S("tilt", "Наклон", -30, 30, 0, "°")], "colors": [("color", "Цвет")],
              "gradient": True},
    "crest": {"name": "Гребень", "group": "head", "icon": "crest", "badge": True, "optional": True,
              "shapes": {"spikes": "Шипы", "fin": "Плавник", "flame": "Пламя"},
              "sliders": [SIZE, S("count", "Шипов", 3, 9, 5)], "colors": [("color", "Цвет")]},
    "scales": {"name": "Чешуя", "group": "body", "icon": "scales", "badge": True,
               "shapes": {"belly": "Полосы на животе", "dots": "Чешуйки", "none": "Без чешуи"},
               "sliders": [S("density", "Плотность", 20, 100, 60)], "colors": [("color", "Цвет")]},
    "glow": {"name": "Свечение", "group": "body", "icon": "glow", "optional": True,
             "shapes": {"aura": "Аура", "sparks": "Искры"},
             "sliders": [S("power", "Сила", 10, 100, 55)], "colors": [("color", "Цвет")],
             "anim": [T("pulse", "Пульсирует", True)]},
    "ghost": {"name": "Тело духа", "group": "body", "icon": "ghost", "badge": True,
              "shapes": {"wisp": "Дымка", "sheet": "Простыня", "flame": "Огонёк"},
              "sliders": [S("width", "Ширина", 70, 140, 100, "%"), S("height", "Высота", 70, 130, 100, "%")],
              "colors": [("color", "Цвет"), ("color2", "Низ")], "gradient": True,
              "anim": [T("float", "Парит", True)]},
    "blob": {"name": "Тело", "group": "body", "icon": "body", "badge": True,
             "shapes": {"round": "Круглое", "tall": "Высокое", "wide": "Широкое", "drop": "Капля",
                        "cloud": "Облачко"},
             "sliders": [S("width", "Ширина", 70, 140, 100, "%"), S("height", "Высота", 70, 130, 100, "%"),
                         S("fluff", "Пушистость", 0, 100, 40)],
             "colors": [("color", "Цвет"), ("color2", "Живот")], "gradient": True,
             "patterns": {"solid": "Однотонный", "belly": "Живот", "spots": "Пятна", "stripes": "Полосы"}},
    # ===== маскот: робот =====
    "chassis": {"name": "Корпус", "group": "body", "icon": "bot", "badge": True,
                "shapes": {"box": "Коробка", "round": "Скруглённый", "capsule": "Капсула", "barrel": "Бочка"},
                "sliders": [S("width", "Ширина", 70, 140, 100, "%"), S("height", "Высота", 70, 130, 100, "%")],
                "colors": [("color", "Металл"), ("color2", "Акцент")], "gradient": True,
                "patterns": {"panel": "Панель", "solid": "Гладкий", "stripes": "Полосы", "rivets": "Заклёпки"}},
    "screen": {"name": "Экран-лицо", "group": "head", "icon": "screen", "badge": True,
               "shapes": {"wide": "Широкий", "round": "Круглый", "visor": "Визор", "tv": "Телевизор"},
               "sliders": [SIZE], "colors": [("color", "Корпус головы"), ("color2", "Экран")], "gradient": True},
    "antenna": {"name": "Антенна", "group": "head", "icon": "antenna", "badge": True, "optional": True,
                "shapes": {"ball": "С шариком", "double": "Двойная", "zigzag": "Зигзаг", "bulb": "Лампочка"},
                "sliders": [S("length", "Длина", 30, 160, 100, "%")], "colors": [("color", "Огонёк")],
                "anim": [T("bob", "Качается", True)]},
    "joints": {"name": "Суставы и руки", "group": "body", "icon": "joint", "badge": True,
               "shapes": {"tube": "Трубки", "segment": "Сегменты", "spring": "Пружины"},
               "sliders": [S("thick", "Толщина", 60, 140, 100, "%")], "colors": [("color", "Цвет")]},
    "legs": {"name": "Ноги", "group": "body", "icon": "body",
             "shapes": {"legs": "Ножки", "wheels": "Колёса", "hover": "Парит", "tracks": "Гусеницы"},
             "sliders": [S("length", "Длина", 60, 140, 100, "%")], "colors": [("color", "Цвет")]},
    "lights": {"name": "Подсветка", "group": "body", "icon": "glow", "badge": True, "optional": True,
               "shapes": {"chest": "На груди", "ears": "Ушки", "stripe": "Полоса"},
               "sliders": [S("power", "Яркость", 10, 100, 70)], "colors": [("color", "Цвет")],
               "anim": [T("pulse", "Мигает", True)]},
    # ===== предметы =====
    "vessel": {"name": "Форма", "group": "thing", "icon": "cup", "badge": True,
               "shapes": {"takeaway": "Стакан с собой", "mug": "Кружка", "glass": "Стакан", "jar": "Банка"},
               "sliders": [S("width", "Ширина", 70, 140, 100, "%"), S("height", "Высота", 70, 130, 100, "%")],
               "colors": [("color", "Стакан"), ("color2", "Манжета")], "gradient": True,
               "patterns": {"sleeve": "Манжета", "solid": "Однотонный", "stripes": "Полоски", "dots": "Горошек"}},
    "lid": {"name": "Крышка", "group": "thing", "icon": "lid", "badge": True, "optional": True,
            "shapes": {"flat": "Плоская", "dome": "Купол", "cream": "Сливки"}, "sliders": [],
            "colors": [("color", "Цвет")]},
    "handle": {"name": "Ручка", "group": "thing", "icon": "handle", "badge": True, "optional": True,
               "shapes": {"round": "Круглая", "square": "Прямая"}, "sliders": [SIZE], "colors": []},
    "steam": {"name": "Пар", "group": "thing", "icon": "steam", "badge": True, "optional": True,
              "shapes": {"swirl": "Завиток", "three": "Три струйки", "heart": "Сердечко"},
              "sliders": [S("size", "Высота", 50, 160, 100, "%")], "colors": [("color", "Цвет")],
              "anim": [T("drift", "Колышется", True)]},
    "book": {"name": "Форма", "group": "thing", "icon": "book", "badge": True,
             "shapes": {"hard": "Твёрдая обложка", "soft": "Тетрадь", "thick": "Толстая"},
             "sliders": [S("width", "Ширина", 70, 140, 100, "%"), S("height", "Высота", 70, 130, 100, "%")],
             "colors": [("color", "Обложка"), ("color2", "Страницы")], "gradient": True,
             "patterns": {"band": "Полоса", "solid": "Однотонная", "dots": "Горошек"}},
    "phone": {"name": "Форма", "group": "thing", "icon": "phone", "badge": True,
              "shapes": {"modern": "Безрамочный", "classic": "С кнопкой", "fold": "Раскладушка"},
              "sliders": [S("width", "Ширина", 70, 140, 100, "%"), S("height", "Высота", 70, 130, 100, "%")],
              "colors": [("color", "Корпус"), ("color2", "Экран")], "gradient": True},
    "sticker": {"name": "Лицо-наклейка", "group": "thing", "icon": "smile", "badge": True,
                "shapes": {"plain": "Прямо на предмете", "circle": "В кружке", "label": "На этикетке"},
                "sliders": [SIZE, POS_Y], "colors": [("color", "Наклейка")]},
    "limbs": {"name": "Ручки-ножки", "group": "body", "icon": "joint", "badge": True,
              "shapes": {"sticks": "Палочки", "noodle": "Лапшой", "gloves": "В перчатках", "none": "Без ручек"},
              "sliders": [S("thick", "Толщина", 60, 160, 100, "%"), S("length", "Длина ног", 60, 140, 100, "%")],
              "colors": [("color", "Цвет"), ("color2", "Перчатки")]},
    # ===== одежда и аксессуары для всех =====
    "scarf": {"name": "Шарф", "group": "clothes", "icon": "scarf", "optional": True,
              "shapes": {"knit": "Вязаный", "bandana": "Бандана", "bow": "Бантик", "long": "Длинный",
                         "snood": "Снуд"}, "sliders": [],
              "colors": [("color", "Цвет"), ("color2", "Полоски")],
              "patterns": {"solid": "Однотонный", "stripes": "Полоски"}},
    "backpack": {"name": "Рюкзак", "group": "clothes", "icon": "backpack", "optional": True,
                 "shapes": {"classic": "Обычный", "mini": "Маленький", "sport": "Спортивный",
                            "hiking": "Туристический"}, "sliders": [],
                 "colors": [("color", "Цвет")]},
    "shirt": {"name": "Кофточка", "group": "clothes", "icon": "clothes", "optional": True,
              "shapes": {"tee": "Футболка", "vest": "Жилетка", "hoodie": "Худи"}, "sliders": [],
              "colors": [("color", "Цвет"), ("color2", "Узор")],
              "patterns": {"solid": "Однотонная", "stripes": "Полоски", "dots": "Горошек"}},
    "glasses": {"name": "Очки", "group": "accessories", "icon": "glasses", "optional": True,
                "shapes": {"round": "Круглые", "square": "Прямоугольные", "nerd": "Толстая оправа",
                           "aviator": "Авиаторы", "cateye": "«Кошачий глаз»", "sun": "Солнцезащитные",
                           "rimless": "Без оправы", "heart": "Сердечки", "monocle": "Монокль"}, "sliders": [],
                "colors": [("color", "Оправа")]},
    "earrings": {"name": "Серьги", "group": "accessories", "icon": "accessories", "optional": True,
                 "shapes": {"stud": "Гвоздики", "hoops": "Кольца", "drops": "Капли", "pearls": "Жемчуг",
                            "stars": "Звёздочки"}, "sliders": [], "colors": [("color", "Цвет")]},
    "headphones": {"name": "Наушники", "group": "accessories", "icon": "headphones", "optional": True,
                   "shapes": {"over": "Большие", "gaming": "С микрофоном", "cat": "С ушками",
                              "earbuds": "Вкладыши"}, "sliders": [], "colors": [("color", "Цвет")]},
    "hat": {"name": "Шапка", "group": "accessories", "icon": "hat", "optional": True,
            "shapes": {"beanie": "Шапка", "cap": "Кепка", "capback": "Кепка козырьком назад", "fedora": "Шляпа",
                       "bucket": "Панама", "beret": "Берет", "cowboy": "Ковбойская шляпа", "tophat": "Цилиндр",
                       "wizard": "Колпак волшебника", "headband": "Ободок", "bandana": "Бандана",
                       "flower": "Цветок", "crown": "Корона", "bow": "Бант"}, "sliders": [],
            "colors": [("color", "Цвет")]},
    # ===== только человек: украшения на шее и сумки =====
    "neck": {"name": "На шее", "group": "accessories", "icon": "accessories", "optional": True,
             "shapes": {"tie": "Галстук", "bowtie": "Бабочка", "necklace": "Бусы", "chain": "Цепочка",
                        "pendant": "Кулон", "choker": "Чокер"}, "sliders": [], "colors": [("color", "Цвет")]},
    "bag": {"name": "Сумка", "group": "accessories", "icon": "backpack", "optional": True,
            "shapes": {"crossbody": "Через плечо", "tote": "Шоппер", "waist": "Поясная", "messenger": "Почтальонка"},
            "sliders": [], "colors": [("color", "Цвет")]},
}

HUMAN_PARTS = ["face", "skin", "eyes", "brows", "nose", "mouth", "hair", "hair_fringe", "hair_back", "ponytail",
               "beard", "body", "top", "bottom", "shoes", "jacket", "scarf", "neck", "bag", "backpack", "glasses",
               "earrings", "headphones", "hat"]
ACC = ["scarf", "backpack", "shirt", "glasses", "headphones", "hat"]

# Виды: какие части есть, значения по умолчанию (цвета и формы), выбор для «Случайно».
SPECIES: dict[str, dict] = {
    "person": {"kind": "human", "name": "Человек", "parts": HUMAN_PARTS},
    "cat": {"kind": "animal", "name": "Кот", "build": "animal",
            "parts": ["head", "ears", "eyes", "brows", "muzzle", "whiskers", "mouth", "fangs", "fur", "paws", "tail",
                      "wings"] + ACC,
            "defaults": {"head": {"shape": "round", "color": "#9c9a9f", "color2": "#eceae6", "pattern": "stripes"},
                         "ears": {"shape": "pointed", "color2": "#f1a8b0"},
                         "muzzle": {"shape": "round", "color": "#f3f1ec", "color2": "#e8848f"},
                         "whiskers": {"on": True, "color": "#ffffff"},
                         "fur": {"shape": "round", "pattern": "stripes", "color2": "#f2f0ea"},
                         "tail": {"shape": "thin", "pattern": "rings", "color2": "#5d5b63",
                                  "p": {"length": 75, "fluff": 20, "bend": 30}},
                         "eyes": {"shape": "round", "color": "#7fb34a"}, "mouth": {"shape": "smile"}},
            "palette": [["#9c9a9f", "#5d5b63"], ["#e38b3d", "#b85a1c"], ["#3a3a40", "#18181c"],
                        ["#f1ede4", "#c9c1b0"], ["#c9a27a", "#8a6440"]]},
    "fox": {"kind": "animal", "name": "Лиса", "build": "animal",
            "parts": ["head", "ears", "eyes", "brows", "muzzle", "whiskers", "mouth", "fangs", "fur", "paws", "tail",
                      "wings"] + ACC,
            "defaults": {"head": {"shape": "pointy", "color": "#e0622a", "color2": "#fff4e6", "pattern": "mask"},
                         "ears": {"shape": "tall", "color2": "#fbe3cf", "p": {"size": 115}},
                         "muzzle": {"shape": "snout", "color": "#fff4e6", "color2": "#2b2224"},
                         "fur": {"shape": "pear", "pattern": "belly", "color2": "#fff4e6"},
                         "paws": {"color": "#3a2522"},
                         "tail": {"shape": "fluffy", "pattern": "tip", "color2": "#fff4e6"},
                         "eyes": {"shape": "almond", "color": "#7a4a22"}, "mouth": {"shape": "smile"}},
            "palette": [["#e0622a", "#fff4e6"], ["#c9502a", "#f6e7d8"], ["#a8acb5", "#f3f3f5"],
                        ["#e89a48", "#fff6ea"]]},
    "dog": {"kind": "animal", "name": "Собака", "build": "animal",
            "parts": ["head", "ears", "eyes", "brows", "muzzle", "mouth", "fangs", "fur", "paws", "tail", "wings"] + ACC,
            "defaults": {"head": {"shape": "wide", "color": "#c98f52", "color2": "#f4e6d2", "pattern": "solid"},
                         "ears": {"shape": "floppy", "color": "#8a5a32", "color2": "#8a5a32"},
                         "muzzle": {"shape": "snout", "color": "#f4e6d2", "color2": "#2b2224", "p": {"nose": 130}},
                         "fur": {"shape": "round", "pattern": "belly", "color2": "#f4e6d2"},
                         "tail": {"shape": "short", "pattern": "solid", "p": {"length": 45, "fluff": 30}},
                         "eyes": {"shape": "round", "color": "#4a3020"}, "mouth": {"shape": "grin"}},
            "palette": [["#c98f52", "#f4e6d2"], ["#3b3030", "#d9c9b8"], ["#e8dcc6", "#ffffff"],
                        ["#8a5a32", "#e9d2b4"]]},
    "rabbit": {"kind": "animal", "name": "Заяц", "build": "animal",
               "parts": ["head", "ears", "eyes", "brows", "muzzle", "whiskers", "mouth", "fur", "paws", "tail",
                         "wings"] + ACC,
               "defaults": {"head": {"shape": "round", "color": "#e9e4dc", "color2": "#ffffff"},
                            "ears": {"shape": "long", "color2": "#f4b3bd", "p": {"size": 110}},
                            "muzzle": {"shape": "flat", "color": "#ffffff", "color2": "#f08a9a"},
                            "whiskers": {"on": True, "color": "#9a948c"},
                            "fur": {"shape": "pear", "pattern": "belly", "color2": "#ffffff"},
                            "tail": {"shape": "short", "pattern": "solid", "p": {"length": 22, "fluff": 100}},
                            "eyes": {"shape": "round", "color": "#3a2a30"}, "mouth": {"shape": "smile"}},
               "palette": [["#e9e4dc", "#ffffff"], ["#b8a593", "#efe6da"], ["#8e8a8f", "#e6e2e4"]]},
    "panda": {"kind": "animal", "name": "Панда", "build": "animal",
              "parts": ["head", "ears", "eyes", "brows", "muzzle", "mouth", "fur", "paws", "tail", "wings"] + ACC,
              "defaults": {"head": {"shape": "wide", "color": "#f5f3ef", "color2": "#2a2a2e", "pattern": "mask"},
                           "ears": {"shape": "round", "color": "#2a2a2e", "color2": "#2a2a2e"},
                           "muzzle": {"shape": "round", "color": "#ffffff", "color2": "#2a2a2e"},
                           "fur": {"shape": "round", "pattern": "patches", "color2": "#2a2a2e"},
                           "paws": {"color": "#2a2a2e"},
                           "tail": {"shape": "short", "pattern": "solid", "color": "#2a2a2e",
                                    "p": {"length": 20, "fluff": 60}},
                           "eyes": {"shape": "round", "color": "#2a2420"}, "mouth": {"shape": "smile"}},
              "palette": [["#f5f3ef", "#2a2a2e"], ["#f2e6d9", "#5a3a2a"]]},
    "bear": {"kind": "animal", "name": "Медведь", "build": "animal",
             "parts": ["head", "ears", "eyes", "brows", "muzzle", "mouth", "fangs", "fur", "paws", "tail", "wings"] + ACC,
             "defaults": {"head": {"shape": "wide", "color": "#8a5a3a", "color2": "#d9b38c"},
                          "ears": {"shape": "round", "color2": "#c99a74"},
                          "muzzle": {"shape": "round", "color": "#d9b38c", "color2": "#2b2224"},
                          "fur": {"shape": "round", "pattern": "belly", "color2": "#d9b38c", "p": {"width": 120}},
                          "tail": {"shape": "short", "p": {"length": 20, "fluff": 40}},
                          "eyes": {"shape": "round", "color": "#2a1e18"}, "mouth": {"shape": "smile"}},
             "palette": [["#8a5a3a", "#d9b38c"], ["#3a2c26", "#a8846a"], ["#e9e4dc", "#ffffff"]]},
    "robot": {"kind": "mascot", "name": "Робот", "build": "robot",
              "parts": ["screen", "eyes", "mouth", "antenna", "chassis", "joints", "legs", "lights", "wings"] + ACC,
              "defaults": {"screen": {"shape": "wide", "color": "#d8dde4", "color2": "#1d2a38"},
                           "eyes": {"shape": "round", "color": "#5fe0ff"}, "mouth": {"shape": "smile", "color": "#5fe0ff"},
                           "antenna": {"on": True, "shape": "ball", "color": "#ff5a4e"},
                           "chassis": {"shape": "round", "color": "#cfd5dd", "color2": "#4c7dff", "pattern": "panel"},
                           "joints": {"shape": "segment", "color": "#8e97a3"},
                           "legs": {"shape": "legs", "color": "#8e97a3"},
                           "lights": {"on": True, "shape": "chest", "color": "#5fe0ff"}},
              "palette": [["#cfd5dd", "#4c7dff"], ["#f2c94c", "#2f3640"], ["#e8edf2", "#ff6b5a"],
                          ["#6fcf97", "#2d3436"]]},
    "blob": {"kind": "mascot", "name": "Капля", "build": "mono",
             "parts": ["blob", "eyes", "brows", "mouth", "limbs", "antenna", "wings"] + ACC,
             "defaults": {"blob": {"shape": "drop", "color": "#57b8ff", "color2": "#bfe6ff", "pattern": "belly"},
                          "eyes": {"shape": "round", "color": "#1f2a44"}, "mouth": {"shape": "grin", "color": "#2f5f9a"},
                          "limbs": {"shape": "noodle", "color": "#2f7fc4", "color2": "#ffffff"}},
             "palette": [["#57b8ff", "#bfe6ff"], ["#ff8fb1", "#ffe0ea"], ["#9be15d", "#e3f9c8"],
                         ["#ffcf4d", "#fff2c2"]]},
    "cup": {"kind": "object", "name": "Чашка кофе", "build": "mono",
            "parts": ["vessel", "lid", "handle", "steam", "sticker", "eyes", "brows", "mouth", "limbs"] + ACC,
            "defaults": {"vessel": {"shape": "takeaway", "color": "#f4efe6", "color2": "#8a5a3a", "pattern": "sleeve"},
                         "lid": {"on": True, "shape": "flat", "color": "#3b2a22"},
                         "handle": {"on": False}, "steam": {"on": True, "shape": "swirl", "color": "#ffffff"},
                         "sticker": {"shape": "plain", "color": "#f4efe6"},
                         "eyes": {"shape": "round", "color": "#2a1e18"}, "mouth": {"shape": "smile", "color": "#7a3a2a"},
                         "limbs": {"shape": "sticks", "color": "#3b2a22", "color2": "#ffffff"}},
            "palette": [["#f4efe6", "#8a5a3a"], ["#ffffff", "#2f8f86"], ["#e9d8c4", "#c0392b"],
                        ["#2f3640", "#f2c94c"]]},
    "book": {"kind": "object", "name": "Книга", "build": "mono",
             "parts": ["book", "sticker", "eyes", "brows", "mouth", "limbs"] + ACC,
             "defaults": {"book": {"shape": "hard", "color": "#c0392b", "color2": "#fbf6ea", "pattern": "band"},
                          "sticker": {"shape": "plain", "color": "#fbf6ea"},
                          "eyes": {"shape": "round", "color": "#2a1e18"}, "mouth": {"shape": "smile", "color": "#7a2a2a"},
                          "limbs": {"shape": "gloves", "color": "#2a1e18", "color2": "#ffffff"}},
             "palette": [["#c0392b", "#fbf6ea"], ["#2f6b55", "#f5f0e0"], ["#3b5bdb", "#fffaf0"],
                         ["#8e44ad", "#fff8ee"]]},
    "phone": {"kind": "object", "name": "Телефон", "build": "mono",
              "parts": ["phone", "sticker", "eyes", "brows", "mouth", "limbs"] + ACC,
              "defaults": {"phone": {"shape": "modern", "color": "#2d2f36", "color2": "#4c7dff"},
                           "sticker": {"shape": "plain", "color": "#4c7dff"},
                           "eyes": {"shape": "round", "color": "#ffffff"}, "mouth": {"shape": "smile", "color": "#ffffff"},
                           "limbs": {"shape": "sticks", "color": "#2d2f36", "color2": "#ffffff"}},
              "palette": [["#2d2f36", "#4c7dff"], ["#f2f2f5", "#ff6b81"], ["#ffd166", "#06d6a0"]]},
    "dragon": {"kind": "fantasy", "name": "Дракон", "build": "animal",
               "parts": ["head", "horns", "crest", "eyes", "brows", "muzzle", "mouth", "fangs", "fur", "scales", "paws",
                         "tail", "wings", "glow"] + ACC,
               "defaults": {"head": {"shape": "round", "color": "#5fb36a", "color2": "#d9efb4"},
                            "horns": {"shape": "curved", "color": "#f2e2b8"},
                            "crest": {"on": True, "shape": "spikes", "color": "#2f7d4a"},
                            "muzzle": {"shape": "snout", "color": "#8fd18c", "color2": "#2f5d3a", "p": {"nose": 70}},
                            "fur": {"shape": "pear", "pattern": "belly", "color2": "#e8f2b0"},
                            "scales": {"shape": "belly", "color": "#c9dc8a"},
                            "tail": {"shape": "thin", "pattern": "solid", "p": {"length": 80, "fluff": 0, "base": 85}},
                            "wings": {"on": True, "shape": "bat", "color": "#2f7d4a", "color2": "#f2a65a"},
                            "eyes": {"shape": "almond", "color": "#c0392b"}, "mouth": {"shape": "grin"}},
               "palette": [["#5fb36a", "#e8f2b0"], ["#c0392b", "#f6d365"], ["#5b6ee1", "#c9d6ff"],
                           ["#8e44ad", "#f3c9ff"]]},
    "spirit": {"kind": "fantasy", "name": "Дух", "build": "mono",
               "parts": ["ghost", "eyes", "brows", "mouth", "horns", "glow", "limbs"] + ACC,
               "defaults": {"ghost": {"shape": "wisp", "color": "#c9f0ff", "color2": "#7cc6ff", "grad": True},
                            "eyes": {"shape": "round", "color": "#1f2a44"}, "mouth": {"shape": "smile", "color": "#4a6fa5"},
                            "horns": {"on": False}, "glow": {"on": True, "shape": "aura", "color": "#9fe3ff"},
                            "limbs": {"shape": "noodle", "color": "#a8dcf5", "color2": "#c9f0ff"}},
               "palette": [["#c9f0ff", "#7cc6ff"], ["#e7d4ff", "#a07cff"], ["#d4ffe9", "#5fd3a0"]]},
    "monster": {"kind": "fantasy", "name": "Монстрик", "build": "mono",
                "parts": ["blob", "horns", "eyes", "brows", "mouth", "fangs", "limbs", "wings", "glow"] + ACC,
                "defaults": {"blob": {"shape": "round", "color": "#8e6cf0", "color2": "#d7c8ff", "pattern": "spots",
                                      "p": {"fluff": 85}},
                             "horns": {"shape": "nubs", "color": "#ffe08a"},
                             "fangs": {"on": True, "shape": "small"},
                             "eyes": {"shape": "round", "color": "#2b8a3e"}, "mouth": {"shape": "grin", "color": "#5a2a8a"},
                             "limbs": {"shape": "sticks", "color": "#6b4fd0", "color2": "#8e6cf0"}},
                "palette": [["#8e6cf0", "#d7c8ff"], ["#ff8a5c", "#ffd6c2"], ["#4fc3a1", "#c9f2e5"]]},
}

KIND_SPECIES = {k: [s for s, d in SPECIES.items() if d["kind"] == k] for k in KIND_IDS}
DEFAULT_SPECIES = {"human": "person", "animal": "fox", "mascot": "robot", "object": "cup", "fantasy": "dragon"}

# Части, которые на виде по умолчанию выключены (добавляются через «+»).
OPTIONAL_OFF = {p for p, d in PARTS.items() if d.get("optional")}


def part_default(pid: str, species: str) -> dict:
    """Настройки части по умолчанию для вида."""
    d = PARTS[pid]
    out = {"shape": next(iter(d["shapes"]), ""), "on": not d.get("optional"), "color": None, "color2": None,
           "pattern": next(iter(d.get("patterns") or {"solid": ""})), "grad": False, "grad_at": 60.0,
           "p": {s["id"]: float(s["default"]) for s in d.get("sliders", [])},
           "anim": {a["id"]: float(a["default"]) for a in d.get("anim", [])}}
    sp = SPECIES.get(species, {})
    over = copy.deepcopy((sp.get("defaults") or {}).get(pid) or {})
    p = over.pop("p", {})
    out.update(over)
    out["p"].update(p)
    return out


def species_parts(species: str) -> list[str]:
    return list(SPECIES.get(species, SPECIES["person"])["parts"])


def part_def_for(pid: str, kind: str) -> dict:
    """Определение части для интерфейса (с бейджем, если часть особенная для типа)."""
    d = copy.deepcopy(PARTS[pid])
    d["id"] = pid
    d["colors"] = [{"key": c[0], "label": c[1], **({"palette": c[2]} if len(c) > 2 else {})}
                   for c in d.get("colors", [])]
    d.setdefault("patterns", {})
    d.setdefault("anim", [])
    d["badge"] = BADGE.get(kind) if d.get("badge") else None
    d["optional"] = bool(d.get("optional"))
    d["gradient"] = bool(d.get("gradient"))
    return d


def catalog_v2() -> dict:
    species = {}
    for sid, sp in SPECIES.items():
        species[sid] = {"id": sid, "kind": sp["kind"], "name": sp["name"], "parts": species_parts(sid),
                        "defaults": {pid: part_default(pid, sid) for pid in species_parts(sid)}}
    return {"kinds": KINDS, "species": species, "kind_species": KIND_SPECIES, "default_species": DEFAULT_SPECIES,
            "groups": GROUPS, "parts": {pid: part_def_for(pid, "") for pid in PARTS},
            "badges": BADGE, "emotions": EMOTIONS, "poses": POSES, "palettes": palettes()}


def palettes() -> dict:
    """Палитры для быстрых цветов в инспекторе (часть ссылается на палитру по имени)."""
    from .model import EYE_COLORS, HAIR_COLORS, SKIN_TONES
    return {"skin": SKIN_TONES, "hair": HAIR_COLORS, "eyes": EYE_COLORS}


def badge_for(pid: str, kind: str) -> Optional[str]:
    return BADGE.get(kind) if PARTS.get(pid, {}).get("badge") else None
