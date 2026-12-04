"""Модель персонажа: слои, стили, поза. Описание каталога частей для интерфейса."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

CANVAS_W, CANVAS_H = 512, 1024

StyleId = Literal["anime", "flat", "sketch", "comic"]

STYLES = [
    {"id": "anime", "name": "Аниме", "available": True, "short": "Большие глаза, острые пряди",
     "description": "Крупные глаза с бликами, острые пряди, тонкий цветной контур и чёткие тени"},
    {"id": "flat", "name": "Плоский рисунок", "available": True, "short": "Без обводки, геометрия",
     "description": "Геометрия без обводки, плоские цвета и мягкие тональные тени"},
    {"id": "sketch", "name": "Скетч (карандаш)", "available": True, "short": "Карандаш и штриховка",
     "description": "Двойная линия «от руки», бледная заливка и штриховка в тенях"},
    {"id": "comic", "name": "Комикс", "available": True, "short": "Чёрный контур, растр",
     "description": "Жирный чёрный контур, резкие тени и растровые точки"},
]

LAYERS = ["head", "eyes", "mouth", "hair", "body", "clothes", "accessories"]

# Каталог частей: варианты, подписи свойств и значения по умолчанию.
CATALOG: dict = {
    "head": {"name": "Голова", "color_label": "Кожа", "scale_label": "Размер", "dx_label": "X", "dy_label": "Y",
             "variants": {"oval": "Овал", "round": "Круглое", "square": "Квадратное", "heart": "Сердечко",
                          "long": "Вытянутое"}},
    "eyes": {"name": "Глаза", "color_label": "Радужка", "scale_label": "Размер", "dx_label": "Расстояние",
             "dy_label": "Высота", "variants": {"round": "Круглые", "almond": "Миндалевидные", "sleepy": "Прищур"}},
    "mouth": {"name": "Рот", "color_label": "Губы", "scale_label": "Ширина", "dx_label": "X", "dy_label": "Высота",
              "variants": {"smile": "Улыбка", "neutral": "Спокойный", "grin": "Широкая улыбка"}},
    "hair": {"name": "Волосы", "color_label": "Цвет", "scale_label": "Объём", "dx_label": "X", "dy_label": "Y",
             "variants": {"none": "Без волос", "buzz": "Ёжик", "short": "Короткие", "bob": "Каре",
                          "long": "Длинные", "ponytail": "Хвост", "curly": "Кудрявые"}},
    "body": {"name": "Тело", "color_label": "Обувь", "scale_label": "Ширина", "dx_label": "X", "dy_label": "Y",
             "variants": {"slim": "Стройное", "regular": "Обычное", "broad": "Крепкое"}},
    "clothes": {"name": "Одежда", "color_label": "Верх", "color2_label": "Низ", "scale_label": None,
                "dx_label": None, "dy_label": None,
                "variants": {"tshirt": "Футболка", "hoodie": "Худи", "shirt": "Рубашка", "sweater": "Свитер",
                             "dress": "Платье"}},
    "accessories": {"name": "Аксессуары", "color_label": "Цвет",
                    "items": {"glasses_round": "Круглые очки", "glasses_square": "Прямоугольные очки",
                              "earrings": "Серьги", "beanie": "Шапка", "cap": "Кепка", "headphones": "Наушники"}},
}

SKIN_TONES = ["#f6d7c3", "#efc3a4", "#e0a986", "#c98a64", "#a86c4a", "#7d4c33", "#5a3524"]
HAIR_COLORS = ["#1f1a1c", "#3b2a22", "#6b4630", "#a8744a", "#d9b37a", "#b8432f", "#9aa0a8", "#5d6bd9"]


def _hex(v: str) -> str:
    v = (v or "").strip()
    if len(v) == 4 and v.startswith("#"):
        v = "#" + "".join(c * 2 for c in v[1:])
    if len(v) != 7 or not v.startswith("#"):
        raise ValueError("цвет в формате #RRGGBB")
    int(v[1:], 16)
    return v.lower()


class Layer(BaseModel):
    variant: str
    color: str = "#888888"
    color2: Optional[str] = None
    scale: float = Field(1.0, ge=0.6, le=1.6)
    dx: float = Field(0.0, ge=-80, le=80)
    dy: float = Field(0.0, ge=-80, le=80)

    @field_validator("color", "color2")
    @classmethod
    def _c(cls, v):
        return None if v is None else _hex(v)


class Accessory(BaseModel):
    id: Literal["glasses_round", "glasses_square", "earrings", "beanie", "cap", "headphones"]
    color: str = "#2a2b2f"

    @field_validator("color")
    @classmethod
    def _c(cls, v):
        return _hex(v)


def default_layers() -> dict:
    return {
        "head": Layer(variant="oval", color="#efc3a4"),
        "eyes": Layer(variant="round", color="#4a3426"),
        "mouth": Layer(variant="smile", color="#c8615e"),
        "hair": Layer(variant="bob", color="#2b2224"),
        "body": Layer(variant="regular", color="#2a2b2f"),
        "clothes": Layer(variant="tshirt", color="#4c7dff", color2="#3a3d44"),
    }


class Character(BaseModel):
    id: Optional[str] = None
    name: str = Field("Мой персонаж", min_length=1, max_length=60)
    style: StyleId = "flat"
    head: Layer = Field(default_factory=lambda: default_layers()["head"])
    eyes: Layer = Field(default_factory=lambda: default_layers()["eyes"])
    mouth: Layer = Field(default_factory=lambda: default_layers()["mouth"])
    hair: Layer = Field(default_factory=lambda: default_layers()["hair"])
    body: Layer = Field(default_factory=lambda: default_layers()["body"])
    clothes: Layer = Field(default_factory=lambda: default_layers()["clothes"])
    accessories: list[Accessory] = Field(default_factory=list, max_length=6)
    created: Optional[float] = None
    updated: Optional[float] = None

    @field_validator("head", "eyes", "mouth", "hair", "body", "clothes")
    @classmethod
    def _variant(cls, v: Layer, info):
        known = CATALOG[info.field_name]["variants"]
        if v.variant not in known:
            v.variant = next(iter(known))
        if info.field_name == "clothes" and v.color2 is None:
            v.color2 = "#3a3d44"
        return v

    @field_validator("accessories")
    @classmethod
    def _uniq(cls, v):
        seen, out = set(), []
        for a in v:
            if a.id not in seen:
                seen.add(a.id)
                out.append(a)
        return out


@dataclass
class Arm:
    """Рука: угол плеча от вертикали наружу (°), сгиб локтя наружу (°), кисть."""
    upper: float = 7.0
    fore: float = -6.0
    hand: Literal["rest", "point", "open"] = "rest"


@dataclass
class Pose:
    eye_open: float = 1.0          # 0 — закрыты, 1 — открыты
    mouth: int = 0                 # 0 — покой, 1..4 — открытый рот (визем)
    head_rot: float = 0.0          # наклон головы, °
    head_dy: float = 0.0           # кивок / дыхание, px холста
    body_dy: float = 0.0           # дыхание плеч
    arm_l: Arm = field(default_factory=Arm)   # рука слева на картинке
    arm_r: Arm = field(default_factory=Arm)   # рука справа на картинке

    def key(self) -> tuple:
        q = lambda v, s: round(v / s) * s  # noqa: E731
        return (q(self.eye_open, 0.25), self.mouth, q(self.head_rot, 0.5), q(self.head_dy, 0.5),
                q(self.body_dy, 0.5), q(self.arm_l.upper, 2), q(self.arm_l.fore, 2), self.arm_l.hand,
                q(self.arm_r.upper, 2), q(self.arm_r.fore, 2), self.arm_r.hand)


def catalog_info() -> dict:
    return {"styles": STYLES, "layers": LAYERS, "catalog": CATALOG, "skin_tones": SKIN_TONES,
            "hair_colors": HAIR_COLORS, "canvas": {"w": CANVAS_W, "h": CANVAS_H},
            "default": Character().model_dump()}
