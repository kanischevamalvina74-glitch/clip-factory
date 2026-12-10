"""«Доступ с телефона»: сопряжение, токены, отзыв, обход для localhost, ограничение попыток, журнал."""
import json
import logging

import pytest
from fastapi.testclient import TestClient

from clipfactory import remote as rmt
from clipfactory.main import create_app

NET = {"hostname": "pc", "addresses": [{"interface": "eth0", "address": "192.168.1.10", "mac": "AA:BB:CC:DD:EE:FF",
                                        "broadcast": "192.168.1.255", "tailscale": False, "private": True}],
       "macs": ["AA:BB:CC:DD:EE:FF"], "broadcasts": ["192.168.1.255"]}
LOCAL = ("127.0.0.1", 50000)
PHONE = ("192.168.1.42", 40000)


class FakeLan:
    def __init__(self):
        self.calls = []
        self.running = False

    def start(self, host, port):
        self.calls.append(("start", host, port))
        self.running = True

    def stop(self):
        self.calls.append(("stop",))
        self.running = False


@pytest.fixture
def env(tmp_path):
    lan = FakeLan()
    app = create_app(tmp_path, start_worker=False, render_scale=0.25, lan_server=lan, remote_net=lambda: NET)
    pc = TestClient(app, client=LOCAL)
    phone = TestClient(app, client=PHONE)
    return app, pc, phone, lan, tmp_path


def enable(pc):
    r = pc.put("/api/remote", json={"enabled": True})
    assert r.status_code == 200, r.text
    return r.json()


def pair(pc, phone, name="Pixel"):
    code = pc.post("/api/remote/pairing").json()["code"]
    r = phone.post("/api/remote/pair", json={"code": code, "name": name})
    assert r.status_code == 200, r.text
    return r.json()


def test_off_by_default_and_localhost_unchanged(env):
    _, pc, phone, lan, _ = env
    st = pc.get("/api/remote").json()
    assert st["enabled"] is False and st["port"] == rmt.DEFAULT_PORT and lan.calls == []
    assert pc.get("/api/projects").status_code == 200
    # выключено: прочие адреса обслуживаются как раньше (веб-версия за прокси), но токен в пути не принимается
    assert phone.get("/api/projects").status_code == 200
    assert phone.get("/r/cfr_aaaaaaaaaaaaaaaaaaaa/api/projects").status_code == 403


def test_enable_starts_lan_and_requires_token(env):
    _, pc, phone, lan, _ = env
    st = enable(pc)
    assert st["enabled"] and st["running"] and lan.calls[-1] == ("start", "0.0.0.0", rmt.DEFAULT_PORT)
    assert phone.get("/api/projects").status_code == 401
    assert phone.get("/api/projects", headers={"Authorization": "Bearer cfr_nope"}).status_code == 401
    # открыто: проверка связи (телефон ждёт пробуждения ПК)
    assert phone.get("/api/health").status_code == 200
    # с самого компьютера — без токена, как раньше
    assert pc.get("/api/projects").status_code == 200


def test_management_is_local_only(env):
    _, pc, phone, _, _ = env
    enable(pc)
    tok = pair(pc, phone)["token"]
    h = {"Authorization": f"Bearer {tok}"}
    for method, path in [("get", "/api/remote"), ("post", "/api/remote/pairing"), ("put", "/api/remote")]:
        kw = {"json": {"enabled": False}} if method == "put" else {}
        assert getattr(phone, method)(path, headers=h, **kw).status_code == 403
    # чужой сайт в браузере компьютера не может управлять доступом
    assert pc.post("/api/remote/pairing", headers={"Origin": "https://evil.example"}).status_code == 403
    assert pc.post("/api/remote/pairing", headers={"Origin": "http://tauri.localhost"}).status_code == 200


