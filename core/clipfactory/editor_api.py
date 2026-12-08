"""HTTP API экрана редактора (макет E2): формат, шаблоны, ИИ-режиссёр, таймлайн, кадр по времени,
субтитры, стикеры, бит, музыка из интернета, экспорт с атрибуцией."""
from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Callable, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from PIL import Image
from pydantic import BaseModel, Field, ValidationError
from starlette.background import BackgroundTask

from . import director, safezones, templates_lib
from .broll import PROVIDERS, BrollClip, BrollError, Provider, StockItem, StockVideo, scene_query
from .cover import compose_cover, to_jpeg
from .beats import BeatCache, video_grid
from .config import ProjectAudio
from .edit import (FORMATS, STICKER_PRESETS, ProjectEdit, auto_keywords, auto_stickers, estimate_layout,
                   role_label, scene_roles, word_timeline, words_relative)
from .formats import Composer
from .llm import LLMError
from .render import composer_frame_png, preview_png
from .script import ROLES, Script, human_error
from .webmusic import WebMusic, WebMusicError, translate_query

log = logging.getLogger("clipfactory")


class DirectorIn(BaseModel):
    action: str = Field(..., max_length=20)
    extra: str = Field("", max_length=800)


class WordsIn(BaseModel):
    words: list[dict] = Field(..., max_length=2000)


class WebTrackIn(BaseModel):
    id: str = Field(..., max_length=60)
    source: str = Field(..., max_length=40)
    title: str = Field(..., max_length=200)
    creator: str = Field("", max_length=120)
    license: str = Field(..., max_length=20)
    license_name: str = Field("", max_length=60)
    license_url: str = Field("", max_length=300)
    page: str = Field("", max_length=400)
    audio_url: str = Field(..., max_length=600)
    attribution: str = Field("", max_length=600)
    personal_only: bool = False


def script_key(script: Script, audio: dict) -> str:
    """Отпечаток того, что влияет на длины сцен: тексты озвучки, длительности, голос."""
    raw = json.dumps([[s.duration_s, s.voiceover, s.text, s.items] for s in script.scenes]
                     + [audio.get("voice_id"), audio.get("voice_speed"), audio.get("recording_mode")],
                     ensure_ascii=False)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


class BrollIn(BaseModel):
    scene: int = Field(..., ge=0, le=99)
    item: StockItem


class AutoIn(BaseModel):
    provider: Provider = "pexels"
    scenes: Optional[list[int]] = None   # None — все сцены без вставки
    overwrite: bool = False


