"""«Доступ с телефона»: ядро слушает локальную сеть, телефон («пульт») работает через токен.

Как устроено:
- Выключено по умолчанию. Пока выключено, ядро слушает только 127.0.0.1:8790, как раньше.
- Когда включено, ядро дополнительно слушает `bind:port` (по умолчанию 0.0.0.0:8791) — отдельный
  uvicorn-сервер в потоке того же процесса (`LanServer`), включается и выключается без перезапуска.
- Любой запрос НЕ с этого компьютера (адрес клиента не loopback) должен нести токен устройства:
  заголовок `Authorization: Bearer <token>` или префикс пути `/r/<token>/api/...`. Префикс нужен,
  потому что `<img>`, `<video>` и ссылки на скачивание не умеют слать заголовки; он вырезается до
  маршрутизации и маскируется в журнале доступа (`/r/***/`).
- Запросы с самого компьютера (127.0.0.1, ::1) идут без токена — поведение настольной версии не меняется.
- Сопряжение: компьютер показывает QR и короткий код (8 символов, живёт 5 минут, одноразовый).
  Телефон меняет код на долгоживущий токен (`POST /api/remote/pair`). Попытки ограничены по адресу
  и в сумме; после лимита неудач код сгорает.
- На диске (remote.json в папке данных) хранится только SHA-256 токенов; код сопряжения — только
  в памяти и тоже в виде хеша. Токены и коды не пишутся в журналы.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import re
import secrets
import socket
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Optional, Protocol
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

log = logging.getLogger("clipfactory.remote")

DEFAULT_PORT = 8791
CODE_TTL_S = 300
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"  # без 0/O, 1/I/L, U — проще вводить вручную
CODE_LEN = 8
TOKEN_PREFIX = "cfr_"
# ограничения подбора кода
FAILS_PER_IP = 5          # неудач с одного адреса за окно
FAIL_WINDOW_S = 600
FAILS_PER_CODE = 20       # неудач всего — код сгорает
LAST_SEEN_EVERY_S = 60    # как часто писать «был в сети» на диск
LOOPBACK = {"127.0.0.1", "::1", "localhost"}
PATH_TOKEN = re.compile(r"^/r/([A-Za-z0-9_\-]{16,128})(/.*)$")
SCOPE_DEVICE = "cf_remote_device"  # ключ в ASGI scope: устройство, от которого пришёл запрос
REDACT = re.compile(r"/r/[A-Za-z0-9_\-]+")


def is_loopback(host: Optional[str]) -> bool:
    if not host:
        return False
    if host in LOOPBACK:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    return ip.is_loopback


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def normalize_code(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())


class RemoteError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


# ---------- сеть компьютера: адреса, MAC, широковещательные адреса ----------

def network_info() -> dict:
    """IPv4-адреса компьютера с MAC и широковещательным адресом сети — для QR и Wake-on-LAN.

    Без psutil (не установлен) возвращает основной адрес без MAC: сопряжение работает,
    кнопка «Разбудить ПК» — нет.
    """
    out: list[dict] = []
    psutil: Any = None
    try:
        import psutil as _psutil  # BSD-3-Clause

        psutil = _psutil
    except ImportError:
        pass
    if psutil is not None:
        try:
            stats = psutil.net_if_stats()
            for name, addrs in psutil.net_if_addrs().items():
                st = stats.get(name)
                if st is not None and not st.isup:
                    continue
                mac = next((a.address for a in addrs if a.family == psutil.AF_LINK), "") or ""
                mac = mac.replace("-", ":").upper()
                if mac in ("", "00:00:00:00:00:00"):
                    mac = ""
                for a in addrs:
                    if a.family != socket.AF_INET:
                        continue
                    try:
                        ip = ipaddress.ip_address(a.address)
                    except ValueError:
                        continue
                    if ip.is_loopback or ip.is_link_local:
                        continue
                    bcast = a.broadcast
                    if not bcast and a.netmask:
                        try:
                            bcast = str(ipaddress.ip_network(f"{a.address}/{a.netmask}", strict=False).broadcast_address)
                        except ValueError:
                            bcast = None
                    tailscale = ip in ipaddress.ip_network("100.64.0.0/10")
                    out.append({"interface": name, "address": a.address, "mac": mac or None,
                                "broadcast": None if tailscale else bcast, "tailscale": tailscale,
                                "private": ip.is_private and not tailscale})
        except Exception as e:  # noqa: BLE001 — сеть не должна ронять настройки
            log.warning("network_info: %s", type(e).__name__)
    if not out:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("10.255.255.255", 1))  # пакет не уходит: так узнаём основной адрес
                addr = s.getsockname()[0]
            out.append({"interface": "", "address": addr, "mac": None, "broadcast": None,
                        "tailscale": False, "private": ipaddress.ip_address(addr).is_private})
        except OSError:
            pass
    # сначала домашняя сеть, потом Tailscale, потом остальное
    out.sort(key=lambda a: (not a["private"], not a["tailscale"], a["address"]))
    return {"hostname": socket.gethostname(), "addresses": out,
            "macs": sorted({a["mac"] for a in out if a["mac"] and a["private"]}),
            "broadcasts": sorted({a["broadcast"] for a in out if a["broadcast"] and a["private"]})}


# ---------- сервер в локальной сети ----------

class LanServer(Protocol):
    def start(self, host: str, port: int) -> None: ...
    def stop(self) -> None: ...
    @property
    def running(self) -> bool: ...


class UvicornLan:
    """Второй uvicorn-сервер того же приложения на адресе локальной сети (в потоке)."""

    def __init__(self, app_ref: Callable[[], Any]):
        self._app_ref = app_ref
        self._server: Any = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and self._server and self._server.started)

    def start(self, host: str, port: int) -> None:
        import uvicorn
        with self._lock:
            self._stop_locked()
            # порт свободен? Иначе uvicorn молча завершит поток — проверяем заранее, чтобы показать ошибку
            fam = socket.AF_INET6 if ":" in host else socket.AF_INET
            with socket.socket(fam, socket.SOCK_STREAM) as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    probe.bind((host, port))
                except OSError as e:
                    raise RemoteError(409, f"Не удалось открыть порт {port} на {host}: {e.strerror or e}") from None
            cfg = uvicorn.Config(self._app_ref(), host=host, port=port, log_level="info",
                                 proxy_headers=False, server_header=False, access_log=True,
                                 log_config=None)  # журнал уже настроен основным сервером
            server = uvicorn.Server(cfg)
            t = threading.Thread(target=server.run, name="cf-lan", daemon=True)
            t.start()
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and t.is_alive() and not server.started:
                time.sleep(0.05)
            self._server, self._thread = server, t
            if not server.started:
                raise RemoteError(500, f"Сервер для телефона не запустился на {host}:{port}")
            log.info("remote access listening on %s:%s", host, port)

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()

    def _stop_locked(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=5)
        if self._server is not None:
            log.info("remote access stopped")
        self._server, self._thread = None, None


class RedactTokens(logging.Filter):
    """Маскирует токены в пути (`/r/<token>/…` → `/r/***/…`) в журнале доступа uvicorn."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.args and isinstance(record.args, tuple):
            record.args = tuple(REDACT.sub("/r/***", a) if isinstance(a, str) else a for a in record.args)
        if isinstance(record.msg, str) and "/r/" in record.msg:
            record.msg = REDACT.sub("/r/***", record.msg)
        return True


