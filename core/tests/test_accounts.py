"""Аккаунты веб-версии: вход обязателен, у каждого свои серии и ролики, общие настройки — у администратора."""
import pytest
from fastapi.testclient import TestClient

from clipfactory.accounts import check_password, hash_password
from clipfactory.main import create_app
from conftest import GOOD, FakeLLM
from test_api import wait_all


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPFACTORY_AUTH", "1")
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, render_scale=0.25)
    return app


def client(app, email=None, password="секрет-123", register=True):
    c = TestClient(app)
    if email:
        r = c.post(f"/api/auth/{'register' if register else 'login'}", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
    return c


def test_password_hash():
    h = hash_password("пароль-1")
    assert h.startswith("scrypt$") and "пароль" not in h
    assert check_password("пароль-1", h) and not check_password("пароль-2", h) and not check_password("x", "bad")


def test_desktop_has_no_login(tmp_path, monkeypatch):
    monkeypatch.delenv("CLIPFACTORY_AUTH", raising=False)
    c = TestClient(create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False))
    assert c.get("/api/auth/me").json() == {"enabled": False, "user": None, "signup": False}
    assert c.get("/api/series").status_code == 200
    assert c.post("/api/auth/login", json={"email": "a@b.ru", "password": "12345678"}).status_code == 404


def test_login_required_and_session(web):
    anon = TestClient(web)
    assert anon.get("/api/series").status_code == 401
    assert anon.get("/api/health").status_code == 200
    me = anon.get("/api/auth/me").json()
    assert me["enabled"] and me["user"] is None and me["signup"]

    a = client(web, "Anna@Example.com")
    me = a.get("/api/auth/me").json()["user"]
    assert me["email"] == "anna@example.com" and me["admin"] is True  # первый аккаунт — администратор
    assert a.get("/api/series").status_code == 200

    # Bearer-токен для скриптов
    tok = TestClient(web).post("/api/auth/login", json={"email": "anna@example.com", "password": "секрет-123"}).json()
    assert TestClient(web).get("/api/series", headers={"Authorization": f"Bearer {tok['token']}"}).status_code == 200

    a.post("/api/auth/logout")
    assert a.get("/api/series").status_code == 401


def test_register_and_login_errors(web, monkeypatch):
    c = TestClient(web)
    assert c.post("/api/auth/register", json={"email": "плохой", "password": "12345678"}).status_code == 400
    assert c.post("/api/auth/register", json={"email": "a@b.ru", "password": "123"}).status_code == 400
    client(web, "a@b.ru")
    assert c.post("/api/auth/register", json={"email": "A@b.ru", "password": "12345678"}).status_code == 409
    for _ in range(5):
        assert c.post("/api/auth/login", json={"email": "a@b.ru", "password": "не тот"}).status_code == 401
    r = c.post("/api/auth/login", json={"email": "a@b.ru", "password": "секрет-123"})
    assert r.status_code == 429  # пауза после пяти неудачных попыток
    monkeypatch.setenv("CLIPFACTORY_SIGNUP", "closed")
    assert c.post("/api/auth/register", json={"email": "c@d.ru", "password": "12345678"}).status_code == 403
    assert c.get("/api/auth/me").json()["signup"] is False


def test_each_user_sees_only_own_videos(web):
    a, b = client(web, "a@b.ru"), client(web, "b@b.ru")
    assert b.get("/api/auth/me").json()["user"]["admin"] is False
    sr = a.post("/api/series", json={"theme": "Факты о сне", "count": 2, "length_s": 10}).json()
    pid = wait_all(a, sr["id"])[0]["id"]
    a.post(f"/api/projects/{pid}/render")
    assert len(a.get("/api/series").json()) == 1 and len(a.get("/api/jobs").json()) == 1
    # чужое не видно и не трогается
    assert b.get("/api/series").json() == [] and b.get("/api/jobs").json() == []
    assert b.get(f"/api/series/{sr['id']}").status_code == 404
    assert b.get(f"/api/projects/{pid}").status_code == 404
    assert b.delete(f"/api/projects/{pid}").status_code == 404
    assert b.post(f"/api/projects/{pid}/render").status_code == 404
    # воркер (без владельца) рендерит задачи всех
    web.state.run_pending()
    assert a.get(f"/api/projects/{pid}").json()["has_video"]


def test_settings_admin_only_and_old_videos_go_to_admin(tmp_path, monkeypatch):
    monkeypatch.delenv("CLIPFACTORY_AUTH", raising=False)
    desk = TestClient(create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False))
    sid = desk.post("/api/series", json={"theme": "Старая серия", "count": 1, "length_s": 10}).json()["id"]
    wait_all(desk, sid)
    monkeypatch.setenv("CLIPFACTORY_AUTH", "1")
    web = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False)
    admin, user = client(web, "admin@b.ru"), client(web, "user@b.ru")
    assert [s["id"] for s in admin.get("/api/series").json()] == [sid]
    assert user.get("/api/series").json() == []
    assert user.put("/api/settings", json={"tts": {"default_speed": 1.1}}).status_code == 403
    assert admin.put("/api/settings", json={"tts": {"default_speed": 1.1}}).status_code == 200
