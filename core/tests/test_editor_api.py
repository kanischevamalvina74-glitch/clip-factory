"""HTTP API экрана редактора (E2)."""
import httpx
from fastapi.testclient import TestClient

from clipfactory.main import create_app
from conftest import FakeLLM
from test_editor_core import OV, click_track, five_scenes, mock_web

REVISED = {"title": "Пять шагов", "scenes": [
    {"template": "title", "duration_s": 2, "text": "Острый хук", "role": "hook"},
    {"template": "bullets", "duration_s": 2, "text": "Проблема", "items": ["А", "Б"]},
    {"template": "cta", "duration_s": 2, "text": "Подпишись"}]}


def make(tmp_path, replies=None):
    llm = FakeLLM(replies or [REVISED])
    app = create_app(tmp_path, llm_factory=lambda: llm, start_worker=False, render_scale=0.25,
                     webmusic=mock_web(tmp_path), preview_scale=0.6)
    c = TestClient(app)
    p = c.post("/api/projects", json={"script": five_scenes().model_dump()}).json()
    return app, c, p["id"], llm


def test_meta(tmp_path):
    _app, c, _pid, _ = make(tmp_path)
    m = c.get("/api/editor/meta").json()
    assert len(m["formats"]) == 5 and len(m["templates"]) == 14
    assert {r["id"] for r in m["roles"]} == {"hook", "problem", "demo", "twist", "cta"}
    assert any(d["id"] == "hook" for d in m["director"]) and m["stickers"]
    r = c.get("/api/edit-templates/kinetic/preview.png?scale=0.15")
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    assert c.get("/api/edit-templates/nope/preview.png").status_code == 404


def test_edit_get_put_merge_and_validation(tmp_path):
    _app, c, pid, _ = make(tmp_path)
    e = c.get(f"/api/projects/{pid}/edit").json()
    assert e["format"] is None and e["captions"]["style"] == "word" and "rendered" not in e
    r = c.put(f"/api/projects/{pid}/edit", json={"format": "split", "captions": {"highlight": "#ff0000"},
                                                  "rendered": {"key": "hack"}})
    assert r.status_code == 200
    e = c.get(f"/api/projects/{pid}/edit").json()
    assert e["format"] == "split" and e["captions"]["highlight"] == "#FF0000" and e["captions"]["style"] == "word"
    assert c.put(f"/api/projects/{pid}/edit", json={"format": "bogus"}).status_code == 422
    assert c.put(f"/api/projects/{pid}/edit", json={"character2_id": "missing"}).status_code == 404
    assert c.get("/api/projects/nope/edit").status_code == 404


def test_timeline_and_frame(tmp_path):
    _app, c, pid, _ = make(tmp_path)
    tl = c.get(f"/api/projects/{pid}/timeline").json()
    assert len(tl["scenes"]) == 5 and tl["estimated"] is True
    assert [s["role"] for s in tl["scenes"]] == ["hook", "problem", "demo", "twist", "cta"]
    assert tl["scenes"][0]["role_name"] == "Хук" and tl["words"] and tl["music"] is None
    assert abs(sum(s["duration"] for s in tl["scenes"]) - tl["total"]) < 0.01
    png = c.get(f"/api/projects/{pid}/frame.png?t=1.0&scale=0.15")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    c.put(f"/api/projects/{pid}/edit", json={"format": "talking"})
    png = c.get(f"/api/projects/{pid}/frame.png?t=99&scale=0.15")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"


def test_words_save_and_reset(tmp_path):
    _app, c, pid, _ = make(tmp_path)
    words = c.get(f"/api/projects/{pid}/timeline").json()["words"]
    words[0]["text"] = "ТОРМОЗИТ"
    words[0]["key"] = True
    assert c.put(f"/api/projects/{pid}/words", json={"words": words}).status_code == 200
    tl = c.get(f"/api/projects/{pid}/timeline").json()
    assert tl["words_custom"] and tl["words"][0]["text"] == "ТОРМОЗИТ" and tl["words"][0]["key"] is True
    assert c.put(f"/api/projects/{pid}/words", json={"words": [{"bad": 1}]}).status_code == 422
    c.delete(f"/api/projects/{pid}/words")
    assert not c.get(f"/api/projects/{pid}/timeline").json()["words_custom"]


def test_stickers_auto(tmp_path):
    _app, c, pid, _ = make(tmp_path)
    p = c.post(f"/api/projects/{pid}/stickers/auto").json()
    texts = [s["text"] for s in p["edit"]["stickers"]]
    assert "85%" in texts
    assert c.get(f"/api/projects/{pid}/timeline").json()["stickers"]


