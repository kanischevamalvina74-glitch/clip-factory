"""«Случайно»: персонаж выбранного типа (и вида) со случайными формами, цветами и окрасом.

Случайность воспроизводима по seed. Формы берутся только из каталога вида, цвета — из палитры
вида (с небольшим разбросом), чтобы результат всегда выглядел цельным, а не «винегретом».
"""
from __future__ import annotations

import colorsys
import random
from typing import Optional

from . import kinds as K
from .model import EYE_COLORS, HAIR_COLORS, SKIN_TONES, Character, Part, default_character

HUMAN_NAMES = ["Аня", "Миша", "Лера", "Тимур", "Соня", "Гоша", "Ника", "Артём", "Вика", "Лёва"]
SPECIES_NAMES = {"cat": ["Барсик", "Мурка", "Пушок"], "fox": ["Рыжик", "Алиса", "Огонёк"],
                 "dog": ["Бобик", "Шарик", "Лаки"], "rabbit": ["Ушастик", "Пух"], "panda": ["Бамбук", "Пандочка"],
                 "bear": ["Топтыжка", "Миша"], "robot": ["Бип", "Робик", "Винтик"], "blob": ["Капа", "Плюх"],
                 "cup": ["Капучик", "Латте"], "book": ["Книжуля", "Том"], "phone": ["Звонок", "Смарти"],
                 "dragon": ["Искра", "Дракоша"], "spirit": ["Дымок", "Тень"], "monster": ["Бу", "Шмяк"]}
CLOTH = ["#4c7dff", "#e2574c", "#2f8f86", "#f2c94c", "#8e6cf0", "#2a2b2f", "#f4efe6", "#ff8fb1", "#6fcf97",
         "#1f3a5f", "#7a2e3a", "#c96f2b", "#5b7f3a", "#9aa0a8", "#e8d5b5", "#3fb5c9", "#b8343c", "#2e2a4a"]
EYES = EYE_COLORS
NATURAL_HAIR = HAIR_COLORS[:7] + HAIR_COLORS[8:17]   # без синего, розового, фиолетового и бирюзового
BOTTOMS = ["#3a3d44", "#2a3550", "#5b4636", "#1f2023", "#6b7380", "#3a5a8c", "#c9b48a", "#4a5a3a", "#7a2e3a"]
SHOES = ["#2a2b2f", "#f4efe6", "#8a5a32", "#e2574c", "#1f3a5f", "#c9b48a", "#6b4630"]
# формы, которые «Случайно» не выбирает: слишком особые для случайного персонажа
RANDOM_SKIP = {("brows", "none"), ("nose", "none"), ("shoes", "barefoot"), ("glasses", "monocle"), ("hat", "wizard"),
               ("hat", "tophat"), ("hair", "mohawk")}
# человеку части-аксессуары включаются реже; у остальных — как раньше
HUMAN_ON = {"beard": 0.22, "neck": 0.2, "bag": 0.18}


def _jitter(c: str, rnd: random.Random, amount: float = 0.06) -> str:
    """Тот же цвет с лёгким сдвигом тона и яркости."""
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, lum, s = colorsys.rgb_to_hls(r, g, b)
    h = (h + rnd.uniform(-amount, amount) * 0.5) % 1.0
    lum = max(0.05, min(0.97, lum + rnd.uniform(-amount, amount)))
    r, g, b = colorsys.hls_to_rgb(h, lum, s)
    return "#%02x%02x%02x" % tuple(int(round(v * 255)) for v in (r, g, b))


def _slider(rnd: random.Random, s: dict, spread: float = 0.35) -> float:
    lo, hi, d = float(s["min"]), float(s["max"]), float(s["default"])
    v = d + rnd.uniform(-spread, spread) * (hi - lo) / 2
    return round(max(lo, min(hi, v)), 1)