def safe_name(title: str) -> str:
    """Название для имени файла: без запрещённых в Windows символов, не длиннее 60."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", title or "")
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:60].rstrip(" .")


def describe(p: dict, name: str) -> str:
    """Подпись к публикации: название, первая фраза (хук) и тезисы сцен."""
    sc = (p.get("script") or {}).get("scenes") or []
    hook = (sc[0].get("voiceover") or sc[0].get("text") or "") if sc else ""
    points = [s.get("text", "") for s in sc[1:-1] if s.get("text")]
    lines = [f"{name}", f"Название: {p.get('title') or ''}"]
    if hook:
        lines.append(f"Описание: {hook}")
    if points:
        lines.append("Тезисы: " + "; ".join(points))
    from .storyboard.build import describe_meta
    lines += describe_meta(p.get("meta") or {})
    return "\n".join(lines)


def make_router(*, store, settings, llm: Callable, characters, music_lib, data: Path,
                resolve_music: Callable, has_voice: Callable[[dict], bool],
                webmusic: Optional[WebMusic] = None, stock: Optional[StockVideo] = None) -> tuple[APIRouter, Callable]:
    r = APIRouter()
    beats = BeatCache(data)
    web = webmusic or WebMusic(data)

    def must(pid: str) -> dict:
        p = store.get_project(pid)
        if not p:
            raise HTTPException(404, "Проект не найден")
        return p

    def must_script(p: dict) -> Script:
        if not p.get("script"):
            raise HTTPException(409, "Сценарий ещё не готов")
        return Script.model_validate(p["script"])

    def edit_of(p: dict) -> ProjectEdit:
        try:
            return ProjectEdit.model_validate(p.get("edit") or {})
        except ValidationError:
            return ProjectEdit()

    def music_info(p: dict) -> tuple[Optional[Path], Optional[dict]]:
        audio = ProjectAudio.model_validate(p.get("audio") or {})
        try:
            path = resolve_music(audio, p)
        except Exception:  # noqa: BLE001 — трек не скачан: без бита
            path = None
        if not path or not Path(path).is_file():
            return None, None
        try:
            return Path(path), beats.get(Path(path))
        except Exception as e:  # noqa: BLE001
            log.warning("beats failed: %s", e)
            return Path(path), None

    def project_chars(p: dict, edit: ProjectEdit):
        """(главный, второй, кто начинает) для Composer.

        Второй персонаж — один источник правды: project.character.partner_id (данные C2);
        ProjectEdit.character2_id читается только как запасной путь для старых проектов."""
        from .character.animate import CharacterUse
        use_raw = p.get("character") or {}
        try:
            use = CharacterUse.model_validate(use_raw)
        except ValidationError:
            use = CharacterUse()
        ch = characters.get(use.character_id) if use.character_id else None
        partner = characters.get(use.partner_id) if use.partner_id else None
        if partner is None and edit.character2_id:
            partner = characters.get(edit.character2_id)
        use.partner = partner
        c1 = (ch, use) if ch else None
        return c1, partner, use.first_speaker

    def composer_for(p: dict, script: Optional[Script] = None) -> Optional[Composer]:
        """Composer проекта или None, если формат не выбран."""
        edit = edit_of(p)
        if not edit.format:
            return None
        script = script or Script.model_validate(p["script"])
        _path, info = music_info(p)
        audio = ProjectAudio.model_validate(p.get("audio") or {})
        c1, c2, first = project_chars(p, edit)
        return Composer(edit, script, c1, c2, beat_info=info, music_start=audio.music_start_s, first_speaker=first,
                        stock=stock)

    def layout(p: dict, script: Script, edit: ProjectEdit, comp: Optional[Composer]):
        """Длины сцен и голос: из последнего рендера, если сценарий не менялся, иначе оценка."""
        audio = p.get("audio") or {}
        rendered = edit.rendered or {}
        if rendered.get("key") == script_key(script, audio) and len(rendered.get("durations", [])) == len(
                script.scenes):
            durs = [float(x) for x in rendered["durations"]]
            spans = [(int(a), float(b), float(c)) for a, b, c in rendered.get("spans", [])]
            return durs, spans, False
        durs, spans = estimate_layout(script, has_voice(p))
        minimum = list(durs)
        if comp is not None:
            durs = comp.adjust_durations(durs, minimum)
            # голос сдвигается вместе с началом сцен
            starts, st = [], 0.0
            for d in durs:
                starts.append(st)
                st += d
            spans = [(i, starts[i] + 0.15, d) for i, _a, d in spans]
        return durs, spans, True

    # ---------- справочник ----------
    @r.get("/api/editor/meta")
    def meta():
        return {"formats": [{"id": k, **v} for k, v in FORMATS.items()],
                "roles": [{"id": k, "name": v} for k, v in ROLES.items()],
                "director": [{"id": k, "label": v["label"]} for k, v in director.ACTIONS.items()],
                "stickers": STICKER_PRESETS, "templates": templates_lib.public(),
                "categories": templates_lib.CATEGORIES, "platforms": safezones.catalog()}

    @r.get("/api/edit-templates/{tid}/preview.png")
    def template_preview(tid: str, scale: float = 0.3):
        g = templates_lib.get(tid)
        if not g:
            raise HTTPException(404, "Нет такого шаблона")
        s = templates_lib.sample_script(g)
        scale = max(0.1, min(0.6, scale))
        brand = settings.load().brand
        if g["format"]:
            edit = templates_lib.apply_to_edit(g, ProjectEdit())
            comp = Composer(edit, s)
            durs, spans = estimate_layout(s, True)
            png = composer_frame_png(comp, s, brand, min(durs[0] - 0.2, 2.6), scale, durs, spans)
        else:
            png = preview_png(s.scenes[0], brand, scale=scale, at=min(s.scenes[0].duration_s - 0.05, 3.0))
        return Response(png, media_type="image/png", headers={"Cache-Control": "max-age=600"})

    # ---------- монтаж проекта ----------
    @r.get("/api/projects/{pid}/safe")
    def safe_check(pid: str):
        """Что в ролике попадает под интерфейс выбранной площадки."""
        e = edit_of(must(pid))
        logo = settings.load().brand.logo_path
        return {"platform": e.platform,
                "issues": safezones.check(e.platform, e.stickers, e.captions.enabled, e.captions.position,
                                          bool(logo and Path(logo).exists()))}

    @r.get("/api/projects/{pid}/edit")
    def get_edit(pid: str):
        return edit_of(must(pid)).model_dump(exclude={"rendered"})

    @r.put("/api/projects/{pid}/edit")
    def put_edit(pid: str, patch: dict):
        p = must(pid)
        cur = edit_of(p).model_dump()
        patch = {k: v for k, v in patch.items() if k != "rendered"}
        for k in ("captions", "beat", "effects", "cover"):
            if isinstance(patch.get(k), dict):
                patch[k] = {**cur[k], **patch[k]}
        try:
            new = ProjectEdit.model_validate({**cur, **patch})
        except ValidationError as e:
            err = e.errors()[0]
            raise HTTPException(422, f"Неверные настройки монтажа: {'.'.join(map(str, err.get('loc', ())))} "
                                     f"{err.get('msg')}") from None
        fields: dict = {}
        if new.character2_id:
            # старое поле второго персонажа: переносим в единый источник — project.character.partner_id
            if not characters.get(new.character2_id):
                raise HTTPException(404, "Второй персонаж не найден")
            fields["character"] = {**(p.get("character") or {}), "partner_id": new.character2_id}
            new = new.model_copy(update={"character2_id": None})
        return store.update_project(pid, edit=new.model_dump(), **fields)

    @r.get("/api/projects/{pid}/timeline")
    def timeline(pid: str):
        p = must(pid)
        script = must_script(p)
        edit = edit_of(p)
        comp = composer_for(p, script)
        durs, spans, estimated = layout(p, script, edit, comp)
        total = sum(durs)
        path, info = music_info(p)
        audio = ProjectAudio.model_validate(p.get("audio") or {})
        roles = scene_roles(script)
        starts, st = [], 0.0
        for d in durs:
            starts.append(st)
            st += d
        grid = video_grid(info, total, audio.music_start_s, "beat") if info else []
        music = None
        if path:
            name = audio.music_name or (music_lib.get(audio.music_id).title if audio.music_id and music_lib.get(
                audio.music_id) else path.name)
            lic = audio.music_license
            if not lic and audio.music_source == "library" and audio.music_id and music_lib.get(audio.music_id):
                lic = music_lib.get(audio.music_id).license
            music = {"name": name, "license": lic, "attribution": audio.music_attribution,
                     "start_s": audio.music_start_s, "duration": (info or {}).get("duration"),
                     "bpm": (info or {}).get("bpm")}
        stickers = [s.model_dump() for s in edit.stickers]
        return {
            "total": round(total, 3), "estimated": estimated,
            "scenes": [{"index": i, "start": round(starts[i], 3), "duration": round(durs[i], 3), "role": roles[i],
                        "role_name": role_label(roles[i]), "template": s.template, "text": s.text}
                       for i, s in enumerate(script.scenes)],
            "words": word_timeline(script, edit, durs, spans),
            "words_custom": edit.words is not None,
            "keywords_auto": auto_keywords(script),
            "voice": [{"scene": i, "start": round(a, 3), "end": round(a + d, 3)} for i, a, d in spans],
            "music": music, "stickers": stickers,
            "beats": {"bpm": (info or {}).get("bpm"), "times": grid},
            "video": {"full": p.get("video_mtime"), "preview": p.get("preview_mtime"), "updated": p.get("updated")},
        }

    @r.get("/api/projects/{pid}/frame.png")
    def frame(pid: str, t: float = 0.0, scale: float = 0.4):
        p = must(pid)
        script = must_script(p)
        scale = max(0.1, min(1.0, scale))
        comp = composer_for(p, script)
        edit = edit_of(p)
        durs, spans, _ = layout(p, script, edit, comp)
        if comp is None:  # без формата — кадр сцены как раньше
            st = 0.0
            for i, d in enumerate(durs):
                if t < st + d or i == len(durs) - 1:
                    sc = script.scenes[i].model_copy(update={"duration_s": max(1.5, min(15.0, d))})
                    png = preview_png(sc, settings.load().brand, scale=scale, at=max(0.0, min(d - 0.01, t - st)))
                    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})
                st += d
        png = composer_frame_png(comp, script, settings.load().brand, t, scale, durs, spans)
        return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})

    # ---------- стоковые вставки (B-roll) ----------
    def need_stock() -> StockVideo:
        if stock is None:
            raise HTTPException(503, "Стоки недоступны")
        return stock

    def bad(e: BrollError) -> HTTPException:
        return HTTPException(502 if "не ответил" in str(e) or "ошибка" in str(e) else 400, str(e))

    def set_clip(p: dict, clip: Optional[BrollClip], scene: int) -> dict:
        edit = edit_of(p)
        rest = [c for c in edit.broll if c.scene != scene]
        if clip is not None:
            rest.append(clip)
        rest.sort(key=lambda c: c.scene)
        return store.update_project(p["id"], edit=edit.model_copy(update={"broll": rest}).model_dump())

    @r.get("/api/broll/status")
    def broll_status():
        return need_stock().status()

    @r.put("/api/broll/keys")
    def broll_keys(body: dict):
        st = need_stock()
        for name in PROVIDERS:
            if name in body:
                v = body[name]
                if v is not None and not isinstance(v, str):
                    raise HTTPException(422, "Ключ должен быть строкой")
                try:
                    st.keys.set(name, v or "")
                except ValueError as e:
                    raise HTTPException(422, str(e)) from None
        return st.status()

    @r.get("/api/broll/search")
    def broll_search(q: str, provider: Provider = "pexels", page: int = 1):
        try:
            items = need_stock().search(q, provider, max(1, min(20, page)))
        except BrollError as e:
            raise bad(e) from None
        return {"provider": provider, "q": q, "items": [i.model_dump() for i in items]}

    @r.get("/api/broll/thumb")
    def broll_thumb(url: str):
        try:
            return Response(need_stock().thumb(url), media_type="image/jpeg",
                            headers={"Cache-Control": "max-age=86400"})
        except BrollError as e:
            raise HTTPException(400, str(e)) from None

    @r.post("/api/projects/{pid}/broll")
    def broll_add(pid: str, body: BrollIn):
        p = must(pid)
        script = must_script(p)
        if body.scene >= len(script.scenes):
            raise HTTPException(400, "Нет такой сцены")
        try:
            name = need_stock().download(body.item)
        except BrollError as e:
            raise bad(e) from None
        clip = BrollClip(scene=body.scene, file=name, provider=body.item.provider,
                         duration=max(0.5, body.item.duration or 10.0), author=body.item.author,
                         page_url=body.item.page_url[:500])
        return set_clip(p, clip, body.scene)

    @r.delete("/api/projects/{pid}/broll/{scene}")
    def broll_remove(pid: str, scene: int):
        return set_clip(must(pid), None, scene)

    @r.post("/api/projects/{pid}/broll/auto")
    def broll_auto(pid: str, body: AutoIn):
        """Подбирает по вставке на сцену: запрос из текста сцены, первый ролик от 3 секунд."""
        st = need_stock()
        p = must(pid)
        script = must_script(p)
        have = {c.scene for c in edit_of(p).broll}
        targets = body.scenes if body.scenes is not None else list(range(len(script.scenes)))
        targets = [i for i in dict.fromkeys(targets) if 0 <= i < len(script.scenes)
                   and (body.overwrite or i not in have)]
        added, missed = [], []
        used: set[int] = {int(c.file.split("-")[1].split(".")[0]) for c in edit_of(p).broll}
        for i in targets:
            sc = script.scenes[i]
            q = scene_query(sc.text, sc.subtext) or script.title
            try:
                items = st.search(q, body.provider, 1, per_page=8)
            except BrollError as e:
                if "ключ" in str(e) or "Лимит" in str(e):
                    raise bad(e) from None
                missed.append({"scene": i, "query": q, "reason": str(e)})
                continue
            fresh = [x for x in items if x.id not in used] or items
            pick = next((x for x in fresh if x.duration >= 3), fresh[0] if fresh else None)
            if pick is None:
                missed.append({"scene": i, "query": q, "reason": "Ничего не нашлось"})
                continue
            try:
                name = st.download(pick)
            except BrollError as e:
                missed.append({"scene": i, "query": q, "reason": str(e)})
                continue
            used.add(pick.id)
            p = set_clip(p, BrollClip(scene=i, file=name, provider=pick.provider, duration=max(0.5, pick.duration or 10),
                                      author=pick.author, page_url=pick.page_url[:500]), i)
            added.append({"scene": i, "query": q})
        return {"project": p, "added": added, "missed": missed}

    # ---------- обложка и пакетный экспорт ----------
    def cover_jpeg(p: dict, scale: float = 1.0) -> bytes:
        """Обложка: кадр ролика без субтитров, стикеров и полосы прогресса + заголовок."""
        script = must_script(p)
        edit = edit_of(p)
        clean = edit.model_copy(update={
            "captions": edit.captions.model_copy(update={"enabled": False}), "stickers": [],
            "effects": edit.effects.model_copy(update={"progress_bar": False, "hook_punch": False})})
        p2 = {**p, "edit": clean.model_dump()}
        comp = composer_for(p2, script)
        durs, spans, _ = layout(p2, script, clean, comp)
        t = edit.cover.t if edit.cover.t is not None else min(durs[0] * 0.7, max(0.0, durs[0] - 0.1))
        t = max(0.0, min(sum(durs) - 0.01, t))
        brand = settings.load().brand
        if comp is None:
            st, png = 0.0, b""
            for i, d in enumerate(durs):
                if t < st + d or i == len(durs) - 1:
                    sc = script.scenes[i].model_copy(update={"duration_s": max(1.5, min(15.0, d))})
                    png = preview_png(sc, brand, scale=scale, at=max(0.0, min(d - 0.01, t - st)))
                    break
                st += d
        else:
            png = composer_frame_png(comp, script, brand, t, scale, durs, spans)
        bg = Image.open(io.BytesIO(png))
        img = compose_cover(bg, edit.cover.title or script.title, edit.cover, brand.accent, platform=edit.platform)
        return to_jpeg(img)

    @r.get("/api/projects/{pid}/cover.jpg")
    def cover(pid: str, scale: float = 1.0, download: bool = False):
        p = must(pid)
        jpg = cover_jpeg(p, max(0.2, min(1.0, scale)))
        headers = {"Cache-Control": "no-store"}
        if download:
            headers["Content-Disposition"] = f'attachment; filename="cover-{pid}.jpg"'
        return Response(jpg, media_type="image/jpeg", headers=headers)

    @r.get("/api/series/{sid}/export")
    def series_export_info(sid: str):
        """Что войдёт в архив серии: готовые ролики и те, что ещё нужно отрендерить."""
        s = store.get_series(sid)
        if not s:
            raise HTTPException(404, "Серия не найдена")
        items = []
        for i, p in enumerate(store.list_projects(sid), 1):
            items.append({"n": i, "id": p["id"], "title": p.get("title") or "", "ready": store.has_video(p["id"]),
                          "has_script": bool(p.get("script"))})
        return {"series": s.get("theme") or s.get("title") or "", "items": items,
                "ready": sum(x["ready"] for x in items), "total": len(items)}

    @r.get("/api/series/{sid}/export.zip")
    def series_export(sid: str):
        """Архив серии: «01 Название.mp4», обложка «01 Название.jpg» и описания в «описания.txt»."""
        info = series_export_info(sid)
        ready = [x for x in info["items"] if x["ready"]]
        if not ready:
            raise HTTPException(409, "В серии ещё нет готовых роликов: сначала отрендерите их")
        tmp = tempfile.NamedTemporaryFile(prefix="series-", suffix=".zip", delete=False, dir=data)
        tmp.close()
        notes = []
        with zipfile.ZipFile(tmp.name, "w") as z:
            for x in ready:
                p = must(x["id"])
                name = f"{x['n']:02d} {safe_name(x['title']) or 'ролик'}"
                z.write(store.video_file(x["id"]), f"{name}.mp4", compress_type=zipfile.ZIP_STORED)
                try:
                    z.writestr(f"{name}.jpg", cover_jpeg(p), compress_type=zipfile.ZIP_STORED)
                except Exception as e:  # noqa: BLE001 — архив важнее обложки
                    log.warning("cover failed for %s: %s", x["id"], e)
                notes.append(describe(p, name))
            missing = [x for x in info["items"] if not x["ready"]]
            if missing:
                notes.append("Ещё не отрендерены: " + ", ".join(f"{x['n']:02d} {x['title']}" for x in missing))
            z.writestr("описания.txt", "\n\n".join(notes) + "\n", compress_type=zipfile.ZIP_DEFLATED)
        fname = f"series-{sid}.zip"
        return FileResponse(tmp.name, media_type="application/zip", filename=fname,
                            background=BackgroundTask(lambda: Path(tmp.name).unlink(missing_ok=True)))

    @r.post("/api/projects/{pid}/director")
    def run_director(pid: str, body: DirectorIn):
        p = must(pid)
        script = must_script(p)
        edit = edit_of(p)
        if body.action not in director.ACTIONS and body.action != "custom":
            raise HTTPException(400, "Неизвестное действие режиссёра")
        try:
            new, reply = director.run(llm(), script, body.action, edit.format, body.extra, edit.lang)
        except (LLMError, ValueError) as e:
            raise HTTPException(502, human_error(e)) from None
        g = templates_lib.get(edit.template_id) if edit.template_id else None
        if g:  # шаблоны сцен из галереи модель не ставит — возвращаем их
            new = templates_lib.apply_to_script(g, new)
        fields = {"script": new.model_dump(), "title": new.title, "state": "draft"}
        if edit.words is not None:  # слова старого текста больше не подходят
            fields["edit"] = edit.model_copy(update={"words": None}).model_dump()
        return {"reply": reply, "project": store.update_project(pid, **fields)}

    @r.post("/api/projects/{pid}/template/{tid}")
    def apply_template(pid: str, tid: str, rewrite: bool = False):
        p = must(pid)
        script = must_script(p)
        g = templates_lib.get(tid)
        if not g:
            raise HTTPException(404, "Нет такого шаблона")
        reply = f"Шаблон «{g['name']}» применён"
        if rewrite:
            try:
                script, reply2 = director.run(llm(), script, "custom", g["format"], templates_lib.rewrite_instruction(g),
                                              edit_of(p).lang)
                reply += " · " + reply2
            except (LLMError, ValueError) as e:
                raise HTTPException(502, human_error(e)) from None
        script = templates_lib.apply_to_script(g, script)
        edit = templates_lib.apply_to_edit(g, edit_of(p))
        return {"reply": reply, "project": store.update_project(pid, script=script.model_dump(), title=script.title,
                                                                edit=edit.model_dump(), state="draft")}

    @r.put("/api/projects/{pid}/words")
    def save_words(pid: str, body: WordsIn):
        p = must(pid)
        script = must_script(p)
        edit = edit_of(p)
        durs, _spans, _ = layout(p, script, edit, composer_for(p, script))
        try:
            rel = words_relative(body.words, durs)
        except (KeyError, ValueError, TypeError, ValidationError):
            raise HTTPException(422, "Неверный список слов") from None
        return store.update_project(pid, edit=edit.model_copy(update={"words": rel}).model_dump())

    @r.delete("/api/projects/{pid}/words")
    def reset_words(pid: str):
        p = must(pid)
        return store.update_project(pid, edit=edit_of(p).model_copy(update={"words": None}).model_dump())

    @r.post("/api/projects/{pid}/stickers/auto")
    def stickers_auto(pid: str):
        p = must(pid)
        script = must_script(p)
        edit = edit_of(p)
        durs, _s, _ = layout(p, script, edit, composer_for(p, script))
        st = auto_stickers(script, durs, edit.format)
        return store.update_project(pid, edit=edit.model_copy(update={"stickers": st}).model_dump())

    # ---------- музыка из интернета ----------
    @r.get("/api/music/web/search")
    def web_search(q: str, source: str = "openverse", page: int = 1):
        q = q.strip()[:100]
        if not q:
            raise HTTPException(400, "Введите запрос")
        mw = settings.load().music_web
        query = translate_query(q)
        q = query
        try:
            if source == "jamendo":
                res = web.search_jamendo(q, mw.jamendo_client_id, max(1, page), mw.allow_noncommercial)
            else:
                res = web.search_openverse(q, max(1, page), mw.allow_noncommercial)
        except WebMusicError as e:
            raise HTTPException(502, str(e)) from None
        return {"results": [t.public() for t in res], "source": source, "query": query}

    @r.post("/api/projects/{pid}/music/web")
    def web_import(pid: str, body: WebTrackIn):
        must(pid)
        if body.personal_only and not settings.load().music_web.allow_noncommercial:
            raise HTTPException(400, "Некоммерческие треки выключены в «Настройках»")
        try:
            path = web.download(body.audio_url, f"music_{pid}")
        except WebMusicError as e:
            raise HTTPException(502, str(e)) from None
        audio = {**(store.get_project(pid).get("audio") or {}), "music_source": "upload",
                 "music_name": f"{body.title} — {body.creator}"[:120] if body.creator else body.title[:120],
                 "music_license": (body.license_name or body.license)[:60], "music_attribution": body.attribution[:600],
                 "music_page": body.page[:400]}
        return store.update_project(pid, music_path=str(path), audio=audio)

    @r.get("/api/projects/{pid}/beats")
    def project_beats(pid: str, unit: str = "beat"):
        p = must(pid)
        path, info = music_info(p)
        if not info:
            return {"bpm": None, "times": [], "offset": None}
        audio = ProjectAudio.model_validate(p.get("audio") or {})
        total = sum(estimate_layout(must_script(p), has_voice(p))[0])
        return {"bpm": info["bpm"], "offset": info["offset"], "duration": info["duration"],
                "times": video_grid(info, total, audio.music_start_s, unit if unit in ("half", "beat", "bar") else "beat")}

    # ---------- экспорт ----------
    @r.get("/api/projects/{pid}/export")
    def export_notes(pid: str):
        p = must(pid)
        return export_info(p)

    def export_info(p: dict) -> dict:
        audio = ProjectAudio.model_validate(p.get("audio") or {})
        attrib: list[str] = []
        if audio.music_attribution and audio.music_source == "upload" and p.get("music_path"):
            attrib.append(audio.music_attribution)
        elif audio.music_source == "library" and audio.music_id and music_lib.get(audio.music_id):
            t = music_lib.get(audio.music_id)
            attrib.append(f"Музыка: «{t.title}» — {t.author}, лицензия {t.license}. Источник: {t.page}")
        title = (p.get("script") or {}).get("title") or p.get("title") or "Ролик"
        desc = title + ("\n\n" + "\n".join(attrib) if attrib else "")
        return {"title": title, "description": desc, "attribution": attrib, "has_video": p.get("has_video"),
                "file": f"{title[:60]}.mp4"}

    r.export_info = export_info  # type: ignore[attr-defined]
    return r, composer_for


def rendered_meta(script: Script, audio: dict, comp: Composer) -> dict:
    return {**comp.timeline(), "key": script_key(script, audio)}
