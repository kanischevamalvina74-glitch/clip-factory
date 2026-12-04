import json
import time

from fastapi.testclient import TestClient

from clipfactory.config import SettingsStore, mask_key
from clipfactory.main import create_app
from conftest import GOOD, FakeLLM


def make(tmp_path, replies=None):
    llm = FakeLLM(replies or [GOOD])
    app = create_app(tmp_path, llm_factory=lambda: llm, start_worker=False, render_scale=0.25)
    return app, TestClient(app), llm


def test_settings_key_masked(tmp_path):
    app, c, _ = make(tmp_path)
    secret = "sk-or-v1-abcdef1234567890SECRET"
    r = c.put("/api/settings", json={"llm": {"provider": "openai-compatible", "api_key": secret}})
    assert r.status_code == 200
    body = r.text
    assert secret not in body
    assert r.json()["llm"]["api_key"] == mask_key(secret)
    assert r.json()["llm"]["api_key_set"] is True
    assert secret not in c.get("/api/settings").text
    # повторное сохранение маски не затирает ключ
    c.put("/api/settings", json={"llm": {"api_key": r.json()["llm"]["api_key"], "api_model": "x/y"}})
    assert SettingsStore(tmp_path).load().llm.api_key == secret


def test_mask_short_and_empty():
    assert mask_key("") == ""
    assert "abc" not in mask_key("abcdef")


def test_series_generate_edit_render_download(tmp_path):
    app, c, llm = make(tmp_path)
    r = c.post("/api/series", json={"theme": "Факты о сне", "count": 2, "length_s": 10})
    assert r.status_code == 200
    sid = r.json()["id"]
    for _ in range(100):
        ps = c.get(f"/api/series/{sid}").json()["projects"]
        if all(p["status"] == "draft" for p in ps):
            break
        time.sleep(0.05)
    assert len(ps) == 2 and all(p["script"] for p in ps)
    # промпт серии упоминает номер ролика
    assert any("№2 из серии" in m["content"] for call in llm.calls for m in call)
    pid = ps[0]["id"]
    script = ps[0]["script"]
    script["scenes"][0]["text"] = "Новый заголовок"
    script["scenes"][0]["animation"] = "typewriter"
    assert c.put(f"/api/projects/{pid}", json={"script": script}).status_code == 200
    assert c.get(f"/api/projects/{pid}").json()["script"]["scenes"][0]["text"] == "Новый заголовок"
    png = c.get(f"/api/projects/{pid}/scenes/0/preview.png?scale=0.2")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    job = c.post(f"/api/projects/{pid}/render").json()
    assert job["status"] == "queued"
    assert c.get(f"/api/projects/{pid}").json()["status"] == "queued"
    assert any(j["id"] == job["id"] for j in c.get("/api/jobs").json())
    app.state.run_pending()
    p = c.get(f"/api/projects/{pid}").json()
    assert p["status"] == "done", p
    v = c.get(f"/api/projects/{pid}/video")
    assert v.status_code == 200 and v.content[4:8] == b"ftyp"


def test_chat_revises_script(tmp_path):
    revised = json.loads(json.dumps(GOOD))
    revised["scenes"].append({"template": "cta", "duration_s": 2, "text": "Подпишись"})
    app, c, llm = make(tmp_path, [revised])
    p = c.post("/api/projects", json={"script": GOOD}).json()
    r = c.post(f"/api/projects/{p['id']}/chat", json={"message": "добавь призыв в конце"})
    assert r.status_code == 200
    assert r.json()["project"]["script"]["scenes"][-1]["template"] == "cta"


def test_bad_script_rejected(tmp_path):
    _, c, _ = make(tmp_path)
    r = c.post("/api/projects", json={"script": {"title": "x", "scenes": [{"template": "nope", "text": "a"}]}})
    assert r.status_code == 422