def install_log_redaction() -> None:
    for name in ("uvicorn.access", "uvicorn.error", "uvicorn"):
        lg = logging.getLogger(name)
        if not any(isinstance(f, RedactTokens) for f in lg.filters):
            lg.addFilter(RedactTokens())


# ---------- состояние ----------

class RemoteAccess:
    """Настройки, устройства и сопряжение. remote.json: {enabled, bind, port, devices:[…]}."""

    def __init__(self, data_dir: Path, lan: Optional[LanServer] = None,
                 clock: Callable[[], float] = time.time, net: Callable[[], dict] = network_info):
        self.path = Path(data_dir) / "remote.json"
        self.lan = lan
        self.clock = clock
        self.net = net
        self._lock = threading.RLock()
        self._code_hash: Optional[str] = None
        self._code_expires = 0.0
        self._code_fails = 0
        self._fails: dict[str, list[float]] = {}
        self._seen_written: dict[str, float] = {}
        self.error: Optional[str] = None
        self.disabled_reason: Optional[str] = None  # например, веб-версия с аккаунтами
        self._cfg = self._load()

    # --- файл ---
    def _load(self) -> dict:
        try:
            raw = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            raw = {}
        devices = [d for d in raw.get("devices", []) if isinstance(d, dict) and d.get("token_sha256") and d.get("id")]
        port = raw.get("port", DEFAULT_PORT)
        return {"enabled": bool(raw.get("enabled", False)), "bind": str(raw.get("bind") or "0.0.0.0"),
                "port": int(port) if isinstance(port, int) and 1024 <= port <= 65535 else DEFAULT_PORT,
                "devices": devices}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._cfg, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(self.path)

    # --- настройки ---
    @property
    def enabled(self) -> bool:
        return self._cfg["enabled"] and self.disabled_reason is None

    @property
    def port(self) -> int:
        return int(self._cfg["port"])

    def status(self) -> dict:
        with self._lock:
            return {"enabled": self._cfg["enabled"], "bind": self._cfg["bind"], "port": self._cfg["port"],
                    "running": bool(self.lan and self.lan.running), "error": self.error,
                    "disabled_reason": self.disabled_reason,
                    "network": self.net(), "devices": [self.public_device(d) for d in self._cfg["devices"]],
                    "pairing_active": self._code_hash is not None and self.clock() < self._code_expires}

    @staticmethod
    def public_device(d: dict) -> dict:
        return {k: d.get(k) for k in ("id", "name", "created_at", "last_seen", "last_ip")}

    def configure(self, enabled: Optional[bool] = None, bind: Optional[str] = None, port: Optional[int] = None) -> dict:
        with self._lock:
            if enabled and self.disabled_reason:
                raise RemoteError(409, self.disabled_reason)
            if bind is not None:
                bind = bind.strip() or "0.0.0.0"
                try:
                    ipaddress.ip_address(bind)
                except ValueError:
                    raise RemoteError(400, "Адрес — IP, например 0.0.0.0 (все сети) или 192.168.1.10") from None
                if is_loopback(bind):
                    raise RemoteError(400, "127.0.0.1 недоступен с телефона: укажите 0.0.0.0 или адрес в сети")
                self._cfg["bind"] = bind
            if port is not None:
                if not 1024 <= int(port) <= 65535 or int(port) == 8790:
                    raise RemoteError(400, "Порт — от 1024 до 65535, кроме 8790 (его занимает само ядро)")
                self._cfg["port"] = int(port)
            if enabled is not None:
                self._cfg["enabled"] = bool(enabled)
            self._save()
            self.apply()
            return self.status()

    def apply(self) -> None:
        """Запустить/остановить сервер в сети по текущим настройкам."""
        if self.lan is None:
            return
        self.error = None
        if self.enabled:
            try:
                self.lan.start(self._cfg["bind"], self.port)
            except RemoteError as e:
                self.error = str(e)
                log.warning("remote access: %s", e)
        else:
            self.lan.stop()
            self._code_hash = None

    # --- сопряжение ---
    def new_code(self) -> dict:
        with self._lock:
            if not self.enabled:
                raise RemoteError(409, "Сначала включите «Доступ с телефона»")
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))
            self._code_hash = token_hash(code)
            self._code_expires = self.clock() + CODE_TTL_S
            self._code_fails = 0
            net = self.net()
            hosts = [a["address"] for a in net["addresses"]][:4]
            payload = ("clipfactory://pair?v=1"
                       f"&h={quote(','.join(hosts), safe=',')}&p={self.port}&c={code}"
                       f"&m={quote(','.join(net['macs']), safe=',:')}"
                       f"&b={quote(','.join(net['broadcasts']), safe=',')}"
                       f"&n={quote(net['hostname'][:40])}")
            return {"code": f"{code[:4]}-{code[4:]}", "expires_in": CODE_TTL_S, "payload": payload,
                    "qr_svg": qr_svg(payload), "hosts": hosts, "port": self.port,
                    "macs": net["macs"], "broadcasts": net["broadcasts"]}

    def cancel_code(self) -> None:
        with self._lock:
            self._code_hash = None

    def _ip_fails(self, ip: str) -> list[float]:
        now = self.clock()
        lst = [t for t in self._fails.get(ip, []) if now - t < FAIL_WINDOW_S]
        self._fails[ip] = lst
        return lst

    def pair(self, code: str, name: str, ip: str) -> dict:
        with self._lock:
            if not self.enabled:
                raise RemoteError(403, "Доступ с телефона выключен на компьютере")
            if len(self._ip_fails(ip)) >= FAILS_PER_IP:
                raise RemoteError(429, "Слишком много неверных кодов. Подождите 10 минут")
            now = self.clock()
            ok = (self._code_hash is not None and now < self._code_expires
                  and hmac.compare_digest(self._code_hash, token_hash(normalize_code(code))))
            if not ok:
                self._fails[ip].append(now)
                if self._code_hash is not None:
                    self._code_fails += 1
                    if self._code_fails >= FAILS_PER_CODE:
                        self._code_hash = None  # подбирают — код сгорает, нужен новый на компьютере
                log.info("remote pairing failed from %s", ip)
                raise RemoteError(401, "Код неверный или устарел. Покажите новый код на компьютере")
            self._code_hash = None  # одноразовый
            token = TOKEN_PREFIX + secrets.token_urlsafe(32)
            dev = {"id": uuid.uuid4().hex[:12], "name": (name or "Телефон").strip()[:60] or "Телефон",
                   "token_sha256": token_hash(token), "created_at": int(now), "last_seen": int(now),
                   "last_ip": ip}
            self._cfg["devices"].append(dev)
            self._save()
            log.info("remote device paired: %s (%s)", dev["name"], dev["id"])
            return {"token": token, "device": self.public_device(dev)}

    # --- токены ---
    def device_by_token(self, token: Optional[str], ip: str = "") -> Optional[dict]:
        if not token or not token.startswith(TOKEN_PREFIX):
            return None
        h = token_hash(token)
        with self._lock:
            for d in self._cfg["devices"]:
                if hmac.compare_digest(d["token_sha256"], h):
                    now = self.clock()
                    if now - self._seen_written.get(d["id"], 0) > LAST_SEEN_EVERY_S:
                        d["last_seen"], d["last_ip"] = int(now), ip or d.get("last_ip")
                        self._seen_written[d["id"]] = now
                        try:
                            self._save()
                        except OSError:
                            pass
                    return d
        return None

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            before = len(self._cfg["devices"])
            self._cfg["devices"] = [d for d in self._cfg["devices"] if d["id"] != device_id]
            if len(self._cfg["devices"]) == before:
                return False
            self._save()
            log.info("remote device revoked: %s", device_id)
            return True