def test_director_and_template(tmp_path):
    _app, c, pid, llm = make(tmp_path)
    c.put(f"/api/projects/{pid}/words", json={"words": c.get(f"/api/projects/{pid}/timeline").json()["words"]})
    r = c.post(f"/api/projects/{pid}/director", json={"action": "hook"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["project"]["script"]["scenes"][0]["text"] == "Острый хук" and "Хук" in body["reply"]
    assert body["project"]["edit"]["words"] is None  # старые слова сброшены
    assert c.post(f"/api/projects/{pid}/director", json={"action": "nope"}).status_code == 400
    r = c.post(f"/api/projects/{pid}/template/kinetic")
    assert r.status_code == 200
    p = r.json()["project"]
    assert p["edit"]["format"] == "talking" and p["edit"]["template_id"] == "kinetic"
    assert p["script"]["scenes"][0]["template"] == "kinetic" and p["script"]["scenes"][-1]["template"] == "cta"
    assert c.post(f"/api/projects/{pid}/template/nope").status_code == 404
    # шаблон сохраняется при правке режиссёром
    r = c.post(f"/api/projects/{pid}/director", json={"action": "custom", "extra": "короче"})
    assert r.json()["project"]["script"]["scenes"][0]["template"] == "kinetic"


def test_director_llm_error_is_human(tmp_path):
    _app, c, pid, _ = make(tmp_path, replies=["не json вовсе"])
    r = c.post(f"/api/projects/{pid}/director", json={"action": "shorter"})
    assert r.status_code == 502 and "Traceback" not in r.text


def test_music_web_search_import_export(tmp_path):
    _app, c, pid, _ = make(tmp_path)
    r = c.get("/api/music/web/search?q=весёлая")
    assert r.status_code == 200 and r.json()["query"] == "happy"
    res = r.json()["results"]
    assert [t["title"] for t in res] == ["Sunny"]
    assert c.get("/api/music/web/search?q=%20").status_code == 400
    assert c.get("/api/music/web/search?q=rock&source=jamendo").status_code == 502  # нет client_id
    c.put("/api/settings", json={"music_web": {"jamendo_client_id": "ok"}})
    assert c.get("/api/music/web/search?q=rock&source=jamendo").json()["results"][0]["title"] == "Drive"
    t = res[0]
    p = c.post(f"/api/projects/{pid}/music/web", json=t).json()
    assert p["audio"]["music_source"] == "upload" and p["audio"]["music_license"].startswith("CC BY")
    assert "Ann" in p["audio"]["music_attribution"]
    ex = c.get(f"/api/projects/{pid}/export").json()
    assert ex["attribution"] and "Ann" in ex["description"]
    # некоммерческий трек при выключенной галочке — отказ
    nc = {**t, "personal_only": True}
    assert c.post(f"/api/projects/{pid}/music/web", json=nc).status_code == 400
    # свой файл стирает чужую атрибуцию
    f = click_track(tmp_path / "own.wav")
    p = c.post(f"/api/projects/{pid}/music", files={"file": ("own.wav", f.read_bytes(), "audio/wav")}).json()
    assert "music_attribution" not in p["audio"]
    assert c.get(f"/api/projects/{pid}/export").json()["attribution"] == []


def test_beats_and_timeline_with_music(tmp_path):
    _app, c, pid, _ = make(tmp_path)
    assert c.get(f"/api/projects/{pid}/beats").json()["times"] == []
    f = click_track(tmp_path / "c.wav", seconds=12)
    c.post(f"/api/projects/{pid}/music", files={"file": ("c.wav", f.read_bytes(), "audio/wav")})
    b = c.get(f"/api/projects/{pid}/beats").json()
    assert b["bpm"] and len(b["times"]) > 5
    assert len(c.get(f"/api/projects/{pid}/beats?unit=bar").json()["times"]) < len(b["times"])
    c.put(f"/api/projects/{pid}/edit", json={"format": "talking", "beat": {"enabled": True, "strength": 1.0}})
    tl = c.get(f"/api/projects/{pid}/timeline").json()
    assert tl["music"]["name"] == "c.wav" and tl["beats"]["times"]
    grid = tl["beats"]["times"]
    for s in tl["scenes"]:
        end = s["start"] + s["duration"]
        assert min(abs(end - g) for g in grid) < 0.01


def test_preview_and_full_render(tmp_path):
    app, c, pid, _ = make(tmp_path)
    c.put(f"/api/projects/{pid}/edit", json={"format": "list"})
    assert c.get(f"/api/projects/{pid}/video?kind=preview").status_code == 404
    assert c.post(f"/api/projects/{pid}/render?kind=weird").status_code == 400
    job = c.post(f"/api/projects/{pid}/render?kind=preview").json()
    assert job["kind"] == "preview"
    # предпросмотр не меняет статус карточки
    p = c.get(f"/api/projects/{pid}").json()
    assert p["status"] == "draft" and p["preview_job"]["status"] == "queued"
    app.state.run_pending()
    p = c.get(f"/api/projects/{pid}").json()
    assert p["preview_job"]["status"] == "done", p["preview_job"]
    assert p["preview_mtime"] and not p["has_video"]
    r = c.get(f"/api/projects/{pid}/video?kind=preview")
    assert r.status_code == 200 and len(r.content) > 1000
    tl = c.get(f"/api/projects/{pid}/timeline").json()
    assert tl["estimated"] is False and tl["video"]["preview"]
    c.post(f"/api/projects/{pid}/render")
    app.state.run_pending()
    p = c.get(f"/api/projects/{pid}").json()
    assert p["status"] == "done" and p["has_video"]
    assert c.get(f"/api/projects/{pid}/video").status_code == 200
    # удаление ролика убирает и предпросмотр
    c.delete(f"/api/projects/{pid}")
    assert not list((tmp_path / "renders").glob(f"{pid}*"))
