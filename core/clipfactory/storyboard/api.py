"""HTTP API раскадровки и скилов.

POST /api/storyboard/parse           — {"text", "llm": true} → разбор, предупреждения, оценка голоса по строкам
POST /api/storyboard/check           — {"storyboard"} → предупреждения и оценка после правок в таблице
POST /api/storyboard/create          — {"storyboard", "character_id", "voice", "live", "engine", "skill_id",
                                        "render"} → новая серия из одного ролика со сценарием по раскадровке
GET  /api/skills                     — встроенные и свои скилы
POST /api/skills                     — создать свой скил
PUT  /api/skills/{id}                — изменить свой скил
DELETE /api/skills/{id}              — удалить свой скил
POST /api/skills/{id}/duplicate      — копия (так правят встроенный)
POST /api/skills/{id}/generate       — {"topic", "character", "length_s"} → раскадровка от модели (текст + разбор)
POST /api/skills/from-storyboard     — {"name", "description", "storyboard"} → «Сохранить как скил»
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..config import ProjectLive
from ..edit import ProjectEdit
from ..llm import LLMError
from ..script import human_error
from ..store import OWNER
from .. import templates_lib
from .build import match_character, meta_of, timing_report, to_script
from .model import Storyboard
from .parse import ParseResult, StoryboardParseError, check, parse_storyboard, to_text
from .skills import Skill, SkillStore, dump, generate_storyboard, skill_from_storyboard

log = logging.getLogger("clipfactory.storyboard")


class ParseIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=20_000)
    llm: bool = True                      # запасной путь через модель, если правила не справились
    voice_speed: Optional[float] = Field(None, ge=0.5, le=2)


class CheckIn(BaseModel):
    storyboard: Storyboard
    voice_speed: Optional[float] = Field(None, ge=0.5, le=2)


class CreateIn(BaseModel):
    storyboard: Storyboard
    character_id: Optional[str] = None
    voice: Optional[str] = None           # None — по умолчанию; "none" — без голоса
    live: bool = True                     # «Живые сцены»: кадры по «Визуалу» с персонажем
    engine: Literal["sd15", "flux2_klein"] = "flux2_klein"
    skill_id: Optional[str] = None
    render: bool = False


class GenerateIn(BaseModel):
    topic: str = Field(..., min_length=2, max_length=500)
    character: str = Field("", max_length=60)
    length_s: Optional[int] = Field(None, ge=8, le=90)
    voice_speed: Optional[float] = Field(None, ge=0.5, le=2)


class FromStoryboardIn(BaseModel):
    name: str = Field("", max_length=80)
    description: str = Field("", max_length=400)
    storyboard: Storyboard


def make_router(*, store, settings, llm: Callable, characters, data: Path, voices,
                valid_use: Callable[[dict], dict], enqueue: Callable[[str], dict]) -> APIRouter:
    r = APIRouter()

    def skills() -> SkillStore:
        return SkillStore(data, OWNER.get())

    def report(res: ParseResult, speed: Optional[float]) -> dict:
        sb = res.storyboard
        match = match_character(sb.character, characters.list()) if sb.character else None
        return {"storyboard": sb.model_dump(), "method": res.method, "warnings": res.warnings,
                "timing": timing_report(sb, speed), "text": to_text(sb), "total_s": sb.total_s,
                "character_match": {"id": match["id"], "name": match.get("name") or ""} if match else None}

    def safe_llm():
        try:
            return llm()
        except Exception:  # noqa: BLE001 — без модели работают только правила
            return None

    # ---------- раскадровка ----------
    @r.post("/api/storyboard/parse")
    def sb_parse(body: ParseIn):
        try:
            res = parse_storyboard(body.text, safe_llm() if body.llm else None)
        except StoryboardParseError as e:
            raise HTTPException(422, str(e)) from None
        except LLMError as e:
            raise HTTPException(502, human_error(e)) from None
        return report(res, body.voice_speed)

    @r.post("/api/storyboard/check")
    def sb_check(body: CheckIn):
        return report(ParseResult(body.storyboard, "edit", check(body.storyboard)), body.voice_speed)

    @r.post("/api/storyboard/create")
    def sb_create(body: CreateIn):
        sb = body.storyboard
        script = to_script(sb)
        voice = None if body.voice in (None, "", "default") else body.voice
        if voice and voice not in ("none", "custom") and not voices.get(voice):
            raise HTTPException(404, "Нет такого голоса")
        use = valid_use({"character_id": body.character_id}) if body.character_id else None
        skill = skills().get(body.skill_id) if body.skill_id else None
        if body.skill_id and skill is None:
            raise HTTPException(404, "Скил не найден")
        length = max(8, min(90, round(sb.total_s)))
        sr = store.create_series(sb.title[:500], 1, length, voice)
        p = store.create_project(title=sb.title[:120], theme=sb.title[:500], series_id=sr["id"],
                                 script=script.model_dump(), audio={"voice_id": voice} if voice else None,
                                 character=use, length_s=length)
        fields: dict = {"meta": meta_of(sb, skill.id if skill else None)}
        if body.live:
            fields["live"] = ProjectLive(mode="live", engine=body.engine, look="character").model_dump()
        g = templates_lib.get(skill.template_id) if skill and skill.template_id else None
        if g is not None and not body.live:  # «Живые сцены» рисуют кадр сами — формат галереи только без них
            fields["edit"] = templates_lib.apply_to_edit(g, ProjectEdit()).model_dump()
        store.update_project(p["id"], **fields)
        if body.render:
            enqueue(p["id"])
        out = store.get_project(p["id"]) or p
        return {**out, "warnings": check(sb)}

    # ---------- скилы ----------
    def must(sid: str) -> Skill:
        sk = skills().get(sid)
        if sk is None:
            raise HTTPException(404, "Скил не найден")
        return sk

    @r.get("/api/skills")
    def skills_list():
        return {"skills": [dump(s) for s in skills().list()],
                "templates": [{"id": g["id"], "name": g["name"]} for g in templates_lib.GALLERY]}

    def check_template(sk: Skill) -> None:
        if sk.template_id and not templates_lib.get(sk.template_id):
            raise HTTPException(422, "Нет такого шаблона в галерее")

    @r.post("/api/skills")
    def skills_create(body: Skill):
        check_template(body)
        return dump(skills().save(body.model_copy(update={"id": ""})))

    @r.put("/api/skills/{sid}")
    def skills_update(sid: str, body: Skill):
        cur = must(sid)
        if cur.builtin:
            raise HTTPException(403, "Встроенный скил менять нельзя — сделайте копию («Дублировать»).")
        check_template(body)
        return dump(skills().save(body.model_copy(update={"id": sid})))

    @r.delete("/api/skills/{sid}")
    def skills_delete(sid: str):
        cur = must(sid)
        if cur.builtin:
            raise HTTPException(403, "Встроенный скил удалить нельзя.")
        skills().delete(sid)
        return {"ok": True}

    @r.post("/api/skills/{sid}/duplicate")
    def skills_duplicate(sid: str):
        must(sid)
        sk = skills().duplicate(sid)
        assert sk is not None
        return dump(sk)

    @r.post("/api/skills/from-storyboard")
    def skills_from_storyboard(body: FromStoryboardIn):
        return dump(skills().save(skill_from_storyboard(body.storyboard, body.name, body.description)))

    @r.post("/api/skills/{sid}/generate")
    def skills_generate(sid: str, body: GenerateIn):
        sk = must(sid)
        try:
            raw, res = generate_storyboard(llm(), sk, body.topic, body.character, body.length_s)
        except StoryboardParseError as e:
            raise HTTPException(422, f"Модель написала раскадровку не по формату: {e}") from None
        except LLMError as e:
            raise HTTPException(502, human_error(e)) from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {**report(res, body.voice_speed), "raw": raw, "skill_id": sk.id}

    return r
