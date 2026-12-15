"""Страница «Шаблоны»: макеты сцен с превью и создание ролика по шаблону галереи."""
import json

from fastapi.testclient import TestClient

from clipfactory import templates_lib
from clipfactory.main import create_app
from clipfactory.script import ALL_TEMPLATES
from conftest import GOOD, FakeLLM
from test_api import wait_all

THREE = {"title": "Python против Java", "scenes": [
    {"template": "title", "duration_s": 3, "text": "Что учить первым?"},
    {"template": "bullets", "duration_s": 3, "text": "Сравним", "items": ["А: проще", "Б: быстрее"]},
    {"template": "cta", "duration_s": 3, "text": "Подпишись"}]}


def make(tmp_path, replies=None):
    llm = FakeLLM(replies or [GOOD])
    app = create_app(tmp_path, llm_factory=lambda: llm, start_worker=False, render_scale=0.25)
    return app, TestClient(app), llm


def test_scene_layouts_list_all_seventeen(tmp_path):
    _app, c, _ = make(tmp_path)
    got = c.get("/api/templates").json()
    assert [t["id"] for t in got] == list(ALL_TEMPLATES) and len(got) == 17
    assert all(t["name"] and t["description"] for t in got)
    assert sum(t["base"] for t in got) == 8
    names = {t["id"]: t["name"] for t in got}
    assert names["step_map"] == "Карта шагов" and names["card_grid"] == "Сетка карточек"
    assert next(t for t in got if t["id"] == "stat")["name"] == "Статистика"


def test_scene_layout_preview_png_for_every_layout_and_cached(tmp_path):
    _app, c, _ = make(tmp_path)
    for tid in ALL_TEMPLATES:
        r = c.get(f"/api/templates/{tid}/preview.png?scale=0.12")
        assert r.status_code == 200 and r.content[:4] == b"\x89PNG", tid
        assert "max-age" in r.headers["cache-control"]
    again = c.get("/api/templates/quiz/preview.png?scale=0.12")
    assert again.content == c.get("/api/templates/quiz/preview.png?scale=0.12").content
    assert c.get("/api/templates/nope/preview.png").status_code == 404


def test_gallery_public_has_description():
    pub = templates_lib.public()
    assert len(pub) == 16 and all(g["description"] for g in pub)
    assert all(g["category"] in templates_lib.CATEGORIES for g in pub)


def test_series_with_template_applies_format_and_scene_templates(tmp_path):
    _app, c, llm = make(tmp_path, [json.loads(json.dumps(THREE))])
    r = c.post("/api/series", json={"theme": "Python или Java", "count": 1, "length_s": 15,
                                    "template_id": "compare"})
    assert r.status_code == 200
    p = wait_all(c, r.json()["id"])[0]
    assert [s["template"] for s in p["script"]["scenes"]] == ["title", "compare", "cta"]
    e = c.get(f"/api/projects/{p['id']}/edit").json()
    assert e["template_id"] == "compare" and e["captions"]["style"] == "plate"
    prompt = llm.calls[0][-1]["content"]
    assert "«Сравнение»" in prompt


def test_series_with_format_template_sets_edit_format(tmp_path):
    _app, c, _ = make(tmp_path)
    r = c.post("/api/series", json={"theme": "Топ привычек", "count": 1, "length_s": 20,
                                    "template_id": "top_list"})
    p = wait_all(c, r.json()["id"])[0]
    e = c.get(f"/api/projects/{p['id']}/edit").json()
    assert e["format"] == "list" and e["template_id"] == "top_list"


def test_series_unknown_template_404_and_no_series_created(tmp_path):
    _app, c, _ = make(tmp_path)
    r = c.post("/api/series", json={"theme": "Тема", "count": 1, "length_s": 15, "template_id": "nope"})
    assert r.status_code == 404
    assert c.get("/api/series").json() == []


def test_series_without_template_unchanged(tmp_path):
    _app, c, llm = make(tmp_path)
    r = c.post("/api/series", json={"theme": "Сон", "count": 1, "length_s": 10})
    p = wait_all(c, r.json()["id"])[0]
    assert [s["template"] for s in p["script"]["scenes"]] == ["title", "bar_chart"]
    assert "шаблону" not in llm.calls[0][-1]["content"]
