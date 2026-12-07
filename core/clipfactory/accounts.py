"""Аккаунты веб-версии: регистрация, вход, сессии и разделение серий и роликов по владельцам.

Включаются переменной CLIPFACTORY_AUTH=1. Настольная версия работает без входа, как раньше.
  CLIPFACTORY_SIGNUP=closed — новые регистрации закрыты (первый аккаунт создать можно всегда).

Пароль хранится как scrypt-хэш с солью, сессия — случайный токен; в базе лежит только его SHA-256.
Токен приходит в cookie `cf_session` (HttpOnly, для браузера) или в заголовке `Authorization: Bearer …`
(для скриптов и API). Владелец текущего запроса кладётся в contextvar store.OWNER, и Store сам отдаёт только
его серии, ролики и задачи. Первый аккаунт — администратор: ему достаются ролики, созданные до включения
входа, и только он меняет общие настройки сервера (модель, ключи API).
"""
from __future__ import annotations

import contextvars
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from typing import Optional

from .store import Store, _id

COOKIE = "cf_session"
SESSION_TTL_S = 30 * 24 * 3600
MIN_PASSWORD = 8
LOGIN_TRIES = 5            # неудачных входов на один email
LOGIN_WINDOW_S = 10 * 60   # … за это время, дальше — пауза

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT, pw TEXT NOT NULL, admin INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY, user_id TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL
);
"""

# Пользователь текущего запроса (None — вход выключен или запрос без сессии)
CURRENT: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("clipfactory_user", default=None)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def enabled() -> bool:
    return os.environ.get("CLIPFACTORY_AUTH") == "1"


def signup_open() -> bool:
    return os.environ.get("CLIPFACTORY_SIGNUP", "open") != "closed"


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${dk.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, salt, _dk = stored.split("$")
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(password, bytes.fromhex(salt)), stored)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AuthError(Exception):
    """Ошибка для человека: текст показывается в форме входа."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def public(user: dict) -> dict:
    return {"id": user["id"], "email": user["email"], "name": user.get("name") or "", "admin": bool(user["admin"])}


class Accounts:
    def __init__(self, store: Store):
        self.store = store
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        with store._lock:
            store._db.script(SCHEMA)
            store._db.commit()

    # --- пользователи ---
    def count(self) -> int:
        return len(self.store._q("SELECT id FROM users"))

    def by_email(self, email: str) -> Optional[dict]:
        rows = self.store._q("SELECT * FROM users WHERE email=?", (email.strip().lower(),))
        return rows[0] if rows else None

    def register(self, email: str, password: str, name: str = "") -> dict:
        email = email.strip().lower()
        if not _EMAIL.match(email) or len(email) > 200:
            raise AuthError("Проверьте email")
        if len(password) < MIN_PASSWORD:
            raise AuthError(f"Пароль — не короче {MIN_PASSWORD} символов")
        first = self.count() == 0
        if not first and not signup_open():
            raise AuthError("Регистрация закрыта: попросите доступ у администратора", 403)
        if self.by_email(email):
            raise AuthError("Такой email уже зарегистрирован — войдите", 409)
        uid = _id()
        self.store._x("INSERT INTO users (id, email, name, pw, admin, created) VALUES (?,?,?,?,?,?)",
                      (uid, email, name.strip()[:100], hash_password(password), 1 if first else 0, time.time()))
        if first:  # ролики, созданные до включения входа, переходят администратору
            self.store._x("UPDATE series SET owner=? WHERE owner IS NULL", (uid,))
            self.store._x("UPDATE projects SET owner=? WHERE owner IS NULL", (uid,))
        user = self.by_email(email)
        assert user
        return user

    def login(self, email: str, password: str) -> dict:
        email = email.strip().lower()
        now = time.time()
        with self._lock:
            tries = [t for t in self._fails.get(email, []) if now - t < LOGIN_WINDOW_S]
            self._fails[email] = tries
            if len(tries) >= LOGIN_TRIES:
                raise AuthError("Слишком много попыток входа. Подождите 10 минут", 429)
        user = self.by_email(email)
        if not user or not check_password(password, user["pw"]):
            with self._lock:
                self._fails.setdefault(email, []).append(now)
            raise AuthError("Неверный email или пароль", 401)
        with self._lock:
            self._fails.pop(email, None)
        return user

    # --- сессии ---
    def new_session(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        self.store._x("DELETE FROM sessions WHERE expires < ?", (now,))
        self.store._x("INSERT INTO sessions (token, user_id, created, expires) VALUES (?,?,?,?)",
                      (_token_hash(token), user_id, now, now + SESSION_TTL_S))
        return token

    def user_by_token(self, token: Optional[str]) -> Optional[dict]:
        if not token:
            return None
        rows = self.store._q("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id "
                             "WHERE s.token=? AND s.expires > ?", (_token_hash(token), time.time()))
        return rows[0] if rows else None

    def end_session(self, token: Optional[str]) -> None:
        if token:
            self.store._x("DELETE FROM sessions WHERE token=?", (_token_hash(token),))
