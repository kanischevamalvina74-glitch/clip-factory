"""Стоковые вставки: разбор ответов Pexels/Pixabay, ключи, скачивание, кадры и рендер с вставкой."""
import io
import subprocess

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from clipfactory.broll import (BrollClip, BrollError, StockItem, StockVideo, darken, parse_pexels, parse_pixabay,
                               pick_file, scene_query)
from clipfactory.main import create_app
from clipfactory.render import ffmpeg_exe
from conftest import GOOD, FakeLLM


class Keys:
    def __init__(self, **kv):
        self.kv = dict(kv)

    def get(self, n):
        return self.kv.get(n, "")

    def set(self, n, v):
        if v and " " in v:
            raise ValueError("Ключ выглядит неправильно")
        if v:
            self.kv[n] = v
        else:
            self.kv.pop(n, None)


PEXELS = {"videos": [
    {"id": 11, "url": "https://www.pexels.com/video/11/", "image": "https://images.pexels.com/v/11.jpg", "duration": 8,
     "user": {"name": "Аня"}, "video_files": [
         {"quality": "hd", "file_type": "video/mp4", "width": 2160, "height": 3840, "link": "https://videos.pexels.com/11-4k.mp4"},
         {"quality": "hd", "file_type": "video/mp4", "width": 1080, "height": 1920, "link": "https://videos.pexels.com/11-hd.mp4"},
         {"quality": "sd", "file_type": "video/mp4", "width": 540, "height": 960, "link": "https://videos.pexels.com/11-sd.mp4"}]},
    {"id": 12, "duration": 2, "video_files": []},
    {"id": 13, "url": "", "image": "", "duration": 2, "user": {"name": "Б"}, "video_files": [
        {"file_type": "video/mp4", "width": 640, "height": 360, "link": "https://videos.pexels.com/13.mp4"}]},
]}
PIXABAY = {"hits": [{"id": 21, "pageURL": "https://pixabay.com/videos/21/", "duration": 12, "user": "max", "videos": {
    "large": {"url": "https://cdn.pixabay.com/v/21-l.mp4", "width": 3840, "height": 2160, "thumbnail": ""},
    "medium": {"url": "https://cdn.pixabay.com/v/21-m.mp4", "width": 1920, "height": 1080,
               "thumbnail": "https://cdn.pixabay.com/v/21-m.jpg"},
    "small": {"url": "https://cdn.pixabay.com/v/21-s.mp4", "width": 1280, "height": 720, "thumbnail": ""}}}]}


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    """Настоящий короткий ролик 320×180, 2 с — для кадров и рендера."""
    p = tmp_path_factory.mktemp("v") / "src.mp4"
    subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=25:duration=2",
                    "-pix_fmt", "yuv420p", str(p)], check=True)
    return p.read_bytes()


def transport(sample: bytes, calls: list):
    def h(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        u = str(req.url)
        if "api.pexels.com" in u:
            if req.headers.get("Authorization") == "bad":
                return httpx.Response(401)
            return httpx.Response(200, json=PEXELS)
        if "pixabay.com/api" in u:
            return httpx.Response(429) if "key=limit" in u else httpx.Response(200, json=PIXABAY)
        if u.endswith(".mp4"):
            return httpx.Response(200, content=sample)
        if u.endswith(".jpg"):
            buf = io.BytesIO()
            Image.new("RGB", (800, 600), "red").save(buf, "JPEG")
            return httpx.Response(200, content=buf.getvalue())
        return httpx.Response(404)
    return httpx.MockTransport(h)


def stock_for(tmp_path, sample, keys=None, calls=None):
    calls = [] if calls is None else calls
    return StockVideo(tmp_path, keys or Keys(pexels="k", pixabay="k"),
                      http=lambda: httpx.Client(transport=transport(sample, calls)))


def test_parse_and_pick():
    items = parse_pexels(PEXELS)
    assert [i.id for i in items] == [11, 13]
    assert items[0].download_url.endswith("11-hd.mp4") and items[0].author == "Аня"
    assert items[1].download_url.endswith("13.mp4")  # нет большого — берём самый большой из есть
    px = parse_pixabay(PIXABAY)
    assert px[0].download_url.endswith("21-s.mp4") and px[0].thumb.endswith("21-m.jpg")
    assert pick_file([]) is None


def test_scene_query():
    assert scene_query("Почему ты не высыпаешься за 8 часов?") == "высыпаешься часов"
    assert scene_query("Сон и кофе", "кофе бодрит") == "сон кофе бодрит"
    assert scene_query("123 !!") == ""


def test_search_keys_and_errors(tmp_path, sample):
    calls: list = []
    st = stock_for(tmp_path, sample, calls=calls)
    assert [i.id for i in st.search("сон", "pexels")] == [11, 13]
    assert "locale=ru-RU" in str(calls[-1].url) and "orientation=portrait" in str(calls[-1].url)
    assert st.search("сон", "pixabay")[0].id == 21 and "lang=ru" in str(calls[-1].url)
    with pytest.raises(BrollError, match="ключ Pexels"):
        stock_for(tmp_path, sample, Keys()).search("сон")
    with pytest.raises(BrollError, match="не принял ключ"):
        stock_for(tmp_path, sample, Keys(pexels="bad")).search("сон")
    with pytest.raises(BrollError, match="Лимит"):
        stock_for(tmp_path, sample, Keys(pixabay="limit")).search("сон", "pixabay")


def test_download_thumb_guard(tmp_path, sample):
    st = stock_for(tmp_path, sample)
    item = parse_pexels(PEXELS)[0]
    name = st.download(item)
    assert name == "pexels-11.mp4" and (tmp_path / "broll" / name).read_bytes() == sample
    with pytest.raises(BrollError, match="не со стока"):
        st.download(item.model_copy(update={"download_url": "https://evil.example/x.mp4"}))
    assert Image.open(io.BytesIO(st.thumb("https://images.pexels.com/v/11.jpg"))).size[0] <= 360
    with pytest.raises(BrollError):
        st.thumb("https://evil.example/a.jpg")
    with pytest.raises(ValueError):
        BrollClip(scene=0, file="../../etc/passwd", provider="pexels", duration=2)


def test_frames_and_prepare(tmp_path, sample):
    st = stock_for(tmp_path, sample)
    name = st.download(parse_pexels(PEXELS)[0])
    clip = BrollClip(scene=0, file=name, provider="pexels", duration=2.0)
    im = st.frame(clip, 0.5, 108, 192)
    assert im.size == (108, 192)
    assert st.frame(clip, 2.5, 108, 192).size == (108, 192)  # зацикливание за концом ролика
    n = st.prepare(clip, 3.0, 108, 192, 10, tmp_path / "fr")
    assert n >= 30  # 3 с при 10 к/с — ролик 2 с зациклен
    d = darken(Image.new("RGB", (10, 20), "white"), 0.5)
    assert d.getpixel((5, 2))[0] < 160 and d.getpixel((5, 19))[0] < d.getpixel((5, 2))[0]


def make(tmp_path, sample, keys=None):
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, render_scale=0.25,
                     stock=stock_for(tmp_path, sample, keys))
    return app, TestClient(app)


