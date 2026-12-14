"""Описания кадров для «Живых сцен»: английские промпты для SD/FLUX из русского сценария.

Промпты просит LLM (одна просьба на ролик), ответ кэшируется по тексту сцен — смена голоса
или музыки их не меняет. Если LLM недоступна — простой шаблон без перевода текста.
Внешность персонажа добавляется одинаковыми токенами во все сцены (плюс общий seed).
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Optional

from ..script import Script

# Готовые подсказки стиля; «character» — без своей подсказки: стиль берётся из персонажа.
LOOK_PROMPTS: dict[str, str] = {
    "cinematic": "cinematic film still, realistic, natural skin, soft key light, shallow depth of field, 35mm",
    "anime": "anime style, cel shading, clean lineart, vibrant colors, detailed background",
    "cartoon3d": "3d cartoon render, pixar-like, soft global illumination, rounded shapes, vivid colors",
}
LOOKS: dict[str, Optional[str]] = {"character": None, **LOOK_PROMPTS}
CHAR_STYLE_LOOK: dict[str, str] = {
    "anime": LOOK_PROMPTS["anime"],
    "flat": "flat vector illustration, clean shapes, soft shading, sitcom background",
    "sketch": "pencil sketch illustration, hand-drawn lines, light watercolor wash",
    "comic": "comic book art, bold ink outlines, halftone shading, vivid colors",
}
NEGATIVE = ("lowres, blurry, deformed face, extra fingers, bad hands, text, watermark, logo, "
            "multiple heads, cropped face, out of frame, ugly, nsfw")
SITCOM = "sitcom scene, vertical 9:16 composition, the main character in the center, medium close-up, " \
         "facing the camera, mouth visible, expressive face"

COLOR_NAMES = [((246, 215, 195), "fair"), ((239, 195, 164), "light"), ((224, 169, 134), "light-medium"),
               ((201, 138, 100), "medium"), ((168, 108, 74), "tan"), ((125, 76, 51), "brown"), ((90, 53, 36), "dark brown")]
HAIR = [((31, 26, 28), "black"), ((59, 42, 34), "dark brown"), ((107, 70, 48), "brown"), ((168, 116, 74), "light brown"),
        ((217, 179, 122), "blonde"), ((184, 67, 47), "red"), ((154, 160, 168), "grey"), ((93, 107, 217), "blue")]
BASIC = [((0, 0, 0), "black"), ((255, 255, 255), "white"), ((200, 40, 40), "red"), ((40, 120, 220), "blue"),
         ((40, 160, 70), "green"), ((240, 200, 40), "yellow"), ((150, 80, 200), "purple"), ((240, 140, 40), "orange"),
         ((128, 128, 128), "grey"), ((120, 80, 50), "brown"), ((240, 150, 190), "pink"), ((30, 40, 80), "navy")]


def _rgb(hexs: str) -> tuple[int, int, int]:
    h = (hexs or "#808080").lstrip("#")
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return 128, 128, 128


def color_name(hexs: str, table=BASIC) -> str:
    r, g, b = _rgb(hexs)
    return min(table, key=lambda t: (t[0][0] - r) ** 2 + (t[0][1] - g) ** 2 + (t[0][2] - b) ** 2)[1]


def _as_dict(v: Any) -> dict:
    return v if isinstance(v, dict) else {}


def _attr(obj, *names, default=None):
    for n in names:
        if obj is None:
            return default
        obj = obj.get(n) if isinstance(obj, dict) else getattr(obj, n, None)
    return obj if obj is not None else default


def character_tokens(ch) -> str:
    """Стабильное описание внешности по модели персонажа (одно и то же во всех сценах)."""
    if ch is None:
        return "a friendly young host"
    d = ch.model_dump() if hasattr(ch, "model_dump") else dict(ch)
    if d.get("kind") and d.get("kind") != "human":
        return creature_tokens(d)
    parts = []
    lay = lambda k: _as_dict(d.get(k))  # noqa: E731
    skin, hair_v, hair_c = lay("head").get("color"), lay("hair").get("variant"), lay("hair").get("color")
    clothes, top = lay("clothes").get("variant"), lay("clothes").get("color")
    acc = accs if isinstance(accs := d.get("accessories"), list) else []
    parts.append("one person")
    if skin:
        parts.append(f"{color_name(skin, COLOR_NAMES)} skin")
    if hair_v and hair_v != "none":
        hv = {"buzz": "buzz cut", "bob": "bob haircut", "ponytail": "ponytail", "pixie": "pixie cut",
              "undercut": "undercut hairstyle", "sidepart": "side-parted hair", "spiky": "spiky hair",
              "mohawk": "mohawk", "wavy": "long wavy hair", "afro": "afro hair", "pigtails": "two pigtails",
              "braids": "two braids", "bun": "hair bun", "twinbuns": "two hair buns"}.get(str(hair_v), f"{hair_v} hair")
        parts.append(f"{color_name(hair_c, HAIR)} {hv}" if hair_c else hv)
    elif hair_v == "none":
        parts.append("bald")
    if clothes:
        cw = {"tshirt": "t-shirt", "tank": "tank top", "crop": "crop top", "polo": "polo shirt",
              "longsleeve": "long-sleeve shirt", "turtleneck": "turtleneck", "formal": "shirt and tie",
              "jersey": "sports jersey", "sundress": "sundress"}.get(str(clothes), str(clothes))
        parts.append(f"{color_name(top)} {cw}" if top else cw)
    names = {"glasses_round": "round glasses", "glasses_square": "rectangular glasses", "earrings": "earrings",
             "beanie": "beanie", "cap": "baseball cap", "headphones": "headphones"}
    for a in acc:
        aid = a.get("id") if isinstance(a, dict) else a
        if aid in names:
            parts.append(names[aid])
    # части v2 без слоя v1: борода, новые очки и головные уборы
    pv = _as_dict(d.get("parts"))

    def on(pid: str) -> str:
        pt = pv.get(pid) or {}
        return str(pt.get("shape") or "") if pt.get("on") else ""
    beard = {"stubble": "stubble", "mustache": "mustache", "handlebar": "handlebar mustache", "goatee": "goatee",
             "short": "short beard", "full": "full beard", "chinstrap": "chinstrap beard"}
    glasses = {"nerd": "thick-rimmed glasses", "aviator": "aviator sunglasses", "cateye": "cat-eye glasses",
               "sun": "sunglasses", "rimless": "rimless glasses", "heart": "heart-shaped glasses", "monocle": "monocle"}
    hats = {"capback": "backwards cap", "fedora": "fedora hat", "bucket": "bucket hat", "beret": "beret",
            "cowboy": "cowboy hat", "tophat": "top hat", "wizard": "wizard hat", "headband": "headband",
            "bandana": "head bandana", "flower": "flower in hair", "crown": "crown", "bow": "hair bow"}
    for pid, words in (("beard", beard), ("glasses", glasses), ("hat", hats)):
        w = words.get(on(pid))
        if w:
            parts.append(w)
    return ", ".join(parts)


SPECIES_EN = {"cat": "cat", "fox": "fox", "dog": "dog", "rabbit": "rabbit", "panda": "panda", "bear": "bear cub",
              "robot": "robot", "blob": "blob creature", "cup": "coffee cup", "book": "book", "phone": "smartphone",
              "dragon": "baby dragon", "spirit": "ghost spirit", "monster": "little monster"}
BODY_PART = {"cat": "head", "fox": "head", "dog": "head", "rabbit": "head", "panda": "head", "bear": "head",
             "dragon": "head", "robot": "chassis", "blob": "blob", "monster": "blob", "cup": "vessel", "book": "book",
             "phone": "phone", "spirit": "ghost"}


def creature_tokens(d: dict) -> str:
    """Описание не-человека: вид, основной цвет, заметные части (одинаково во всех сценах)."""
    sp = str(d.get("species") or "")
    parts = _as_dict(d.get("parts"))
    on = lambda pid: bool((parts.get(pid) or {}).get("on")) and (parts.get(pid) or {}).get("shape") != "none"  # noqa: E731
    main = (parts.get(BODY_PART.get(sp, "")) or {}).get("color")
    noun = SPECIES_EN.get(sp, "cartoon creature")
    who = [f"one anthropomorphic cartoon {noun}"]
    if main:
        who[0] = f"one anthropomorphic cartoon {color_name(main)} {noun}"
    if d.get("kind") == "object":
        who.append("with a cute face, small arms and legs")
    extras = {"wings": "wings", "horns": "horns", "antenna": "antenna", "steam": "steam rising", "lid": "a lid",
              "crest": "spiky crest", "glow": "glowing aura", "whiskers": "whiskers"}
    for pid, word in extras.items():
        if pid in parts and on(pid):
            pc = (parts.get(pid) or {}).get("color")
            who.append(f"{color_name(pc)} {word}" if pc and pid in ("wings", "horns") else word)
    tail = parts.get("tail") or {}
    if tail.get("on") and tail.get("shape") in ("fluffy", "three"):
        who.append("fluffy tail" if tail.get("shape") == "fluffy" else "three tails")
    acc = {"scarf": "scarf", "backpack": "backpack", "shirt": "shirt", "glasses": "glasses",
           "headphones": "headphones", "hat": "hat"}
    for pid, word in acc.items():
        if on(pid):
            pc = (parts.get(pid) or {}).get("color")
            who.append(f"{color_name(pc)} {word}" if pc else word)
    return ", ".join(who)


def look_tokens(look: str, ch=None) -> str:
    if look != "character":
        return LOOK_PROMPTS.get(look) or LOOK_PROMPTS["cinematic"]
    style = _attr(ch.model_dump() if hasattr(ch, "model_dump") else ch, "style") if ch is not None else None
    return CHAR_STYLE_LOOK.get(str(style), LOOK_PROMPTS["cartoon3d"])


SYSTEM = """You write short English image prompts for a vertical AI sitcom video.
For EACH scene, describe only what the camera sees: place, light, action, emotion, props.
The same main character appears in every scene (do not describe their looks, they are added separately).
If a scene has "[кадр: …]" (the author's storyboard), translate and follow it exactly: that place, action and props.
No text, letters or logos in the image. Max 40 words per scene. Answer ONLY with JSON:
{"prompts": ["...", "..."]} — exactly one prompt per scene, same order."""


def scene_hash(script: Script) -> str:
    # описание кадра из раскадровки входит в ключ, только если оно есть: кэш старых роликов остаётся годным
    raw = json.dumps([[s.text, s.subtext, s.voiceover, s.items] + ([s.visual] if s.visual else [])
                      for s in script.scenes], ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def fallback_prompt(i: int, n: int) -> str:
    places = ["a cozy living room with a sofa and warm lamps", "a bright modern kitchen", "a small home office with plants",
              "a sunny city street cafe", "a park bench in autumn", "a studio with soft colored lights"]
    mood = "smiling and greeting the viewer" if i == 0 else ("waving goodbye" if i == n - 1 else "explaining with a gesture")
    return f"{places[i % len(places)]}, the character {mood}"


def scene_prompts(script: Script, llm, cache_dir: Path) -> tuple[list[str], bool]:
    """(промпты по сценам, получены ли от LLM). Кэш — по тексту сцен."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"prompts_{scene_hash(script)}.json"
    n = len(script.scenes)
    if path.is_file():
        try:
            data = json.loads(path.read_text("utf-8"))
            if isinstance(data, list) and len(data) == n:
                return [str(x) for x in data], True
        except Exception:  # noqa: BLE001
            pass
    lines = [f"{i + 1}. {s.text}" + (f" — {s.voiceover}" if s.voiceover and not s.mute else "")
             + (f" [кадр: {s.visual}]" if s.visual else "") for i, s in enumerate(script.scenes)]
    try:
        raw = llm.chat([{"role": "system", "content": SYSTEM},
                        {"role": "user", "content": f"Title: {script.title}\nScenes (Russian):\n" + "\n".join(lines)}],
                       temperature=0.4)
        m = re.search(r"\{.*\}", raw, re.S)
        data = json.loads(m.group(0))["prompts"] if m else None
        if isinstance(data, list) and len(data) >= n:
            out = [re.sub(r"\s+", " ", str(x)).strip()[:300] or fallback_prompt(i, n) for i, x in enumerate(data[:n])]
            path.write_text(json.dumps(out, ensure_ascii=False), "utf-8")
            return out, True
    except Exception:  # noqa: BLE001 — нет LLM: шаблон
        pass
    return [story_fallback(s.visual) if s.visual else fallback_prompt(i, n)
            for i, s in enumerate(script.scenes)], False


# Без модели описание кадра из раскадровки остаётся русским; самые частые слова съёмки переводятся,
# чтобы англоязычные модели картинок (FLUX.1 schnell в облаке) поняли хотя бы план и свет.
STORY_WORDS = {"тёмная комната": "dark room", "темная комната": "dark room", "свет монитора": "monitor light",
               "крупно": "close-up", "крупный план": "close-up", "портрет": "portrait", "терминал": "terminal screen",
               "ошибка": "error message", "кофе": "coffee", "чашк": "cups", "часы": "clock", "код": "code",
               "ночь": "night", "смеётся": "laughing", "смеется": "laughing", "спокойный свет": "soft calm light",
               "таймлапс": "time-lapse", "зум": "zoom", "кухня": "kitchen", "офис": "office", "улица": "street"}


def story_fallback(visual: str) -> str:
    low = visual.lower()
    hints = [en for ru, en in STORY_WORDS.items() if ru in low]
    return ", ".join(dict.fromkeys(hints + [re.sub(r"\s+", " ", visual).strip()[:200]]))


def full_prompt(scene_prompt: str, look: str, ch=None, speaking: bool = True, portrait: Optional[dict] = None) -> str:
    """portrait — данные выбранного «портрета» (вкладка «Генерация»): его описание заменяет описание
    плоского персонажа, а при стиле «как у персонажа» — и стиль кадров."""
    who = character_tokens(ch)
    look_s = look_tokens(look, ch)
    if portrait:
        who = str(portrait.get("subject") or who)
        if look == "character" and portrait.get("look"):
            look_s = str(portrait["look"])
    frame = SITCOM if speaking else "sitcom scene, vertical 9:16 composition"
    return f"{look_s}, {frame}, {who}, {scene_prompt}"


def stable_seed(base: Optional[int], project_id: str) -> int:
    if base is not None:
        return int(base)
    return int(hashlib.sha1(project_id.encode()).hexdigest()[:8], 16) % 2_147_483_647
