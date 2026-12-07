"""Хранилище ключей облачных сервисов (Groq, NVIDIA, стоки Pexels и Pixabay) только на этом компьютере.

Порядок:
  1. keyring — на Windows это «Диспетчер учётных данных» (Windows Credential Manager);
  2. если keyring недоступен: на Windows — файл, зашифрованный DPAPI (CryptProtectData,
     расшифровать может только эта учётная запись Windows);
  3. на других системах — файл с правами 0600 и простым шифрованием со случайным ключом
     в соседнем файле (защита от случайного просмотра, а не от владельца компьютера).

Ключи никогда не пишутся в журнал, не возвращаются в API (только маска) и отправляются
только тому сервису, которому принадлежат.
"""
from __future__ import annotations

import base64
import json
import os
import secrets as _rnd
import sys
import threading
from pathlib import Path
from typing import Optional, Protocol

SERVICE = "ClipFactory"
NAMES = ("groq", "nvidia", "pexels", "pixabay")


class Backend(Protocol):
    kind: str

    def get(self, name: str) -> Optional[str]: ...
    def set(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...


class KeyringBackend:
    kind = "keyring"

    def __init__(self, kr):
        self.kr = kr

    def get(self, name: str) -> Optional[str]:
        return self.kr.get_password(SERVICE, name)

    def set(self, name: str, value: str) -> None:
        self.kr.set_password(SERVICE, name, value)

    def delete(self, name: str) -> None:
        try:
            self.kr.delete_password(SERVICE, name)
        except Exception:  # noqa: BLE001 — ключа и так нет
            pass


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = BLOB()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32  # type: ignore[attr-defined]
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(blob_in), None, None, None, None, 0x01, ctypes.byref(blob_out))  # UI_FORBIDDEN
    if not ok:
        raise OSError("DPAPI")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


class FileBackend:
    """Зашифрованный файл в папке данных. На Windows — DPAPI, иначе XOR-поток со случайным ключом."""

    def __init__(self, data_dir: Path, use_dpapi: Optional[bool] = None):
        self.dir = Path(data_dir) / "secrets"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "keys.bin"
        self.use_dpapi = sys.platform == "win32" if use_dpapi is None else use_dpapi
        self.kind = "dpapi-file" if self.use_dpapi else "local-file"
        self._lock = threading.Lock()

    def _pad(self, n: int) -> bytes:
        kf = self.dir / "keys.key"
        if not kf.is_file():
            kf.write_bytes(_rnd.token_bytes(64))
            try:
                os.chmod(kf, 0o600)
            except OSError:
                pass
        k = kf.read_bytes()
        import hashlib
        out, i = b"", 0
        while len(out) < n:
            out += hashlib.sha256(k + i.to_bytes(4, "big")).digest()
            i += 1
        return out[:n]

    def _enc(self, raw: bytes) -> bytes:
        if self.use_dpapi:
            return _dpapi(raw, True)
        pad = self._pad(len(raw))
        return base64.b64encode(bytes(a ^ b for a, b in zip(raw, pad)))

    def _dec(self, blob: bytes) -> bytes:
        if self.use_dpapi:
            return _dpapi(blob, False)
        raw = base64.b64decode(blob)
        pad = self._pad(len(raw))
        return bytes(a ^ b for a, b in zip(raw, pad))

    def _load(self) -> dict:
        if not self.path.is_file():
            return {}
        try:
            return json.loads(self._dec(self.path.read_bytes()).decode("utf-8"))
        except Exception:  # noqa: BLE001 — файл с другой учётной записи или повреждён
            return {}

    def _save(self, d: dict) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_bytes(self._enc(json.dumps(d).encode("utf-8")))
        os.replace(tmp, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def get(self, name: str) -> Optional[str]:
        with self._lock:
            return self._load().get(name)

    def set(self, name: str, value: str) -> None:
        with self._lock:
            d = self._load()
            d[name] = value
            self._save(d)

    def delete(self, name: str) -> None:
        with self._lock:
            d = self._load()
            if d.pop(name, None) is not None:
                self._save(d)


def _keyring_backend() -> Optional[KeyringBackend]:
    try:
        import keyring
        from keyring.backends import fail
        kr = keyring.get_keyring()
        if isinstance(kr, fail.Keyring) or getattr(kr, "priority", 0) <= 0:
            return None
        name = type(kr).__name__.lower()
        if "null" in name or "plaintext" in name:
            return None
        return KeyringBackend(keyring)
    except Exception:  # noqa: BLE001
        return None


class SecretStore:
    def __init__(self, data_dir: Path, backend: Optional[Backend] = None):
        self.data_dir = Path(data_dir)
        self.backend: Backend = backend or _keyring_backend() or FileBackend(self.data_dir)
        self._fallback: Optional[FileBackend] = None

    @property
    def kind(self) -> str:
        return self.backend.kind

    def _check(self, name: str) -> None:
        if name not in NAMES:
            raise KeyError(name)

    def get(self, name: str) -> str:
        self._check(name)
        try:
            v = self.backend.get(name)
        except Exception:  # noqa: BLE001 — Credential Manager недоступен: пробуем файл
            v = self._file().get(name)
        return v or ""

    def has(self, name: str) -> bool:
        return bool(self.get(name))

    def set(self, name: str, value: str) -> None:
        self._check(name)
        value = (value or "").strip()
        if not value:
            return self.delete(name)
        if len(value) > 500 or any(c.isspace() for c in value):
            raise ValueError("Ключ выглядит неправильно: без пробелов, до 500 символов")
        try:
            self.backend.set(name, value)
        except Exception:  # noqa: BLE001
            self._file().set(name, value)

    def delete(self, name: str) -> None:
        self._check(name)
        for b in (self.backend, self._file()):
            try:
                b.delete(name)
            except Exception:  # noqa: BLE001
                pass

    def _file(self) -> FileBackend:
        if isinstance(self.backend, FileBackend):
            return self.backend
        if self._fallback is None:
            self._fallback = FileBackend(self.data_dir)
        return self._fallback

    def redact(self, text: str) -> str:
        """Убирает ключи из текста ошибки перед показом/журналом."""
        for n in NAMES:
            try:
                k = self.get(n)
            except Exception:  # noqa: BLE001
                k = ""
            if k and k in text:
                text = text.replace(k, "***")
        return text
