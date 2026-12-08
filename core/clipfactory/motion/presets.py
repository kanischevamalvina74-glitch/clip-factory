"""«Пресеты моушна»: сторонние наборы приёмов моушн-дизайна — по желанию, только в папку данных.

У репозиториев remotion-dev/skills и delphi-ai/animate-skill на момент добавления НЕТ лицензии: их
текст и код в репозиторий Clip Factory не входят. Программа по явному согласию скачивает архив с
GitHub в <папка данных>/motion/presets/<id> для личного использования (почитать, дать своему агенту).
Ничего из скачанного не встраивается в ролики и не распространяется дальше.
"""
from __future__ import annotations

import io
import json
import shutil
import time
import zipfile
from pathlib import Path
from typing import Callable, Optional

import httpx

SOURCES: dict[str, dict] = {
    "remotion-dev": {
        "name": "Пресеты Remotion (remotion-dev)", "repo": "https://github.com/remotion-dev/skills",
        "zip": ["https://codeload.github.com/remotion-dev/skills/zip/refs/heads/main",
                "https://codeload.github.com/remotion-dev/skills/zip/refs/heads/master"],
    },
    "delphi-animate": {
        "name": "Пресеты анимации (delphi-ai)", "repo": "https://github.com/delphi-ai/animate-skill",
        "zip": ["https://codeload.github.com/delphi-ai/animate-skill/zip/refs/heads/main",
                "https://codeload.github.com/delphi-ai/animate-skill/zip/refs/heads/master"],
    },
}
NOTICE = ("У этого пресета нет лицензии: скачивается только на ваш компьютер для личного использования, "
          "в программу и ролики не встраивается и дальше не распространяется.")
MAX_BYTES = 30 * 1024 * 1024
MAX_FILES = 3000

Getter = Callable[[str], httpx.Response]


def presets_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "motion" / "presets"


def status(data_dir: Path) -> list[dict]:
    out = []
    for sid, src in SOURCES.items():
        d = presets_dir(data_dir) / sid
        meta: dict = {}
        try:
            meta = json.loads((d / ".clipfactory.json").read_text("utf-8"))
        except (OSError, ValueError):
            pass
        out.append({"id": sid, "name": src["name"], "repo": src["repo"], "license": None, "notice": NOTICE,
                    "downloaded": bool(meta), "fetched_at": meta.get("fetched_at"), "path": str(d) if meta else None})
    return out


def _default_get(url: str) -> httpx.Response:
    return httpx.get(url, timeout=60, follow_redirects=True)


def _safe_extract(zf: zipfile.ZipFile, dst: Path) -> int:
    """Распаковка без выхода за папку назначения; верхняя папка архива («repo-main/») срезается."""
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_BYTES:
        raise RuntimeError("Архив слишком большой")
    root = dst.resolve()
    n = 0
    for info in infos:
        parts = Path(info.filename).parts[1:]
        if not parts:
            continue
        target = (dst / Path(*parts)).resolve()
        if root not in target.parents:
            raise RuntimeError("Подозрительный путь в архиве")
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, open(target, "wb") as f:
            shutil.copyfileobj(src, f)
        n += 1
    return n


def fetch(data_dir: Path, sid: str, consent: bool, get: Optional[Getter] = None) -> dict:
    if sid not in SOURCES:
        raise KeyError(sid)
    if not consent:
        raise PermissionError("Подтвердите, что набор нужен только для личного использования: " + NOTICE)
    getter = get or _default_get
    last = ""
    for url in SOURCES[sid]["zip"]:
        try:
            r = getter(url)
        except httpx.HTTPError as e:
            last = str(e)
            continue
        if r.status_code == 200 and r.content:
            if len(r.content) > MAX_BYTES:
                raise RuntimeError("Архив слишком большой")
            dst = presets_dir(data_dir) / sid
            tmp = dst.with_name(sid + ".tmp")
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            try:
                with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
                    files = _safe_extract(zf, tmp)
            except (zipfile.BadZipFile, RuntimeError):
                shutil.rmtree(tmp, ignore_errors=True)
                raise
            (tmp / ".clipfactory.json").write_text(json.dumps(
                {"source": SOURCES[sid]["repo"], "url": url, "fetched_at": int(time.time()), "files": files,
                 "license": None, "personal_use_only": True}, ensure_ascii=False), "utf-8")
            shutil.rmtree(dst, ignore_errors=True)
            tmp.rename(dst)
            return next(s for s in status(data_dir) if s["id"] == sid)
        last = f"HTTP {r.status_code}"
    raise RuntimeError(f"Не удалось скачать {SOURCES[sid]['name']}: {last}")


def remove(data_dir: Path, sid: str) -> None:
    if sid not in SOURCES:
        raise KeyError(sid)
    shutil.rmtree(presets_dir(data_dir) / sid, ignore_errors=True)
