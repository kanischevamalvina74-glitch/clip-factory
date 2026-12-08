"""API «Моушн»: статус движков, шаблоны, пример на 3 секунды, «Пресеты моушна».

GET  /api/motion                 — движок из настроек, готовность HyperFrames/Remotion, Node.js, лицензии
GET  /api/motion/templates       — встроенные шаблоны
POST /api/motion/test            — нарисовать пример на 3 с; GET /api/motion/test — ход; /video — файл
GET  /api/motion/presets         — «Пресеты моушна» без лицензии (скачиваются только к пользователю)
POST /api/motion/presets/{id}    — скачать с согласием {"consent": true}; DELETE — удалить

Модули движков регистрируются на экране «Модули» (ставятся npm в <папка данных>/modules/node).
Выбор движка — в настройках: PUT /api/settings {"motion": {"engine": "hyperframes"|"remotion"|"off"}}.
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..config import SettingsStore
from ..modules import ModuleSpec, register_module
from . import presets
from .engines import (HYPERFRAMES_LICENSE_NOTE, NODE_DOCS, QUIET_ENV, REMOTION_LICENSE_NOTE, ensure_browser_marker,
                      engine_status, install_commands, node_problem)
from .pipeline import Motion
from .templates import CATALOG

LICENSES = {
    "hyperframes": {"name": "HyperFrames", "license": "Apache-2.0", "url": "https://github.com/heygen-com/hyperframes",
                    "note": HYPERFRAMES_LICENSE_NOTE},
    "remotion": {"name": "Remotion", "license": "Remotion License", "url": "https://www.remotion.dev/license",
                 "note": REMOTION_LICENSE_NOTE},
    "remocn": {"name": "Remocn", "license": "MIT", "url": "https://github.com/Remocn/remocn",
               "note": "Компоненты Remocn (MIT) работают поверх Remotion — на них действует лицензия Remotion."},
}


def register_modules(data_dir: Path, settings: SettingsStore, motion: Motion) -> None:
    """Движки «Моушн» на экране «Модули»: кнопка ставит пакеты npm и скачивает Chrome."""
    for k, v in QUIET_ENV.items():  # дочерние процессы движков — без телеметрии
        os.environ.setdefault(k, v)

    def spec(engine: str, name: str, purpose: str, size: str, docs: str, notes: list[str]) -> ModuleSpec:
        def ready() -> bool:
            st = engine_status(data_dir, engine, motion.finder.get(), settings.load().motion.browser_path)
            return bool(st["ready"])

        def requires():
            return node_problem(motion.finder.get(refresh=True), engine)

        def commands(dd: Path) -> list[list[str]]:
            own = bool(settings.load().motion.browser_path)
            return install_commands(dd, engine, motion.finder.get(), skip_browser=own)

        def after(dd: Path) -> None:
            ensure_browser_marker(dd, engine, motion.finder.get())

        return ModuleSpec(
            id=f"motion-{engine}", name=name, purpose=purpose, imports=[], size_hint=size, used_by=["Моушн"],
            docs_url=docs, check=ready, commands=commands, requires=requires, after_install=after, notes=notes,
            manual_steps=[f"Установите Node.js (LTS) с {NODE_DOCS} — вместе с ним ставится npm.",
                          "Нажмите «Проверить снова»: появится кнопка «Установить».",
                          "Или выполните команды ниже сами и нажмите «Проверить снова»."])

    register_module(spec(
        "hyperframes", "Моушн: HyperFrames",
        "Анимированные титры, заголовок-хук, концовка и переходы поверх ролика (HTML → видео в Chrome)",
        "≈ 250 МБ с браузером", "https://github.com/heygen-com/hyperframes",
        [HYPERFRAMES_LICENSE_NOTE, "Нужен Node.js 22.19+. Chrome для рендера скачивается при установке."]))
    register_module(spec(
        "remotion", "Моушн: Remotion + Remocn",
        "Второй движок «Моушн» на React: те же шаблоны, плюс компоненты Remocn (MIT) для своих сцен",
        "≈ 350 МБ с браузером", "https://www.remotion.dev/docs",
        [REMOTION_LICENSE_NOTE, "Нужен Node.js 18+. Chrome для рендера скачивается при установке."]))


class PresetFetch(BaseModel):
    consent: bool = False


def make_router(data_dir: Path, settings: SettingsStore, motion: Motion) -> APIRouter:
    router = APIRouter()
    register_modules(data_dir, settings, motion)

    @router.get("/api/motion")
    def motion_status(refresh: bool = False):
        return {**motion.status(settings.load().motion, refresh=refresh), "licenses": LICENSES,
                "templates": CATALOG, "test": motion.test_state()}

    @router.get("/api/motion/templates")
    def templates():
        return CATALOG

    @router.post("/api/motion/test")
    def test_start():
        try:
            return motion.start_test(settings.load())
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from None

    @router.get("/api/motion/test")
    def test_state():
        return motion.test_state()

    @router.get("/api/motion/test/video")
    def test_video():
        p = motion.test_video()
        if motion.test_state()["status"] != "done" or not p.is_file():
            raise HTTPException(404, "Пример ещё не готов")
        return FileResponse(p, media_type="video/mp4")

    @router.get("/api/motion/presets")
    def presets_list():
        return {"notice": presets.NOTICE, "items": presets.status(data_dir)}

    @router.post("/api/motion/presets/{sid}")
    def presets_fetch(sid: str, body: PresetFetch):
        try:
            return presets.fetch(data_dir, sid, body.consent)
        except KeyError:
            raise HTTPException(404, "Неизвестный пресет") from None
        except PermissionError as e:
            raise HTTPException(400, str(e)) from None
        except RuntimeError as e:
            raise HTTPException(502, str(e)) from None

    @router.delete("/api/motion/presets/{sid}")
    def presets_remove(sid: str):
        try:
            presets.remove(data_dir, sid)
        except KeyError:
            raise HTTPException(404, "Неизвестный пресет") from None
        return {"items": presets.status(data_dir)}

    return router
