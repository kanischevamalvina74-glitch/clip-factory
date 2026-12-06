from fastapi.testclient import TestClient

from clipfactory import main as cf_main
from clipfactory.main import create_app
from conftest import GOOD, FakeLLM


def make(tmp_path):
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, render_scale=0.25)
    return TestClient(app)


def test_logo_small_saved_whole(tmp_path):
    c = make(tmp_path)
    payload = b"\x89PNG" + b"x" * (3 * cf_main.UPLOAD_CHUNK + 17)  # несколько чанков
    r = c.post("/api/brand/logo", files={"file": ("logo.png", payload, "image/png")})
    assert r.status_code == 200
    assert (tmp_path / "uploads" / "logo.png").read_bytes() == payload


def test_logo_too_big_rejected_not_truncated(tmp_path):
    c = make(tmp_path)
    payload = b"x" * (10_000_000 + 1)
    r = c.post("/api/brand/logo", files={"file": ("logo.png", payload, "image/png")})
    assert r.status_code == 413
    assert "Логотип" in r.json()["detail"]
    assert not (tmp_path / "uploads" / "logo.png").exists()


def test_photo_too_big_rejected(tmp_path):
    c = make(tmp_path)
    r = c.post("/api/character/from-photo", files={"file": ("a.jpg", b"x" * (15_000_000 + 1), "image/jpeg")})
    assert r.status_code == 413