def test_pairing_flow_bearer_and_path_token(env):
    _, pc, phone, _, tmp = env
    enable(pc)
    code = pc.post("/api/remote/pairing").json()
    assert len(code["code"]) == 9 and code["code"][4] == "-"
    assert code["payload"].startswith("clipfactory://pair?v=1&h=192.168.1.10&p=8791&c=")
    assert "m=AA:BB:CC:DD:EE:FF" in code["payload"] and "b=192.168.1.255" in code["payload"]
    assert code["qr_svg"] is None or code["qr_svg"].lstrip().startswith("<svg")
    r = phone.post("/api/remote/pair", json={"code": code["code"].lower().replace("-", " "), "name": "Pixel 8"})
    assert r.status_code == 200
    tok = r.json()["token"]
    assert tok.startswith("cfr_") and r.json()["device"]["name"] == "Pixel 8"
    # одноразовый
    assert phone.post("/api/remote/pair", json={"code": code["code"], "name": "x"}).status_code == 401
    # заголовок и префикс пути
    assert phone.get("/api/projects", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
    assert phone.get(f"/r/{tok}/api/projects").status_code == 200
    me = phone.get(f"/r/{tok}/api/remote/me").json()
    assert me["device"]["name"] == "Pixel 8" and me["macs"] == ["AA:BB:CC:DD:EE:FF"] and not me["local"]
    # на диске — только хеш
    saved = (tmp / "remote.json").read_text("utf-8")
    assert tok not in saved and rmt.token_hash(tok) in saved
    assert code["code"].replace("-", "") not in saved
    devs = pc.get("/api/remote").json()["devices"]
    assert [d["name"] for d in devs] == ["Pixel 8"] and "token_sha256" not in devs[0]


def test_code_expires(env, monkeypatch):
    app, pc, phone, _, _ = env
    enable(pc)
    code = pc.post("/api/remote/pairing").json()["code"]
    ra = app.state.remote
    t0 = ra.clock()
    ra.clock = lambda: t0 + rmt.CODE_TTL_S + 1
    assert phone.post("/api/remote/pair", json={"code": code}).status_code == 401


def test_revoke_and_unpair_self(env):
    _, pc, phone, _, _ = env
    enable(pc)
    a = pair(pc, phone, "A")
    b = pair(pc, phone, "B")
    ha = {"Authorization": f"Bearer {a['token']}"}
    hb = {"Authorization": f"Bearer {b['token']}"}
    assert pc.delete(f"/api/remote/devices/{a['device']['id']}").status_code == 200
    assert phone.get("/api/projects", headers=ha).status_code == 401
    assert phone.get("/api/projects", headers=hb).status_code == 200
    assert pc.delete("/api/remote/devices/nope").status_code == 404
    assert phone.delete("/api/remote/me", headers=hb).status_code == 200
    assert phone.get("/api/projects", headers=hb).status_code == 401
    assert pc.get("/api/remote").json()["devices"] == []


def test_disable_stops_lan_and_blocks_tokens(env):
    _, pc, phone, lan, _ = env
    enable(pc)
    tok = pair(pc, phone)["token"]
    assert pc.put("/api/remote", json={"enabled": False}).json()["running"] is False
    assert lan.calls[-1] == ("stop",)
    assert phone.get(f"/r/{tok}/api/projects").status_code == 403
    # включили снова — старый телефон работает без нового сопряжения
    enable(pc)
    assert phone.get(f"/r/{tok}/api/projects").status_code == 200


def test_pair_rate_limit_per_ip_and_code_burns(env):
    app, pc, phone, _, _ = env
    enable(pc)
    code = pc.post("/api/remote/pairing").json()["code"]
    for _ in range(rmt.FAILS_PER_IP):
        assert phone.post("/api/remote/pair", json={"code": "WRONGCOD"}).status_code == 401
    # с этого адреса больше нельзя даже с верным кодом
    assert phone.post("/api/remote/pair", json={"code": code}).status_code == 429
    # перебор с разных адресов сжигает код
    for i in range(rmt.FAILS_PER_CODE):
        other = TestClient(app, client=(f"10.0.0.{i + 1}", 1))
        other.post("/api/remote/pair", json={"code": "WRONGCOD"})
    fresh = TestClient(app, client=("10.0.1.1", 1))
    assert fresh.post("/api/remote/pair", json={"code": code}).status_code == 401


def test_settings_validation(env):
    _, pc, _, lan, _ = env
    assert pc.put("/api/remote", json={"port": 8790}).status_code == 400
    assert pc.put("/api/remote", json={"port": 80}).status_code == 400
    assert pc.put("/api/remote", json={"bind": "127.0.0.1"}).status_code == 400
    assert pc.put("/api/remote", json={"bind": "not-an-ip"}).status_code == 400
    st = pc.put("/api/remote", json={"enabled": True, "bind": "192.168.1.10", "port": 9000}).json()
    assert st["bind"] == "192.168.1.10" and st["port"] == 9000
    assert lan.calls[-1] == ("start", "192.168.1.10", 9000)
    # пары кодов без включения нет
    pc.put("/api/remote", json={"enabled": False})
    assert pc.post("/api/remote/pairing").status_code == 409


def test_lan_start_error_is_reported(tmp_path):
    class Busy(FakeLan):
        def start(self, host, port):
            raise rmt.RemoteError(409, "порт занят")

    app = create_app(tmp_path, start_worker=False, lan_server=Busy(), remote_net=lambda: NET)
    st = TestClient(app, client=LOCAL).put("/api/remote", json={"enabled": True}).json()
    assert st["enabled"] and not st["running"] and st["error"] == "порт занят"


def test_download_streams_video_with_auth(env, good_script):
    app, pc, phone, _, tmp = env
    enable(pc)
    tok = pair(pc, phone)["token"]
    pid = pc.post("/api/projects", json={"script": good_script}).json()["id"]
    vid = tmp / "renders" / f"{pid}.mp4"
    vid.write_bytes(b"\x00" * 1000 + b"END")
    app.state.store._x("UPDATE projects SET video_path=? WHERE id=?", (str(vid), pid))
    assert phone.get(f"/api/remote/download/{pid}").status_code == 401
    assert phone.get(f"/r/{tok}/api/remote/download/{pid}?kind=preview").status_code == 404
    r = phone.get(f"/r/{tok}/api/remote/download/{pid}")
    assert r.status_code == 200 and r.content.endswith(b"END")
    assert "attachment" in r.headers["content-disposition"] and f"clip-{pid}.mp4" in r.headers["content-disposition"]
    part = phone.get(f"/r/{tok}/api/remote/download/{pid}", headers={"Range": "bytes=1000-"})
    assert part.status_code == 206 and part.content == b"END"
    assert phone.get(f"/r/{tok}/api/remote/download/nope").status_code == 404


def test_cors_on_401_for_phone_app(env):
    _, pc, phone, _, _ = env
    enable(pc)
    r = phone.get("/api/projects", headers={"Origin": "http://tauri.localhost"})
    assert r.status_code == 401 and r.headers.get("access-control-allow-origin") == "http://tauri.localhost"


def test_log_redaction():
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                            ("1.2.3.4:5", "GET", "/r/cfr_SECRETtoken123456789/api/projects", "1.1", 200), None)
    rmt.RedactTokens().filter(rec)
    assert "SECRET" not in rec.getMessage() and "/r/***/api/projects" in rec.getMessage()