def qr_svg(payload: str) -> Optional[str]:
    """QR-код строкой SVG (segno, BSD-3-Clause). Без segno — None, в окне остаётся короткий код."""
    try:
        import segno
    except ImportError:
        return None
    import io
    buf = io.BytesIO()
    segno.make(payload, error="m").save(buf, kind="svg", scale=6, border=2, dark="#111", light="#fff",
                                        xmldecl=False, svgns=True)
    return buf.getvalue().decode("utf-8")


# ---------- ASGI-прослойка ----------

class RemoteAuthMiddleware:
    """Пропускает запросы с этого компьютера как раньше; остальным нужен токен устройства.

    Префикс `/r/<token>` вырезается из пути до маршрутизации. Открыты без токена только
    `POST /api/remote/pair` (обмен кода на токен) и `GET /api/health` (телефон ждёт, пока ПК проснётся).
    """

    OPEN = {("POST", "/api/remote/pair"), ("GET", "/api/health")}

    def __init__(self, app, remote: Callable[[], Optional[RemoteAccess]]):
        self.app = app
        self.remote = remote

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        token: Optional[str] = None
        m = PATH_TOKEN.match(path)
        if m:
            token = m.group(1)
            scope = dict(scope)
            scope["path"] = m.group(2)
            raw = scope.get("raw_path")
            if isinstance(raw, (bytes, bytearray)):
                rm = re.match(rb"^/r/[A-Za-z0-9_\-]+(/.*)$", bytes(raw))
                scope["raw_path"] = rm.group(1) if rm else m.group(2).encode()
        client = scope.get("client") or ("", 0)
        ip = client[0] if client else ""
        if is_loopback(ip):
            return await self.app(scope, receive, send)
        ra = self.remote()
        if ra is None or not ra.enabled:
            # доступ с телефона выключен: чужие адреса обслуживаются как раньше (веб-версия за прокси),
            # но токен в пути не принимаем
            if m:
                return await _deny(scope, send, 403, "Доступ с телефона выключен")
            return await self.app(scope, receive, send)
        method = scope.get("method", "GET")
        if method == "OPTIONS" or (method, scope["path"]) in self.OPEN:
            return await self.app(scope, receive, send)
        if token is None:
            for k, v in scope.get("headers", []):
                if k == b"authorization":
                    s = v.decode("latin-1")
                    if s.lower().startswith("bearer "):
                        token = s[7:].strip()
                    break
        dev = ra.device_by_token(token, ip)
        if dev is None:
            return await _deny(scope, send, 401, "Нужно сопряжение с компьютером")
        scope = dict(scope)
        scope[SCOPE_DEVICE] = RemoteAccess.public_device(dev)
        return await self.app(scope, receive, send)


