"""Модель персонажа: слои, стили, поза. Описание каталога частей для интерфейса."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from . import kinds as K

CANVAS_W, CANVAS_H = 512, 1024

StyleId = Literal["anime", "flat", "sketch", "comic"]
HandId = Literal["rest", "point", "open"]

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
                          "long": "Вытянутое", "diamond": "Ромб", "triangle": "Широкие скулы",
                          "chubby": "Пухлые щёки"}},
    "eyes": {"name": "Глаза", "color_label": "Радужка", "scale_label": "Размер", "dx_label": "Расстояние",
             "dy_label": "Высота", "variants": {"round": "Круглые", "almond": "Миндалевидные", "sleepy": "Прищур", "big": "Большие",
                          "narrow": "Узкие", "cat": "Кошачьи", "droopy": "Опущенные уголки",
                          "lashes": "С ресницами", "dot": "Точки"}},
    "mouth": {"name": "Рот", "color_label": "Губы", "scale_label": "Ширина", "dx_label": "X", "dy_label": "Высота",
              "variants": {"smile": "Улыбка", "neutral": "Спокойный", "grin": "Широкая улыбка", "smirk": "Ухмылка",
                           "open": "Открытая улыбка", "teeth": "Зубастая", "tongue": "С языком", "pout": "Бантиком",
                           "flat": "Ровная линия", "frown": "Недовольный"}},
    "hair": {"name": "Волосы", "color_label": "Цвет", "scale_label": "Объём", "dx_label": "X", "dy_label": "Y",
             "variants": {"none": "Без волос", "buzz": "Ёжик", "short": "Короткие", "bob": "Каре",
                          "long": "Длинные", "ponytail": "Хвост", "curly": "Кудрявые", "pixie": "Пикси",
                          "undercut": "Андеркат", "sidepart": "С косым пробором", "spiky": "Торчком",
                          "mohawk": "Ирокез", "wavy": "Волнистые", "afro": "Афро", "pigtails": "Два хвостика",
                          "braids": "Косички", "bun": "Пучок", "twinbuns": "Два пучка"}},
    "body": {"name": "Тело", "color_label": "Обувь", "scale_label": "Ширина", "dx_label": "X", "dy_label": "Y",
             "variants": {"slim": "Стройное", "regular": "Обычное", "broad": "Крепкое"}},
    "clothes": {"name": "Одежда", "color_label": "Верх", "color2_label": "Низ", "scale_label": None,
                "dx_label": None, "dy_label": None,
                "variants": {"tshirt": "Футболка", "hoodie": "Худи", "shirt": "Рубашка", "sweater": "Свитер",
                             "dress": "Платье", "tank": "Майка", "crop": "Топ", "polo": "Поло",
                             "longsleeve": "Лонгслив", "turtleneck": "Водолазка", "formal": "Рубашка с галстуком",
                             "blouse": "Блузка", "jersey": "Спортивная майка", "overalls": "Комбинезон",
                             "sundress": "Сарафан"}},
    "accessories": {"name": "Аксессуары", "color_label": "Цвет",
                    "items": {"glasses_round": "Круглые очки", "glasses_square": "Прямоугольные очки",
                              "earrings": "Серьги", "beanie": "Шапка", "cap": "Кепка", "headphones": "Наушники"}},
}

# первые 7 тонов кожи и 8 цветов волос — прежние (на них ссылаются старые персонажи и подбор по фото)
SKIN_TONES = ["#f6d7c3", "#efc3a4", "#e0a986", "#c98a64", "#a86c4a", "#7d4c33", "#5a3524",
              "#fbe6d9", "#f3cfb3", "#e8b98f", "#d9a07a", "#c68e5e", "#b07a52", "#8f5b3c", "#6b4029", "#4a2c1d"]
HAIR_COLORS = ["#1f1a1c", "#3b2a22", "#6b4630", "#a8744a", "#d9b37a", "#b8432f", "#9aa0a8", "#5d6bd9",
               "#0f0d0e", "#4e3426", "#8a5a36", "#c49060", "#ecd9a8", "#f3ecd8", "#d26b2e", "#8c2f2a",
               "#e6e6e6", "#f2a7c3", "#9b6ad6", "#3fb59a"]
EYE_COLORS = ["#4a3426", "#2a1e18", "#7a4a22", "#a0682b", "#3d6fa8", "#6fa6d6", "#4f8a3c", "#7fb069",
              "#5a5f6a", "#8e9aa6", "#6b8e7f", "#9c6b3f", "#3a2a4a", "#b08d57"]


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


SCHEMA = 2  # версия модели персонажа; v1 — только слои человека (до 2026-12-05)


class Part(BaseModel):
    """Настройки одной части (v2): форма-пресет, ползунки, цвета, окрас, анимация."""
    shape: str = ""
    on: bool = True
    color: Optional[str] = None
    color2: Optional[str] = None
    pattern: str = "solid"
    grad: bool = False
    grad_at: float = Field(60.0, ge=0, le=100)
    p: dict[str, float] = Field(default_factory=dict)
    anim: dict[str, float] = Field(default_factory=dict)

    @field_validator("color", "color2")
    @classmethod
    def _c(cls, v):
        return None if v in (None, "") else _hex(v)

    def val(self, key: str, default: float = 0.0) -> float:
        v = self.p.get(key)
        return float(default if v is None else v)

    def on_anim(self, key: str, default: float = 0.0) -> float:
        v = self.anim.get(key)
        return float(default if v is None else v)


LEGACY_KEYS = ("head", "eyes", "mouth", "hair", "body", "clothes", "accessories")
# слой v1 → часть v2: (слой, какие поля переносятся)
LEGACY_MAP = {"face": "head", "eyes": "eyes", "mouth": "mouth", "hair": "hair", "body": "body", "top": "clothes"}
ACC_LEGACY = {"glasses": {"round": "glasses_round", "square": "glasses_square"}, "earrings": {"stud": "earrings"},
              "headphones": {"over": "headphones"}, "hat": {"beanie": "beanie", "cap": "cap"}}


def _slider_clip(pid: str, key: str, v: float) -> float:
    for s in K.PARTS.get(pid, {}).get("sliders", []):
        if s["id"] == key:
            return max(float(s["min"]), min(float(s["max"]), float(v)))
    for a in K.PARTS.get(pid, {}).get("anim", []):
        if a["id"] == key:
            return max(float(a.get("min", 0)), min(float(a.get("max", 1)), float(v)))
    return float(v)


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
    # ---- v2 ----
    schema_version: int = SCHEMA
    kind: Literal["human", "animal", "mascot", "object", "fantasy"] = "human"
    species: str = "person"
    parts: dict[str, Part] = Field(default_factory=dict)
    emotion: str = "neutral"
    pose: str = "stand"
    blink: bool = True
    lipsync: bool = True
    seed: int = Field(0, ge=0, le=2_147_483_647)
    # «Объём»: мягкие градиентные тени, блики на волосах и глазах, тень на земле. Выключить — прежний плоский рисунок
    volume: bool = True
    legacy_in: bool = Field(False, exclude=True)  # во входных данных были слои v1 (старый клиент)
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

    @model_validator(mode="before")
    @classmethod
    def _which(cls, data):
        if isinstance(data, dict):
            data = dict(data)
            data["legacy_in"] = any(k in data for k in LEGACY_KEYS)
        return data

    @model_validator(mode="after")
    def _v2(self):
        """Миграция v1 → v2 и согласование частей со слоями v1.

        Нет частей (старый файл) — части строятся из слоёв. Есть части без слоёв (редактор v2) —
        слои v1 переписываются из частей (их по-прежнему читают видео-рендер и «Живые сцены»).
        Есть и то и другое (клиент v1) — слои главнее для своих полей."""
        if self.species not in K.SPECIES or K.SPECIES[self.species]["kind"] != self.kind:
            self.species = K.DEFAULT_SPECIES[self.kind]
        if self.emotion not in K.EMOTION_IDS:
            self.emotion = "neutral"
        if self.pose not in K.POSE_IDS:
            self.pose = "stand"
        if not self.parts:
            self.parts = parts_from_legacy(self)
        elif self.legacy_in and self.kind == "human":
            # старый клиент прислал и слои, и части: правит он слои — они главнее для своих полей
            self.parts = parts_from_legacy(self, keep=self.parts)
        else:
            self.parts = normalize_parts(self.parts, self.species)
            legacy_from_parts(self)
        self.schema_version = SCHEMA
        return self

    def part(self, pid: str) -> Part:
        """Часть (или её значения по умолчанию для вида, если её нет)."""
        p = self.parts.get(pid)
        if p is None:
            if pid in K.PARTS:
                return Part(**K.part_default(pid, self.species))
            return Part(on=False)
        return p

    def has(self, pid: str) -> bool:
        p = self.parts.get(pid)
        return bool(p and p.on and p.shape != "none")

    def resync_from_legacy(self) -> "Character":
        """После прямой правки слоёв v1 в коде (разбор фото) — перенести их в части."""
        self.parts = parts_from_legacy(self, keep=self.parts)
        return self


def normalize_parts(parts: dict, species: str) -> dict:
    """Все части вида на месте, формы и окрасы — из каталога, ползунки — в пределах."""
    out: dict[str, Part] = {}
    for pid in K.species_parts(species):
        d = K.PARTS[pid]
        base = Part(**K.part_default(pid, species))
        cur = parts.get(pid)
        if cur is None:
            out[pid] = base
            continue
        cur = cur if isinstance(cur, Part) else Part.model_validate(cur)
        if d["shapes"] and cur.shape not in d["shapes"]:
            cur.shape = base.shape
        pats = d.get("patterns") or {}
        if pats and cur.pattern not in pats:
            cur.pattern = base.pattern
        p = dict(base.p)
        p.update({k: _slider_clip(pid, k, v) for k, v in cur.p.items() if k in base.p})
        cur.p = p
        an = dict(base.anim)
        an.update({k: _slider_clip(pid, k, v) for k, v in cur.anim.items() if k in base.anim})
        cur.anim = an
        if cur.color is None and base.color:
            cur.color = base.color
        if cur.color2 is None and base.color2:
            cur.color2 = base.color2
        out[pid] = cur
    return out


def parts_from_legacy(ch: "Character", keep: Optional[dict] = None) -> dict:
    """Части v2 по слоям v1 (для человека) или по умолчанию для вида."""
    parts = normalize_parts(dict(keep or {}), ch.species)
    if ch.kind != "human":
        return parts
    for pid, lid in LEGACY_MAP.items():
        L: Layer = getattr(ch, lid)
        pt = parts[pid]
        pt.shape = L.variant
        if pid != "face":
            pt.color = L.color
        if pid in ("face", "eyes", "mouth", "hair", "body"):
            pt.p.update({"size": round(L.scale * 100, 1), "x": L.dx, "y": L.dy})
        if pid == "top":
            pt.color2 = pt.color2 or shade_hex(L.color, -0.25)
    parts["skin"].color = ch.head.color
    parts["bottom"].color = ch.clothes.color2 or "#3a3d44"
    parts["shoes"].color = ch.body.color
    have = {a.id: a for a in ch.accessories}
    for pid, m in ACC_LEGACY.items():
        hit = next(((shape, have[aid]) for shape, aid in m.items() if aid in have), None)
        if hit is None and keep and pid in keep and parts[pid].on and parts[pid].shape not in m:
            continue  # форма есть только в v2 (у слоёв v1 такой нет) — не выключаем
        parts[pid].on = hit is not None
        if hit:
            parts[pid].shape, parts[pid].color = hit[0], hit[1].color
    return parts


def legacy_from_parts(ch: "Character") -> None:
    """Слои v1 из частей v2: видео-рендер человека и «Живые сцены» читают их."""
    if ch.kind != "human":
        # у не-людей слой глаз/рта общий; цвет «кожи» — основной цвет вида (для описаний и теней)
        for pid, lid in (("eyes", "eyes"), ("mouth", "mouth")):
            if pid in ch.parts:
                pt, L = ch.parts[pid], getattr(ch, lid)
                if pt.shape in CATALOG[lid]["variants"]:
                    L.variant = pt.shape
                if pt.color:
                    L.color = pt.color
                L.scale = max(0.6, min(1.6, pt.val("size", 100) / 100))
                L.dx, L.dy = max(-80, min(80, pt.val("x"))), max(-80, min(80, pt.val("y")))
        return
    for pid, lid in LEGACY_MAP.items():
        pt, L = ch.parts[pid], getattr(ch, lid)
        if pt.shape in CATALOG[lid]["variants"]:
            L.variant = pt.shape
        if pid != "face" and pt.color:
            L.color = pt.color
        if pid in ("face", "eyes", "mouth", "hair", "body"):
            L.scale = max(0.6, min(1.6, pt.val("size", 100) / 100))
            L.dx, L.dy = max(-80, min(80, pt.val("x"))), max(-80, min(80, pt.val("y")))
    if ch.parts["skin"].color:
        ch.head.color = ch.parts["skin"].color
    ch.clothes.color2 = ch.parts["bottom"].color or ch.clothes.color2
    if ch.parts["shoes"].color:
        ch.body.color = ch.parts["shoes"].color
    accs = []
    for pid, m in ACC_LEGACY.items():
        ap = ch.parts.get(pid)
        if ap and ap.on and ap.shape in m:
            accs.append(Accessory(id=m[ap.shape], color=ap.color or "#2a2b2f"))
    ch.accessories = accs


def shade_hex(c: str, k: float) -> str:
    from .geom import shade
    return shade(c, k)


@dataclass
class Arm:
    """Рука: угол плеча от вертикали наружу (°), сгиб локтя наружу (°), кисть."""
    upper: float = 7.0
    fore: float = -6.0
    hand: HandId = "rest"


@dataclass
class Pose:
    eye_open: float = 1.0          # 0 — закрыты, 1 — открыты
    mouth: int = 0                 # 0 — покой, 1..4 — открытый рот (визем)
    head_rot: float = 0.0          # наклон головы, °
    head_dy: float = 0.0           # кивок / дыхание, px холста
    body_dy: float = 0.0           # дыхание плеч
    arm_l: Arm = field(default_factory=Arm)   # рука слева на картинке
    arm_r: Arm = field(default_factory=Arm)   # рука справа на картинке
    # v2: эмоция, поза целиком (сдвиг тела, присед), хвост/уши/крылья, фаза мелких анимаций
    emotion: Optional[str] = None  # None — эмоция персонажа по умолчанию
    lift: float = 0.0              # прыжок: подъём всего персонажа, px
    crouch: float = 0.0            # присед: 0..1
    tail: float = 0.0              # отклонение хвоста, °
    ears: float = 0.0              # подёргивание ушей, °
    wings: float = 0.0             # взмах крыльев, °
    phase: float = 0.0             # 0..1 — пар, антенна, свечение

    def key(self) -> tuple:
        q = lambda v, s: round(v / s) * s  # noqa: E731
        return (q(self.eye_open, 0.25), self.mouth, q(self.head_rot, 0.5), q(self.head_dy, 0.5),
                q(self.body_dy, 0.5), q(self.arm_l.upper, 2), q(self.arm_l.fore, 2), self.arm_l.hand,
                q(self.arm_r.upper, 2), q(self.arm_r.fore, 2), self.arm_r.hand, self.emotion,
                q(self.lift, 2), q(self.crouch, 0.05), q(self.tail, 1.5), q(self.ears, 1.5), q(self.wings, 2),
                q(self.phase, 0.125))


def pose_preset(name: str) -> Pose:
    """Поза из ленты «Позы»: руки, подъём, присед."""
    if name == "wave":
        return Pose(arm_r=Arm(102, 84, "open"))
    if name == "point":
        return Pose(arm_l=Arm(112, 2, "point"))
    if name == "think":
        return Pose(arm_r=Arm(18, -150, "rest"), head_rot=-4)
    if name == "hips":
        return Pose(arm_l=Arm(44, -96, "rest"), arm_r=Arm(44, -96, "rest"))
    if name == "shrug":
        return Pose(arm_l=Arm(30, 82, "open"), arm_r=Arm(30, 82, "open"), head_rot=5, body_dy=-4)
    if name == "jump":
        return Pose(arm_l=Arm(150, 10, "open"), arm_r=Arm(150, 10, "open"), lift=46, emotion="happy")
    if name == "sit":
        return Pose(crouch=1.0, arm_l=Arm(16, -30), arm_r=Arm(16, -30))
    return Pose()


def default_character(kind: str = "human", species: Optional[str] = None, **kw) -> Character:
    species = species or K.DEFAULT_SPECIES[kind]
    parts = {pid: Part(**K.part_default(pid, species)) for pid in K.species_parts(species)}
    if kind == "human":
        return Character(**kw)
    return Character(kind=kind, species=species, parts=parts, **kw)


def catalog_info() -> dict:
    return {"styles": STYLES, "layers": LAYERS, "catalog": CATALOG, "skin_tones": SKIN_TONES,
            "hair_colors": HAIR_COLORS, "eye_colors": EYE_COLORS, "canvas": {"w": CANVAS_W, "h": CANVAS_H},
            "default": Character().model_dump(), "v2": K.catalog_v2(),
            "defaults": {sid: default_character(sp["kind"], sid).model_dump() for sid, sp in K.SPECIES.items()}}
