"""«Генерация» персонажа: картинка персонажа нейросетью — «По описанию» или «Из фото» (селфи → стилизованный
персонаж, похожий на человека), в одном из стилей каталога STYLE_CATALOG, с кадрированием «Голова» / «По пояс» /
«В полный рост».

Новых поставщиков здесь нет — используются те же движки, что рисуют кадры «Живых сцен»
(live/pipeline.py решает, что доступно, по тем же настройкам и ключам):

- облако NVIDIA (cloud.py, IMAGE_MODELS: FLUX.1 [schnell], FLUX.2 [klein]) — рисует только по тексту;
  если выбрана опора «фото», из фото локально (OpenCV, photo.py) берутся признаки: тон кожи, волосы, очки;
- своя видеокарта: «Быстро» (SD 1.5 + IP-Adapter Plus, live/local_sd.py) или «Высокое качество»
  (FLUX.2 klein 4B с картинкой-референсом, live/local_flux.py); опора (фото или текущий плоский
  персонаж) идёт в IP-Adapter / референс klein.

В режиме «Из фото» при «авто» выбирается своя видеокарта (если она есть): только там фото реально
обусловливает картинку (IP-Adapter Plus / референс FLUX.2 klein). Схема запроса облачных моделей NVIDIA
сверена только для генерации по тексту, поэтому в облаке сходство приблизительное — по признакам лица.

Описание просится в виде «листа персонажа»: один персонаж, анфас, спокойное лицо
с закрытым ртом, ровный светлый фон — такую картинку потом удобно использовать как референс
«Живых сцен» и для губ под голос. Русское описание переводится на английский моделью для сценариев
(если она не ответила — уходит как есть, с пояснением).

Работа идёт в фоне (одна генерация за раз — видеокарта одна), с долей прогресса и оценкой времени.
Если рисовать нечем (нет ключа NVIDIA и нет подходящей видеокарты), поднимается CharGenUnavailable
с тем же человеческим текстом, что и у «Живых сцен».

Фото для опоры не сохраняется: оно живёт в памяти и во временной папке задачи, которая удаляется в конце.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from PIL import Image, ImageOps

from ..config import ProjectLive
from ..live.local_sd import StillJob
from ..live.prompts import COLOR_NAMES, HAIR, NEGATIVE, character_tokens, color_name
from ..live.vram import STALE_LIBS_MESSAGE, Cancelled, LiveUnavailable, broken_libs

@dataclass(frozen=True)
class StylePreset:
    """Пресет стиля. Чтобы добавить стиль, достаточно новой строки в STYLE_CATALOG.

    prompt — английский фрагмент в начало описания; negative — что убрать (уходит в негатив SD 1.5;
    FLUX негатив не принимает). Без имён художников и товарных знаков — только описание приёмов."""
    id: str
    name: str
    group: str
    prompt: str
    negative: str = ""
    # для карточки в галерее (рисуется в интерфейсе, без картинок из сети): три цвета и приём
    swatch: tuple[str, str, str] = ("#3a3b40", "#8c8f98", "#e7e8eb")
    motif: str = "flat"


STYLE_GROUPS = ["Аватар из фото", "Реализм", "3D", "Рисунок", "Стилизация"]
STYLE_CATALOG: list[StylePreset] = [
    # --- аватар из фото (как в приложениях-«мультяшках»: сходство с человеком на фото) ---
    StylePreset("toonportrait", "Мультяшный 3D-портрет", "Аватар из фото",
                "stylized 3d cartoon portrait of the person, keeps the facial features and likeness, "
                "big expressive eyes, smooth stylized skin shading, soft studio light",
                "photo, realistic skin pores, 2d, sketch, different person",
                ("#2d3a5a", "#f2a65a", "#ffe3c4"), "toon"),
    StylePreset("caricature", "Карикатура", "Аватар из фото",
                "humorous caricature portrait, exaggerated head and facial features while keeping the likeness, "
                "small body, clean digital painting",
                "realistic proportions, photo, different person",
                ("#f4e1c1", "#d9773b", "#3a2a22"), "paint"),
    StylePreset("comichero", "Комикс-герой", "Аватар из фото",
                "superhero comic book portrait of the person, heroic confident look, bold ink lines, "
                "dynamic cel shading, dramatic saturated colors",
                "photo, realistic skin, soft blur, pastel",
                ("#1b2a6b", "#d7263d", "#ffd23f"), "halftone"),
    StylePreset("vectoravatar", "Векторный аватар", "Аватар из фото",
                "vector avatar illustration of the person, simplified face, smooth flat color shapes, "
                "subtle gradients, clean edges",
                "photo, texture, noise, sketch lines",
                ("#5b5fc7", "#9ad1d4", "#fef6e4"), "flat"),
    StylePreset("retro2d", "Ретро-мультфильм (2D)", "Аватар из фото",
                "classic hand-drawn 2d animation style of the 1950s, ink and paint cel look, rounded shapes, "
                "warm vintage colors",
                "photo, 3d render, realistic skin, modern digital gradients",
                ("#e8d5a3", "#c0392b", "#2c3e50"), "cel"),
    StylePreset("marker", "Скетч маркером", "Аватар из фото",
                "alcohol marker sketch portrait, bold marker strokes, fineliner outlines, white paper, "
                "limited warm and cool greys with one accent color",
                "photo, 3d render, smooth digital shading",
                ("#ffffff", "#9aa0a8", "#e4572e"), "sketch"),
    StylePreset("popart", "Поп-арт", "Аватар из фото",
                "pop art portrait, bold flat primary colors, thick black outlines, halftone dots, high contrast",
                "photo, soft shading, muted colors, 3d render",
                ("#ffde22", "#ff4f81", "#2ec4f1"), "halftone"),
    # --- реализм ---
    StylePreset("photoreal", "Фотореализм", "Реализм",
                "photorealistic photo portrait, real person, natural skin texture with pores, 85mm lens, "
                "studio softbox lighting, sharp focus, high detail",
                "cartoon, anime, illustration, drawing, painting, 3d render, cgi, plastic skin, doll",
                ("#2b2b2e", "#c9a28a", "#f3e6dc"), "photo"),
    StylePreset("cinematic", "Кинематографичный", "Реализм",
                "cinematic film still, realistic, cinematic lighting with soft rim light, subtle film grain, "
                "anamorphic lens look, color graded",
                "cartoon, anime, illustration, flat lighting, overexposed",
                ("#0f2a3a", "#d98c3f", "#f2d0a4"), "grain"),
    StylePreset("realistic3d", "Реалистичный 3D", "Реализм",
                "realistic 3d render, physically based materials, ray-traced global illumination, "
                "subsurface scattering skin, detailed fabric, high-end game cinematic quality",
                "2d, flat, drawing, sketch, lowres textures",
                ("#1e2430", "#7f8fa6", "#dfe6ee"), "render"),
    # --- 3D ---
    StylePreset("cartoon3d", "3D мультфильм", "3D",
                "3d animated feature film character, stylized proportions, big expressive eyes, "
                "soft global illumination, rounded friendly shapes, vivid colors",
                "photo, realistic skin, 2d, sketch",
                ("#3d5af1", "#ffb86b", "#fff1d6"), "toon"),
    StylePreset("clay", "Глина/пластилин", "3D",
                "claymation character, handmade plasticine figure, visible fingerprints and clay texture, "
                "stop-motion look, soft studio light",
                "photo, realistic skin, glossy plastic, 2d",
                ("#c97b63", "#e9c46a", "#f4ece1"), "clay"),
    StylePreset("lowpoly", "Low-poly", "3D",
                "low-poly 3d character, faceted geometric polygons, flat-shaded facets, minimal color palette",
                "smooth surfaces, high detail, photo, realistic skin",
                ("#264653", "#2a9d8f", "#e9c46a"), "poly"),
    StylePreset("toy", "Игрушка/фигурка", "3D",
                "collectible vinyl toy figure, glossy painted plastic, product photo on a plain backdrop, "
                "miniature figurine proportions",
                "realistic skin, photo of a person, 2d, sketch",
                ("#ef476f", "#ffd166", "#f8f9fa"), "toy"),
    StylePreset("chibi", "Чиби", "3D",
                "chibi character, super-deformed cute proportions, oversized head, small body, kawaii style",
                "realistic proportions, photo, long legs",
                ("#ffafcc", "#bde0fe", "#fffafc"), "chibi"),
    # --- рисунок ---
    StylePreset("anime", "Аниме", "Рисунок",
                "anime style character illustration, cel shading, clean lineart, vibrant colors",
                "photo, realistic, 3d render",
                ("#4361ee", "#f72585", "#fde2e4"), "cel"),
    StylePreset("manga", "Манга ч/б", "Рисунок",
                "black and white manga illustration, screentone shading, crisp ink lines, monochrome",
                "color, colorful, photo, 3d render",
                ("#111111", "#777777", "#f5f5f5"), "ink"),
    StylePreset("comic", "Комикс", "Рисунок",
                "western comic book art, bold ink outlines, halftone dots, dramatic flat colors",
                "photo, realistic skin, 3d render, soft blur",
                ("#1d3557", "#e63946", "#f1c40f"), "halftone"),
    StylePreset("watercolor", "Акварель", "Рисунок",
                "watercolor illustration, soft color washes, visible paper texture, delicate ink lines",
                "photo, 3d render, hard digital shading",
                ("#7fb7be", "#f4a7a7", "#fbf7f0"), "watercolor"),
    StylePreset("oil", "Масло/живопись", "Рисунок",
                "classical oil painting, visible brush strokes, rich impasto texture, painterly lighting, canvas",
                "photo, 3d render, flat vector, anime",
                ("#3e2723", "#b5651d", "#e8d8b0"), "paint"),
    StylePreset("sketch", "Карандашный скетч", "Рисунок",
                "graphite pencil sketch, hand-drawn lines, cross-hatching, sketchbook paper",
                "color, photo, 3d render",
                ("#2f2f2f", "#9e9e9e", "#f4f1ea"), "sketch"),
    StylePreset("flatvector", "Плоская векторная иллюстрация", "Рисунок",
                "flat vector illustration, clean geometric shapes, solid colors, no gradients, minimal shading",
                "photo, realistic, 3d render, texture, noise",
                ("#6c63ff", "#ff6584", "#f9f9f9"), "flat"),
    # --- стилизация ---
    StylePreset("pixel", "Пиксель-арт", "Стилизация",
                "pixel art character sprite, 32-bit retro game style, crisp pixels, limited palette",
                "smooth gradients, photo, blurry, 3d render",
                ("#1a1c2c", "#5d275d", "#ffcd75"), "pixel"),
    StylePreset("cyberpunk", "Киберпанк", "Стилизация",
                "cyberpunk character, neon rim lighting in magenta and cyan, futuristic techwear, "
                "subtle cybernetic details",
                "medieval, rustic, dull colors",
                ("#0b0221", "#ff2a6d", "#05d9e8"), "neon"),
    StylePreset("fantasy", "Фэнтези-арт", "Стилизация",
                "epic fantasy character art, detailed costume, painterly digital illustration, "
                "dramatic soft lighting",
                "modern clothes, photo, flat vector",
                ("#2d1b4e", "#7b2cbf", "#e0aaff"), "paint"),
]
STYLES: dict[str, StylePreset] = {st.id: st for st in STYLE_CATALOG}
DEFAULT_STYLE = "photoreal"
CUSTOM_STYLE_MAX = 200
# общая часть «листа персонажа»: анфас, спокойное лицо с закрытым ртом, ровный фон — удобно для губ под голос
SHEET = ("single character, front view, facing the camera, looking at the viewer, neutral calm expression, "
         "mouth closed, face clearly visible and unobstructed, centered, plain light grey seamless studio background, "
         "even soft lighting, no props, no text")
# кадрирование: id → (подпись, фрагмент промпта, фрагмент негатива)
FRAMINGS: dict[str, tuple[str, str, str]] = {
    "head": ("Голова", "head and shoulders portrait, close-up, the face fills the upper half of the frame",
             "full body, tiny face, distant"),
    "waist": ("По пояс", "waist-up portrait, medium shot, arms relaxed", "full body, legs, extreme close-up"),
    "full": ("В полный рост", "character design sheet, full body, standing straight, arms relaxed at the sides, "
                              "whole figure in frame with some margin", "cropped legs, close-up, cut off feet"),
}
DEFAULT_FRAMING = "full"
MODES = ("description", "photo")    # «По описанию» | «Из фото» (сходство с человеком на фото)
NEGATIVE_GEN = NEGATIVE + (", side view, back view, profile, busy background, scenery, multiple characters, "
                           "hands covering face, open mouth")
REFERENCES = ("none", "character", "photo")
MAX_COUNT = 8
# оценки (не замеры) секунд на вариант — только для первой оценки времени, дальше по факту
PRIOR: dict[str, Any] = {"cloud": 6.0, "sd15": {"4gb": 40.0, "6gb+": 12.0}, "flux2_klein": {"4gb": 75.0, "6gb+": 20.0}}
TRANSLATE_SYSTEM = ("Translate the Russian description of a character into a short English image prompt "
                    "(max 60 words). Describe only the character's appearance, age, body, clothing and colors. "
                    "No background, no camera words. Answer with the prompt text only.")


class CharGenUnavailable(LiveUnavailable):
    """Генерация сейчас невозможна. Текст — для человека."""


class CharGenBusy(RuntimeError):
    pass


@dataclass
class GenRequest:
    description: str = ""
    style: str = DEFAULT_STYLE
    custom_style: str = ""          # «свой стиль»: свободный текст, добавляется к пресету
    mode: str = "description"       # description | photo («Из фото»: опора — фото, сходство с человеком)
    framing: str = DEFAULT_FRAMING  # head | waist | full
    count: int = 4
    seed: Optional[int] = None
    reference: str = "none"         # none | character | photo
    backend: str = "auto"           # auto | nvidia | local — как у «Живых сцен»
    engine: str = "auto"            # auto | sd15 | flux2_klein (своя видеокарта)

    def clean(self) -> "GenRequest":
        if self.mode not in MODES:
            raise ValueError("Неизвестный режим генерации")
        if self.framing not in FRAMINGS:
            raise ValueError("Неизвестное кадрирование")
        if self.mode == "photo":
            self.reference = "photo"
        elif self.reference == "photo":
            self.mode = "photo"
        if self.style not in STYLES:
            raise ValueError("Неизвестный стиль")
        if self.reference not in REFERENCES:
            raise ValueError("Неизвестная опора")
        if self.backend not in ("auto", "nvidia", "local"):
            raise ValueError("Неизвестный способ генерации")
        if self.engine not in ("auto", "sd15", "flux2_klein"):
            raise ValueError("Неизвестный движок")
        if not 1 <= int(self.count) <= MAX_COUNT:
            raise ValueError(f"Число вариантов — от 1 до {MAX_COUNT}")
        if self.seed is not None and not 0 <= int(self.seed) <= 2_147_483_647:
            raise ValueError("seed — от 0 до 2147483647")
        self.description = re.sub(r"\s+", " ", self.description or "").strip()[:600]
        self.custom_style = re.sub(r"\s+", " ", self.custom_style or "").strip()[:CUSTOM_STYLE_MAX]
        return self


@dataclass
class Plan:
    backend: str                    # nvidia | local
    engine: str = ""                # sd15 | flux2_klein | "" (облако)
    model: str = ""                 # модель облака
    notices: list[str] = field(default_factory=list)


def _sha(*parts: Any) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8"))
        h.update(b"|")
    return h.hexdigest()[:20]


def is_english(text: str) -> bool:
    return not re.search(r"[А-Яа-яЁё]", text or "")


def translate(description: str, llm: Any, cache_dir: Path) -> tuple[str, bool]:
    """(английское описание, удалось ли). Без LLM — исходный текст и False. Кэш — по тексту."""
    if not description or is_english(description):
        return description, True
    path = cache_dir / f"{_sha(description)}.json"
    try:
        return str(json.loads(path.read_text("utf-8"))["en"]), True
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if llm is None:
        return description, False
    try:
        raw = llm.chat([{"role": "system", "content": TRANSLATE_SYSTEM},
                        {"role": "user", "content": description}], temperature=0.2)
    except Exception:  # noqa: BLE001 — модель недоступна: уходит как есть
        return description, False
    en = re.sub(r"\s+", " ", str(raw or "")).strip().strip('"').strip()[:400]
    if not en or not is_english(en):
        return description, False
    cache_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"ru": description, "en": en}, ensure_ascii=False), "utf-8")
    return en, True


FACE_EN = {"oval": "oval face", "round": "round face", "square": "square jaw", "heart": "heart-shaped face",
           "long": "long face"}


def photo_tokens(features: dict) -> str:
    """Признаки фото (photo.analyze) → английские слова для описания."""
    out = []
    if features.get("face_shape") in FACE_EN:
        out.append(FACE_EN[features["face_shape"]])
    if features.get("skin"):
        out.append(f"{color_name(features['skin'], COLOR_NAMES)} skin")
    hl = features.get("hair_length")
    if hl == "none":
        out.append("bald or very short hair")
    elif hl in ("short", "medium", "long"):
        word = {"short": "short", "medium": "chin-length", "long": "long"}[hl]
        hc = features.get("hair_color")
        out.append(f"{color_name(hc, HAIR)} {word} hair" if hc else f"{word} hair")
    if features.get("glasses"):
        out.append("glasses")
    return ", ".join(out)


def subject_text(description_en: str, ch: Any = None, reference: str = "none", photo_feats: str = "") -> str:
    """Кто на картинке: описание пользователя + внешность текущего персонажа или признаки фото."""
    parts = [p for p in (description_en.strip(),) if p]
    if reference == "character" and ch is not None:
        parts.append(character_tokens(ch))
    if reference == "photo":
        parts.insert(0, "the person from the reference photo, same face and likeness")
        if photo_feats:
            parts.append(photo_feats)
    if not parts:
        parts.append(character_tokens(ch) if ch is not None else "a friendly young host")
    return ", ".join(parts)


def style_look(style: str, custom_en: str = "") -> str:
    """Фрагмент стиля: пресет + «свой стиль» (уже по-английски)."""
    look = STYLES.get(style, STYLES[DEFAULT_STYLE]).prompt
    return f"{look}, {custom_en.strip()}" if custom_en.strip() else look


def style_negative(style: str, framing: str = DEFAULT_FRAMING) -> str:
    neg = STYLES.get(style, STYLES[DEFAULT_STYLE]).negative
    fr = FRAMINGS.get(framing, FRAMINGS[DEFAULT_FRAMING])[2]
    return ", ".join(x for x in (NEGATIVE_GEN, neg, fr) if x)


def build_prompt(subject: str, style: str, custom_en: str = "", framing: str = DEFAULT_FRAMING) -> str:
    fr = FRAMINGS.get(framing, FRAMINGS[DEFAULT_FRAMING])[1]
    return f"{style_look(style, custom_en)}, {fr}, {SHEET}, {subject}"


def load_photo(data: bytes, side: int = 1024) -> Image.Image:
    """Фото для опоры: поворот по EXIF, RGB, не больше side по большей стороне. ValueError — не картинка."""
    try:
        src = Image.open(io.BytesIO(data))
        im: Image.Image = (ImageOps.exif_transpose(src) or src).convert("RGB")
    except Exception as e:  # noqa: BLE001
        raise ValueError("Не удалось открыть фото: нужен JPG, PNG или WEBP") from e
    k = side / max(im.width, im.height)
    if k < 1:
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.Resampling.LANCZOS)
    return im


def to_png(raw: bytes) -> bytes:
    buf = io.BytesIO()
    Image.open(io.BytesIO(raw)).convert("RGB").save(buf, "PNG", optimize=True)
    return buf.getvalue()


class CharGen:
    """Фоновые задачи генерации и их состояние (в памяти процесса ядра)."""

    def __init__(self, data_dir: Path, characters: Any, pipeline: Any, llm: Callable[[], Any] = lambda: None,
                 runner: Optional[Callable[[Callable[[], None]], None]] = None, analyze: Optional[Callable] = None):
        self.dir = Path(data_dir) / "character_gen"
        self.characters, self.pipeline, self.llm = characters, pipeline, llm
        self.runner = runner or (lambda fn: threading.Thread(target=fn, name="cf-chargen", daemon=True).start())
        self._analyze = analyze
        self._lock = threading.Lock()
        self._jobs: dict[str, dict] = {}
        self._cancel: dict[str, bool] = {}

    # ---------- что доступно ----------
    def availability(self) -> dict:
        av = self.pipeline.availability()
        return {"available": bool(av["available"]), "cloud_images": bool(av["cloud_images"]),
                "local_images": bool(av["local_images"]), "cloud_model": av.get("cloud_model"),
                "flux": bool(av.get("flux", {}).get("available")), "images_pack": bool(av["packs"]["images"]),
                "reasons": list(av.get("reasons") or []), "local_reason": av.get("local_reason", ""),
                "cloud_reason": av.get("cloud_reason", "")}

    def options(self) -> dict:
        return {"styles": [{"id": st.id, "name": st.name, "group": st.group, "swatch": list(st.swatch),
                            "motif": st.motif} for st in STYLE_CATALOG],
                "modes": [{"id": "description", "name": "По описанию"}, {"id": "photo", "name": "Из фото"}],
                "framings": [{"id": k, "name": v[0]} for k, v in FRAMINGS.items()], "default_framing": DEFAULT_FRAMING,
                "style_groups": STYLE_GROUPS, "default_style": DEFAULT_STYLE, "custom_style_max": CUSTOM_STYLE_MAX,
                "default_count": 4, "max_count": MAX_COUNT,
                "references": [{"id": "none", "name": "Без опоры"}, {"id": "character", "name": "Текущий персонаж"},
                               {"id": "photo", "name": "Фото"}],
                "availability": self.availability()}

    def plan(self, req: GenRequest) -> Plan:
        """Чем рисовать: те же правила, что у «Живых сцен» (live/pipeline.py: choose_backend, resolve_engine)."""
        av = self.pipeline.availability()
        engine = req.engine
        if engine == "auto":   # для одной картинки качество важнее скорости
            engine = "flux2_klein" if av.get("flux", {}).get("available") else "sd15"
        live = ProjectLive(mode="live", backend=req.backend, engine=engine)
        if req.mode == "photo" and req.backend == "auto" and av["local_images"]:
            # «Из фото»: сходство держит только своя видеокарта (фото идёт в IP-Adapter / референс klein)
            live = ProjectLive(mode="live", backend="local", engine=engine)
        try:
            backend = self.pipeline.choose_backend(live, av)
            if backend == "nvidia":
                return Plan("nvidia", "", self.pipeline.cloud_image_model() or "")
            eng, why = self.pipeline.resolve_engine(live, av)
            return Plan("local", eng, "", [why] if why else [])
        except LiveUnavailable as e:
            raise CharGenUnavailable("Генерация персонажа недоступна. " + str(e)) from None

    # ---------- задачи ----------
    def job(self, jid: str) -> Optional[dict]:
        with self._lock:
            j = self._jobs.get(jid)
            return json.loads(json.dumps(j)) if j else None

    def _set(self, jid: str, **kw: Any) -> None:
        with self._lock:
            self._jobs[jid].update(kw)

    def cancel(self, jid: str) -> Optional[dict]:
        with self._lock:
            if jid not in self._jobs:
                return None
            self._cancel[jid] = True
        return self.job(jid)

    def start(self, cid: str, req: GenRequest, photo: Optional[bytes] = None) -> dict:
        ch = self.characters.get(cid)
        if ch is None:
            raise KeyError(cid)
        req.clean()
        if req.reference == "photo" and not photo:
            raise ValueError("Загрузите фото (селфи) для режима «Из фото» или выберите другую опору")
        ref_img = load_photo(photo) if photo and req.reference == "photo" else None
        plan = self.plan(req)
        with self._lock:
            if any(j["status"] == "running" for j in self._jobs.values()):
                raise CharGenBusy("Уже идёт генерация — дождитесь её или остановите")
            jid = uuid.uuid4().hex[:12]
            seed = int(req.seed) if req.seed is not None else secrets.randbelow(2_000_000_000)
            self._jobs[jid] = {"id": jid, "character_id": cid, "status": "running", "progress": 0.0,
                               "stage": "Подготовка", "eta_s": None, "variants": [], "notices": list(plan.notices),
                               "error": None, "backend": plan.backend, "engine": plan.engine, "model": plan.model,
                               "count": req.count, "seed": seed, "started": time.time()}
            self._cancel[jid] = False
            for old in [k for k, v in self._jobs.items() if v["status"] != "running"][:-20]:
                self._jobs.pop(old, None)
                self._cancel.pop(old, None)
        self.runner(lambda: self._run(jid, ch, req, plan, seed, photo, ref_img))
        return self.job(jid) or {}

    # ---------- работа ----------
    def _run(self, jid: str, ch: Any, req: GenRequest, plan: Plan, seed: int, photo: Optional[bytes],
             ref_img: Optional[Image.Image]) -> None:
        tmp = self.dir / "jobs" / jid
        cancelled = lambda: bool(self._cancel.get(jid))  # noqa: E731
        notices: list[str] = list(plan.notices)
        try:
            self._set(jid, stage="Описание персонажа")
            llm = None
            if not is_english(req.description) or not is_english(req.custom_style):
                try:
                    llm = self.llm()
                except Exception:  # noqa: BLE001
                    llm = None
            desc_en, ok = translate(req.description, llm, self.dir / "translate")
            custom_en, ok2 = translate(req.custom_style, llm, self.dir / "translate")
            ok = ok and ok2
            if not ok:
                notices.append("Описание не переведено на английский (модель для сценариев не ответила) — "
                               "картинка может хуже совпасть с описанием.")
            feats = ""
            if req.reference == "photo" and photo:
                feats = self._photo_feats(photo, notices)
            subject = subject_text(desc_en, ch, req.reference, feats)
            prompt = build_prompt(subject, req.style, custom_en, req.framing)
            negative = style_negative(req.style, req.framing)
            meta = {"description": req.description, "style": req.style, "style_name": STYLES[req.style].name,
                    "custom_style": req.custom_style, "mode": req.mode, "framing": req.framing, "subject": subject, "look": style_look(req.style, custom_en),
                    "prompt": prompt, "reference": req.reference}
            self._set(jid, notices=list(dict.fromkeys(notices)))
            if cancelled():
                raise Cancelled()
            seeds = [seed + i for i in range(req.count)]
            t0 = time.time()

            def saved(png: bytes, s: int, backend: str, engine: str, model: str) -> None:
                row = self.characters.add_variant(ch.id, png, {**meta, "seed": s, "backend": backend,
                                                               "engine": engine, "model": model})
                with self._lock:
                    j = self._jobs[jid]
                    j["variants"].append(row)
                    n = len(j["variants"])
                    per = (time.time() - t0) / max(1, n)
                    j["progress"] = round(min(0.99, n / req.count), 3)
                    j["eta_s"] = round(per * (req.count - n))

            todo = list(seeds)
            if plan.backend == "nvidia":
                if req.mode == "photo":
                    notices.append("Облако NVIDIA рисует только по тексту, поэтому сходство с фото приблизительное: "
                                   "учтены форма лица, тон кожи, волосы и очки. Для настоящего сходства нужна своя "
                                   "видеокарта NVIDIA (фото идёт в IP-Adapter / FLUX.2 klein).")
                elif req.reference != "none":
                    notices.append("Облако NVIDIA рисует только по тексту: опора учтена словами описания "
                                   "(внешность персонажа).")
                todo = self._cloud(jid, plan, prompt, todo, saved, notices, cancelled)
                if todo and req.backend == "auto":
                    av = self.pipeline.availability()
                    if av["local_images"]:
                        notices.append("Облако NVIDIA не ответило — недостающие варианты рисует своя видеокарта.")
                        live = ProjectLive(mode="live", backend="local",
                                           engine="flux2_klein" if av.get("flux", {}).get("available") else "sd15")
                        eng, why = self.pipeline.resolve_engine(live, av)
                        if why:
                            notices.append(why)
                        plan = Plan("local", eng)
                        self._set(jid, backend="nvidia+local", engine=eng)
            if todo and plan.backend == "local":
                ref = self._reference(ch, req, ref_img)
                todo = self._local(jid, plan, prompt, todo, ref, tmp, saved, notices, cancelled, negative)
            done = self.job(jid) or {}
            got = len(done.get("variants") or [])
            if not got:
                raise CharGenUnavailable("Ни один вариант не получился. " + (notices[-1] if notices else ""))
            if todo:
                notices.append(f"Получилось вариантов: {got} из {req.count}.")
            self._set(jid, status="done", progress=1.0, eta_s=0, stage=None, notices=list(dict.fromkeys(notices)))
        except Cancelled:
            self._set(jid, status="cancelled", stage=None, eta_s=None, notices=list(dict.fromkeys(notices)))
        except LiveUnavailable as e:
            self._set(jid, status="error", error=str(e), stage=None, eta_s=None,
                      notices=list(dict.fromkeys(notices)))
        except Exception as e:  # noqa: BLE001 — показываем пользователю любую причину
            why = STALE_LIBS_MESSAGE if broken_libs(e) else (e or type(e).__name__)
            self._set(jid, status="error", error=f"Генерация не удалась: {why}", stage=None,
                      eta_s=None, notices=list(dict.fromkeys(notices)))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)   # фото-опора и промежуточные кадры не хранятся

    def _photo_feats(self, photo: bytes, notices: list[str]) -> str:
        try:
            if self._analyze is None:
                from .photo import analyze
                self._analyze = analyze
            res = self._analyze(photo)
        except Exception:  # noqa: BLE001 — нет OpenCV или битое фото: опора только картинкой
            notices.append("Не удалось разобрать фото — признаки лица в описание не добавлены.")
            return ""
        if not res.get("detected"):
            notices.append("На фото не найдено лицо — признаки лица в описание не добавлены.")
            return ""
        return photo_tokens(res.get("features") or {})

    def _reference(self, ch: Any, req: GenRequest, ref_img: Optional[Image.Image]) -> Optional[Image.Image]:
        if req.reference == "photo":
            return ref_img
        if req.reference == "character":
            from .api import reference_png   # та же картинка, что GET /api/characters/{id}/reference.png
            return Image.open(io.BytesIO(reference_png(ch, 768))).convert("RGB")
        return None

    def _cloud(self, jid: str, plan: Plan, prompt: str, seeds: list[int], saved: Callable, notices: list[str],
               cancelled: Callable[[], bool]) -> list[int]:
        """Рисует варианты в облаке. Возвращает seed'ы, которые не получились из-за облака (не фильтра)."""
        from ..cloud import CloudError, ContentFiltered, nvidia_image, soften_prompt
        key = self.pipeline.keys("nvidia")
        self._set(jid, stage=f"Рисую варианты в облаке NVIDIA ({plan.model})",
                  eta_s=round(PRIOR["cloud"] * len(seeds)))
        failed: list[int] = []
        for s in seeds:
            if cancelled():
                raise Cancelled()
            try:
                try:
                    raw = nvidia_image(self.pipeline.http, key, plan.model, prompt, s)
                except ContentFiltered:
                    raw = nvidia_image(self.pipeline.http, key, plan.model, soften_prompt(prompt), s + 1)
            except ContentFiltered:
                notices.append("Фильтр NVIDIA дважды отклонил описание — перефразируйте его и повторите.")
                continue
            except CloudError as e:
                notices.append(str(e))
                failed.append(s)
                continue
            saved(to_png(raw), s, "nvidia", "", plan.model)
        return failed

    def _local(self, jid: str, plan: Plan, prompt: str, seeds: list[int], ref: Optional[Image.Image], tmp: Path,
               saved: Callable, notices: list[str], cancelled: Callable[[], bool],
               negative: str = NEGATIVE_GEN) -> list[int]:
        prof = self.pipeline.gpu.get()
        names = {"sd15": "«Быстро» (SD 1.5)", "flux2_klein": "«Высокое качество» (FLUX.2 klein)"}
        engine = plan.engine or "sd15"
        tmp.mkdir(parents=True, exist_ok=True)
        ref_sha = _sha(hashlib.sha1(ref.tobytes()).hexdigest(), ref.size) if ref is not None else ""

        def run(eng: str, todo: list[int]) -> None:
            per = PRIOR[eng].get(prof.id, PRIOR[eng]["4gb"])
            self._set(jid, stage=f"Рисую варианты на видеокарте: {names[eng]}", eta_s=round(per * len(todo)),
                      engine=eng)
            jobs = [StillJob(i, prompt, negative if eng == "sd15" else "", s, tmp / f"{eng}-{s}.png")
                    for i, s in enumerate(todo)]

            def done(j: StillJob) -> None:
                saved(j.out.read_bytes(), j.seed, "local", eng, "")

            if eng == "flux2_klein":
                fx = self.pipeline.flux_factory(prof, cancelled)
                ref_path = fx.character_embeds(ref, tmp / f"ref-{ref_sha}.png") if ref is not None else None
                fx.generate(jobs, ref_path, on_done=done)
            else:
                sd = self.pipeline.sd_factory(prof, cancelled)
                emb = sd.character_embeds(ref, tmp / f"emb-{ref_sha}.pt") if ref is not None else None
                sd.generate(jobs, emb, on_done=done)

        left = list(seeds)

        def remaining() -> list[int]:
            have = {v.get("seed") for v in (self.job(jid) or {}).get("variants", [])}
            return [s for s in left if s not in have]

        try:
            run(engine, left)
        except LiveUnavailable as e:
            av = self.pipeline.availability()
            if engine != "flux2_klein" or not av["packs"]["images"]:
                raise CharGenUnavailable(str(e)) from None
            notices.append(f"«Высокое качество»: {e} Недостающие варианты нарисованы в режиме «Быстро» (SD 1.5).")
            run("sd15", remaining())
        return remaining()
