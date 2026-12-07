"""HTTP-маршруты редактора персонажей v2: «Случайно», миниатюры форм, PNG-референс, «Генерация».

«Генерация» (character/generate.py):
GET    /api/character/gen/options                — стили, опоры, что сейчас доступно (облако / видеокарта)
POST   /api/characters/{id}/generate             — запустить (multipart: mode, description, style, custom_style,
                                                    framing, count, seed, reference, backend, engine, photo)
GET    /api/character/gen/jobs/{job}             — состояние задачи: прогресс, этап, готовые варианты
POST   /api/character/gen/jobs/{job}/cancel      — остановить (готовые варианты остаются)
GET    /api/characters/{id}/portraits            — варианты и выбранный «портрет»
GET    /api/characters/{id}/portraits/{v}.png    — картинка варианта
PUT    /api/characters/{id}/portrait             — {"variant_id": "…" | null} — выбрать / снять «портрет»
DELETE /api/characters/{id}/portraits/{v}        — удалить вариант
"""
from __future__ import annotations

import io
from functools import lru_cache
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image
from pydantic import BaseModel, Field

from . import kinds as K
from .assemble import WIDE_CROP, character_image, character_svg, part_layer, shapes_for
from .geom import layer_boxes, to_svg
from .model import CANVAS_H, CANVAS_W, LEGACY_KEYS
from .model import Character, default_character, pose_preset
from .randomize import random_character


class RandomIn(BaseModel):
    kind: str = "human"
    species: Optional[str] = None
    style: Optional[str] = None
    seed: Optional[int] = Field(None, ge=0, le=2_147_483_647)
    name: Optional[str] = None
    keep: Optional[Character] = None  # перемешать только цвета/формы, оставив имя, стиль и id


class PresetsIn(BaseModel):
    character: Character
    part: str
    size: int = Field(96, ge=32, le=256)


class PortraitIn(BaseModel):
    variant_id: Optional[str] = Field(None, max_length=40)


class ViewIn(BaseModel):
    character: Character
    pose: Optional[str] = None
    emotion: Optional[str] = None


def _crop_svg(svg: str, box: list[float], pad: float = 0.18) -> str:
    x, y, w, h = box
    s = max(w, h) * (1 + pad * 2)
    cx, cy = x + w / 2, y + h / 2
    vb = f'viewBox="{cx - s / 2:.1f} {cy - s / 2:.1f} {s:.1f} {s:.1f}"'
    head, rest = svg.split(">", 1)
    import re
    head = re.sub(r'viewBox="[^"]*"', vb, head)
    head = re.sub(r'\swidth="[^"]*"', ' width="100%"', head)
    head = re.sub(r'\sheight="[^"]*"', ' height="100%"', head)
    return head + ">" + rest


def v2_copy(ch: Character, parts: dict) -> Character:
    """Копия с другими частями; слои v1 пересобираются из частей (их читает рисунок человека)."""
    d = ch.model_dump(exclude=set(LEGACY_KEYS))
    d["parts"] = {k: v.model_dump() for k, v in parts.items()}
    return Character.model_validate(d)


def preset_thumbs(ch: Character, pid: str) -> dict[str, str]:
    """Миниатюры всех форм части: персонаж с этой формой, кадр — по рамке части."""
    if pid not in K.PARTS or pid not in ch.parts:
        raise KeyError(pid)
    out: dict[str, str] = {}
    shapes = K.PARTS[pid]["shapes"]
    for shape in shapes:
        parts = {k: v.model_copy(deep=True) for k, v in ch.parts.items()}
        parts[pid].shape = shape
        parts[pid].on = True
        c2 = v2_copy(ch, parts)
        lay = part_layer(c2, pid)
        only = [s for s in shapes_for(c2) if s.layer == lay]
        if not only:  # форма «нет»: пустая миниатюра
            out[shape] = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10" width="100%" height="100%"/>'
            continue
        box = layer_boxes(only)[lay]
        out[shape] = _crop_svg(to_svg(only, CANVAS_W, CANVAS_H), box, pad=0.08)
    return out


