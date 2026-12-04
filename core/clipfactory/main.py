"""HTTP API ядра Clip Factory (FastAPI, 127.0.0.1:8790)."""
from __future__ import annotations

import logging
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, ValidationError

from . import __version__
from .config import ProjectAudio, SettingsStore, TTSSettings, default_data_dir
from .llm import LLMClient, LLMError, list_ollama_models, make_client, test_connection
from .product import PRODUCT
from .render import preview_png, render_video
from .script import TEMPLATES, Script, clean_text, generate_script, revise_script
from .store import Store
from .music import MusicLibrary
from .tts import PiperTTS, make_tts, voices_info
from .voices import VoiceManager, clamp_speed, length_scale
from .character.animate import CharacterUse
from .character.assemble import character_svg
from .character.model import Arm, Character, Pose, catalog_info
from .character.photo import PhotoError, analyze as analyze_photo, character_from_features
from .character.store import CharacterStore

log = logging.getLogger("clipfactory")


class SeriesIn(BaseModel):
    theme: str = Field(..., min_length=2, max_length=500)
    count: int = Field(3, ge=1, le=20)
    length_s: int = Field(30, ge=8, le=90)
    voice: Optional[str] = None
    character: Optional[dict] = None  # CharacterUse для всех роликов серии
    auto_render: bool = False


class ProjectIn(BaseModel):
    title: Optional[str] = None
    theme: Optional[str] = None
    length_s: int = Field(30, ge=8, le=90)
    script: Optional[Script] = None


class ProjectPatch(BaseModel):
    title: Optional[str] = None
    script: Optional[Script] = None
    audio: Optional[dict] = None  # частичное обновление ProjectAudio
    character: Optional[dict] = None  # CharacterUse; {"character_id": null} — без персонажа


class ArmIn(BaseModel):
    upper: float = Field(7, ge=-30, le=180)
    fore: float = Field(-6, ge=-60, le=160)
    hand: str = "rest"


class PoseIn(BaseModel):
    eye_open: float = Field(1.0, ge=0, le=1)
    mouth: int = Field(0, ge=0, le=4)
    head_rot: float = Field(0, ge=-15, le=15)
    head_dy: float = Field(0, ge=-20, le=20)
    arm_l: ArmIn = ArmIn()
    arm_r: ArmIn = ArmIn()

    def to_pose(self) -> Pose:
        def arm(a: ArmIn) -> Arm:
            return Arm(a.upper, a.fore, a.hand if a.hand in ("rest", "point", "open") else "rest")
        return Pose(eye_open=self.eye_open, mouth=self.mouth, head_rot=self.head_rot, head_dy=self.head_dy,
                    arm_l=arm(self.arm_l), arm_r=arm(self.arm_r))


class SvgIn(BaseModel):
    character: Character
    pose: PoseIn = PoseIn()


AUDIO_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".m4a": "audio/mp4",
               ".aac": "audio/aac", ".flac": "audio/flac"}


def resolve_voice(audio: ProjectAudio, tts: TTSSettings, voices: VoiceManager):
    """Движок озвучки для проекта или None. Ошибка, если выбран голос из каталога, а он не скачан."""
    vid = audio.voice_id
    if vid is None:
        if tts.engine != "piper":
            return None
        vid = tts.default_voice or "custom"
    if vid == "none":
        return None
    speed = clamp_speed(audio.voice_speed if audio.voice_speed is not None else tts.default_speed)
    if vid == "custom":
        engine = make_tts(TTSSettings(**{**tts.model_dump(), "engine": "piper"}), length_scale=length_scale(speed))
        return engine if engine.available() else None
    model = voices.model_path(vid)
    if not model:
        raise RuntimeError("Голос не скачан: откройте «Голоса» и нажмите «Скачать»")
    engine = make_tts(tts, model=str(model), length_scale=length_scale(speed))
    if not engine.available():
        raise RuntimeError("Piper не найден: установите piper или пакет piper-tts")
    return engine


def resolve_music(audio: ProjectAudio, project: dict, library: MusicLibrary) -> Optional[Path]:
    src = audio.music_source or ("upload" if project.get("music_path") else "none")
    if src == "library" and audio.music_id:
        return library.ensure(audio.music_id)
    if src == "upload" and project.get("music_path"):
        return Path(project["music_path"])
    return None


class ChatIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)


