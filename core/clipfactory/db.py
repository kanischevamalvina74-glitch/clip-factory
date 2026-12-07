"""Соединение с базой: SQLite (настольная версия) или PostgreSQL (веб-версия, несколько серверов и воркеров).

Store пишет SQL в диалекте SQLite с плейсхолдерами `?`; для PostgreSQL они заменяются на `%s`, а REAL в схеме —
на DOUBLE PRECISION (время хранится в секундах с дробной частью, float4 его бы округлял).
PostgreSQL включается адресом `CLIPFACTORY_DATABASE_URL=postgresql://user:pass@host/db` и пакетом psycopg
(`pip install "psycopg[binary]"`); без адреса всё как раньше — файл SQLite рядом с данными.
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any, Optional, Sequence

_REAL = re.compile(r"\bREAL\b")


def is_postgres_url(url: Optional[str]) -> bool:
    return bool(url) and str(url).split(":", 1)[0] in ("postgres", "postgresql")


class Cursor:
    """Результат запроса: строки — словари, rowcount — сколько строк изменено."""

    def __init__(self, rows: list[dict], rowcount: int):
        self._rows = rows
        self.rowcount = rowcount

    def fetchall(self) -> list[dict]:
        return self._rows

    def fetchone(self) -> Optional[dict]:
        return self._rows[0] if self._rows else None


class Db:
    kind = "sqlite"
    # ошибки «база занята / связь прервалась» — фоновые циклы воркера переживают их и пробуют снова
    transient: tuple[type[Exception], ...] = (sqlite3.OperationalError,)

    def execute(self, sql: str, args: Sequence[Any] = ()) -> Cursor:
        raise NotImplementedError

    def commit(self) -> None:
        raise NotImplementedError

    def script(self, sql: str) -> None:
        for stmt in (s.strip() for s in sql.split(";")):
            if stmt:
                self.execute(stmt)

    def columns(self, table: str) -> set[str]:
        raise NotImplementedError


class SqliteDb(Db):
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._c = sqlite3.connect(str(path), check_same_thread=False, timeout=15)
        self._c.row_factory = sqlite3.Row
        self._c.execute("PRAGMA journal_mode=WAL")  # чтение не ждёт записи другого процесса
        self._c.execute("PRAGMA busy_timeout=15000")

    def execute(self, sql: str, args: Sequence[Any] = ()) -> Cursor:
        cur = self._c.execute(sql, tuple(args))
        rows = [dict(r) for r in cur.fetchall()] if cur.description else []
        return Cursor(rows, cur.rowcount)

    def commit(self) -> None:
        self._c.commit()

    def columns(self, table: str) -> set[str]:
        return {r[1] for r in self._c.execute(f"PRAGMA table_info({table})").fetchall()}


class PostgresDb(Db):
    kind = "postgres"

    def __init__(self, url: str):
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as e:  # pragma: no cover - зависит от окружения
            raise RuntimeError('Для PostgreSQL установите psycopg: pip install "psycopg[binary]"') from e
        # autocommit: каждый запрос Store — отдельная атомарная операция (claim — один UPDATE … RETURNING),
        # а соединение не висит «idle in transaction» между опросами очереди
        self._c = psycopg.connect(url, row_factory=dict_row, autocommit=True)
        self.transient = (psycopg.OperationalError,)

    @staticmethod
    def sql(sql: str) -> str:
        return _REAL.sub("DOUBLE PRECISION", sql.replace("%", "%%").replace("?", "%s"))

    def execute(self, sql: str, args: Sequence[Any] = ()) -> Cursor:
        cur = self._c.execute(self.sql(sql), tuple(args))
        rows = [dict(r) for r in cur.fetchall()] if cur.description else []
        return Cursor(rows, cur.rowcount)

    def commit(self) -> None:
        pass  # autocommit

    def columns(self, table: str) -> set[str]:
        rows = self.execute("SELECT column_name FROM information_schema.columns "
                            "WHERE table_schema = current_schema() AND table_name = ?", (table,)).fetchall()
        return {r["column_name"] for r in rows}


def connect(path: Path, url: Optional[str] = None) -> Db:
    """url — адрес PostgreSQL; без него — SQLite по пути path."""
    return PostgresDb(str(url)) if is_postgres_url(url) else SqliteDb(Path(path))