def test_api_flow_and_render(tmp_path, sample):
    app, c = make(tmp_path, sample, Keys(pexels="k"))
    st = c.get("/api/broll/status").json()["providers"]
    assert {p["id"]: p["key_set"] for p in st} == {"pexels": True, "pixabay": False}
    assert c.put("/api/broll/keys", json={"pixabay": "x y"}).status_code == 422
    assert c.put("/api/broll/keys", json={"pixabay": "abc"}).json()["providers"][1]["key_set"] is True
    pid = c.post("/api/projects", json={"script": GOOD}).json()["id"]
    c.put(f"/api/projects/{pid}/edit", json={"format": "list"})
    plain = Image.open(io.BytesIO(c.get(f"/api/projects/{pid}/frame.png?t=0.5&scale=0.2").content)).convert("RGB")
    r = c.get("/api/broll/search", params={"q": "сон"}).json()
    assert r["items"][0]["id"] == 11
    p = c.post(f"/api/projects/{pid}/broll", json={"scene": 0, "item": r["items"][0]}).json()
    assert p["edit"]["broll"][0]["file"] == "pexels-11.mp4"
    assert c.post(f"/api/projects/{pid}/broll", json={"scene": 9, "item": r["items"][0]}).status_code == 400
    with_b = Image.open(io.BytesIO(c.get(f"/api/projects/{pid}/frame.png?t=0.5&scale=0.2").content)).convert("RGB")
    assert with_b.tobytes() != plain.tobytes()
    # автоподбор: сцена 0 уже со вставкой — подбирается только сцена 1, другим роликом
    a = c.post(f"/api/projects/{pid}/broll/auto", json={}).json()
    assert [x["scene"] for x in a["added"]] == [1] and a["missed"] == []
    files = {b["scene"]: b["file"] for b in a["project"]["edit"]["broll"]}
    assert files == {0: "pexels-11.mp4", 1: "pexels-13.mp4"}
    # полный рендер с вставками
    c.post(f"/api/projects/{pid}/render")
    app.state.run_pending()
    pr = c.get(f"/api/projects/{pid}").json()
    assert pr["status"] == "done", pr.get("error")
    # удаление вставки
    p = c.delete(f"/api/projects/{pid}/broll/0").json()
    assert [b["scene"] for b in p["edit"]["broll"]] == [1]
    assert c.get("/api/broll/thumb", params={"url": "https://evil.example/a.jpg"}).status_code == 400


def test_auto_without_key(tmp_path, sample):
    _, c = make(tmp_path, sample, Keys())
    pid = c.post("/api/projects", json={"script": GOOD}).json()["id"]
    r = c.post(f"/api/projects/{pid}/broll/auto", json={"provider": "pexels"})
    assert r.status_code == 400 and "ключ" in r.json()["detail"]
    assert c.get("/api/broll/search", params={"q": "сон"}).status_code == 400


def test_missing_file_falls_back(tmp_path, sample):
    """Файл вставки удалили — рендер не падает, сцена с обычным фоном."""
    app, c = make(tmp_path, sample)
    pid = c.post("/api/projects", json={"script": GOOD}).json()["id"]
    c.put(f"/api/projects/{pid}/edit", json={"format": "talking", "broll": [
        {"scene": 0, "file": "pexels-999.mp4", "provider": "pexels", "duration": 3}]})
    assert c.get(f"/api/projects/{pid}/frame.png?t=0.5&scale=0.2").status_code == 200
    c.post(f"/api/projects/{pid}/render")
    app.state.run_pending()
    assert c.get(f"/api/projects/{pid}").json()["status"] == "done"
    assert StockItem(provider="pixabay", id=1, download_url="https://cdn.pixabay.com/a.mp4").thumb == ""
