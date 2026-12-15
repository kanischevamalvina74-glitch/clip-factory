"""HTTP API ядра Clip Factory (FastAPI, 127.0.0.1:8790)."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import socket
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional, cast

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field, ValidationError

from . import __version__, templates_lib
from .config import ProjectAudio, ProjectLive, SettingsStore, TTSSettings, default_data_dir
from .llm import LLMClient, LLMError, list_ollama_models, make_client, test_connection
from .product import PRODUCT
from .render import FPS, preview_png, render_video
from .edit import ProjectEdit
from .scenes_layouts import allow_image_dir
from .script import IMAGE_EXTS, Script, clean_text, generate_script, human_error, revise_script
from .hook import apply_hook, check_hook, check_script, suggest_hooks
from . import accounts as acc
from .blobs import is_ref as is_blob_ref
from .store import LEASE_S, OWNER, Store
from .music import MusicLibrary
from .modules import ensure_on_path, make_router as modules_router
from .asr import LocalWhisper, WordTimer, make_router as asr_router
from .myvoice import REC_EXT, MyVoice, Recordings
from .tts import make_tts
# UPLOAD_CHUNK реэкспортируется: на него опирается tests/test_uploads.py.
from .uploads import UPLOAD_CHUNK, read_upload, save_upload  # noqa: F401
from .voices import VoiceManager, clamp_speed, length_scale
from .character.animate import CharacterUse
from .broll import StockVideo
from .translate import LANG_TAGS, LANGS, langs_public, translate_script
from .editor_api import make_router as editor_router, rendered_meta
from .library_api import make_router as library_router, require_track, require_voice
from .setup_api import make_router as setup_router
from . import remote as rmt
from .character.assemble import character_svg
from .character.model import Arm, Character, HandId, Pose, catalog_info
from .character.photo import PhotoError, analyze as analyze_photo, character_from_features
from .character.store import CharacterStore
from .cloud import CloudHTTP
from .keystore import SecretStore
from .live.api import make_router as live_router
from .live.catalog import LiveModels
from .live.gpu import GpuCache
from .live.pipeline import LivePipeline
from .live.vram import STALE_LIBS_MESSAGE, Cancelled, LiveUnavailable, broken_libs
from .motion.api import make_router as motion_router
from .motion.layout import capture as motion_capture
from .motion.pipeline import Motion
from .motion.render import MotionCancelled
from .storyboard.api import make_router as storyboard_router
from .storyboard.timing import max_tempo

log = logging.getLogger("clipfactory")


class TranslateIn(BaseModel):
    lang: str = Field(..., pattern=r"^[a-z]{2}$")
    voice: Optional[str] = None  # None — голос языка по умолчанию; "none" — без озвучки


class SeriesIn(BaseModel):
    theme: str = Field(..., min_length=2, max_length=500)
    count: int = Field(3, ge=1, le=20)
    length_s: int = Field(30, ge=8, le=90)
    voice: Optional[str] = None
    character: Optional[dict] = None  # CharacterUse для всех роликов серии
    auto_render: bool = False
    template_id: Optional[str] = Field(None, max_length=40)  # шаблон ролика из галереи (страница «Шаблоны»)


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
    live: Optional[dict] = None  # частичное обновление ProjectLive («Живые сцены»)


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
            # cast оправдан: принадлежность HandId проверена тут же
            return Arm(a.upper, a.fore, cast(HandId, a.hand) if a.hand in ("rest", "point", "open") else "rest")
        return Pose(eye_open=self.eye_open, mouth=self.mouth, head_rot=self.head_rot, head_dy=self.head_dy,
                    arm_l=arm(self.arm_l), arm_r=arm(self.arm_r))


class SvgIn(BaseModel):
    character: Character
    pose: PoseIn = PoseIn()



PREVIEW_FPS = 15  # быстрый предпросмотр редактора: малое разрешение и 15 кадров/с




def resolve_voice(audio: ProjectAudio, tts: TTSSettings, voices: VoiceManager):
    """Движок озвучки для проекта или None. Ошибка, если выбран голос из каталога, а он не скачан."""
    vid = audio.voice_id
    if vid is None:
        if tts.engine != "piper":
            return None
        vid = tts.default_voice or "custom"
    if vid in ("none", "recorded"):
        return None
    speed = clamp_speed(audio.voice_speed if audio.voice_speed is not None else tts.default_speed)
    if vid == "custom":
        engine = make_tts(TTSSettings(**{**tts.model_dump(), "engine": "piper"}), length_scale=length_scale(speed))
        return engine if engine.available() else None
    if not voices.get(vid):
        raise RuntimeError("Голос не найден в каталоге: выберите другой в «Голосах»")
    engine = voices.engine(vid, speed, lambda model, ls: make_tts(tts, model=model, length_scale=ls))
    if not engine.available():
        if getattr(engine, "name", "") == "piper":
            raise RuntimeError("Piper не найден: установите piper или пакет piper-tts")
        raise RuntimeError("Движок озвучки недоступен")
    return engine


def resolve_music(audio: ProjectAudio, project: dict, library: MusicLibrary) -> Optional[Path]:
    src = audio.music_source or ("upload" if project.get("music_path") else "none")
    if src == "library" and audio.music_id:
        return library.ensure(audio.music_id)
    if src == "upload" and project.get("music_path"):
        return Path(project["music_path"])
    return None


class RegenerateIn(BaseModel):
    hint: Optional[str] = Field(None, max_length=300)


class HookIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=160)
    voiceover: Optional[str] = Field(None, max_length=600)
    lang: Optional[str] = Field(None, pattern=r"^[a-z]{2}$")


class ChatIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)


def project_lang(p: dict) -> str:
    """Язык ролика (монтаж → lang); у старых роликов — русский."""
    return (p.get("edit") or {}).get("lang") or "ru"


def render_threads() -> int:
    """Сколько рендеров идёт одновременно в одном процессе (CLIPFACTORY_RENDER_THREADS, 1–8)."""
    try:
        return max(1, min(8, int(os.environ.get("CLIPFACTORY_RENDER_THREADS", "1"))))
    except ValueError:
        return 1


class AuthIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)
    name: str = Field("", max_length=100)


def create_app(data_dir: Optional[Path] = None, llm_factory: Optional[Callable[[], LLMClient]] = None,
               start_worker: bool = True, render_scale: float = 1.0, voices: Optional[VoiceManager] = None,
               music_lib: Optional[MusicLibrary] = None, myvoice: Optional[MyVoice] = None,
               keystore: Optional[SecretStore] = None, gpu: Optional[GpuCache] = None,
               live_models: Optional[LiveModels] = None, cloud_http: Optional[CloudHTTP] = None,
               live_pipeline: Optional[LivePipeline] = None, webmusic=None, stock=None,
               preview_scale: float = 0.34, ollama_pull=None, module_installer=None,
               local_whisper: Optional[LocalWhisper] = None, worker_mode: bool = False,
               lease_s: float = LEASE_S, motion: Optional[Motion] = None,
               lan_server: Optional[rmt.LanServer] = None, remote_net=None) -> FastAPI:
    """worker_mode=True — приложение для отдельного процесса рендера (`python -m clipfactory worker`):
    не трогает незавершённые генерации процесса API и не запускает свой воркер."""
    data = Path(data_dir or default_data_dir())
    # доп. модули (PyTorch) из папки данных — до проверок наличия; отложенную установку (python.pending)
    # переносит только основное ядро, не отдельный воркер
    ensure_on_path(data, apply_pending_install=not worker_mode)
    (data / "renders").mkdir(parents=True, exist_ok=True)
    (data / "uploads").mkdir(parents=True, exist_ok=True)
    allow_image_dir(data / "uploads")  # картинки карточек «Сетки карточек» читаются только отсюда
    settings = SettingsStore(data)
    store = Store(data / "clipfactory.sqlite3", recover=not worker_mode)
    voices = voices or VoiceManager(data)
    music_lib = music_lib or MusicLibrary(data)
    characters = CharacterStore(data)
    myvoice = myvoice or MyVoice(data)
    myvoice.set_models_dir(settings.load().myvoice.models_dir or None)
    recordings = Recordings(data)
    gen_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="cf-gen")
    wake = threading.Event()
    keystore = keystore or SecretStore(data)
    gpu = gpu or GpuCache()
    live_models = live_models or LiveModels(data)
    cloud_http = cloud_http or CloudHTTP()
    live = live_pipeline or LivePipeline(data, live_models, gpu, keystore.get, lambda: settings.load().cloud, cloud_http)
    groq_pick: dict = {}
    local_whisper = local_whisper or LocalWhisper(data / "models" / "whisper")

    def word_timer(language: str = "ru") -> WordTimer:
        """Время слов субтитров по текущим настройкам: свой Whisper, затем Groq (если включён)."""
        st = settings.load()
        groq = None
        if st.cloud.whisper_captions and keystore.get("groq"):
            from .cloud import groq_words

            def groq(wav: Path, lang: str = "ru") -> list[dict]:
                return groq_words(cloud_http, keystore.get("groq"), wav, language=lang)
        return WordTimer(data / "cache" / "words", local_whisper, st.asr.local, st.asr.model, groq, language)

    if isinstance(live, LivePipeline):
        live.word_timer = word_timer
        # выбранный «портрет» персонажа (вкладка «Генерация») — референс кадров «Живых сцен»
        live.portrait_of = lambda ch: characters.portrait(getattr(ch, "id", None))

    def llm() -> LLMClient:
        if llm_factory:
            return llm_factory()
        s_llm = settings.load().llm
        if s_llm.provider == "groq" and not s_llm.groq_model:
            # модель не выбрана — берём актуальную из списка Groq (раз за запуск)
            if "model" not in groq_pick:
                from .cloud import GROQ_BASE, CloudError, list_chat_models
                from .llm import GROQ_DEFAULT_MODELS
                try:
                    ids = [m["id"] for m in list_chat_models(cloud_http, "Groq", GROQ_BASE, keystore.get("groq"))]
                    groq_pick["model"] = next((m for m in GROQ_DEFAULT_MODELS if m in ids), ids[0] if ids else "")
                except CloudError:
                    groq_pick["model"] = ""
            s_llm = s_llm.model_copy(update={"groq_model": groq_pick["model"]})
        return make_client(s_llm, keystore.get)

    app = FastAPI(title="Clip Factory Core", version=__version__)
    # «Доступ с телефона»: сервер в локальной сети и токены устройств (remote.py). Прослойка с токенами
    # добавляется ДО CORS, чтобы оказаться внутри неё: ответ 401 телефону тоже уходит с заголовками CORS.
    remote = rmt.RemoteAccess(data, lan_server if lan_server is not None else rmt.UvicornLan(lambda: app),
                              **({"net": remote_net} if remote_net else {}))
    if worker_mode:
        remote.lan = None
    app.state.remote = remote
    app.add_middleware(rmt.RemoteAuthMiddleware, remote=lambda: remote)
    origin_re = r"^(https?://(127\.0\.0\.1|localhost)(:\d+)?|tauri://localhost|https?://tauri\.localhost)$"
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=origin_re,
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
        use = CharacterUse.model_validate(use_raw)
        if use.partner_id:  # второй персонаж («Диалог двух персонажей»)
            use.partner = characters.get(use.partner_id)
        return ch, use
    app.state.myvoice = myvoice
    app.state.keystore = keystore
    app.state.live = live
    motion = motion or Motion(data)
    app.state.motion = motion
    # до роутера модулей: движки «Моушн» появляются на экране «Модули»
    app.include_router(motion_router(data, settings, motion))
    app.include_router(modules_router(data, module_installer))
    app.include_router(asr_router(local_whisper.models_dir, settings))
    app.include_router(live_router(settings, keystore, live_models, gpu, live, cloud_http))

    def has_voice(p: dict) -> bool:
        """Будет ли в ролике голос (для оценки длин сцен до рендера)."""
        audio = ProjectAudio.model_validate(p.get("audio") or {})
        if audio.voice_id == "recorded":
            return True
        try:
            return resolve_voice(audio, settings.load().tts, voices) is not None
        except Exception:  # noqa: BLE001 — голос не скачан: оцениваем без него
            return False

    ed_router, composer_for = editor_router(
        store=store, settings=settings, llm=llm, characters=characters, music_lib=music_lib, data=data,
        resolve_music=lambda audio, p: resolve_music(audio, p, music_lib), has_voice=has_voice,
        webmusic=webmusic, stock=stock or StockVideo(data, keystore))
    app.include_router(ed_router)
    app.state.composer_for = composer_for

    # ---------- worker ----------
    def run_job(job: dict, lost: Callable[[], bool] = lambda: False) -> None:
        """lost() — аренду задачи потеряли (её вернули в очередь): рендер бросаем и ничего не пишем."""
        jid, pid = job["id"], job["project_id"]
        p = store.get_project(pid)
        if not p or not p.get("script"):
            store.set_job(jid, status="error", error="Нет сценария")
            return
        store.set_job(jid, status="rendering", progress=0.0, stage=None, eta_s=None, notice=None)
        s = settings.load()
        preview = (job.get("kind") or "full") == "preview"
        out = store.preview_path(pid) if preview else data / "renders" / f"{pid}.mp4"
        last = [0.0]
        cancelled = lambda: lost() or store.cancel_requested(jid)  # noqa: E731
        base, share = [0.0], [1.0]

        def cb(f: float) -> None:
            if cancelled():
                raise Cancelled()
            g = base[0] + share[0] * f
            if g - last[0] >= 0.02 or f >= 1.0:
                last[0] = g
                store.set_job(jid, progress=round(g, 3))

        try:
            script = Script.model_validate(p["script"])
            audio = ProjectAudio.model_validate(p.get("audio") or {})
            live_cfg = ProjectLive.model_validate(p.get("live") or {})
            rec = None
            if audio.voice_id == "recorded":
                rec = recordings.for_render(pid, audio.recording_mode)
                if not rec:
                    raise RuntimeError("Нет записи голоса: запишите озвучку в шаге «Озвучка»")
            tts = resolve_voice(audio, s.tts, voices)
            if tts is not None and audio.voice_profile:
                tts = myvoice.wrap(tts, audio.voice_profile, s.myvoice.use_gpu)
            music = resolve_music(audio, p, music_lib)
            vol = audio.music_volume if audio.music_volume is not None else s.tts.music_volume
            extra: dict = {}
            edit = ProjectEdit.model_validate(p.get("edit") or {})
            # «Моушн»: слой поверх готового ролика; без модуля (нет Node/Chrome) — ролик как раньше + подсказка
            m_engine, m_why = (None, None) if preview else motion.check(s, edit)
            if m_why:
                store.set_job(jid, notice=m_why)
            m_caps = m_engine is not None and edit.motion.captions != "off" and edit.captions.enabled
            p_comp = p
            if m_caps:  # анимированные титры «Моушн» заменяют обычные субтитры формата
                p_comp = {**p, "edit": edit.model_copy(update={"captions": edit.captions.model_copy(
                    update={"enabled": False})}).model_dump()}
            composer = composer_for(p_comp, script) if edit.format else None
            tts2 = None
            if composer is not None and edit.format == "dialog" and edit.voice2_id and tts is not None:
                try:  # второй голос — для реплик второго персонажа
                    tts2 = resolve_voice(audio.model_copy(update={"voice_id": edit.voice2_id}), s.tts, voices)
                except RuntimeError as e:
                    store.set_job(jid, notice=f"Второй голос недоступен ({e}) — реплики озвучены первым голосом.")
            # раскадровка: на сколько ещё можно ускорить голос сцены, не выходя за предел скорости голосов
            fit_max = max_tempo(audio.voice_speed if audio.voice_speed is not None else s.tts.default_speed)
            render_notes: list[str] = []
            if live_cfg.mode == "live" and not preview:
                def live_cb(f: float, stage: str, eta) -> None:
                    store.set_job(jid, progress=round(f, 3), stage=stage, eta_s=None if eta is None else round(eta))
                try:
                    res = live.prepare(pid, script, live_cfg, tts=tts, recording=rec, voice_fit_max=fit_max,
                                       voice_key=json.dumps([audio.voice_id, audio.voice_speed, audio.voice_profile,
                                                             s.tts.default_voice, s.tts.default_speed,
                                                             s.tts.piper_model]),
                                       character=project_character(p), llm=safe_llm(), progress=live_cb,
                                       cancel=cancelled)
                    extra = {"backdrop": res.backdrop, "overlay": res.overlay}
                    rec, tts = res.recording, (None if res.recording else tts)
                    if res.notices:
                        store.set_job(jid, notice=" ".join(res.notices)[:1000])
                    base[0], share[0] = 0.85, 0.15
                    store.set_job(jid, stage="Сборка видео")
                except LiveUnavailable as e:
                    store.set_job(jid, notice=f"«Живые сцены» сейчас недоступны: {e} Ролик собран в обычном стиле — "
                                              "исправьте причину и нажмите «Повторить».", stage="Сборка видео")
                except Cancelled:
                    raise
                except Exception as e:  # noqa: BLE001 — без стека для человека
                    log.exception("live scenes failed")
                    if broken_libs(e):
                        msg = f"«Живые сцены» сейчас недоступны: {STALE_LIBS_MESSAGE} Ролик собран в обычном стиле."
                    else:
                        msg = ("«Живые сцены» не получились из-за внутренней ошибки (подробности — в журнале). "
                               "Ролик собран в обычном стиле. Нажмите «Повторить».")
                    store.set_job(jid, notice=msg, stage="Сборка видео")
            timer = None
            if composer is not None and not extra:
                timer = None if preview else word_timer(composer.edit.lang)
                extra = {"composer": composer, "tts2": tts2, "word_timer": timer if timer and timer.enabled else None}
            layout: dict = {}

            def on_layout(durations, spans, timed) -> None:
                layout.update(durations=durations, spans=spans, timed=timed)

            if m_engine:  # последняя четверть шкалы — слой «Моушн»
                share[0] *= 0.75
            render_args = dict(music=music, music_volume=vol, music_ducking=audio.music_ducking,
                               music_fade=audio.music_fade_s, music_start=audio.music_start_s,
                               scale=render_scale * (preview_scale if preview else 1.0),
                               fps=PREVIEW_FPS if preview else FPS, progress=cb,
                               character=project_character(p), recording=rec, voice_fit_max=fit_max,
                               notices=render_notes)
            if m_engine:
                with motion_capture(on_layout):
                    render_video(script, s.brand, out, tts=tts, **render_args, **extra)
            else:
                render_video(script, s.brand, out, tts=tts, **render_args, **extra)
            if m_engine and layout:
                base[0], share[0] = base[0] + share[0], 1.0 - (base[0] + share[0])
                store.set_job(jid, stage="Моушн")
                try:
                    motion.apply(m_engine, s, script, edit, out, layout["durations"], layout["spans"],
                                 layout["timed"], FPS, progress=cb, cancel=cancelled)
                except (Cancelled, MotionCancelled):
                    raise Cancelled() from None
                except Exception as e:  # noqa: BLE001 — ролик всё равно нужен
                    log.exception("motion layer failed")
                    note = f"«Моушн» не получился ({keystore.redact(str(e))[:300]}). Ролик собран без него."
                    if m_caps and composer is not None:  # титры были отданы «Моушн» — пересобираем с обычными
                        composer = composer_for(p, script)
                        if "composer" in extra:
                            extra["composer"] = composer
                        base[0], share[0] = 0.0, 1.0
                        store.set_job(jid, stage="Сборка видео")
                        render_notes.clear()  # заметки первой сборки повторятся
                        render_video(script, s.brand, out, tts=tts, **render_args, **extra)
                    store.set_job(jid, notice=note, stage=None)
            if render_notes:
                prev_note = (store.get_job(jid) or {}).get("notice")
                store.set_job(jid, notice=(((prev_note + " ") if prev_note else "") + " ".join(render_notes))[:1000])
            if timer is not None and timer.notices:
                note = " ".join(dict.fromkeys(timer.notices)) + " Время слов рассчитано приблизительно."
                prev_note = (store.get_job(jid) or {}).get("notice")
                store.set_job(jid, notice=((prev_note + " ") if prev_note else "") + note[:600])
            cur = store.get_project(pid)
            if not cur:  # ролик удалили, пока шёл рендер
                out.unlink(missing_ok=True)
                return
            fields: dict = {} if preview else {"video_path": str(out)}
            if not preview and store.blobs.enabled:  # веб-версия: готовый ролик — в S3, его видят все серверы
                old = store.video_path(pid)
                fields["video_path"] = store.blobs.put(out, f"videos/{pid}-{uuid.uuid4().hex[:10]}.mp4")
                if is_blob_ref(old):  # прошлая версия ролика в бакете больше не нужна
                    store.blobs.delete(old)
            if composer is not None and "composer" in extra:  # реальные длины сцен — для таймлайна
                cur_edit = ProjectEdit.model_validate(cur.get("edit") or {})
                fields["edit"] = cur_edit.model_copy(
                    update={"rendered": rendered_meta(script, p.get("audio") or {}, composer)}).model_dump()
            if lost():  # задачу уже ведёт другой воркер
                return
            if fields:
                store.update_project(pid, **fields)
            store.set_job(jid, status="done", progress=1.0, stage=None, eta_s=None)
        except Cancelled:
            if not lost():
                store.set_job(jid, status="cancelled", stage=None, eta_s=None)
        except Exception as e:  # noqa: BLE001
            log.exception("render failed")
            store.set_job(jid, status="error", error=keystore.redact(str(e))[:500])

    def safe_llm():
        try:
            return llm()
        except Exception:  # noqa: BLE001 — без LLM описания кадров будут по шаблону
            return None

    def run_claimed(job: dict, wid: str) -> None:
        """Рендер взятой задачи с пульсом аренды в отдельном потоке."""
        stop, lost = threading.Event(), threading.Event()

        def beat() -> None:
            while not stop.wait(max(0.05, lease_s / 3)):
                if not store.heartbeat(job["id"], wid, lease_s):
                    lost.set()
                    return
        t = threading.Thread(target=beat, name="cf-lease", daemon=True)
        t.start()
        try:
            run_job(job, lost.is_set)
        finally:
            stop.set()

    def work(wid: str, stop: threading.Event, threads: int = 1, kinds: Optional[list[str]] = None,
             idle: float = 1.0) -> list[threading.Thread]:
        """Запускает воркер рендера: threads потоков разбирают общую очередь, отдельный поток отмечает воркер
        живым и возвращает в очередь задачи упавших воркеров."""
        host, ppid = socket.gethostname(), os.getpid()
        store.worker_seen(wid, host, ppid, threads)

        def loop() -> None:
            while not stop.is_set():
                try:
                    job = store.claim(wid, lease_s, kinds)
                except store.transient as e:  # база занята другим процессом дольше busy_timeout
                    log.warning("claim failed: %s", e)
                    job = None
                if job:
                    run_claimed(job, wid)
                    store.worker_seen(wid, host, ppid, threads, done=1)
                    continue
                wake.wait(idle)
                wake.clear()

        def keeper() -> None:
            while not stop.wait(min(5.0, lease_s / 2)):
                try:
                    store.worker_seen(wid, host, ppid, threads)
                    store.reap()
                except store.transient as e:
                    log.warning("worker keeper: %s", e)

        ts = [threading.Thread(target=loop, name=f"cf-render-{i}", daemon=True) for i in range(max(1, threads))]
        ts.append(threading.Thread(target=keeper, name="cf-keeper", daemon=True))
        for t in ts:
            t.start()
        return ts

    app.state.work = work
    app.state.wake = wake
    app.state.store = store
    if start_worker and not worker_mode and os.environ.get("CLIPFACTORY_EXTERNAL_WORKERS") != "1":
        local_id = f"local-{socket.gethostname()}"
        store.release(local_id)  # прошлый запуск этого же процесса мог оборваться посреди рендера
        work(local_id, threading.Event(), threads=render_threads())

    def run_pending() -> list:
        out = []
        for j in iter(lambda: store.claim("test", lease_s), None):
            run_claimed(j, "test")
            out.append(j["id"])
        return out
    app.state.run_pending = run_pending

    def enqueue(pid: str, kind: str = "full") -> dict:
        existing = store.active_job(pid, kind)
        if existing:
            return existing
        job = store.enqueue(pid, kind)
        wake.set()
        return job

    def generate_into(pid: str, theme: str, length_s: int, variant: Optional[int], total: Optional[int],
                      auto_render: bool, hint: Optional[str] = None) -> None:
        if not store.get_project(pid):
            return
        try:
            # ролик по шаблону галереи: подсказка модели и шаблоны сцен после генерации
            tid = ((store.get_project(pid) or {}).get("edit") or {}).get("template_id")
            g = templates_lib.get(tid) if tid else None
            if g:
                hint = " ".join(x for x in (templates_lib.generation_hint(g), hint) if x)
            script = generate_script(llm(), theme, length_s, variant=variant, total=total, hint=hint)
            if g:
                script = templates_lib.apply_to_script(g, script)
            if not store.get_project(pid):  # удалили во время генерации
                return
            store.update_project(pid, title=script.title, script=script.model_dump(), state="draft", error=None)
            if auto_render:
                enqueue(pid)
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, (LLMError, ValueError)):
                log.exception("generation failed")
            else:
                log.warning("generation failed: %s", str(e)[:300])
            if store.get_project(pid):
                store.update_project(pid, state="error", error=human_error(e)[:500])

    def remove_project_files(pid: str) -> None:
        """Удаляет всё, что лежит на диске у ролика: видео, загруженную музыку, записи голоса."""
        (data / "renders" / f"{pid}.mp4").unlink(missing_ok=True)
        store.preview_path(pid).unlink(missing_ok=True)
        vp = store.video_path(pid)
        if is_blob_ref(vp):
            store.blobs.delete(vp)
            for f in (data / "renders" / "s3").glob(f"{pid}-*"):
                f.unlink(missing_ok=True)
        elif vp:
            try:
                path = Path(vp).resolve()
                if path.is_relative_to((data / "renders").resolve()):
                    path.unlink(missing_ok=True)
            except OSError:
                pass
        for f in (data / "uploads").glob(f"music_{pid}.*"):
            f.unlink(missing_ok=True)
        for f in (data / "uploads").glob(f"rec_{pid}_*"):
            f.unlink(missing_ok=True)
        for f in (data / "uploads" / "cards").glob(f"{pid}_*"):  # картинки карточек
            f.unlink(missing_ok=True)
        try:
            recordings.delete(pid)
        except ValueError:
            pass

    def drop_project(pid: str) -> None:
        remove_project_files(pid)
        store.delete_project(pid)

    def must(pid: str) -> dict:
        p = store.get_project(pid)
        if not p:
            raise HTTPException(404, "Проект не найден")
        return p

    # ---------- аккаунты (веб-версия, CLIPFACTORY_AUTH=1) ----------
    auth_on = acc.enabled() and not worker_mode
    accounts = acc.Accounts(store) if auth_on else None
    app.state.accounts = accounts
    if accounts is not None:
        remote.disabled_reason = "В веб-версии с аккаунтами доступ с телефона не нужен: откройте сайт в браузере"

    def remote_video(pid: str, kind: str):
        must(pid)
        if kind == "preview":
            return store.preview_path(pid)
        path = store.video_path(pid)
        return Path(path) if path and not is_blob_ref(path) else None

    app.include_router(rmt.make_router(remote, remote_video, lambda o: re.match(origin_re, o) is not None))
    open_paths = {"/api/health", "/api/auth/me", "/api/auth/login", "/api/auth/register", "/api/auth/logout"}

    def session_token(request: Request) -> Optional[str]:
        h = request.headers.get("authorization", "")
        return h[7:].strip() if h.lower().startswith("bearer ") else request.cookies.get(acc.COOKIE)

    if accounts is not None:
        @app.middleware("http")
        async def require_login(request: Request, call_next):
            path = request.url.path
            user = accounts.user_by_token(session_token(request))
            if user is None and request.method != "OPTIONS" and path.startswith("/api/") and path not in open_paths:
                return JSONResponse({"detail": "Войдите в аккаунт"}, status_code=401)
            t_owner = OWNER.set(user["id"] if user else None)
            t_user = acc.CURRENT.set(user)
            try:
                return await call_next(request)
            finally:
                acc.CURRENT.reset(t_user)
                OWNER.reset(t_owner)

    def admin_only() -> None:
        """Общие настройки сервера (модель, ключи API) меняет только администратор."""
        user = acc.CURRENT.get()
        if accounts is not None and not (user and user["admin"]):
            raise HTTPException(403, "Общие настройки меняет администратор")

    def with_session(user: dict) -> JSONResponse:
        assert accounts is not None
        token = accounts.new_session(user["id"])
        r = JSONResponse({"user": acc.public(user), "token": token})
        r.set_cookie(acc.COOKIE, token, max_age=acc.SESSION_TTL_S, httponly=True, samesite="lax",
                     secure=os.environ.get("CLIPFACTORY_COOKIE_SECURE") == "1")
        return r

    def auth_call(fn, *args):
        if accounts is None:
            raise HTTPException(404, "Вход выключен: это настольная версия")
        try:
            return fn(*args)
        except acc.AuthError as e:
            raise HTTPException(e.status, str(e)) from None

    @app.get("/api/auth/me")
    def auth_me():
        user = acc.CURRENT.get()
        return {"enabled": accounts is not None, "user": acc.public(user) if user else None,
                "signup": accounts is not None and (acc.signup_open() or accounts.count() == 0)}

    @app.post("/api/auth/register")
    def auth_register(body: AuthIn):
        return with_session(auth_call(lambda: accounts.register(body.email, body.password, body.name)))  # type: ignore[union-attr]

    @app.post("/api/auth/login")
    def auth_login(body: AuthIn):
        return with_session(auth_call(lambda: accounts.login(body.email, body.password)))  # type: ignore[union-attr]

    @app.post("/api/auth/logout")
    def auth_logout(request: Request):
        if accounts is not None:
            accounts.end_session(session_token(request))
        r = JSONResponse({"ok": True})
        r.delete_cookie(acc.COOKIE)
        return r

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
        admin_only()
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
        return test_connection(s.llm, keystore.get)

    @app.get("/api/llm/models")
    def models(base_url: Optional[str] = None):
        try:
            return {"models": list_ollama_models(base_url or settings.load().llm.ollama_base_url)}
        except LLMError as e:
            raise HTTPException(502, str(e)) from None

    @app.get("/api/templates")
    def templates():
        """Макеты сцен (все 17): базовые ИИ ставит сам, остальные — шаблоны роликов и монтаж."""
        return templates_lib.scene_layouts()

    scene_previews: dict[tuple, bytes] = {}

    @app.get("/api/templates/{tid}/preview.png")
    def scene_template_preview(tid: str, scale: float = 0.22):
        sc = templates_lib.scene_sample(tid)
        if sc is None:
            raise HTTPException(404, "Нет такого макета")
        scale = round(max(0.1, min(0.6, scale)), 2)
        brand = settings.load().brand
        key = (tid, scale, brand.model_dump_json())
        png = scene_previews.get(key)
        if png is None:
            png = preview_png(sc, brand, scale=scale, at=min(sc.duration_s - 0.05, 3.0))
            if len(scene_previews) > 64:
                scene_previews.clear()
            scene_previews[key] = png
        return Response(png, media_type="image/png", headers={"Cache-Control": "max-age=600"})

    app.include_router(library_router(settings=settings, voices=voices, myvoice=myvoice,
                                 music_lib=music_lib, data=data))
    app.include_router(setup_router(settings=settings, store=store, voices=voices, keys=keystore.get,
                                    pull=ollama_pull))
    @app.post("/api/brand/logo")
    async def upload_logo(file: UploadFile = File(...)):
        ext = Path(file.filename or "logo.png").suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            raise HTTPException(400, "Логотип: PNG, JPG или WEBP")
        dst = data / "uploads" / f"logo{ext}"
        await save_upload(file, dst, 10_000_000, "Логотип")
        settings.update({"brand": {"logo_path": str(dst)}})
        return settings.public()

    @app.post("/api/projects/{pid}/card-image")
    async def upload_card_image(pid: str, file: UploadFile = File(...)):
        """Картинка для карточки «Сетки карточек». Возвращает путь — его редактор кладёт в cards[i].image."""
        must(pid)
        ext = Path(file.filename or "card.png").suffix.lower()
        if ext not in IMAGE_EXTS:
            raise HTTPException(400, "Картинка карточки: PNG, JPG или WEBP")
        dst = data / "uploads" / "cards" / f"{pid}_{uuid.uuid4().hex[:16]}{ext}"
        await save_upload(file, dst, 15_000_000, "Картинка")
        try:
            from PIL import Image
            with Image.open(dst) as im:
                im.verify()
        except Exception:  # noqa: BLE001 — не картинка: удаляем и говорим по-человечески
            dst.unlink(missing_ok=True)
            raise HTTPException(400, "Файл не похож на картинку") from None
        return {"path": str(dst)}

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
            require_voice(voices, voice)
        char_use = None
        if body.character and body.character.get("character_id"):
            char_use = valid_use(body.character)
        g = templates_lib.get(body.template_id) if body.template_id else None
        if body.template_id and g is None:
            raise HTTPException(404, "Нет такого шаблона")
        sr = store.create_series(theme, body.count, body.length_s, voice)
        audio = {"voice_id": voice} if voice else None
        for i in range(body.count):
            p = store.create_project(title=f"{theme[:60]} · {i + 1}", theme=theme, series_id=sr["id"],
                                     state="generating", audio=audio, character=char_use, length_s=body.length_s)
            if g is not None:  # формат и субтитры шаблона — сразу, шаблоны сцен — после генерации сценария
                store.update_project(p["id"], edit=templates_lib.apply_to_edit(g, ProjectEdit()).model_dump())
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

    @app.post("/api/series/{sid}/render")
    def render_series(sid: str, only_missing: bool = True):
        """Пакетный рендер серии: ставит в очередь все ролики со сценарием (по умолчанию — ещё не готовые)."""
        if not store.get_series(sid):
            raise HTTPException(404, "Серия не найдена")
        queued, skipped = [], []
        for p in store.list_projects(sid):
            ready = store.has_video(p["id"])
            if not p.get("script") or (only_missing and ready):
                skipped.append(p["id"])
                continue
            queued.append(enqueue(p["id"])["id"])
        return {"queued": len(queued), "skipped": len(skipped), "jobs": queued}

    # ---------- перевод ----------
    def translate_into(pid: str, src_script: dict, lang: str) -> None:
        if not store.get_project(pid):
            return
        try:
            p = store.get_project(pid) or {}
            ed = ProjectEdit.model_validate(p.get("edit") or {})
            res = translate_script(llm(), Script.model_validate(src_script), lang, ed.cover.title,
                                   [st.text for st in ed.stickers])
            if not store.get_project(pid):
                return
            stickers = [st.model_copy(update={"text": t}) for st, t in zip(ed.stickers, res.stickers)]
            ed = ed.model_copy(update={"cover": ed.cover.model_copy(update={"title": res.cover_title}),
                                       "stickers": stickers})
            store.update_project(pid, title=f"{res.script.title[:110]} · {LANG_TAGS[lang]}",
                                 script=res.script.model_dump(), edit=ed.model_dump(), state="draft", error=None)
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, (LLMError, ValueError)):
                log.exception("translation failed")
            else:
                log.warning("translation failed: %s", str(e)[:300])
            if store.get_project(pid):
                store.update_project(pid, state="error", error=human_error(e)[:500])

    def translation_voice(body: TranslateIn) -> str:
        if body.lang not in LANGS:
            raise HTTPException(400, "Этот язык пока не поддерживается")
        voice = body.voice or LANGS[body.lang][2]
        if voice != "none":
            require_voice(voices, voice)
        return voice

    def copy_translated(p: dict, lang: str, voice: str, series_id: Optional[str]) -> dict:
        try:
            ed = ProjectEdit.model_validate(p.get("edit") or {})
        except ValidationError:
            ed = ProjectEdit()
        # время слов и раскладка рендера — от русской озвучки; второй голос диалога — русский
        ed = ed.model_copy(update={"rendered": None, "words": None, "voice2_id": None, "lang": lang,
                                   "source_id": p["id"]})
        audio = {**(p.get("audio") or {}), "voice_id": voice}
        title = f"{(p.get('title') or '')[:100]} · {LANG_TAGS[lang]}"
        np = store.create_project(title=title, theme=p.get("theme") or "", series_id=series_id, state="generating",
                                  audio=audio, character=p.get("character"), length_s=p.get("length_s"))
        store.update_project(np["id"], edit=ed.model_dump())
        for f in (data / "uploads").glob(f"music_{p['id']}.*"):  # свой трек — тот же
            shutil.copyfile(f, f.with_name(f"music_{np['id']}{f.suffix}"))
        gen_pool.submit(translate_into, np["id"], p["script"], lang)
        return store.get_project(np["id"]) or np

    @app.get("/api/translate/langs")
    def translate_langs():
        return {"langs": langs_public(), "voices": {k: voices.installed(v[2]) for k, v in LANGS.items()}}

    @app.post("/api/projects/{pid}/translate")
    def translate_project(pid: str, body: TranslateIn):
        p = store.get_project(pid)
        if not p:
            raise HTTPException(404, "Ролик не найден")
        if not p.get("script"):
            raise HTTPException(409, "Сначала нужен сценарий")
        voice = translation_voice(body)
        return copy_translated(p, body.lang, voice, p.get("series_id"))

    @app.post("/api/series/{sid}/translate")
    def translate_series(sid: str, body: TranslateIn):
        """Новая серия на другом языке: копии роликов со сценарием, перевод идёт в фоне."""
        sr = store.get_series(sid)
        if not sr:
            raise HTTPException(404, "Серия не найдена")
        voice = translation_voice(body)
        src = [p for p in store.list_projects(sid) if p.get("script")]
        if not src:
            raise HTTPException(409, "В серии нет готовых сценариев")
        theme = f"{sr['theme'][:480]} · {LANG_TAGS[body.lang]}"
        new = store.create_series(theme, len(src), sr.get("length_s") or 30, None if voice == "none" else voice)
        for p in src:
            copy_translated(store.get_project(p["id"]) or p, body.lang, voice, new["id"])
        return {**new, "projects": store.list_projects(new["id"]), "voice_installed":
                voice == "none" or voices.installed(voice)}

    @app.delete("/api/series/{sid}")
    def delete_series(sid: str):
        if not store.get_series(sid):
            raise HTTPException(404, "Серия не найдена")
        removed = 0
        for p in store.list_projects(sid):
            drop_project(p["id"])
            removed += 1
        store.delete_series(sid)
        return {"ok": True, "removed": removed}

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
        p = store.create_project(body.title or theme[:60], theme, state="generating", length_s=body.length_s)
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
            merged = {**(must(pid).get("audio") or {}), **body.audio}
            try:
                audio = ProjectAudio.model_validate(merged)
            except ValidationError as e:
                raise HTTPException(422, f"Неверные настройки звука: {e.errors()[0].get('msg')}") from None
            if audio.voice_id and audio.voice_id not in ("none", "custom", "recorded"):
                require_voice(voices, audio.voice_id)
            if audio.voice_profile and not myvoice.get(audio.voice_profile):
                raise HTTPException(404, "Нет такого профиля голоса")
            if audio.music_source == "library":
                if not audio.music_id:
                    raise HTTPException(422, "Выберите трек из библиотеки")
                require_track(music_lib, audio.music_id)
            fields["audio"] = audio.model_dump(exclude_none=True)
        if body.live is not None:
            merged = {**(must(pid).get("live") or {}), **body.live}
            try:
                fields["live"] = ProjectLive.model_validate(merged).model_dump()
            except ValidationError as e:
                raise HTTPException(422, f"Неверные настройки «Живых сцен»: {e.errors()[0].get('msg')}") from None
        if body.character is not None:
            merged = {**(must(pid).get("character") or {}), **body.character}
            # второй персонаж (partner_id) можно выбрать и при встроенном главном — для форматов редактора
            fields["character"] = valid_use(merged) if (merged.get("character_id") or merged.get("partner_id")) else {}
        return store.update_project(pid, **fields)

    @app.delete("/api/projects/{pid}")
    def delete_project(pid: str):
        p = must(pid)
        drop_project(pid)
        sid = p.get("series_id")
        if sid and store.get_series(sid):
            left = len(store.list_projects(sid))
            if left == 0:
                store.delete_series(sid)  # последний ролик — серия больше не нужна
            else:
                store.set_series_count(sid, left)
        return {"ok": True}

    @app.post("/api/projects/{pid}/regenerate")
    def regenerate(pid: str, body: Optional[RegenerateIn] = None):
        p = must(pid)
        if not p.get("theme"):
            raise HTTPException(400, "У проекта нет темы")
        if p.get("state") == "generating":
            raise HTTPException(409, "Сценарий уже пишется")
        if (job := store.active_job(pid)) and job["status"] == "rendering":
            raise HTTPException(409, "Идёт рендер: дождитесь окончания")
        hint = clean_text(body.hint, 300) if body and body.hint else None
        series = store.get_series(p["series_id"]) if p.get("series_id") else None
        length_s = p.get("length_s") or (series or {}).get("length_s") or 30
        variant = total = None
        if series:
            ids = [x["id"] for x in store.list_projects(series["id"])]
            total = len(ids)
            variant = ids.index(pid) + 1 if pid in ids else None
        # старый ролик больше не соответствует сценарию — удаляем видео и историю рендеров
        store.clear_jobs(pid)
        (data / "renders" / f"{pid}.mp4").unlink(missing_ok=True)
        if is_blob_ref(old := store.video_path(pid)):
            store.blobs.delete(old)
        store.update_project(pid, state="generating", error=None, video_path=None)
        gen_pool.submit(generate_into, pid, p["theme"], int(length_s), variant, total, False, hint)
        return store.get_project(pid)

    @app.post("/api/projects/{pid}/chat")
    def chat(pid: str, body: ChatIn):
        p = must(pid)
        if not p.get("script"):
            raise HTTPException(409, "Сценарий ещё не готов")
        try:
            lang = project_lang(p)
            new = revise_script(llm(), Script.model_validate(p["script"]), body.message, lang)
        except LLMError as e:
            raise HTTPException(502, human_error(e)) from None
        updated = store.update_project(pid, script=new.model_dump(), title=new.title, state="draft")
        return {"reply": f"Готово: {len(new.scenes)} сцен, ~{round(new.total_s)} с.", "project": updated}

    # ---------- хук первых 3 секунд ----------
    @app.post("/api/hook/check")
    def hook_check_text(body: HookIn):
        """Проверка ещё не сохранённого текста (редактор проверяет на лету)."""
        return check_hook(body.text, body.voiceover, body.lang)

    @app.get("/api/projects/{pid}/hook")
    def hook_check(pid: str):
        p = must(pid)
        if not p.get("script"):
            raise HTTPException(409, "Сценарий ещё не готов")
        return check_script(Script.model_validate(p["script"]), project_lang(p))

    @app.post("/api/projects/{pid}/hook/suggest")
    def hook_suggest(pid: str):
        p = must(pid)
        if not p.get("script"):
            raise HTTPException(409, "Сценарий ещё не готов")
        try:
            hooks = suggest_hooks(llm(), Script.model_validate(p["script"]), lang=project_lang(p))
        except LLMError as e:
            raise HTTPException(502, human_error(e)) from None
        return {"hooks": hooks}

    @app.post("/api/projects/{pid}/hook")
    def hook_apply(pid: str, body: HookIn):
        p = must(pid)
        if not p.get("script"):
            raise HTTPException(409, "Сценарий ещё не готов")
        job = store.active_job(pid)
        if job and job["status"] == "rendering":
            raise HTTPException(409, "Идёт рендер: дождитесь окончания")
        try:
            new = apply_hook(Script.model_validate(p["script"]), body.text, body.voiceover or "")
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        fields: dict = {"script": new.model_dump()}
        notice = None
        edit = ProjectEdit.model_validate(p.get("edit") or {})
        if edit.words:  # правленые слова субтитров первой сцены больше не совпадают с текстом
            fields["edit"] = edit.model_copy(update={"words": [w for w in edit.words if w.scene != 0] or None}
                                             ).model_dump()
            notice = "Правки слов субтитров в первой сцене сброшены: текст изменился."
        updated = store.update_project(pid, **fields)
        return {"project": updated, "hook": check_script(new, project_lang(p)), "notice": notice}

    @app.get("/api/projects/{pid}/scenes/{idx}/preview.png")
    def preview(pid: str, idx: int, scale: float = 0.4, t: Optional[float] = None):
        p = must(pid)
        if not p.get("script"):
            raise HTTPException(409, "Сценарий ещё не готов")
        script = Script.model_validate(p["script"])
        if not 0 <= idx < len(script.scenes):
            raise HTTPException(404, "Нет такой сцены")
        live_cfg = ProjectLive.model_validate(p.get("live") or {})
        bd = ov = None
        if live_cfg.mode == "live":
            vis = live.cached_visuals(pid, script, live_cfg, project_character(p))
            if vis and vis[idx].still:
                from .live.compose import LiveBackdrop, LiveOverlay
                bd, ov = LiveBackdrop(vis), LiveOverlay(vis, captions=False)
                ctx_w = int(1080 * max(0.1, min(1.0, scale))) // 2 * 2
                bd.bind(ctx_w, int(1920 * max(0.1, min(1.0, scale))) // 2 * 2, [])
        png = preview_png(script.scenes[idx], settings.load().brand, scale=max(0.1, min(1.0, scale)), at=t,
                          character=project_character(p), backdrop=bd, overlay=ov, index=idx)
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
        await save_upload(file, dst, 60_000_000, "Музыка")
        audio = {**(must(pid).get("audio") or {}), "music_source": "upload",
                 "music_name": Path(file.filename or dst.name).name[:120]}
        for k in ("music_license", "music_attribution", "music_page"):  # свой файл — без чужой атрибуции
            audio.pop(k, None)
        return store.update_project(pid, music_path=str(dst), audio=audio)

    @app.delete("/api/projects/{pid}/music")
    def delete_music(pid: str):
        p = must(pid)
        audio = {**(p.get("audio") or {}), "music_source": "none"}
        for k in ("music_name", "music_license", "music_attribution", "music_page"):
            audio.pop(k, None)
        return store.update_project(pid, music_path=None, audio=audio)

    # ---------- «Мой голос»: своя запись ----------
    def rec_key(key: str) -> str:
        try:
            Recordings.key_name(key)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return key

    @app.get("/api/projects/{pid}/recordings")
    def list_recordings(pid: str):
        must(pid)
        return recordings.list(pid)

    @app.post("/api/projects/{pid}/recordings/{key}")
    async def upload_recording(pid: str, key: str, file: UploadFile = File(...)):
        must(pid)
        rec_key(key)
        ext = Path(file.filename or "rec.webm").suffix.lower() or ".webm"
        if ext not in REC_EXT:
            raise HTTPException(400, "Запись: WAV, MP3, OGG, WEBM, M4A, AAC, FLAC или OPUS")
        tmp = data / "uploads" / f"rec_{pid}_{key}{ext}"
        await save_upload(file, tmp, 100_000_000, "Запись")
        try:
            dur = recordings.save(pid, key, tmp)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        finally:
            tmp.unlink(missing_ok=True)
        p = must(pid)
        audio = {**(p.get("audio") or {}), "voice_id": "recorded",
                 "recording_mode": "full" if key == "full" else "scenes"}
        store.update_project(pid, audio=audio)
        return {"duration_s": round(dur, 2), "recordings": recordings.list(pid), "project": store.get_project(pid)}

    @app.get("/api/projects/{pid}/recordings/{key}.wav")
    def get_recording(pid: str, key: str):
        must(pid)
        path = recordings.path(pid, rec_key(key))
        if not path:
            raise HTTPException(404, "Записи нет")
        return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.delete("/api/projects/{pid}/recordings/{key}")
    def delete_recording(pid: str, key: str):
        must(pid)
        recordings.delete(pid, rec_key(key))
        return recordings.list(pid)

    @app.post("/api/projects/{pid}/render")
    def render(pid: str, kind: str = "full"):
        p = must(pid)
        if not p.get("script"):
            raise HTTPException(409, "Сценарий ещё не готов")
        if kind not in ("full", "preview"):
            raise HTTPException(400, "kind: full или preview")
        return enqueue(pid, kind)

    @app.get("/api/projects/{pid}/video")
    def video(pid: str, kind: str = "full"):
        must(pid)
        if kind == "preview":
            prev = store.preview_path(pid)
            if not prev.is_file():
                raise HTTPException(404, "Предпросмотр ещё не готов")
            return FileResponse(prev, media_type="video/mp4", headers={"Cache-Control": "no-store"})
        path = store.video_path(pid)
        if is_blob_ref(path):  # веб-версия: файл в S3 — отдаём временную ссылку, а не гоним через сервер
            return RedirectResponse(store.blobs.url(path, f"clip-{pid}.mp4"), status_code=307)
        if not path or not Path(path).is_file():
            raise HTTPException(404, "Видео ещё не отрендерено")
        return FileResponse(path, media_type="video/mp4", filename=f"clip-{pid}.mp4")

    @app.get("/api/jobs")
    def jobs():
        return store.queue()

    @app.get("/api/workers")
    def workers():
        """Воркеры рендера, которые отмечались за сутки: живые ли, сколько потоков, какую задачу ведут."""
        ws = store.workers()
        queued = len(store._q("SELECT id FROM jobs WHERE status='queued'"))
        return {"workers": ws, "alive": sum(1 for w in ws if w["alive"]), "queued": queued}

    @app.post("/api/jobs/{jid}/cancel")
    def cancel_job(jid: str):
        job = store.cancel_job(jid)
        if not job:
            raise HTTPException(404, "Задача не найдена")
        return job

    # ---------- персонажи ----------
    def valid_use(raw: dict) -> dict:
        try:
            use = CharacterUse.model_validate(raw)
        except ValidationError as e:
            raise HTTPException(422, f"Неверные настройки персонажа: {e.errors()[0].get('msg')}") from None
        if use.character_id and not characters.get(use.character_id):
            raise HTTPException(404, "Персонаж не найден")
        if use.partner_id and not characters.get(use.partner_id):
            raise HTTPException(404, "Второй персонаж не найден")
        return use.model_dump()

    app.include_router(storyboard_router(store=store, settings=settings, llm=llm, characters=characters, data=data,
                                         voices=voices, valid_use=valid_use, enqueue=enqueue))

    @app.get("/api/character/catalog")
    def character_catalog():
        return catalog_info()

    @app.post("/api/character/svg")
    def character_render(body: SvgIn):
        return character_svg(body.character, body.pose.to_pose())

    @app.post("/api/character/from-photo")
    async def character_from_photo(file: UploadFile = File(...), style: str = "flat", name: Optional[str] = None):
        # фото читается в память, разбирается локально и не сохраняется
        data = await read_upload(file, 15_000_000, "Фото")
        try:
            result = analyze_photo(data)
        except PhotoError as e:
            raise HTTPException(400, str(e)) from None
        finally:
            del data
        if result.get("detected"):
            result["character"] = character_from_features(result["features"], style, name=name).resync_from_legacy().model_dump()
        return result

    from .character.api import character_router
    from .character.generate import CharGen
    char_gen = CharGen(data, characters, live, llm=safe_llm)
    app.state.char_gen = char_gen
    app.include_router(character_router(characters, char_gen))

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
    rmt.install_log_redaction()  # токены телефона в пути (/r/<token>/…) не попадают в журнал
    if not shutil.which("ffmpeg"):
        log.info("Системный ffmpeg не найден — будет использован imageio-ffmpeg")
    app = create_app()
    app.state.remote.apply()  # «Доступ с телефона» был включён — снова слушаем сеть
    uvicorn.run(app, host="127.0.0.1", port=8790, log_level="info")


if __name__ == "__main__":
    run()
