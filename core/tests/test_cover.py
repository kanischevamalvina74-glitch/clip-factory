"""Обложка ролика и пакетный экспорт серии."""
import io
import time
import zipfile

from fastapi.testclient import TestClient
from PIL import Image

from clipfactory.cover import CoverSettings, compose_cover, text_area
from clipfactory.editor_api import describe, safe_name
from clipfactory.main import create_app
from conftest import GOOD, FakeLLM


def make(tmp_path):
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, render_scale=0.25)
    return app, TestClient(app)


def test_text_area_inside_grid_and_zone():
    x0, y0, x1, y1 = text_area(1080, 1920, None)
    assert y0 >= 240 and y1 <= 1680
    tx0, ty0, tx1, ty1 = text_area(1080, 1920, "tiktok")
    assert ty1 <= 1920 - 480 and tx1 <= 1080 - 150


def test_compose_cover_styles_and_long_title():
    bg = Image.new("RGB", (270, 480), (240, 240, 240))
    for style in ("plate", "outline", "clean"):
        img = compose_cover(bg, "Три факта о сне, которые меняют всё", CoverSettings(style=style))
        assert img.size == (270, 480) and img.mode == "RGB"
        # текст и затемнение заметно меняют светлый фон по центру
        assert img.getpixel((135, 240)) != (240, 240, 240)
    long = compose_cover(bg, "очень " * 30, CoverSettings(position="top"))
    assert long.size == (270, 480)
    # строки за пределами области заголовка не трогаются у краёв сетки 3:4
    assert compose_cover(bg, "Сон", CoverSettings(position="center")).getpixel((5, 5)) == (240, 240, 240)


def test_safe_name_and_describe():
    assert safe_name('Кофе: правда/миф?  * часть 1.') == "Кофе правда миф часть 1"
    assert len(safe_name("я" * 200)) == 60
    d = describe({"title": "Сон", "script": {"scenes": [{"text": "Хук", "voiceover": "Почему ты не спишь?"},
                                                         {"text": "Пункт"}, {"text": "Подпишись"}]}}, "01 Сон")
    assert "Описание: Почему ты не спишь?" in d and "Тезисы: Пункт" in d and "Подпишись" not in d


def test_cover_endpoint_with_and_without_format(tmp_path):
    _, c = make(tmp_path)
    p = c.post("/api/projects", json={"script": GOOD}).json()
    r = c.get(f"/api/projects/{p['id']}/cover.jpg?scale=0.25")
    assert r.status_code == 200 and r.content[:3] == b"\xff\xd8\xff"
    assert Image.open(io.BytesIO(r.content)).size == (270, 480)
    c.put(f"/api/projects/{p['id']}/edit", json={"format": "talking", "platform": "reels",
                                                 "cover": {"title": "Своя обложка", "style": "outline", "t": 1.0}})
    e = c.get(f"/api/projects/{p['id']}/edit").json()
    assert e["cover"] == {"title": "Своя обложка", "t": 1.0, "style": "outline", "position": "center"}
    # частичная правка обложки не сбрасывает остальные поля
    c.put(f"/api/projects/{p['id']}/edit", json={"cover": {"position": "top"}})
    assert c.get(f"/api/projects/{p['id']}/edit").json()["cover"]["title"] == "Своя обложка"
    r = c.get(f"/api/projects/{p['id']}/cover.jpg?scale=0.25&download=true")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert c.put(f"/api/projects/{p['id']}/edit", json={"cover": {"style": "neon"}}).status_code == 422


def _series(c, n=3):
    sid = c.post("/api/series", json={"theme": "Сон", "count": n, "length_s": 10}).json()["id"]
    for _ in range(200):
        ps = c.get(f"/api/series/{sid}").json()["projects"]
        if len(ps) == n and all(p["status"] == "draft" for p in ps):
            return sid, ps
        time.sleep(0.03)
    raise AssertionError("серия не сгенерировалась")


def test_series_batch_render_and_export(tmp_path):
    app, c = make(tmp_path)
    sid, ps = _series(c)
    assert c.get(f"/api/series/{sid}/export.zip").status_code == 409
    # один ролик «готов»: подкладываем файл
    vid = tmp_path / "ready.mp4"
    vid.write_bytes(b"\x00\x00\x00\x18ftypmp42fake")
    app.state.store.update_project(ps[0]["id"], video_path=str(vid))
    r = c.post(f"/api/series/{sid}/render").json()
    assert r == {"queued": 2, "skipped": 1, "jobs": r["jobs"]} and len(r["jobs"]) == 2
    # повторный вызов не плодит задания
    assert c.post(f"/api/series/{sid}/render").json()["jobs"] == r["jobs"]
    assert c.post(f"/api/series/{sid}/render?only_missing=false").json()["queued"] == 3
    info = c.get(f"/api/series/{sid}/export").json()
    assert info["ready"] == 1 and info["total"] == 3
    z = c.get(f"/api/series/{sid}/export.zip")
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    title = safe_name(ps[0]["title"])
    assert f"01 {title}.mp4" in names and f"01 {title}.jpg" in names and "описания.txt" in names
    txt = zipfile.ZipFile(io.BytesIO(z.content)).read("описания.txt").decode()
    assert "Ещё не отрендерены: 02" in txt
    assert c.get("/api/series/nope/export.zip").status_code == 404
    assert c.post("/api/series/nope/render").status_code == 404
