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


def wait_all(c, sid, states=("draft",), n=200):
    for _ in range(n):
        ps = c.get(f"/api/series/{sid}").json()["projects"]
        if ps and all(p["status"] in states for p in ps):
            return ps
        time.sleep(0.03)
    return ps


def test_series_count_respected(tmp_path):
    _, c, _ = make(tmp_path)
    for count in (1, 3, 5):
        sr = c.post("/api/series", json={"theme": f"Тема {count}", "count": count, "length_s": 15}).json()
        assert sr["count"] == count and len(sr["projects"]) == count
        ps = wait_all(c, sr["id"])
        assert len(ps) == count
    assert sorted(len(s["projects"]) for s in c.get("/api/series").json()) == [1, 3, 5]


def test_regenerate_one_video_keeps_series_settings(tmp_path):
    other = json.loads(json.dumps(GOOD))
    other["title"] = "Новый вариант"
    app, c, llm = make(tmp_path, [GOOD])
    sr = c.post("/api/series", json={"theme": "Факты о сне", "count": 3, "length_s": 20}).json()
    ps = wait_all(c, sr["id"])
    pid = ps[1]["id"]
    # рендерим, чтобы проверить, что старое видео удалится
    c.post(f"/api/projects/{pid}/render")
    app.state.run_pending()
    assert c.get(f"/api/projects/{pid}").json()["has_video"]
    llm.replies = [other]
    llm.calls.clear()
    r = c.post(f"/api/projects/{pid}/regenerate", json={"hint": "больше юмора"})
    assert r.status_code == 200 and r.json()["status"] == "generating"
    assert not (tmp_path / "renders" / f"{pid}.mp4").exists()
    for _ in range(200):
        p = c.get(f"/api/projects/{pid}").json()
        if p["status"] == "draft":
            break
        time.sleep(0.03)
    assert p["title"] == "Новый вариант" and p["has_video"] is False and p["job"] is None
    prompt = llm.calls[0][-1]["content"]
    assert "больше юмора" in prompt and "20 секунд" in prompt and "№2 из серии в 3" in prompt
    assert abs(sum(s["duration_s"] for s in p["script"]["scenes"]) - 20) < 2
    # другие ролики серии не тронуты
    rest = {x["id"]: x for x in c.get(f"/api/series/{sr['id']}").json()["projects"]}
    assert rest[ps[0]["id"]]["title"] == GOOD["title"] and len(rest) == 3


def test_regenerate_without_body_and_conflict(tmp_path):
    _, c, llm = make(tmp_path)
    p = c.post("/api/projects", json={"theme": "Кофе", "length_s": 20}).json()
    for _ in range(200):
        if c.get(f"/api/projects/{p['id']}").json()["status"] == "draft":
            break
        time.sleep(0.03)
    llm.calls.clear()
    assert c.post(f"/api/projects/{p['id']}/regenerate").status_code == 200
    for _ in range(200):
        if llm.calls:
            break
        time.sleep(0.03)
    assert "20 секунд" in llm.calls[0][-1]["content"]  # длительность проекта сохраняется
    assert c.post("/api/projects/nope/regenerate").status_code == 404
    long_hint = {"hint": "x" * 301}
    for _ in range(200):
        if c.get(f"/api/projects/{p['id']}").json()["status"] != "generating":
            break
        time.sleep(0.03)
    assert c.post(f"/api/projects/{p['id']}/regenerate", json=long_hint).status_code == 422


def test_error_card_human_message_then_regenerate_fixes(tmp_path):
    app, c, llm = make(tmp_path, ['{"title": "x", "scenes": []}'])
    sr = c.post("/api/series", json={"theme": "сон", "count": 1, "length_s": 15}).json()
    ps = wait_all(c, sr["id"], states=("error",))
    p = ps[0]
    assert p["status"] == "error"
    assert "validation" not in p["error"] and "too_short" not in p["error"]
    assert "Перегенерировать" in p["error"]
    llm.replies = [GOOD]
    c.post(f"/api/projects/{p['id']}/regenerate")
    ps = wait_all(c, sr["id"])
    assert ps[0]["status"] == "draft" and ps[0]["error"] is None