def test_loopback_detection():
    assert rmt.is_loopback("127.0.0.1") and rmt.is_loopback("::1") and rmt.is_loopback("::ffff:127.0.0.1")
    assert not rmt.is_loopback("192.168.1.2") and not rmt.is_loopback("testclient") and not rmt.is_loopback("")


def test_settings_survive_restart(tmp_path):
    lan = FakeLan()
    app = create_app(tmp_path, start_worker=False, lan_server=lan, remote_net=lambda: NET)
    pc = TestClient(app, client=LOCAL)
    enable(pc)
    tok = pair(pc, TestClient(app, client=PHONE))["token"]
    lan2 = FakeLan()
    app2 = create_app(tmp_path, start_worker=False, lan_server=lan2, remote_net=lambda: NET)
    app2.state.remote.apply()  # так делает run() при запуске
    assert lan2.calls == [("start", "0.0.0.0", rmt.DEFAULT_PORT)]
    assert TestClient(app2, client=PHONE).get(f"/r/{tok}/api/projects").status_code == 200
    assert json.loads((tmp_path / "remote.json").read_text("utf-8"))["enabled"] is True


def test_real_uvicorn_lan_server(tmp_path):
    """Настоящий второй сервер в потоке: слушает, требует токен, останавливается."""
    import socket as s
    import httpx

    with s.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    app = create_app(tmp_path, start_worker=False, remote_net=lambda: NET)
    ra = app.state.remote
    ra.configure(enabled=True, bind="0.0.0.0", port=port)
    try:
        assert ra.status()["running"], ra.error
        # с 127.0.0.1 — локальный запрос, без токена
        with httpx.Client(trust_env=False, timeout=5) as h:
            assert h.get(f"http://127.0.0.1:{port}/api/projects").status_code == 200
            # с адреса в сети (если он есть у машины) — нужен токен
            lan_ip = next((a["address"] for a in rmt.network_info()["addresses"]), None)
            if lan_ip and not rmt.is_loopback(lan_ip):
                assert h.get(f"http://{lan_ip}:{port}/api/projects").status_code == 401
                assert h.get(f"http://{lan_ip}:{port}/api/health").status_code == 200
    finally:
        ra.configure(enabled=False)
    assert not ra.status()["running"]
