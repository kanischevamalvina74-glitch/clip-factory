"""Безопасные зоны TikTok, Reels и Shorts: субтитры, логотип, стикеры."""
from fastapi.testclient import TestClient

from clipfactory import safezones
from clipfactory.config import BrandSettings
from clipfactory.edit import ProjectEdit, Sticker
from clipfactory.formats import Composer
from clipfactory.main import create_app
from clipfactory.render import H, W, Ctx
from clipfactory.script import Script
from conftest import GOOD, FakeLLM


def test_all_is_strictest():
    a = safezones.PLATFORMS["all"]
    for k in ("tiktok", "reels", "shorts"):
        z = safezones.PLATFORMS[k]
        assert a.top >= z.top and a.bottom >= z.bottom and a.right >= z.right and a.left >= z.left
    ids = [p["id"] for p in safezones.catalog()]
    assert ids == ["tiktok", "reels", "shorts", "all"]


def test_caption_clamp_and_width():
    y = safezones.clamp_caption_y("tiktok", 0.8 * H, W, H, 90, 90)
    assert y == H - 480 - 90
    assert safezones.clamp_caption_y(None, 0.8 * H, W, H, 90, 90) == 0.8 * H
    assert safezones.clamp_caption_y("reels", 10, W, H, 50, 50) == 220 + 50
    assert safezones.caption_max_width("tiktok", W, H, W * 0.86) == 2 * (W / 2 - 150)
    assert safezones.caption_max_width(None, W, H, 500) == 500


def test_logo_inside_zone():
    assert safezones.logo_xy(None, W, H, 100, 50, 50, 60) == (W - 150, 60)
    x, y = safezones.logo_xy("shorts", W, H, 100, 50, 50, 60)
    assert (x, y) == (W - 140 - 100, 150)


def test_sticker_check_and_fix():
    bad = Sticker(text="СКИДКА", start=0, end=2, x=0.95, y=0.9)
    good = Sticker(text="ОК", start=0, end=2, x=0.5, y=0.5)
    issues = safezones.check("tiktok", [bad, good], True, "auto", False)
    assert len(issues) == 1 and issues[0]["id"] == bad.id
    fx, fy = issues[0]["fix"]["x"], issues[0]["fix"]["y"]
    assert safezones.inside("tiktok", safezones.sticker_box(bad.text, fx, fy))
    assert safezones.check(None, [bad], True, "bottom", True) == []
    kinds = {i["kind"] for i in safezones.check("reels", [], True, "bottom", True)}
    assert kinds == {"captions", "logo"}


def _comp(platform):
    s = Script.model_validate(GOOD)
    e = ProjectEdit(format="tutorial", platform=platform)
    e.captions.position = "bottom"
    c = Composer(e, s)
    ctx = Ctx(brand=BrandSettings(), scale=0.25, w=int(W * 0.25) // 2 * 2, h=int(H * 0.25) // 2 * 2)
    return c, ctx


def test_composer_lifts_bottom_captions():
    c0, ctx = _comp(None)
    c1, _ = _comp("tiktok")
    y0, y1 = c0._cap_pos(ctx), c1._cap_pos(ctx)
    assert y1 < y0
    _, _, _, safe_bottom = safezones.PLATFORMS["tiktok"].rect(ctx.w, ctx.h)
    assert y1 + ctx.u(96) * 0.95 <= safe_bottom + 0.01
    assert c1._cap_maxw(ctx) < c0._cap_maxw(ctx)


def test_api_meta_and_safe(tmp_path):
    c = TestClient(create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, render_scale=0.25))
    meta = c.get("/api/editor/meta").json()
    assert {p["id"] for p in meta["platforms"]} == {"tiktok", "reels", "shorts", "all"}
    p = c.post("/api/projects", json={"script": GOOD}).json()
    assert c.get(f"/api/projects/{p['id']}/safe").json() == {"platform": None, "issues": []}
    c.put(f"/api/projects/{p['id']}/edit", json={"platform": "tiktok", "stickers": [
        {"text": "ЖМИ", "start": 0, "end": 1, "x": 0.97, "y": 0.5}]})
    r = c.get(f"/api/projects/{p['id']}/safe").json()
    assert r["platform"] == "tiktok" and r["issues"][0]["kind"] == "sticker"
    assert c.put(f"/api/projects/{p['id']}/edit", json={"platform": "vk"}).status_code == 422