def test_legacy_pydantic_error_is_humanized(tmp_path):
    app, c, _ = make(tmp_path)
    p = c.post("/api/projects", json={"script": GOOD}).json()
    raw = ("Модель дважды вернула некорректный сценарий: 1 validation error for Script scenes List should "
           "have at least 1 item after validation, not 0 (type=too_short)")
    app.state.store.update_project(p["id"], state="error", error=raw)
    e = c.get(f"/api/projects/{p['id']}").json()["error"]
    assert "validation" not in e and "Перегенерировать" in e


def test_delete_video_removes_files_and_updates_series(tmp_path):
    app, c, _ = make(tmp_path)
    sr = c.post("/api/series", json={"theme": "сон", "count": 2, "length_s": 10}).json()
    ps = wait_all(c, sr["id"])
    pid = ps[0]["id"]
    c.post(f"/api/projects/{pid}/render")
    app.state.run_pending()
    (tmp_path / "uploads" / f"music_{pid}.mp3").write_bytes(b"x")
    rec = tmp_path / "recordings" / pid
    rec.mkdir(parents=True)
    (rec / "full.wav").write_bytes(b"x")
    assert (tmp_path / "renders" / f"{pid}.mp4").exists()
    assert c.delete(f"/api/projects/{pid}").status_code == 200
    assert not (tmp_path / "renders" / f"{pid}.mp4").exists()
    assert not (tmp_path / "uploads" / f"music_{pid}.mp3").exists()
    assert not rec.exists()
    assert c.get(f"/api/projects/{pid}").status_code == 404
    s = c.get(f"/api/series/{sr['id']}").json()
    assert len(s["projects"]) == 1 and s["count"] == 1
    assert all(j["project_id"] != pid for j in c.get("/api/jobs").json())
    # удаление последнего ролика удаляет и пустую серию
    c.delete(f"/api/projects/{s['projects'][0]['id']}")
    assert c.get(f"/api/series/{sr['id']}").status_code == 404


def test_delete_series_removes_everything(tmp_path):
    app, c, _ = make(tmp_path)
    keep = c.post("/api/series", json={"theme": "оставить", "count": 1, "length_s": 10}).json()
    sr = c.post("/api/series", json={"theme": "удалить", "count": 3, "length_s": 10}).json()
    ps = wait_all(c, sr["id"])
    wait_all(c, keep["id"])
    c.post(f"/api/projects/{ps[0]['id']}/render")
    app.state.run_pending()
    r = c.delete(f"/api/series/{sr['id']}")
    assert r.status_code == 200 and r.json()["removed"] == 3
    assert c.get(f"/api/series/{sr['id']}").status_code == 404
    assert not list((tmp_path / "renders").glob(f"{ps[0]['id']}*"))
    assert [s["id"] for s in c.get("/api/series").json()] == [keep["id"]]
    assert len(c.get("/api/projects").json()) == 1
    assert c.delete(f"/api/series/{sr['id']}").status_code == 404


def test_delete_while_generating_does_not_resurrect(tmp_path):
    import threading
    gate = threading.Event()

    class SlowLLM(FakeLLM):
        def chat(self, messages, temperature=None, schema=None):
            gate.wait(5)
            return super().chat(messages, temperature, schema)

    llm = SlowLLM([GOOD])
    app = create_app(tmp_path, llm_factory=lambda: llm, start_worker=False, render_scale=0.25)
    c = TestClient(app)
    p = c.post("/api/projects", json={"theme": "сон"}).json()
    assert c.delete(f"/api/projects/{p['id']}").status_code == 200
    gate.set()
    time.sleep(0.3)
    assert c.get(f"/api/projects/{p['id']}").status_code == 404
    assert c.get("/api/projects").json() == []
