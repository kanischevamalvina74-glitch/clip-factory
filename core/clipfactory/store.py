"""SQLite: серии, проекты (ролики) и очередь рендера."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS series (
  id TEXT PRIMARY KEY, theme TEXT NOT NULL, count INTEGER NOT NULL, length_s INTEGER NOT NULL,
  voice TEXT, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, series_id TEXT, theme TEXT, title TEXT NOT NULL, script TEXT,
  state TEXT NOT NULL DEFAULT 'draft', error TEXT, music_path TEXT, video_path TEXT,
  created REAL NOT NULL, updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, status TEXT NOT NULL, progress REAL NOT NULL DEFAULT 0,
  error TEXT, created REAL NOT NULL, updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, created);
"""


LEGACY_SCRIPT_ERROR = ("Модель не справилась со сценарием. Нажмите «Перегенерировать» "
                       "или выберите модель покрупнее в «Настройках».")


def _id() -> str:
    return uuid.uuid4().hex[:12]


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(SCHEMA)
            cols = {r[1] for r in self._db.execute("PRAGMA table_info(projects)").fetchall()}
            if "audio" not in cols:  # миграция: настройки голоса и музыки проекта (JSON)
                self._db.execute("ALTER TABLE projects ADD COLUMN audio TEXT")
            if "character" not in cols:  # миграция: персонаж проекта (JSON CharacterUse)
                self._db.execute("ALTER TABLE projects ADD COLUMN character TEXT")
            if "live" not in cols:  # миграция: «Живые сцены» проекта (JSON ProjectLive)
                self._db.execute("ALTER TABLE projects ADD COLUMN live TEXT")
            if "length_s" not in cols:  # миграция: длительность для перегенерации
                self._db.execute("ALTER TABLE projects ADD COLUMN length_s INTEGER")
            if "edit" not in cols:  # миграция: монтаж редактора (формат, субтитры, стикеры, бит) — JSON ProjectEdit
                self._db.execute("ALTER TABLE projects ADD COLUMN edit TEXT")
            jcols = {r[1] for r in self._db.execute("PRAGMA table_info(jobs)").fetchall()}
            for col, typ in (("stage", "TEXT"), ("eta_s", "REAL"), ("notice", "TEXT"), ("cancel", "INTEGER DEFAULT 0"),
                             ("kind", "TEXT DEFAULT 'full'")):
                if col not in jcols:  # миграция: этап, оценка времени, пояснение и отмена рендера
                    self._db.execute(f"ALTER TABLE jobs ADD COLUMN {col} {typ}")
            # после перезапуска незавершённые рендеры возвращаются в очередь
            self._db.execute("UPDATE jobs SET status='cancelled' WHERE status='rendering' AND cancel=1")
            self._db.execute("UPDATE jobs SET status='queued', progress=0, stage=NULL, eta_s=NULL "
                             "WHERE status='rendering'")
            self._db.execute("UPDATE projects SET state='error', error='Генерация прервана перезапуском' "
                             "WHERE state='generating'")
            self._db.commit()

    def _q(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    def _x(self, sql: str, args: tuple = ()) -> None:
        with self._lock:
            self._db.execute(sql, args)
            self._db.commit()

    # --- series ---
    def create_series(self, theme: str, count: int, length_s: int, voice: Optional[str]) -> dict:
        sid = _id()
        self._x("INSERT INTO series VALUES (?,?,?,?,?,?)", (sid, theme, count, length_s, voice, time.time()))
        return self.get_series(sid)

    def get_series(self, sid: str) -> Optional[dict]:
        rows = self._q("SELECT * FROM series WHERE id=?", (sid,))
        return rows[0] if rows else None

    def list_series(self) -> list[dict]:
        return self._q("SELECT * FROM series ORDER BY created DESC")

    def set_series_count(self, sid: str, count: int) -> None:
        self._x("UPDATE series SET count=? WHERE id=?", (count, sid))

    def delete_series(self, sid: str) -> None:
        self._x("DELETE FROM series WHERE id=?", (sid,))

    # --- projects ---
    def create_project(self, title: str, theme: str = "", series_id: Optional[str] = None,
                       script: Optional[dict] = None, state: str = "draft", audio: Optional[dict] = None,
                       character: Optional[dict] = None, length_s: Optional[int] = None) -> dict:
        pid, now = _id(), time.time()
        self._x("INSERT INTO projects (id, series_id, theme, title, script, state, created, updated, audio, character, "
                "length_s) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (pid, series_id, theme, title, json.dumps(script, ensure_ascii=False) if script else None,
                 state, now, now, json.dumps(audio, ensure_ascii=False) if audio else None,
                 json.dumps(character, ensure_ascii=False) if character else None, length_s))
        return self.get_project(pid)

    def get_project(self, pid: str) -> Optional[dict]:
        rows = self._q("SELECT * FROM projects WHERE id=?", (pid,))
        return self._decorate(rows[0]) if rows else None

    def list_projects(self, series_id: Optional[str] = None) -> list[dict]:
        if series_id:
            rows = self._q("SELECT * FROM projects WHERE series_id=? ORDER BY created", (series_id,))
        else:
            rows = self._q("SELECT * FROM projects ORDER BY created DESC")
        return [self._decorate(r) for r in rows]

    def update_project(self, pid: str, **fields: Any) -> Optional[dict]:
        for key in ("script", "audio", "character", "live", "edit"):
            if key in fields and fields[key] is not None and not isinstance(fields[key], str):
                fields[key] = json.dumps(fields[key], ensure_ascii=False)
        if not fields:
            return self.get_project(pid)
        cols = ", ".join(f"{k}=?" for k in fields)
        self._x(f"UPDATE projects SET {cols}, updated=? WHERE id=?", (*fields.values(), time.time(), pid))
        return self.get_project(pid)

    def delete_project(self, pid: str) -> None:
        self._x("DELETE FROM jobs WHERE project_id=?", (pid,))
        self._x("DELETE FROM projects WHERE id=?", (pid,))

    def clear_jobs(self, pid: str) -> None:
        """История рендеров проекта (кроме идущего) — после перегенерации старый статус не нужен."""
        self._x("DELETE FROM jobs WHERE project_id=? AND status!='rendering'", (pid,))

    def _decorate(self, row: dict) -> dict:
        row = dict(row)
        row["script"] = json.loads(row["script"]) if row.get("script") else None
        row["audio"] = json.loads(row["audio"]) if row.get("audio") else {}
        row["character"] = json.loads(row["character"]) if row.get("character") else {}
        row["live"] = json.loads(row["live"]) if row.get("live") else {}
        row["edit"] = json.loads(row["edit"]) if row.get("edit") else {}
        job = self.latest_job(row["id"])
        row["job"] = job
        row["preview_job"] = self.latest_job(row["id"], "preview")
        # единый статус карточки для UI
        if job and job["status"] in ("queued", "rendering", "error"):
            row["status"] = job["status"]
            row["progress"] = job["progress"]
        elif job and job["status"] == "done" and row.get("video_path"):
            row["status"], row["progress"] = "done", 1.0
        else:
            row["status"], row["progress"] = row["state"], 0.0
        row["has_video"] = bool(row.get("video_path")) and Path(row["video_path"]).is_file()
        row["video_mtime"] = Path(row["video_path"]).stat().st_mtime if row["has_video"] else None
        prev = self.preview_path(row["id"])
        row["preview_mtime"] = prev.stat().st_mtime if prev.is_file() else None
        if row.get("error") and ("validation error" in row["error"] or "Модель дважды" in row["error"]):  # старые записи с дампом pydantic
            row["error"] = LEGACY_SCRIPT_ERROR
        row.pop("video_path", None)
        row.pop("music_path_internal", None)
        return row

    def preview_path(self, pid: str) -> Path:
        """Быстрый предпросмотр (малое разрешение) лежит рядом с базой, в renders/."""
        return self.path.parent / "renders" / f"{pid}_preview.mp4"

    def video_path(self, pid: str) -> Optional[str]:
        rows = self._q("SELECT video_path FROM projects WHERE id=?", (pid,))
        return rows[0]["video_path"] if rows else None

    # --- jobs ---
    def enqueue(self, pid: str, kind: str = "full") -> dict:
        """kind: full — итоговый MP4; preview — быстрый предпросмотр для плеера редактора."""
        jid, now = _id(), time.time()
        self._x("INSERT INTO jobs (id, project_id, status, progress, error, created, updated, kind) "
                "VALUES (?,?,?,?,?,?,?,?)", (jid, pid, "queued", 0.0, None, now, now, kind))
        return self.get_job(jid)

    def get_job(self, jid: str) -> Optional[dict]:
        rows = self._q("SELECT * FROM jobs WHERE id=?", (jid,))
        return rows[0] if rows else None

    def latest_job(self, pid: str, kind: str = "full") -> Optional[dict]:
        """Последняя задача ролика этого вида (предпросмотр не меняет статус карточки)."""
        rows = self._q("SELECT * FROM jobs WHERE project_id=? AND COALESCE(kind,'full')=? ORDER BY created DESC LIMIT 1",
                       (pid, kind))
        return rows[0] if rows else None

    def active_job(self, pid: str, kind: Optional[str] = None) -> Optional[dict]:
        if kind is None:
            rows = self._q("SELECT * FROM jobs WHERE project_id=? AND status IN ('queued','rendering')", (pid,))
        else:
            rows = self._q("SELECT * FROM jobs WHERE project_id=? AND status IN ('queued','rendering') "
                           "AND COALESCE(kind,'full')=?", (pid, kind))
        return rows[0] if rows else None

    def next_queued(self) -> Optional[dict]:
        rows = self._q("SELECT * FROM jobs WHERE status='queued' ORDER BY created LIMIT 1")
        return rows[0] if rows else None

    def set_job(self, jid: str, **fields: Any) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        self._x(f"UPDATE jobs SET {cols}, updated=? WHERE id=?", (*fields.values(), time.time(), jid))

    def cancel_job(self, jid: str) -> Optional[dict]:
        """В очереди — отменяется сразу; во время рендера — флаг, который проверяет рендер."""
        with self._lock:
            job = self.get_job(jid)
            if not job:
                return None
            if job["status"] == "queued":
                self._x("UPDATE jobs SET status='cancelled', updated=? WHERE id=?", (time.time(), jid))
            elif job["status"] == "rendering":
                self._x("UPDATE jobs SET cancel=1, updated=? WHERE id=?", (time.time(), jid))
        return self.get_job(jid)

    def cancel_requested(self, jid: str) -> bool:
        rows = self._q("SELECT cancel FROM jobs WHERE id=?", (jid,))
        return bool(rows and rows[0]["cancel"])

    def queue(self) -> list[dict]:
        return self._q("SELECT j.*, p.title FROM jobs j JOIN projects p ON p.id=j.project_id "
                       "WHERE j.status IN ('queued','rendering') OR j.updated > ? ORDER BY j.created DESC LIMIT 30",
                       (time.time() - 3600,))
