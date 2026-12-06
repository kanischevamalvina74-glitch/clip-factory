"""Мастер первого запуска: что готово, скачивание модели Ollama, отметка «мастер пройден».

Мастер показывается, пока в настройках нет ui.first_run_done и нет ни одной серии
(старые пользователи с проектами его не видят).
"""
from __future__ import annotations

import json
import shutil
import threading
from typing import Callable, Optional

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .llm import _is_local, test_connection

# Piper, свободная лицензия: годится и для коммерческих роликов, ставится без PyTorch.
RECOMMENDED_VOICE = "ru_RU-denis-medium"


class OllamaPull:
    """Фоновое `ollama pull` через HTTP API Ollama (/api/pull, поток NDJSON)."""

    def __init__(self, client_factory: Optional[Callable[[str], httpx.Client]] = None):
        self._lock = threading.Lock()
        self._state: dict = {"status": "idle", "model": "", "progress": 0.0, "message": "", "error": None}
        self._client_factory = client_factory or (
            lambda url: httpx.Client(timeout=httpx.Timeout(30, read=None), trust_env=not _is_local(url)))

    def state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def _set(self, **kw) -> None:
        with self._lock:
            self._state.update(kw)

    def start(self, base_url: str, model: str) -> dict:
        with self._lock:
            if self._state["status"] == "downloading":
                return dict(self._state)
            self._state = {"status": "downloading", "model": model, "progress": 0.0,
                           "message": "Подключаюсь к Ollama…", "error": None}
        threading.Thread(target=self.run, args=(base_url, model), daemon=True).start()
        return self.state()

    def run(self, base_url: str, model: str) -> dict:
        url = base_url.rstrip("/") + "/api/pull"
        try:
            with self._client_factory(base_url) as c, c.stream("POST", url, json={"model": model, "stream": True}) as r:
                if r.status_code != 200:
                    raise RuntimeError(f"Ollama ответила {r.status_code}")
                for line in r.iter_lines():
                    if not line.strip():
                        continue
                    ev = json.loads(line)
                    if ev.get("error"):
                        raise RuntimeError(str(ev["error"]))
                    total, done = ev.get("total") or 0, ev.get("completed") or 0
                    upd: dict = {"message": str(ev.get("status", ""))}
                    if total:
                        upd["progress"] = round(min(1.0, done / total), 4)
                    self._set(**upd)
                    if ev.get("status") == "success":
                        self._set(status="done", progress=1.0, message="Модель скачана")
                        return self.state()
            raise RuntimeError("Ollama оборвала загрузку")
        except httpx.HTTPError as e:
            self._set(status="error", error=f"Ollama недоступна: {type(e).__name__}")
        except Exception as e:  # noqa: BLE001 — показываем пользователю любую причину
            self._set(status="error", error=str(e) or type(e).__name__)
        return self.state()


class PullIn(BaseModel):
    model: Optional[str] = Field(None, max_length=200)


def make_router(*, settings, store, voices, keys, pull: Optional[OllamaPull] = None) -> APIRouter:
    router = APIRouter()
    puller = pull or OllamaPull()

    def done() -> bool:
        return settings.load().ui.first_run_done or bool(store.list_series())

    @router.get("/api/setup/status")
    def status(check_llm: bool = True):
        s = settings.load()
        catalog = voices.list()
        installed = [v["id"] for v in catalog if v["installed"]]
        rec = next((v for v in catalog if v["id"] == RECOMMENDED_VOICE), None)
        llm = {"provider": s.llm.provider,
               "model": s.llm.ollama_model if s.llm.provider == "ollama" else None}
        if check_llm:
            llm.update(test_connection(s.llm, keys))
        return {
            "done": done(),
            "llm": llm,
            "voice": {"default_voice": s.tts.default_voice, "installed": installed,
                      "recommended": rec and {"id": rec["id"], "name": rec["name"], "size_bytes": rec["size_bytes"],
                                              "installed": rec["installed"], "download": rec["download"]}},
            "ffmpeg": bool(shutil.which("ffmpeg")),
        }

    @router.post("/api/setup/done")
    def mark_done():
        settings.update({"ui": {"first_run_done": True}})
        return {"ok": True}

    @router.post("/api/llm/pull")
    def start_pull(body: Optional[PullIn] = None):
        s = settings.load().llm
        if s.provider != "ollama":
            raise HTTPException(409, "Скачивание модели нужно только для Ollama")
        return puller.start(s.ollama_base_url, (body and body.model) or s.ollama_model)

    @router.get("/api/llm/pull")
    def pull_state():
        return puller.state()

    return router
