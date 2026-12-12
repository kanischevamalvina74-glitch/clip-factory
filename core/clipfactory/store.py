"""База: серии, проекты (ролики) и очередь рендера. SQLite на компьютере или PostgreSQL на сервере (db.py)."""
from __future__ import annotations

import contextvars
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from . import blobs as blobs_mod
from .blobs import Blobs
from .db import Db, connect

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


# Владелец текущего запроса (аккаунты веб-версии, accounts.py). None — без входа (настольная версия) или фоновая
# работа (воркер, генерация): тогда Store видит всё.
OWNER: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("clipfactory_owner", default=None)


def _id() -> str:
    return uuid.uuid4().hex[:12]


MAX_ATTEMPTS = 3      # сколько раз задача может «потеряться» (упал воркер), прежде чем станет ошибкой
LEASE_S = 60.0        # аренда задачи воркером; продлевается пульсом, истёкшая — задача возвращается в очередь
WORKER_SEEN_S = 30.0  # воркер считается живым, если отмечался за это время

WORKERS_SCHEMA = """
CREATE TABLE IF NOT EXISTS workers (
  id TEXT PRIMARY KEY, host TEXT, pid INTEGER, threads INTEGER, started REAL NOT NULL, seen REAL NOT NULL,
  jobs_done INTEGER NOT NULL DEFAULT 0
);
"""


