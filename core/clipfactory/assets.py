"""Скачивание каталожных ресурсов (голоса, музыка) в папку данных с прогрессом и проверкой.

Каждый ресурс — набор файлов с ожидаемым размером и контрольной суммой (md5 или sha256).
Загрузка идёт в фоне в отдельном потоке, файл пишется во временный *.part и
переименовывается только после проверки. Для больших файлов (``resumable=True``,
веса нейросетей «Живых сцен») *.part сохраняется при обрыве сети, и следующая загрузка
продолжает его с места остановки (HTTP Range). Если сервер Range не поддерживает —
файл качается заново. При несовпадении контрольной суммы *.part удаляется всегда.
Имя файла может содержать подпапку (``unet/model.safetensors``).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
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
    resumable: bool = False        # докачка *.part после обрыва (большие файлы)


@dataclass
class DownloadState:
    status: str = "idle"           # idle | downloading | done | error | cancelled
    progress: float = 0.0
    error: Optional[str] = None
    done_bytes: int = 0
    total_bytes: int = 0
    eta_s: Optional[float] = None  # оценка оставшегося времени по скорости этой загрузки
    speed_bps: Optional[float] = None
    started_at: float = 0.0
    start_bytes: int = -1          # сколько уже было на диске к началу (докачка не считается в скорость)

    def public(self) -> dict:
        return {"status": self.status, "progress": round(self.progress, 3), "error": self.error,
                "done_bytes": self.done_bytes, "total_bytes": self.total_bytes,
                "eta_s": None if self.eta_s is None else round(self.eta_s),
                "speed_bps": None if self.speed_bps is None else round(self.speed_bps)}


class DownloadError(RuntimeError):
    pass


class DownloadCancelled(DownloadError):
    """Загрузку отменили: недокачанный большой файл (*.part) остаётся для докачки."""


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
        self._cancel: set[str] = set()
        self._lock = threading.Lock()

    def state(self, key: str) -> DownloadState:
        with self._lock:
            return self._states.get(key) or DownloadState()

    def _set(self, key: str, **kw) -> None:
        with self._lock:
            st = self._states.setdefault(key, DownloadState())
            for k, v in kw.items():
                setattr(st, k, v)
            if "done_bytes" in kw and st.status == "downloading":
                now = time.time()
                if st.start_bytes < 0:
                    st.start_bytes, st.started_at = st.done_bytes, now
                dt, got = now - st.started_at, st.done_bytes - st.start_bytes
                if dt >= 2.0 and got > 0:
                    st.speed_bps = got / dt
                    st.eta_s = max(0.0, (st.total_bytes - st.done_bytes) / st.speed_bps) if st.total_bytes else None

    def cancel(self, key: str) -> DownloadState:
        """Просит остановить загрузку; скачанная часть больших файлов остаётся для докачки."""
        with self._lock:
            st = self._states.get(key)
            if st and st.status == "downloading":
                self._cancel.add(key)
        return self.state(key)

    def _check_cancel(self, key: str) -> None:
        with self._lock:
            if key in self._cancel:
                self._cancel.discard(key)
                raise DownloadCancelled("Загрузка отменена")

    def start(self, key: str, files: list[AssetFile], dest: Path, base_url: str = "") -> DownloadState:
        with self._lock:
            st = self._states.get(key)
            if st and st.status == "downloading":
                return st
            self._cancel.discard(key)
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
            self._set(key, status="done", progress=1.0, error=None, eta_s=0.0)
        except DownloadCancelled:
            self._set(key, status="cancelled", error=None, eta_s=None)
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
                self._check_cancel(key)
                url = af.url if af.url.startswith(("http://", "https://")) else base_url.rstrip("/") + "/" + af.url
                final = dest / af.name
                final.parent.mkdir(parents=True, exist_ok=True)
                part = final.with_name(final.name + ".part")
                if af.resumable and final.is_file() and af.size is not None and final.stat().st_size == af.size \
                        and (dest / (af.name + ".ok")).is_file():
                    done += af.size  # уже скачан и проверен
                    self._set(key, done_bytes=done, progress=min(0.99, done / total) if total else 0.0)
                    continue
                have = part.stat().st_size if (af.resumable and part.is_file()) else 0
                if af.resumable and af.size is not None and have > af.size:
                    part.unlink(missing_ok=True)
                    have = 0
                try:
                    headers = {"Range": f"bytes={have}-"} if have else {}
                    with client.stream("GET", url, headers=headers) as r:
                        if have and r.status_code == 206:
                            mode, got = "ab", have
                        elif r.status_code == 200:
                            mode, got = "wb", 0
                        elif have and r.status_code == 416 and af.size is not None and have == af.size:
                            mode, got = None, have  # уже докачан до конца
                        else:
                            raise DownloadError(f"Сервер ответил {r.status_code} для {af.name}")
                        if mode:
                            with open(part, mode) as out:
                                for chunk in r.iter_bytes(CHUNK):
                                    self._check_cancel(key)
                                    out.write(chunk)
                                    got += len(chunk)
                                    if af.size and got > af.size:
                                        raise DownloadError(f"{af.name}: файл больше ожидаемого")
                                    cur = done + got
                                    self._set(key, done_bytes=cur,
                                              progress=min(0.99, cur / total) if total else 0.0)
                    try:
                        self._verify(af, part)
                    except DownloadError:
                        part.unlink(missing_ok=True)  # битый файл не докачиваем
                        raise
                    os.replace(part, final)
                    if af.sha256 is None:
                        # контрольная сумма не известна заранее — сохраняем после первой загрузки
                        (dest / (af.name + ".sha256")).write_text(file_digest(final, "sha256"), "utf-8")
                    if af.resumable:
                        (dest / (af.name + ".ok")).write_text("ok", "utf-8")
                except BaseException:
                    if not af.resumable:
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
