"""Сохранённые персонажи: по JSON-файлу на персонажа в папке данных пользователя (characters/)."""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from .model import Character


class CharacterStore:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir) / "characters"
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, cid: str) -> Path:
        if not cid or not cid.isalnum():
            raise KeyError(cid)
        return self.dir / f"{cid}.json"

    def list(self) -> list[dict]:
        out = []
        for p in self.dir.glob("*.json"):
            try:
                out.append(Character.model_validate_json(p.read_text("utf-8")).model_dump())
            except Exception:
                continue
        return sorted(out, key=lambda c: c.get("updated") or 0, reverse=True)

    def get(self, cid: str) -> Optional[Character]:
        try:
            p = self._path(cid)
        except KeyError:
            return None
        if not p.is_file():
            return None
        try:
            return Character.model_validate_json(p.read_text("utf-8"))
        except Exception:
            return None

    def save(self, ch: Character) -> Character:
        now = time.time()
        with self._lock:
            if not ch.id or not self.get(ch.id):
                ch = ch.model_copy(update={"id": ch.id if ch.id and ch.id.isalnum() else uuid.uuid4().hex[:12],
                                           "created": ch.created or now})
            ch = ch.model_copy(update={"updated": now})
            p = self._path(ch.id)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(ch.model_dump_json(indent=2), "utf-8")
            os.replace(tmp, p)
        return ch

    def delete(self, cid: str) -> bool:
        try:
            p = self._path(cid)
        except KeyError:
            return False
        if p.is_file():
            p.unlink()
            return True
        return False