def reference_png(ch: Character, height: int = 768, background: str = "#ffffff") -> bytes:
    """Референс персонажа для «Живых сцен» (IP-Adapter): анфас, спокойная поза, светлый фон."""
    c = ch.model_copy(update={"pose": "stand", "emotion": "neutral"})
    img = character_image(c, pose_preset("stand"), height=height, crop=WIDE_CROP)
    bb = img.getchannel("A").getbbox()
    if bb:
        img = img.crop(bb)
    side = int(max(img.width, img.height) * 1.12)
    bg = Image.new("RGBA", (side, side), background)
    bg.alpha_composite(img, ((side - img.width) // 2, (side - img.height) // 2))
    buf = io.BytesIO()
    bg.convert("RGB").save(buf, "PNG", optimize=True)
    return buf.getvalue()


@lru_cache(maxsize=64)
def _species_thumb(species: str, style: str) -> str:
    sp = K.SPECIES[species]
    ch = default_character(sp["kind"], species, style=style)
    return character_svg(ch, wide=True)["svg"]


def character_router(characters, gen=None) -> APIRouter:
    r = APIRouter()

    @r.get("/api/character/v2")
    def catalog_v2():
        return K.catalog_v2()

    @r.post("/api/character/random")
    def random_one(body: RandomIn):
        if body.kind not in K.KIND_IDS:
            raise HTTPException(422, "Неизвестный тип персонажа")
        ch = random_character(body.kind, body.species, body.seed, body.style, body.name)
        if body.keep is not None:
            ch = ch.model_copy(update={"id": body.keep.id, "name": body.keep.name, "style": body.keep.style,
                                       "created": body.keep.created, "updated": body.keep.updated,
                                       "emotion": body.keep.emotion, "pose": body.keep.pose,
                                       "blink": body.keep.blink, "lipsync": body.keep.lipsync})
        return ch.model_dump()

    @r.post("/api/character/default")
    def default_one(kind: str = "human", species: Optional[str] = None, style: str = "flat"):
        if kind not in K.KIND_IDS:
            raise HTTPException(422, "Неизвестный тип персонажа")
        if species and (species not in K.SPECIES or K.SPECIES[species]["kind"] != kind):
            raise HTTPException(422, "Неизвестный вид")
        st = style if style in ("anime", "flat", "sketch", "comic") else "flat"
        return default_character(kind, species, style=st).model_dump()

    @r.post("/api/character/presets")
    def presets(body: PresetsIn):
        try:
            return {"part": body.part, "thumbs": preset_thumbs(body.character, body.part)}
        except KeyError:
            raise HTTPException(404, "У этого персонажа нет такой части") from None

    @r.get("/api/character/species-thumb/{species}")
    def species_thumb(species: str, style: str = "flat"):
        if species not in K.SPECIES:
            raise HTTPException(404, "Неизвестный вид")
        return {"svg": _species_thumb(species, style if style in ("anime", "flat", "sketch", "comic") else "flat")}

    @r.post("/api/character/view")
    def view(body: ViewIn):
        """SVG персонажа в позе/эмоции из лент редактора (без сохранения)."""
        ch = body.character
        upd = {}
        if body.pose in K.POSE_IDS:
            upd["pose"] = body.pose
        if body.emotion in K.EMOTION_IDS:
            upd["emotion"] = body.emotion
        ch = ch.model_copy(update=upd)
        pose = pose_preset(ch.pose)
        return character_svg(ch, pose, wide=True)

    @r.post("/api/character/reference.png")
    def reference_unsaved(body: ViewIn):
        return Response(reference_png(body.character), media_type="image/png")

    @r.get("/api/characters/{cid}/reference.png")
    def reference(cid: str, height: int = 768):
        ch = characters.get(cid)
        if not ch:
            raise HTTPException(404, "Персонаж не найден")
        return Response(reference_png(ch, max(256, min(1536, height))), media_type="image/png",
                        headers={"Content-Disposition": f'attachment; filename="{cid}-reference.png"'})

    # ---------- «Генерация» ----------
    from .generate import CharGenBusy, CharGenUnavailable, GenRequest

    def need_gen():
        if gen is None:
            raise HTTPException(503, "Генерация персонажа не подключена в этом ядре")
        return gen

    def need_char(cid: str):
        ch = characters.get(cid)
        if not ch:
            raise HTTPException(404, "Персонаж не найден")
        return ch

    def with_urls(cid: str, info: dict) -> dict:
        for v in info["variants"]:
            v["url"] = f"/api/characters/{cid}/portraits/{v['id']}.png"
        return {**info, "character_id": cid}

    @r.get("/api/character/gen/options")
    def gen_options():
        return need_gen().options()

    @r.post("/api/characters/{cid}/generate")
    async def gen_start(cid: str, description: str = Form(""), style: str = Form("photoreal"),
                        custom_style: str = Form(""), mode: str = Form("description"),
                        framing: str = Form("full"), count: int = Form(4),
                        seed: Optional[int] = Form(None), reference: str = Form("none"),
                        backend: str = Form("auto"), engine: str = Form("auto"),
                        photo: Optional[UploadFile] = File(None)):
        g = need_gen()
        need_char(cid)
        data = None
        if photo is not None and (reference == "photo" or mode == "photo"):
            from ..uploads import read_upload
            data = await read_upload(photo, 15_000_000, "Фото")
        req = GenRequest(description=description, style=style, custom_style=custom_style, mode=mode,
                         framing=framing, count=count, seed=seed, reference=reference,
                         backend=backend, engine=engine)
        try:
            return g.start(cid, req, data)
        except KeyError:
            raise HTTPException(404, "Персонаж не найден") from None
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        except CharGenUnavailable as e:
            raise HTTPException(409, str(e)) from None
        except CharGenBusy as e:
            raise HTTPException(409, str(e)) from None
        finally:
            del data

    @r.get("/api/character/gen/jobs/{jid}")
    def gen_job(jid: str):
        j = need_gen().job(jid)
        if not j:
            raise HTTPException(404, "Задача генерации не найдена")
        with_urls(j["character_id"], {"variants": j["variants"]})
        return j

    @r.post("/api/character/gen/jobs/{jid}/cancel")
    def gen_cancel(jid: str):
        j = need_gen().cancel(jid)
        if not j:
            raise HTTPException(404, "Задача генерации не найдена")
        return j

    @r.get("/api/characters/{cid}/portraits")
    def portraits(cid: str):
        need_char(cid)
        return with_urls(cid, characters.portraits(cid))

    @r.get("/api/characters/{cid}/portraits/{vid}.png")
    def portrait_png(cid: str, vid: str):
        p = characters.variant_path(cid, vid)
        if not p:
            raise HTTPException(404, "Вариант не найден")
        return FileResponse(p, media_type="image/png")

    @r.put("/api/characters/{cid}/portrait")
    def portrait_select(cid: str, body: PortraitIn):
        need_char(cid)
        try:
            return with_urls(cid, characters.select_portrait(cid, body.variant_id))
        except KeyError:
            raise HTTPException(404, "Вариант не найден") from None

    @r.delete("/api/characters/{cid}/portraits/{vid}")
    def portrait_delete(cid: str, vid: str):
        need_char(cid)
        if not characters.delete_variant(cid, vid):
            raise HTTPException(404, "Вариант не найден")
        return with_urls(cid, characters.portraits(cid))

    return r
