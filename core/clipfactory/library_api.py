"""Библиотеки ассетов: голоса Piper/Silero, клон голоса «Мой голос», музыка.

Вынесено из ``create_app``: 16 маршрутов с одним и тем же набором зависимостей —
настройки, каталог голосов, профили «Моего голоса», музыкальная библиотека и
папка данных. Фабрика возвращает ``APIRouter``, поэтому main.py только
подключает его одной строкой, как уже сделано для редактора и персонажей.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .myvoice import REC_EXT
from .tts import PiperTTS, voices_info
from .uploads import save_upload
from .voices import PREVIEW_TEXT, clamp_speed

# Отдаём трек с правильным типом; неизвестное расширение — поток байт, чтобы
# браузер не пытался отрисовать содержимое как HTML.
AUDIO_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".m4a": "audio/mp4",
               ".aac": "audio/aac", ".flac": "audio/flac"}


# Проверки живут на уровне модуля, а не внутри фабрики: те же самые 404 нужны
# маршрутам проектов и серий в main.py (`/api/series`, `PUT /api/projects/{pid}`),
# которые ссылаются на голоса и треки по id. Дублировать их в двух местах
# означало бы разъехавшиеся тексты ошибок.
def require_voice(voices, vid: str) -> None:
    """404, если такого голоса нет в каталоге."""
    if not voices.get(vid):
        raise HTTPException(404, "Нет такого голоса")


def require_track(music_lib, tid: str) -> None:
    """404, если такого трека нет в библиотеке."""
    if not music_lib.get(tid):
        raise HTTPException(404, "Нет такого трека")


def make_router(*, settings, voices, myvoice, music_lib, data: Path) -> APIRouter:
    router = APIRouter()

    # ---------- голоса Piper/Silero ----------
    @router.get("/api/voices")
    def list_voices():
        s = settings.load().tts
        return {**voices_info(s), "default_voice": s.default_voice, "default_speed": s.default_speed,
                "custom_model": s.piper_model, "catalog": voices.list()}

    @router.post("/api/voices/{vid}/download")
    def download_voice(vid: str):
        require_voice(voices, vid)
        return voices.start_download(vid)

    @router.delete("/api/voices/{vid}")
    def delete_voice(vid: str):
        require_voice(voices, vid)
        gone = voices.delete(vid)
        s = settings.load().tts
        if s.default_voice in gone:
            settings.update({"tts": {"default_voice": ""}})
        return {"ok": True, "removed": gone}

    @router.get("/api/voices/{vid}/preview.wav")
    def preview_voice(vid: str, speed: float = 1.0):
        require_voice(voices, vid)
        if not voices.installed(vid):
            raise HTTPException(409, "Голос ещё не скачан")
        tts_s = settings.load().tts
        v = voices.get(vid)
        if v.engine == "piper" and not PiperTTS(tts_s.piper_path, "")._cmd():
            raise HTTPException(409, "Piper не найден: установите piper или пакет piper-tts")
        need = voices.needs(v)
        if need:
            raise HTTPException(409, f"Для голосов Silero {need}")
        try:
            wav = voices.preview(vid, speed, lambda model, ls: PiperTTS(tts_s.piper_path, model, ls))
        except RuntimeError as e:
            raise HTTPException(500, str(e)) from None
        return FileResponse(wav, media_type="audio/wav")

    # ---------- «Мой голос»: клон тембра ----------
    @router.get("/api/myvoice")
    def myvoice_status():
        return {**myvoice.status(settings.load().myvoice.use_gpu), "use_gpu": settings.load().myvoice.use_gpu}

    @router.put("/api/myvoice/settings")
    def myvoice_settings(body: dict):
        patch = {k: body[k] for k in ("models_dir", "use_gpu") if k in body}
        if "models_dir" in patch and patch["models_dir"]:
            d = Path(str(patch["models_dir"])).expanduser()
            try:
                d.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise HTTPException(400, f"Не удалось создать папку: {e}") from None
        new = settings.update({"myvoice": patch})
        myvoice.set_models_dir(new.myvoice.models_dir or None)
        return myvoice_status()

    @router.post("/api/myvoice/model/download")
    def myvoice_download():
        return myvoice.start_download()

    @router.delete("/api/myvoice/model")
    def myvoice_delete_model():
        myvoice.delete_model()
        return myvoice_status()

    @router.post("/api/myvoice/profiles")
    async def myvoice_create(name: str = Form("Мой голос"), consent: bool = Form(False),
                             file: UploadFile = File(...)):
        if not consent:
            raise HTTPException(400, "Отметьте: «Это мой голос, или у меня есть разрешение владельца»")
        ext = Path(file.filename or "sample.webm").suffix.lower() or ".webm"
        if ext not in REC_EXT:
            raise HTTPException(400, "Образец: WAV, MP3, OGG, WEBM, M4A, AAC, FLAC или OPUS")
        tmp = data / "uploads" / f"voice_sample{ext}"
        # Потоковая запись с лимитом 50 МБ и 413 при превышении — общий приём из
        # uploads.py (был молчаливый обрез по срезу, файл портился).
        await save_upload(file, tmp, 50_000_000, "Образец голоса")
        try:
            prof = myvoice.create_profile(name, consent, tmp, settings.load().myvoice.use_gpu)
        except PermissionError as e:
            raise HTTPException(400, str(e)) from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from None
        finally:
            tmp.unlink(missing_ok=True)
        return prof.public()

    def must_profile(prof: str):
        """404, если профиля клонированного голоса нет."""
        if not myvoice.get(prof):
            raise HTTPException(404, "Нет такого профиля голоса")

    @router.delete("/api/myvoice/profiles/{prof}")
    def myvoice_delete(prof: str):
        must_profile(prof)
        myvoice.delete_profile(prof)
        return {"ok": True}

    @router.get("/api/myvoice/profiles/{prof}/sample.wav")
    def myvoice_sample(prof: str):
        must_profile(prof)
        return FileResponse(myvoice.sample_path(prof), media_type="audio/wav")

    @router.get("/api/myvoice/profiles/{prof}/preview.wav")
    def myvoice_preview(prof: str, voice: str, speed: float = 1.0):
        must_profile(prof)
        require_voice(voices, voice)
        s = settings.load()
        try:
            base = voices.engine(voice, speed, lambda model, ls: PiperTTS(s.tts.piper_path, model, ls))
            eng = myvoice.wrap(base, prof, s.myvoice.use_gpu)
            out = data / "voices" / ".preview" / f"mv_{prof}_{voice}_{clamp_speed(speed):.2f}.wav"
            if not out.is_file():
                eng.synthesize(PREVIEW_TEXT, out)
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from None
        return FileResponse(out, media_type="audio/wav")

    # ---------- музыкальная библиотека ----------
    @router.get("/api/music")
    def list_music():
        return music_lib.list()

    @router.post("/api/music/{tid}/download")
    def download_track(tid: str):
        require_track(music_lib, tid)
        return music_lib.start_download(tid)

    @router.delete("/api/music/{tid}")
    def delete_track(tid: str):
        require_track(music_lib, tid)
        music_lib.delete(tid)
        return {"ok": True}

    @router.get("/api/music/{tid}/preview")
    def preview_track(tid: str):
        require_track(music_lib, tid)
        try:
            path = music_lib.ensure(tid)
        except RuntimeError as e:
            raise HTTPException(502, str(e)) from None
        return FileResponse(path, media_type=AUDIO_TYPES.get(path.suffix.lower(), "application/octet-stream"))

    return router