async def _deny(scope, send, status: int, detail: str) -> None:
    if scope["type"] == "websocket":
        await send({"type": "websocket.close", "code": 4401})
        return
    body = json.dumps({"detail": detail}, ensure_ascii=False).encode("utf-8")
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json; charset=utf-8"),
                            (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


# ---------- HTTP API ----------

class RemoteSettingsIn(BaseModel):
    enabled: Optional[bool] = None
    bind: Optional[str] = Field(None, max_length=45)
    port: Optional[int] = None


class PairIn(BaseModel):
    code: str = Field(..., min_length=4, max_length=32)
    name: str = Field("Телефон", max_length=60)


def make_router(remote: RemoteAccess, video_path: Callable[[str, str], Optional[Path]],
                allowed_origin: Callable[[str], bool]):
    r = APIRouter()

    def client_ip(request: Request) -> str:
        return request.client.host if request.client else ""

    def local_only(request: Request) -> None:
        """Управление доступом — только с самого компьютера (и только из окна Clip Factory)."""
        if not is_loopback(client_ip(request)):
            raise HTTPException(403, "Это меняется только на компьютере")
        origin = request.headers.get("origin")
        if origin and not allowed_origin(origin):
            raise HTTPException(403, "Запрос не из окна Clip Factory")

    def call(fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except RemoteError as e:
            raise HTTPException(e.status, str(e)) from None

    @r.get("/api/remote")
    def remote_status(request: Request):
        local_only(request)
        return remote.status()

    @r.put("/api/remote")
    def remote_settings(body: RemoteSettingsIn, request: Request):
        local_only(request)
        return call(remote.configure, enabled=body.enabled, bind=body.bind, port=body.port)

    @r.post("/api/remote/pairing")
    def remote_new_code(request: Request):
        local_only(request)
        return call(remote.new_code)

    @r.delete("/api/remote/pairing")
    def remote_cancel_code(request: Request):
        local_only(request)
        remote.cancel_code()
        return {"ok": True}

    @r.delete("/api/remote/devices/{device_id}")
    def remote_revoke(device_id: str, request: Request):
        local_only(request)
        if not remote.revoke(device_id):
            raise HTTPException(404, "Устройство не найдено")
        return {"ok": True}

    @r.post("/api/remote/pair")
    def remote_pair(body: PairIn, request: Request):
        return call(remote.pair, body.code, body.name, client_ip(request))

    @r.get("/api/remote/me")
    def remote_me(request: Request):
        """Телефон проверяет связь и обновляет данные для Wake-on-LAN (MAC и широковещательный адрес)."""
        net = remote.net()
        return {"device": request.scope.get(SCOPE_DEVICE), "local": is_loopback(client_ip(request)),
                "hostname": net["hostname"], "macs": net["macs"], "broadcasts": net["broadcasts"],
                "port": remote.port}

    @r.delete("/api/remote/me")
    def remote_unpair_self(request: Request):
        dev = request.scope.get(SCOPE_DEVICE)
        if not dev:
            raise HTTPException(400, "Это запрос не с сопряжённого телефона")
        remote.revoke(dev["id"])
        return {"ok": True}

    @r.get("/api/remote/download/{pid}")
    def remote_download(pid: str, kind: str = "full"):
        """Готовый ролик файлом (потоком, с поддержкой Range) — для сохранения на телефон."""
        if kind not in ("full", "preview"):
            raise HTTPException(400, "kind: full или preview")
        path = video_path(pid, kind)
        if path is None or not path.is_file():
            raise HTTPException(404, "Видео ещё не отрендерено")
        name = f"clip-{pid}{'-preview' if kind == 'preview' else ''}.mp4"
        return FileResponse(path, media_type="video/mp4", filename=name,
                            headers={"Cache-Control": "no-store"})

    return r
