"""Сохранённые персонажи: по JSON-файлу на персонажа в папке данных пользователя (characters/).

Сгенерированные картинки персонажа («Генерация») лежат отдельно: characters/portraits/<id>/<вариант>.png
и index.json со списком вариантов и выбранным «портретом». Сам JSON персонажа они не трогают, поэтому
сохранение из редактора не может случайно сбросить выбранный портрет.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from .model import Character


MAX_VARIANTS = 24   # больше — самые старые невыбранные варианты удаляются


class CharacterStore:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir) / "characters"
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, cid: str) -> Path:
        if not cid or not cid.isalnum():
            raise KeyError(cid)
        return self.dir / f"{cid}.json"

    def _load(self, p: Path) -> Character:
        raw = p.read_text("utf-8")
        self._backup_v1(p, raw)
        return Character.model_validate_json(raw)

    def _backup_v1(self, p: Path, raw: str) -> None:
        """Файл модели v1 (до типов персонажей) один раз копируется в characters/backup-v1/ как есть."""
        try:
            ver = json.loads(raw).get("schema_version", 1)
        except (ValueError, AttributeError):
            return
        if isinstance(ver, int) and ver >= 2:
            return
        dst = self.dir / "backup-v1" / p.name
        if dst.exists():
            return
        try:
            dst.parent.mkdir(exist_ok=True)
            dst.write_text(raw, "utf-8")
        except OSError:
            pass

    def list(self) -> list[dict]:
        out = []
        for p in self.dir.glob("*.json"):
            try:
                out.append(self._load(p).model_dump())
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
            return self._load(p)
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
            if p.is_file():
                try:
                    self._backup_v1(p, p.read_text("utf-8"))
                except OSError:
                    pass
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
            shutil.rmtree(self._portraits(cid), ignore_errors=True)
            return True
        return False

    # ---------- сгенерированные варианты и «портрет» ----------
    def _portraits(self, cid: str) -> Path:
        if not cid or not cid.isalnum():
            raise KeyError(cid)
        return self.dir / "portraits" / cid

    def _index(self, cid: str) -> dict:
        p = self._portraits(cid) / "index.json"
        try:
            data = json.loads(p.read_text("utf-8"))
        except (OSError, ValueError):
            return {"selected": None, "variants": []}
        if not isinstance(data, dict) or not isinstance(data.get("variants"), list):
            return {"selected": None, "variants": []}
        return {"selected": data.get("selected"), "variants": [v for v in data["variants"] if isinstance(v, dict)]}

    def _write_index(self, cid: str, idx: dict) -> None:
        d = self._portraits(cid)
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "index.tmp"
        tmp.write_text(json.dumps(idx, ensure_ascii=False, indent=2), "utf-8")
        os.replace(tmp, d / "index.json")

    def portraits(self, cid: str) -> dict:
        """{"selected": id | None, "variants": [...]} — только варианты, у которых есть файл."""
        try:
            d = self._portraits(cid)
        except KeyError:
            return {"selected": None, "variants": []}
        idx = self._index(cid)
        vs = [v for v in idx["variants"] if str(v.get("id", "")).isalnum() and (d / f"{v['id']}.png").is_file()]
        sel = idx["selected"] if any(v["id"] == idx["selected"] for v in vs) else None
        return {"selected": sel, "variants": vs}

    def variant_path(self, cid: str, vid: str) -> Optional[Path]:
        if not vid or not vid.isalnum():
            return None
        try:
            p = self._portraits(cid) / f"{vid}.png"
        except KeyError:
            return None
        return p if p.is_file() else None

    def add_variant(self, cid: str, png: bytes, meta: dict) -> dict:
        """Сохраняет PNG варианта; meta — как он получен (описание, стиль, движок, seed)."""
        d = self._portraits(cid)
        d.mkdir(parents=True, exist_ok=True)
        vid = uuid.uuid4().hex[:12]
        tmp = d / f"{vid}.tmp"
        tmp.write_bytes(png)
        os.replace(tmp, d / f"{vid}.png")
        row = {**meta, "id": vid, "created": time.time()}
        with self._lock:
            idx = self._index(cid)
            idx["variants"].append(row)
            extra = len(idx["variants"]) - MAX_VARIANTS
            if extra > 0:
                old = [v for v in idx["variants"] if v.get("id") != idx["selected"]][:extra]
                for v in old:
                    (d / f"{v.get('id')}.png").unlink(missing_ok=True)
                gone = {v.get("id") for v in old}
                idx["variants"] = [v for v in idx["variants"] if v.get("id") not in gone]
            self._write_index(cid, idx)
        return row

    def select_portrait(self, cid: str, vid: Optional[str]) -> dict:
        """Выбирает вариант «портретом» (None — снять выбор). KeyError — нет такого варианта."""
        with self._lock:
            if vid is not None and not self.variant_path(cid, vid):
                raise KeyError(vid)
            idx = self._index(cid)
            idx["selected"] = vid
            self._write_index(cid, idx)
        return self.portraits(cid)

    def delete_variant(self, cid: str, vid: str) -> bool:
        p = self.variant_path(cid, vid)
        if not p:
            return False
        with self._lock:
            p.unlink(missing_ok=True)
            idx = self._index(cid)
            idx["variants"] = [v for v in idx["variants"] if v.get("id") != vid]
            if idx["selected"] == vid:
                idx["selected"] = None
            self._write_index(cid, idx)
        return True

    def portrait(self, cid: Optional[str]) -> Optional[tuple[Path, dict]]:
        """Выбранный «портрет» персонажа: (путь к PNG, данные варианта) или None."""
        if not cid:
            return None
        info = self.portraits(cid)
        sel = info["selected"]
        if not sel:
            return None
        p = self.variant_path(cid, sel)
        row = next((v for v in info["variants"] if v["id"] == sel), None)
        return (p, row) if p and row else None