def create_app(data_dir: Optional[Path] = None, llm_factory: Optional[Callable[[], LLMClient]] = None,
               start_worker: bool = True, render_scale: float = 1.0, voices: Optional[VoiceManager] = None,
               music_lib: Optional[MusicLibrary] = None) -> FastAPI:
    data = Path(data_dir or default_data_dir())
    (data / "renders").mkdir(parents=True, exist_ok=True)
    (data / "uploads").mkdir(parents=True, exist_ok=True)
    settings = SettingsStore(data)
    store = Store(data / "clipfactory.sqlite3")
    voices = voices or VoiceManager(data)
    music_lib = music_lib or MusicLibrary(data)
    characters = CharacterStore(data)
    gen_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="cf-gen")
    wake = threading.Event()

    def llm() -> LLMClient:
        if llm_factory:
            return llm_factory()
        return make_client(settings.load().llm)

    app = FastAPI(title="Clip Factory Core", version=__version__)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^(https?://(127\.0\.0\.1|localhost)(:\d+)?|tauri://localhost|https?://tauri\.localhost)$",
        allow_methods=["*"], allow_headers=["*"],
    )
    app.state.store = store
    app.state.settings = settings
    app.state.voices = voices
    app.state.music = music_lib
    app.state.characters = characters

    def project_character(p: dict):
        """(Character, CharacterUse) проекта или None."""
        use_raw = p.get("character") or {}
        if not use_raw.get("character_id"):
            return None
        ch = characters.get(use_raw["character_id"])
        if not ch:
            return None
        return ch, CharacterUse.model_validate(use_raw)

    # ---------- worker ----------
    def run_job(job: dict) -> None:
        jid, pid = job["id"], job["project_id"]
        p = store.get_project(pid)
        if not p or not p.get("script"):
            store.set_job(jid, status="error", error="Нет сценария")
            return
        store.set_job(jid, status="rendering", progress=0.0)
        s = settings.load()
        out = data / "renders" / f"{pid}.mp4"
        last = [0.0]

        def cb(f: float) -> None:
            if f - last[0] >= 0.02 or f >= 1.0:
                last[0] = f
                store.set_job(jid, progress=round(f, 3))

        try:
            script = Script.model_validate(p["script"])
            audio = ProjectAudio.model_validate(p.get("audio") or {})
            tts = resolve_voice(audio, s.tts, voices)
            music = resolve_music(audio, p, music_lib)
            vol = audio.music_volume if audio.music_volume is not None else s.tts.music_volume
            render_video(script, s.brand, out, tts=tts, music=music, music_volume=vol,
                         music_ducking=audio.music_ducking, music_fade=audio.music_fade_s,
                         music_start=audio.music_start_s, scale=render_scale, progress=cb,
                         character=project_character(p))
            store.update_project(pid, video_path=str(out))
            store.set_job(jid, status="done", progress=1.0)
        except Exception as e:  # noqa: BLE001
            log.exception("render failed")
            store.set_job(jid, status="error", error=str(e)[:500])

    def worker() -> None:
        while True:
            job = store.next_queued()
            if job:
                run_job(job)
                continue
            wake.wait(1.0)
            wake.clear()

    if start_worker:
        threading.Thread(target=worker, name="cf-render", daemon=True).start()
    app.state.run_pending = lambda: [run_job(j) for j in iter(store.next_queued, None)]

    def enqueue(pid: str) -> dict:
        existing = store.active_job(pid)
        if existing:
            return existing
        job = store.enqueue(pid)
        wake.set()
        return job

    def generate_into(pid: str, theme: str, length_s: int, variant: Optional[int], total: Optional[int],
                      auto_render: bool) -> None:
        try:
            script = generate_script(llm(), theme, length_s, variant=variant, total=total)
            store.update_project(pid, title=script.title, script=script.model_dump(), state="draft", error=None)
            if auto_render:
                enqueue(pid)
        except (LLMError, ValueError) as e:
            store.update_project(pid, state="error", error=str(e)[:500])
        except Exception as e:  # noqa: BLE001
            log.exception("generation failed")
            store.update_project(pid, state="error", error=f"Ошибка генерации: {type(e).__name__}")

    def must(pid: str) -> dict:
        p = store.get_project(pid)
        if not p:
            raise HTTPException(404, "Проект не найден")
        return p

    # ---------- system ----------
    @app.get("/api/health")
    def health():
        s = settings.load()
        return {"ok": True, "version": __version__, "provider": s.llm.provider,
                "model": s.llm.ollama_model if s.llm.provider == "ollama" else s.llm.api_model,
                "product": PRODUCT}

    @app.get("/api/settings")
    def get_settings():
        return settings.public()

    @app.put("/api/settings")
    def put_settings(patch: dict):
        try:
            return settings.public(settings.update(patch))
        except ValidationError as e:
            raise HTTPException(422, f"Неверные настройки: {e.errors()[0].get('msg')}") from None

    @app.post("/api/settings/test")
    def test_settings(patch: Optional[dict] = None):
        s = settings.load()
        if patch:
            import json
            d = json.loads(s.model_dump_json())
            llm_patch = {k: v for k, v in (patch.get("llm") or {}).items()
                         if not (k == "api_key" and (not v or "•" in str(v))) and k != "api_key_set"}
            d["llm"].update(llm_patch)
            from .config import Settings
            s = Settings.model_validate(d)
        return test_connection(s.llm)

    @app.get("/api/llm/models")
    def models(base_url: Optional[str] = None):
        try:
            return {"models": list_ollama_models(base_url or settings.load().llm.ollama_base_url)}
        except LLMError as e:
            raise HTTPException(502, str(e)) from None

    @app.get("/api/templates")
    def templates():
        return [{"id": k, "description": v} for k, v in TEMPLATES.items()]

    @app.get("/api/voices")
    def list_voices():
        s = settings.load().tts
        return {**voices_info(s), "default_voice": s.default_voice, "default_speed": s.default_speed,
                "custom_model": s.piper_model, "catalog": voices.list()}

    def known_voice(vid: str):
        if not voices.get(vid):
            raise HTTPException(404, "Нет такого голоса")

    @app.post("/api/voices/{vid}/download")
    def download_voice(vid: str):
        known_voice(vid)
        return voices.start_download(vid)

    @app.delete("/api/voices/{vid}")
    def delete_voice(vid: str):
        known_voice(vid)
        voices.delete(vid)
        s = settings.load().tts
        if s.default_voice == vid:
            settings.update({"tts": {"default_voice": ""}})
        return {"ok": True}

    @app.get("/api/voices/{vid}/preview.wav")
    def preview_voice(vid: str, speed: float = 1.0):
        known_voice(vid)
        if not voices.installed(vid):
            raise HTTPException(409, "Голос ещё не скачан")
        tts_s = settings.load().tts
        if not PiperTTS(tts_s.piper_path, "")._cmd():
            raise HTTPException(409, "Piper не найден: установите piper или пакет piper-tts")
        try:
            wav = voices.preview(vid, speed, lambda model, ls: PiperTTS(tts_s.piper_path, model, ls))
        except RuntimeError as e:
            raise HTTPException(500, str(e)) from None
        return FileResponse(wav, media_type="audio/wav")

    # ---------- music library ----------
    @app.get("/api/music")
    def list_music():
        return music_lib.list()

    def known_track(tid: str):
        if not music_lib.get(tid):
            raise HTTPException(404, "Нет такого трека")

    @app.post("/api/music/{tid}/download")
    def download_track(tid: str):
        known_track(tid)
        return music_lib.start_download(tid)

    @app.delete("/api/music/{tid}")
    def delete_track(tid: str):
        known_track(tid)
        music_lib.delete(tid)
        return {"ok": True}

    @app.get("/api/music/{tid}/preview")
    def preview_track(tid: str):
        known_track(tid)
        try:
            path = music_lib.ensure(tid)
        except RuntimeError as e:
            raise HTTPException(502, str(e)) from None
        return FileResponse(path, media_type=AUDIO_TYPES.get(path.suffix.lower(), "application/octet-stream"))

    @app.post("/api/brand/logo")
    async def upload_logo(file: UploadFile = File(...)):
        ext = Path(file.filename or "logo.png").suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            raise HTTPException(400, "Логотип: PNG, JPG или WEBP")
        dst = data / "uploads" / f"logo{ext}"
        dst.write_bytes((await file.read())[:10_000_000])
        settings.update({"brand": {"logo_path": str(dst)}})
        return settings.public()

    @app.delete("/api/brand/logo")
    def delete_logo():
        settings.update({"brand": {"logo_path": None}})
        return settings.public()

    # ---------- series ----------
    @app.post("/api/series")
    def create_series(body: SeriesIn):
        theme = clean_text(body.theme, 500)
        voice = None if body.voice in (None, "", "piper", "default") else body.voice
        if voice and voice not in ("none", "custom"):
            known_voice(voice)
        char_use = None
        if body.character and body.character.get("character_id"):
            char_use = valid_use(body.character)
        sr = store.create_series(theme, body.count, body.length_s, voice)
        audio = {"voice_id": voice} if voice else None
        for i in range(body.count):
            p = store.create_project(title=f"{theme[:60]} · {i + 1}", theme=theme, series_id=sr["id"],
                                     state="generating", audio=audio, character=char_use)
            gen_pool.submit(generate_into, p["id"], theme, body.length_s, i + 1, body.count, body.auto_render)
        return {**sr, "projects": store.list_projects(sr["id"])}

    @app.get("/api/series")
    def list_series():
        return [{**s, "projects": store.list_projects(s["id"])} for s in store.list_series()]

    @app.get("/api/series/{sid}")
    def get_series(sid: str):
        s = store.get_series(sid)
        if not s:
            raise HTTPException(404, "Серия не найдена")
        return {**s, "projects": store.list_projects(sid)}

    # ---------- projects ----------
    @app.get("/api/projects")
    def list_projects():
        return store.list_projects()

    @app.post("/api/projects")
    def create_project(body: ProjectIn):
        if body.script:
            return store.create_project(body.title or body.script.title, body.theme or "",
                                        script=body.script.model_dump())
        if not body.theme:
            raise HTTPException(400, "Нужна тема или готовый сценарий")
        theme = clean_text(body.theme, 500)
        p = store.create_project(body.title or theme[:60], theme, state="generating")
        gen_pool.submit(generate_into, p["id"], theme, body.length_s, None, None, False)
        return store.get_project(p["id"])

    @app.get("/api/projects/{pid}")
    def get_project(pid: str):
        return must(pid)

    @app.put("/api/projects/{pid}")
    def put_project(pid: str, body: ProjectPatch):
        must(pid)
        fields: dict = {}
        if body.title is not None:
            fields["title"] = clean_text(body.title, 120) or "Без названия"
        if body.script is not None:
            fields["script"] = body.script.model_dump()
            fields["state"] = "draft"
        if body.audio is not None:
            merged = {**(store.get_project(pid).get("audio") or {}), **body.audio}
            try:
                audio = ProjectAudio.model_validate(merged)
            except ValidationError as e:
                raise HTTPException(422, f"Неверные настройки звука: {e.errors()[0].get('msg')}") from None
            if audio.voice_id and audio.voice_id not in ("none", "custom"):
                known_voice(audio.voice_id)
            if audio.music_source == "library":
                if not audio.music_id:
                    raise HTTPException(422, "Выберите трек из библиотеки")
                known_track(audio.music_id)
            fields["audio"] = audio.model_dump(exclude_none=True)
        if body.character is not None:
            merged = {**(store.get_project(pid).get("character") or {}), **body.character}
            fields["character"] = valid_use(merged) if merged.get("character_id") else {}
        return store.update_project(pid, **fields)

    @app.delete("/api/projects/{pid}")
    def delete_project(pid: str):
        must(pid)
        store.delete_project(pid)
        return {"ok": True}

    @app.post("/api/projects/{pid}/regenerate")
    def regenerate(pid: str):
        p = must(pid)
        if not p.get("theme"):
            raise HTTPException(400, "У проекта нет темы")
        store.update_project(pid, state="generating", error=None)
        gen_pool.submit(generate_into, pid, p["theme"], 30, None, None, False)
        return store.get_project(pid)

    @app.post("/api/projects/{pid}/chat")
    def chat(pid: str, body: ChatIn):
        p = must(pid)
        if not p.get("script"):
            raise HTTPException(409, "Сценарий ещё не готов")
        try:
            new = revise_script(llm(), Script.model_validate(p["script"]), body.message)
        except LLMError as e:
            raise HTTPException(502, str(e)) from None
        updated = store.update_project(pid, script=new.model_dump(), title=new.title, state="draft")
        return {"reply": f"Готово: {len(new.scenes)} сцен, ~{round(new.total_s)} с.", "project": updated}

    @app.get("/api/projects/{pid}/scenes/{idx}/preview.png")
    def preview(pid: str, idx: int, scale: float = 0.4, t: Optional[float] = None):
        p = must(pid)
        if not p.get("script"):
            raise HTTPException(409, "Сценарий ещё не готов")
        script = Script.model_validate(p["script"])
        if not 0 <= idx < len(script.scenes):
            raise HTTPException(404, "Нет такой сцены")
        png = preview_png(script.scenes[idx], settings.load().brand, scale=max(0.1, min(1.0, scale)), at=t,
                          character=project_character(p))
        return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.post("/api/projects/{pid}/music")
    async def upload_music(pid: str, file: UploadFile = File(...)):
        must(pid)
        ext = Path(file.filename or "music.mp3").suffix.lower()
        if ext not in (".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac"):
            raise HTTPException(400, "Музыка: MP3, WAV, OGG, M4A, AAC или FLAC")
        dst = data / "uploads" / f"music_{pid}{ext}"
        for old in (data / "uploads").glob(f"music_{pid}.*"):
            old.unlink(missing_ok=True)
        dst.write_bytes((await file.read())[:60_000_000])
        audio = {**(store.get_project(pid).get("audio") or {}), "music_source": "upload",
                 "music_name": Path(file.filename or dst.name).name[:120]}
        return store.update_project(pid, music_path=str(dst), audio=audio)

    @app.delete("/api/projects/{pid}/music")
    def delete_music(pid: str):
        p = must(pid)
        audio = {**(p.get("audio") or {}), "music_source": "none"}
        audio.pop("music_name", None)
        return store.update_project(pid, music_path=None, audio=audio)

    @app.post("/api/projects/{pid}/render")
    def render(pid: str):
        p = must(pid)
        if not p.get("script"):
            raise HTTPException(409, "Сценарий ещё не готов")
        return enqueue(pid)

    @app.get("/api/projects/{pid}/video")
    def video(pid: str):
        must(pid)
        path = store.video_path(pid)
        if not path or not Path(path).is_file():
            raise HTTPException(404, "Видео ещё не отрендерено")
        return FileResponse(path, media_type="video/mp4", filename=f"clip-{pid}.mp4")

    @app.get("/api/jobs")
    def jobs():
        return store.queue()

    # ---------- персонажи ----------
    def valid_use(raw: dict) -> dict:
        try:
            use = CharacterUse.model_validate(raw)
        except ValidationError as e:
            raise HTTPException(422, f"Неверные настройки персонажа: {e.errors()[0].get('msg')}") from None
        if use.character_id and not characters.get(use.character_id):
            raise HTTPException(404, "Персонаж не найден")
        return use.model_dump()

    @app.get("/api/character/catalog")
    def character_catalog():
        return catalog_info()

    @app.post("/api/character/svg")
    def character_render(body: SvgIn):
        return character_svg(body.character, body.pose.to_pose())

    @app.post("/api/character/from-photo")
    async def character_from_photo(file: UploadFile = File(...), style: str = "flat", name: Optional[str] = None):
        # фото читается в память, разбирается локально и не сохраняется
        data = await file.read(15_000_000)
        try:
            result = analyze_photo(data)
        except PhotoError as e:
            raise HTTPException(400, str(e)) from None
        finally:
            del data
        if result.get("detected"):
            result["character"] = character_from_features(result["features"], style, name=name).model_dump()
        return result

    @app.get("/api/characters")
    def list_characters():
        return characters.list()

    @app.post("/api/characters")
    def create_character(body: Character):
        return characters.save(body.model_copy(update={"id": None, "created": None})).model_dump()

    @app.get("/api/characters/{cid}")
    def get_character(cid: str):
        ch = characters.get(cid)
        if not ch:
            raise HTTPException(404, "Персонаж не найден")
        return ch.model_dump()

    @app.put("/api/characters/{cid}")
    def put_character(cid: str, body: Character):
        old = characters.get(cid)
        if not old:
            raise HTTPException(404, "Персонаж не найден")
        return characters.save(body.model_copy(update={"id": cid, "created": old.created})).model_dump()

    @app.delete("/api/characters/{cid}")
    def delete_character(cid: str):
        if not characters.delete(cid):
            raise HTTPException(404, "Персонаж не найден")
        return {"ok": True}

    return app


def run() -> None:
    import uvicorn
    logging.basicConfig(level=logging.INFO)
    if not shutil.which("ffmpeg"):
        log.info("Системный ffmpeg не найден — будет использован imageio-ffmpeg")
    uvicorn.run(create_app(), host="127.0.0.1", port=8790, log_level="info")


if __name__ == "__main__":
    run()
