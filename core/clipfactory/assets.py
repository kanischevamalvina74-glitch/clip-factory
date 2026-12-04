"""Скачивание каталожных ресурсов (голоса, музыка) в папку данных с прогрессом и проверкой.

Каждый ресурс — набор файлов с ожидаемым размером и контрольной суммой (md5 или sha256).
Загрузка идёт в фоне в отдельном потоке, файл пишется во временный *.part и
переименовывается только после проверки. Докачка не поддерживается — при ошибке
временный файл удаляется и загрузку можно начать заново.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import httpx

CHUNK = 256 * 1024


@dataclass
class AssetFile:
    url: str                       # абсолютный URL или путь относительно base_url каталога
    name: str                      # имя файла в папке ресурса
    size: Optional[int] = None     # ожидаемый размер в байтах
    md5: Optional[str] = None
    sha256: Optional[str] = None
    is_json: bool = False          # проверить, что файл — корректный JSON


@dataclass
class DownloadState:
    status: str = "idle"           # idle | downloading | done | error
    progress: float = 0.0
    error: Optional[str] = None
    done_bytes: int = 0
    total_bytes: int = 0

    def public(self) -> dict:
        return {"status": self.status, "progress": round(self.progress, 3), "error": self.error,
                "done_bytes": self.done_bytes, "total_bytes": self.total_bytes}


class DownloadError(RuntimeError):
    pass


def file_digest(path: Path, algo: str) -> str:
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


class Downloader:
    """Фоновые загрузки по ключу (id ресурса). Один ресурс качается не более одного раза одновременно."""

    def __init__(self, timeout: float = 60.0, client_factory: Optional[Callable[[], httpx.Client]] = None):
        self.timeout = timeout
        self._client_factory = client_factory
        self._states: dict[str, DownloadState] = {}
        self._lock = threading.Lock()

    def state(self, key: str) -> DownloadState:
        with self._lock:
            return self._states.get(key) or DownloadState()

    def _set(self, key: str, **kw) -> None:
        with self._lock:
            st = self._states.setdefault(key, DownloadState())
            for k, v in kw.items():
                setattr(st, k, v)

    def start(self, key: str, files: list[AssetFile], dest: Path, base_url: str = "") -> DownloadState:
        with self._lock:
            st = self._states.get(key)
            if st and st.status == "downloading":
                return st
            self._states[key] = DownloadState(status="downloading",
                                              total_bytes=sum(f.size or 0 for f in files))
        threading.Thread(target=self._run_safe, args=(key, files, dest, base_url), daemon=True,
                         name=f"cf-dl-{key}").start()
        return self.state(key)

    def run(self, key: str, files: list[AssetFile], dest: Path, base_url: str = "") -> DownloadState:
        """Синхронная загрузка (используется в фоне и в тестах)."""
        self._set(key, status="downloading", progress=0.0, error=None, done_bytes=0,
                  total_bytes=sum(f.size or 0 for f in files))
        self._run_safe(key, files, dest, base_url)
        return self.state(key)

    def _run_safe(self, key: str, files: list[AssetFile], dest: Path, base_url: str) -> None:
        try:
            self._download(key, files, Path(dest), base_url)
            self._set(key, status="done", progress=1.0, error=None)
        except Exception as e:  # noqa: BLE001
            self._set(key, status="error", error=str(e)[:300])

    def _client(self) -> httpx.Client:
        if self._client_factory:
            return self._client_factory()
        return httpx.Client(timeout=self.timeout, follow_redirects=True,
                            headers={"User-Agent": "ClipFactory/0.1 (+local app)"})

    def _download(self, key: str, files: list[AssetFile], dest: Path, base_url: str) -> None:
        dest.mkdir(parents=True, exist_ok=True)
        total = sum(f.size or 0 for f in files)
        done = 0
        with self._client() as client:
            for af in files:
                url = af.url if af.url.startswith(("http://", "https://")) else base_url.rstrip("/") + "/" + af.url
                final = dest / af.name
                part = dest / (af.name + ".part")
                try:
                    with client.stream("GET", url) as r:
                        if r.status_code != 200:
                            raise DownloadError(f"Сервер ответил {r.status_code} для {af.name}")
                        with open(part, "wb") as out:
                            got = 0
                            for chunk in r.iter_bytes(CHUNK):
                                out.write(chunk)
                                got += len(chunk)
                                if af.size and got > af.size:
                                    raise DownloadError(f"{af.name}: файл больше ожидаемого")
                                cur = done + got
                                self._set(key, done_bytes=cur,
                                          progress=min(0.99, cur / total) if total else 0.0)
                    self._verify(af, part)
                    os.replace(part, final)
                    if af.sha256 is None:
                        # контрольная сумма не известна заранее — сохраняем после первой загрузки
                        (dest / (af.name + ".sha256")).write_text(file_digest(final, "sha256"), "utf-8")
                except BaseException:
                    part.unlink(missing_ok=True)
                    raise
                done += af.size or final.stat().st_size

    @staticmethod
    def _verify(af: AssetFile, path: Path) -> None:
        size = path.stat().st_size
        if af.size is not None and size != af.size:
            raise DownloadError(f"{af.name}: размер {size} вместо {af.size} байт")
        if af.md5 and file_digest(path, "md5") != af.md5:
            raise DownloadError(f"{af.name}: не совпала контрольная сумма md5")
        if af.sha256 and file_digest(path, "sha256") != af.sha256:
            raise DownloadError(f"{af.name}: не совпала контрольная сумма sha256")
        if af.is_json:
            try:
                json.loads(path.read_text("utf-8"))
            except Exception:
                raise DownloadError(f"{af.name}: повреждённый JSON") from None