def random_character(kind: str = "human", species: Optional[str] = None, seed: Optional[int] = None,
                     style: Optional[str] = None, name: Optional[str] = None) -> Character:
    if kind not in K.KIND_IDS:
        kind = "human"
    seed = random.randrange(1, 2_000_000_000) if seed is None else int(seed) % 2_147_483_647
    rnd = random.Random(seed)
    if species not in K.KIND_SPECIES[kind]:
        species = rnd.choice(K.KIND_SPECIES[kind])
    base = default_character(kind, species)
    sp = K.SPECIES[species]
    main, second = rnd.choice(sp.get("palette") or [[None, None]])
    parts: dict[str, Part] = {}
    keep_shape = {"hair_fringe", "hair_back"}  # «по причёске» — так цельнее
    for pid in K.species_parts(species):
        d = K.PARTS[pid]
        pt = base.part(pid).model_copy(deep=True)
        shapes = [s for s in d["shapes"] if s not in ("style",) and (pid, s) not in RANDOM_SKIP]
        if shapes and pid not in keep_shape:
            pt.shape = rnd.choice(shapes)
        pats = list((d.get("patterns") or {}).keys())
        if pats:
            pt.pattern = rnd.choice(pats)
        for s in d.get("sliders", []):
            if s["id"] in ("x", "y"):
                continue
            pt.p[s["id"]] = _slider(rnd, s)
        if d.get("optional"):
            pt.on = rnd.random() < (HUMAN_ON.get(pid, 0.3) if kind == "human" or pid in K.ACC else 0.45)
        if d.get("gradient"):
            pt.grad = rnd.random() < 0.25
        parts[pid] = pt
    # цвета
    if kind == "human":
        skin = rnd.choice(SKIN_TONES)
        parts["skin"].color = skin
        hc = rnd.choice(NATURAL_HAIR if rnd.random() < 0.88 else HAIR_COLORS)
        parts["hair"].color = hc
        parts["hair"].color2 = _jitter(hc, rnd, 0.12)
        parts["brows"].color = hc
        parts["eyes"].color = rnd.choice(EYES)
        parts["mouth"].color = _jitter("#c8615e", rnd)
        top = rnd.choice(CLOTH)
        parts["top"].color = top
        parts["top"].color2 = rnd.choice([c for c in CLOTH if c != top])
        parts["bottom"].color = rnd.choice(BOTTOMS)
        parts["shoes"].color = rnd.choice(SHOES)
        if "beard" in parts:
            parts["beard"].color = hc
            if parts["top"].shape in ("dress", "sundress", "blouse"):
                parts["beard"].on = False
        for pid in ("jacket", "scarf", "backpack", "glasses", "earrings", "headphones", "hat", "neck", "bag"):
            if pid in parts:
                parts[pid].color = rnd.choice(CLOTH)
        if parts["hair"].shape != "ponytail":
            parts["ponytail"].on = False
    else:
        for pid, pt in parts.items():
            dflt = base.part(pid)
            if main and dflt.color and _close(dflt.color, base_main(base)):
                pt.color = _jitter(main, rnd)
            elif dflt.color:
                pt.color = _jitter(dflt.color, rnd, 0.04)
            if second and dflt.color2 and pid in ("head", "fur", "blob", "chassis", "vessel", "book", "phone",
                                                   "ghost", "tail"):
                pt.color2 = _jitter(second, rnd, 0.03)
            if pid in K.ACC:
                pt.color = rnd.choice(CLOTH)
        # части, без которых вид не узнать, не выключаем
        for pid in ("antenna", "lid", "steam", "whiskers", "crest", "wings") if species in (
                "robot", "cup", "cat", "dragon") else ():
            if pid in parts and pid in (sp.get("defaults") or {}) and (sp["defaults"][pid].get("on")):
                parts[pid].on = rnd.random() < 0.85
    ch = Character(kind=kind, species=species, style=style or rnd.choice(["anime", "flat", "sketch", "comic"]),
                   parts=parts, seed=seed,
                   name=name or rnd.choice(SPECIES_NAMES.get(species) or HUMAN_NAMES),
                   emotion="neutral", pose="stand")
    return ch


def base_main(ch: Character) -> Optional[str]:
    """Основной цвет вида: цвет первой «телесной» части."""
    for pid in ("head", "fur", "blob", "chassis", "vessel", "book", "phone", "ghost", "skin"):
        p = ch.parts.get(pid)
        if p and p.color:
            return p.color
    return None


def _close(a: Optional[str], b: Optional[str]) -> bool:
    if not a or not b:
        return False
    return sum(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) for i in (1, 3, 5)) < 30
