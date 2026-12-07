"""Слой базы: выбор SQLite/PostgreSQL и перевод SQL Store в диалект PostgreSQL (сам PostgreSQL — в CI)."""
from clipfactory.db import PostgresDb, SqliteDb, connect, is_postgres_url


def test_url_selects_backend(tmp_path):
    assert is_postgres_url("postgresql://u:p@h/db") and is_postgres_url("postgres://h/db")
    assert not is_postgres_url(None) and not is_postgres_url("") and not is_postgres_url("sqlite:///x")
    assert isinstance(connect(tmp_path / "a.sqlite3", None), SqliteDb)


def test_postgres_sql_translation():
    assert PostgresDb.sql("SELECT * FROM jobs WHERE id=? AND kind IN (?,?)") == \
        "SELECT * FROM jobs WHERE id=%s AND kind IN (%s,%s)"
    # время — секунды с дробной частью: float4 (REAL в PostgreSQL) округлял бы его до минут
    assert PostgresDb.sql("created REAL NOT NULL, eta_s REAL") == \
        "created DOUBLE PRECISION NOT NULL, eta_s DOUBLE PRECISION"
    assert PostgresDb.sql("SELECT '100%'") == "SELECT '100%%'"


def test_sqlite_db_basics(tmp_path):
    db = connect(tmp_path / "b.sqlite3")
    db.script("CREATE TABLE t (id TEXT PRIMARY KEY, n INTEGER); CREATE INDEX ti ON t(n)")
    assert db.columns("t") == {"id", "n"}
    db.execute("INSERT INTO t VALUES (?,?)", ("a", 1))
    db.commit()
    assert db.execute("UPDATE t SET n=2 WHERE id=?", ("a",)).rowcount == 1
    assert db.execute("SELECT * FROM t").fetchone() == {"id": "a", "n": 2}