class Store:
    """Хранилище. Одну базу могут открывать несколько процессов: сервер API и отдельные воркеры
    рендера (`python -m clipfactory worker`). Задачи разбираются атомарно (claim), держатся арендой с пульсом.

    recover=True (процесс API): «Генерация прервана перезапуском» для незавершённых генераций — их ведёт
    только процесс API. Воркеры открывают базу с recover=False."""

    def __init__(self, path: Path, recover: bool = True, url: Optional[str] = None):
        """path — файл SQLite; рядом с ним лежат рендеры (renders/). url — адрес PostgreSQL, по умолчанию
        из CLIPFACTORY_DATABASE_URL; с ним база общая для всех серверов и воркеров, а path задаёт только папку."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.blobs = Blobs.from_env()  # S3 для готовых роликов (веб-версия); без настройки — диск
        self._db: Db = connect(self.path, url if url is not None else os.environ.get("CLIPFACTORY_DATABASE_URL"))
        self.transient = self._db.transient
        with self._lock:
            self._db.script(SCHEMA + WORKERS_SCHEMA)
            cols = self._db.columns("projects")
            if "audio" not in cols:  # миграция: настройки голоса и музыки проекта (JSON)
                self._db.execute("ALTER TABLE projects ADD COLUMN audio TEXT")
            if "character" not in cols:  # миграция: персонаж проекта (JSON CharacterUse)
                self._db.execute("ALTER TABLE projects ADD COLUMN character TEXT")
            if "live" not in cols:  # миграция: «Живые сцены» проекта (JSON ProjectLive)
                self._db.execute("ALTER TABLE projects ADD COLUMN live TEXT")
            if "length_s" not in cols:  # миграция: длительность для перегенерации
                self._db.execute("ALTER TABLE projects ADD COLUMN length_s INTEGER")
            if "owner" not in cols:  # миграция: владелец ролика (аккаунты веб-версии)
                self._db.execute("ALTER TABLE projects ADD COLUMN owner TEXT")
            if "owner" not in self._db.columns("series"):
                self._db.execute("ALTER TABLE series ADD COLUMN owner TEXT")
            if "edit" not in cols:  # миграция: монтаж редактора (формат, субтитры, стикеры, бит) — JSON ProjectEdit
                self._db.execute("ALTER TABLE projects ADD COLUMN edit TEXT")
            if "meta" not in cols:  # миграция: сведения о ролике (раскадровка: CTA, цель, дисклеймер, скил) — JSON
                self._db.execute("ALTER TABLE projects ADD COLUMN meta TEXT")
            jcols = self._db.columns("jobs")
            for col, typ in (("stage", "TEXT"), ("eta_s", "REAL"), ("notice", "TEXT"), ("cancel", "INTEGER DEFAULT 0"),
                             ("kind", "TEXT DEFAULT 'full'"), ("worker", "TEXT"), ("lease_until", "REAL"),
                             ("attempts", "INTEGER DEFAULT 0")):
                if col not in jcols:  # миграция: этап, оценка времени, пояснение и отмена рендера
                    self._db.execute(f"ALTER TABLE jobs ADD COLUMN {col} {typ}")
            if recover:
                self._db.execute("UPDATE projects SET state='error', error='Генерация прервана перезапуском' "
                                 "WHERE state='generating'")
            self._db.commit()
        # рендеры, брошенные упавшим процессом, возвращаются в очередь (живые воркеры держат аренду)
        self.reap()

    def _q(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def _x(self, sql: str, args: tuple = ()) -> None:
        with self._lock:
            self._db.execute(sql, args)
            self._db.commit()

    # --- series ---
    def create_series(self, theme: str, count: int, length_s: int, voice: Optional[str]) -> dict:
        sid = _id()
        self._x("INSERT INTO series (id, theme, count, length_s, voice, created, owner) VALUES (?,?,?,?,?,?,?)",
                (sid, theme, count, length_s, voice, time.time(), OWNER.get()))
        row = self.get_series(sid)
        assert row is not None  # строку только что вставили
        return row

    @staticmethod
    def _mine(alias: str = "") -> tuple[str, tuple]:
        """Условие «только записи владельца запроса»; без владельца — всё."""
        owner = OWNER.get()
        return (f" AND {alias}owner=?", (owner,)) if owner else ("", ())

    def get_series(self, sid: str) -> Optional[dict]:
        cond, args = self._mine()
        rows = self._q(f"SELECT * FROM series WHERE id=?{cond}", (sid, *args))
        return rows[0] if rows else None

    def list_series(self) -> list[dict]:
        cond, args = self._mine()
        return self._q(f"SELECT * FROM series WHERE 1=1{cond} ORDER BY created DESC", args)

    def set_series_count(self, sid: str, count: int) -> None:
        self._x("UPDATE series SET count=? WHERE id=?", (count, sid))

    def delete_series(self, sid: str) -> None:
        self._x("DELETE FROM series WHERE id=?", (sid,))

    # --- projects ---
    def create_project(self, title: str, theme: str = "", series_id: Optional[str] = None,
                       script: Optional[dict] = None, state: str = "draft", audio: Optional[dict] = None,
                       character: Optional[dict] = None, length_s: Optional[int] = None) -> dict:
        pid, now = _id(), time.time()
        owner = OWNER.get()
        if owner is None and series_id:  # фоновая работа: ролик принадлежит владельцу серии
            rows = self._q("SELECT owner FROM series WHERE id=?", (series_id,))
            owner = rows[0]["owner"] if rows else None
        self._x("INSERT INTO projects (id, series_id, theme, title, script, state, created, updated, audio, character, "
                "length_s, owner) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, series_id, theme, title, json.dumps(script, ensure_ascii=False) if script else None,
                 state, now, now, json.dumps(audio, ensure_ascii=False) if audio else None,
                 json.dumps(character, ensure_ascii=False) if character else None, length_s, owner))
        row = self.get_project(pid)
        assert row is not None  # строку только что вставили
        return row

    def get_project(self, pid: str) -> Optional[dict]:
        cond, args = self._mine()
        rows = self._q(f"SELECT * FROM projects WHERE id=?{cond}", (pid, *args))
        return self._decorate(rows[0]) if rows else None

    def list_projects(self, series_id: Optional[str] = None) -> list[dict]:
        cond, args = self._mine()
        if series_id:
            rows = self._q(f"SELECT * FROM projects WHERE series_id=?{cond} ORDER BY created", (series_id, *args))
        else:
            rows = self._q(f"SELECT * FROM projects WHERE 1=1{cond} ORDER BY created DESC", args)
        return [self._decorate(r) for r in rows]

    def update_project(self, pid: str, **fields: Any) -> Optional[dict]:
        for key in ("script", "audio", "character", "live", "edit", "meta"):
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
        row["meta"] = json.loads(row["meta"]) if row.get("meta") else {}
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
        vp = row.get("video_path")
        if blobs_mod.is_ref(vp):  # в S3 ссылка пишется только после удачной загрузки
            row["has_video"], row["video_mtime"] = True, row.get("updated")
        else:
            row["has_video"] = bool(vp and Path(vp).is_file())
            row["video_mtime"] = Path(vp).stat().st_mtime if vp and row["has_video"] else None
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

    def has_video(self, pid: str) -> bool:
        vp = self.video_path(pid)
        return blobs_mod.is_ref(vp) or bool(vp and Path(vp).is_file())

    def video_file(self, pid: str) -> Optional[Path]:
        """Готовый MP4 файлом на диске: из S3 подтягивается в кэш (renders/s3/). None — ролика нет."""
        vp = self.video_path(pid)
        if not vp:
            return None
        if blobs_mod.is_ref(vp):
            return self.blobs.fetch(vp, self.path.parent / "renders" / "s3" / Path(blobs_mod.split_ref(vp)[1]).name)
        return Path(vp) if Path(vp).is_file() else None

    # --- jobs ---
    def enqueue(self, pid: str, kind: str = "full") -> dict:
        """kind: full — итоговый MP4; preview — быстрый предпросмотр для плеера редактора."""
        jid, now = _id(), time.time()
        self._x("INSERT INTO jobs (id, project_id, status, progress, error, created, updated, kind) "
                "VALUES (?,?,?,?,?,?,?,?)", (jid, pid, "queued", 0.0, None, now, now, kind))
        row = self.get_job(jid)
        assert row is not None  # строку только что вставили
        return row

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

    def claim(self, worker: str, lease_s: float = LEASE_S, kinds: Optional[list[str]] = None) -> Optional[dict]:
        """Атомарно берёт следующую задачу: сначала предпросмотры (их ждёт плеер), затем по времени постановки.
        Два воркера никогда не получат одну задачу: UPDATE … WHERE status='queued' срабатывает один раз."""
        now = time.time()
        where, args = "status='queued'", []
        if kinds:
            where += f" AND COALESCE(kind,'full') IN ({','.join('?' * len(kinds))})"
            args = list(kinds)
        # PostgreSQL: строку, которую уже берёт другой воркер, пропускаем, а не ждём (иначе второй получит None)
        skip = " FOR UPDATE SKIP LOCKED" if self._db.kind == "postgres" else ""
        sql = (f"UPDATE jobs SET status='rendering', worker=?, lease_until=?, attempts=COALESCE(attempts,0)+1, "
               f"progress=0, stage=NULL, eta_s=NULL, updated=? WHERE id=(SELECT id FROM jobs WHERE {where} "
               f"ORDER BY CASE COALESCE(kind,'full') WHEN 'preview' THEN 0 ELSE 1 END, created LIMIT 1{skip}) "
               f"AND status='queued' RETURNING *")
        with self._lock:
            row = self._db.execute(sql, (worker, now + lease_s, now, *args)).fetchone()
            self._db.commit()
        return dict(row) if row else None

    def heartbeat(self, jid: str, worker: str, lease_s: float = LEASE_S) -> bool:
        """Продлевает аренду. False — задача уже не наша (вернули в очередь или удалили): рендер надо бросить."""
        with self._lock:
            cur = self._db.execute("UPDATE jobs SET lease_until=? WHERE id=? AND worker=? AND status='rendering'",
                                   (time.time() + lease_s, jid, worker))
            self._db.commit()
            return cur.rowcount > 0

    def release(self, worker: str) -> int:
        """Процесс с постоянным id перезапустился: его прежние задачи точно брошены — в очередь сразу,
        не дожидаясь конца аренды (отменённые — отменены, после MAX_ATTEMPTS — ошибка)."""
        with self._lock:
            self._db.execute("UPDATE jobs SET lease_until=NULL WHERE status='rendering' AND worker=?", (worker,))
            self._db.commit()
        return self.reap()

    def owns(self, jid: str, worker: str) -> bool:
        rows = self._q("SELECT 1 FROM jobs WHERE id=? AND worker=? AND status='rendering'", (jid, worker))
        return bool(rows)

    def reap(self, now: Optional[float] = None) -> int:
        """Задачи с истёкшей арендой (воркер упал или завис): отменённые — отменены, после MAX_ATTEMPTS — ошибка,
        остальные — снова в очередь. Аренда NULL — задача старой версии или процесса без аренды."""
        now = time.time() if now is None else now
        lost = "status='rendering' AND (lease_until IS NULL OR lease_until < ?)"
        with self._lock:
            n = self._db.execute(f"UPDATE jobs SET status='cancelled', updated=? WHERE {lost} AND cancel=1",
                                 (now, now)).rowcount
            n += self._db.execute(
                f"UPDATE jobs SET status='error', stage=NULL, eta_s=NULL, updated=?, error=? WHERE {lost} "
                f"AND COALESCE(attempts,0) >= ?",
                (now, f"Рендер прерывался {MAX_ATTEMPTS} раза подряд (падал процесс рендера). "
                      "Нажмите «Повторить» или проверьте журнал.", now, MAX_ATTEMPTS)).rowcount
            n += self._db.execute(
                f"UPDATE jobs SET status='queued', worker=NULL, lease_until=NULL, progress=0, stage=NULL, "
                f"eta_s=NULL, updated=? WHERE {lost}", (now, now)).rowcount
            self._db.commit()
        return n

    # --- workers ---
    def worker_seen(self, wid: str, host: str, pid: int, threads: int, done: int = 0) -> None:
        now = time.time()
        self._x("INSERT INTO workers (id, host, pid, threads, started, seen, jobs_done) VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET seen=excluded.seen, jobs_done=workers.jobs_done+?",
                (wid, host, pid, threads, now, now, done, done))

    def worker_gone(self, wid: str) -> None:
        self._x("DELETE FROM workers WHERE id=?", (wid,))

    def workers(self) -> list[dict]:
        now = time.time()
        self._x("DELETE FROM workers WHERE seen < ?", (now - 24 * 3600,))
        rows = self._q("SELECT * FROM workers ORDER BY started")
        busy = {r["worker"]: r["id"] for r in self._q("SELECT id, worker FROM jobs WHERE status='rendering'")}
        return [{**r, "alive": now - r["seen"] <= WORKER_SEEN_S, "job": busy.get(r["id"])} for r in rows]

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
        cond, args = self._mine("p.")
        return self._q("SELECT j.*, p.title FROM jobs j JOIN projects p ON p.id=j.project_id "
                       f"WHERE (j.status IN ('queued','rendering') OR j.updated > ?){cond} "
                       "ORDER BY j.created DESC LIMIT 30", (time.time() - 3600, *args))
