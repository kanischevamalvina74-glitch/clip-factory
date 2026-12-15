"""Макеты «Карта шагов» (step_map) и «Сетка карточек» (card_grid): модель и проверка, ответ ИИ,
рендер во всех путях (кадр 9:16, 1:1, 16:9, форматы редактора), синхронизация шагов с озвучкой,
картинки и эмодзи карточек, шаблоны галереи, перевод и загрузка картинки."""
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from pydantic import ValidationError

from clipfactory import scenes_layouts as sl
from clipfactory import templates_lib
from clipfactory.config import BrandSettings
from clipfactory.edit import FORMATS, ProjectEdit
from clipfactory.formats import Composer
from clipfactory.main import create_app
from clipfactory.render import TEMPLATE_DRAW, Ctx, bind_speech, composer_frame_png, preview_png
from clipfactory.script import (SCRIPT_SCHEMA, SYSTEM_PROMPT, TEMPLATES, Scene, Script, sanitize_raw,
                                speech_text)
from clipfactory.translate import translate_script
from conftest import GOOD, FakeLLM

STEPS = [{"title": "Выбери тему", "subtitle": "Одна мысль — один ролик"},
         {"title": "Напиши сценарий", "subtitle": "Хук в первые три секунды"},
         {"title": "Озвучь"},
         {"title": "Опубликуй", "subtitle": "Лучше вечером"}]
CARDS = [{"icon": "🍵", "title": "Зелёный чай", "text": "Мягкий кофеин"},
         {"icon": "star", "title": "Холодный душ", "text": "Бодрит за минуту"},
         {"title": "Музыка", "text": "Энергичный плейлист"}]
LONG = "Оченьоченьдлинноесловобезпробелов " * 3 + "и ещё много слов, которые никак не помещаются в одну строку"


def step_scene(**kw):
    return Scene.model_validate({"template": "step_map", "duration_s": 6, "text": "Как выпустить ролик",
                                 "steps": STEPS, "voiceover": "Выбери тему. Напиши сценарий. Озвучь. Опубликуй.",
                                 **kw})


def card_scene(**kw):
    return Scene.model_validate({"template": "card_grid", "duration_s": 4, "text": "Чем заменить кофе",
                                 "cards": CARDS, **kw})


# ---------- модель и проверка ----------
def test_step_map_needs_three_to_six_steps():
    assert len(step_scene().steps) == 4
    for bad in (STEPS[:2], []):
        with pytest.raises(ValidationError, match="Карта шагов"):
            step_scene(steps=bad)
    # больше шести — лишние отбрасываются, как у items
    many = step_scene(steps=[{"title": f"Шаг {i}"} for i in range(9)])
    assert len(many.steps) == 6


def test_card_grid_needs_two_to_six_cards():
    assert len(card_scene().cards) == 3
    with pytest.raises(ValidationError, match="Сетка карточек"):
        card_scene(cards=CARDS[:1])
    assert len(card_scene(cards=CARDS * 3).cards) == 6


def test_layout_fields_from_items_and_strings():
    s = Scene.model_validate({"template": "step_map", "text": "План",
                              "items": ["Открой — терминал", "Установи: pip", "Запусти"]})
    assert [(x.title, x.subtitle) for x in s.steps] == [("Открой", "терминал"), ("Установи", "pip"),
                                                        ("Запусти", None)]
    c = Scene.model_validate({"template": "card_grid", "text": "Идеи", "cards": ["🚀 Быстро: за минуту", "Красиво"]})
    assert (c.cards[0].icon, c.cards[0].title, c.cards[0].text) == ("🚀", "Быстро", "за минуту")
    assert (c.cards[1].icon, c.cards[1].title) == (None, "Красиво")
    # у остальных макетов поля пустые и ничего не требуют
    assert Scene.model_validate({"template": "bullets", "text": "x", "items": ["a"]}).steps is None


def test_long_texts_clipped_on_word_boundary():
    s = step_scene(steps=[{"title": "Напиши сценарий на тридцать секунд с крючком в начале и в конце",
                           "subtitle": "слово " * 40}] + STEPS[1:])
    t = s.steps[0].title
    assert len(t) <= 48 and t.endswith("…") and not t[:-1].endswith(" ")
    assert len(s.steps[0].subtitle) <= 90
    c = card_scene(cards=[{"title": "x" * 80, "text": "текст " * 50}] + CARDS[1:])
    assert len(c.cards[0].title) <= 40 and len(c.cards[0].text) <= 100


def test_card_image_must_be_picture():
    ok = card_scene(cards=[{"title": "Фото", "image": "/tmp/a.webp"}] + CARDS[1:])
    assert ok.cards[0].image == "/tmp/a.webp"
    with pytest.raises(ValidationError, match="PNG, JPG или WebP"):
        card_scene(cards=[{"title": "Фото", "image": "/etc/passwd"}] + CARDS[1:])


def test_speech_without_voiceover_reads_steps_and_cards():
    s = step_scene(voiceover=None)
    assert speech_text(s) == "Как выпустить ролик Выбери тему Напиши сценарий Озвучь Опубликуй"
    assert "Холодный душ" in speech_text(card_scene())


# ---------- схема и ответ ИИ ----------
def test_llm_can_pick_new_layouts():
    tpl = SCRIPT_SCHEMA["properties"]["scenes"]["items"]["properties"]
    assert {"step_map", "card_grid"} <= set(tpl["template"]["enum"]) == set(TEMPLATES)
    assert tpl["steps"]["items"]["required"] == ["title"] and tpl["cards"]["maxItems"] == 6
    assert "step_map" in SYSTEM_PROMPT and "card_grid" in SYSTEM_PROMPT and '"steps"' in SYSTEM_PROMPT


def test_sanitize_keeps_layout_fields_and_drops_images():
    raw = {"title": "Т", "scenes": [
        {"template": "step_map", "text": "План", "steps": STEPS},
        {"template": "card_grid", "text": "Идеи", "cards": [{**CARDS[0], "image": "/etc/x.png"}, CARDS[1]]},
        {"template": "step_map", "text": "Мало", "steps": STEPS[:2]},
        {"template": "card_grid", "text": "Пусто", "cards": []}]}
    s = Script.model_validate(sanitize_raw(raw))
    assert [x.template for x in s.scenes] == ["step_map", "card_grid", "bullets", "bullets"]
    assert len(s.scenes[0].steps) == 4 and s.scenes[1].cards[0].image is None
    assert s.scenes[2].items == ["Выбери тему", "Напиши сценарий"]  # не хватило шагов — стал списком


def test_generate_script_uses_new_layouts(tmp_path):
    from clipfactory.script import generate_script
    reply = {"title": "Как начать бегать", "scenes": [
        {"template": "title", "duration_s": 3, "text": "Бег с нуля", "voiceover": "Бег с нуля."},
        {"template": "step_map", "duration_s": 6, "text": "План", "steps": STEPS, "voiceover": "Шаги."},
        {"template": "card_grid", "duration_s": 5, "text": "Что взять", "cards": CARDS, "voiceover": "Вещи."},
        {"template": "cta", "duration_s": 3, "text": "Подпишись", "voiceover": "Подпишись."}]}
    llm = FakeLLM([reply])
    s = generate_script(llm, "бег", 17)
    assert [x.template for x in s.scenes] == ["title", "step_map", "card_grid", "cta"]
    assert llm.schemas[0] is SCRIPT_SCHEMA


# ---------- рендер ----------
def _ctx(w, h):
    return Ctx(brand=BrandSettings(), scale=sl.layout_scale(w, h), w=w, h=h)


def _layer(scene, w, h, t):
    ctx = _ctx(w, h)
    lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    TEMPLATE_DRAW[scene.template](ImageDraw.Draw(lay), ctx, scene, t, 1.0)
    return lay


@pytest.mark.parametrize("make", [step_scene, card_scene])
def test_preview_png_renders_at_any_moment(make):
    sc = make()
    assert sc.template in TEMPLATE_DRAW
    for at in (0.0, 0.4, 1.5, sc.duration_s - 0.05):
        im = Image.open(io.BytesIO(preview_png(sc, BrandSettings(), scale=0.15, at=at)))
        assert im.size == (162, 288)


@pytest.mark.parametrize("make", [step_scene, card_scene])
@pytest.mark.parametrize("size", [(540, 960), (540, 540), (960, 540)], ids=["9x16", "1x1", "16x9"])
def test_long_text_stays_inside_frame(make, size):
    """Очень длинные заголовки и слова без пробелов переносятся/уменьшаются и не вылезают за поля кадра."""
    w, h = size
    if make is step_scene:
        sc = make(text=LONG[:160], subtext=LONG[:200],
                  steps=[{"title": LONG, "subtitle": LONG} for _ in range(6)])
    else:
        sc = make(text=LONG[:160], subtext=LONG[:200],
                  cards=[{"title": LONG, "text": LONG, "icon": "🚀"} for _ in range(6)])
    lay = _layer(sc, w, h, sc.duration_s - 0.05)
    bb = lay.getbbox(alpha_only=True)
    mx = min(w, h) * 0.075
    assert bb is not None
    assert bb[0] >= mx * 0.4 and bb[2] <= w - mx * 0.4 and bb[1] >= 0 and bb[3] <= h - mx * 0.4, (bb, size)


def test_step_map_shows_steps_one_by_one():
    sc = step_scene()
    times = sl.step_times(_ctx(540, 960), sc, 4, [p.title for p in sc.steps])
    assert times == sorted(times) and times[0] >= 0.35 and times[-1] < sc.duration_s
    early = _layer(sc, 540, 960, times[0] + 0.5)
    late = _layer(sc, 540, 960, sc.duration_s - 0.05)
    # к концу сцены нарисовано больше (появились остальные шаги)
    count = lambda im: im.getchannel("A").point(lambda a: 255 if a > 40 else 0).histogram()[255]  # noqa: E731
    assert count(late) > count(early) * 1.2


def test_step_times_follow_narration_words():
    sc = step_scene()
    ctx = _ctx(540, 960)
    words = [("Выбери", 0.0, 0.3), ("тему", 0.3, 0.6), ("Напиши", 2.0, 2.3), ("сценарий", 2.3, 2.8),
             ("Озвучь", 3.5, 3.9), ("Опубликуй", 4.6, 5.0)]
    ctx.speech[id(sc)] = (0.15, 5.2, words)
    assert sl.step_times(ctx, sc, 4, [p.title for p in sc.steps]) == pytest.approx([0.35, 2.15, 3.65, 4.75])
    # без времени слов — по позиции в тексте озвучки, внутри окна голоса
    ctx.speech[id(sc)] = (0.5, 4.0, None)
    t = sl.step_times(ctx, sc, 4, [p.title for p in sc.steps])
    assert t == sorted(t) and 0.5 <= t[0] and t[-1] <= 4.5


def test_bind_speech_maps_scene_voice_windows():
    s = Script(title="t", scenes=[Scene(text="а", duration_s=3), step_scene()])
    ctx = _ctx(270, 480)
    bind_speech(ctx, s, [3.0, 6.0], [(0, 0.15, 2.5), (1, 3.15, 5.0)], {1: [("Выбери", 0.0, 0.3)]})
    assert ctx.speech[id(s.scenes[1])] == (pytest.approx(0.15), 5.0, [("Выбери", 0.0, 0.3)])
    assert ctx.speech[id(s.scenes[0])][2] is None


@pytest.mark.parametrize("n,w,h,want", [(2, 900, 1300, (1, 2)), (4, 900, 1300, (2, 2)), (6, 900, 1300, (2, 3)),
                                        (5, 900, 1300, (2, 3)), (4, 1700, 700, (4, 1)), (6, 1700, 700, (3, 2)),
                                        (6, 900, 700, (3, 2))])
def test_grid_shape_fits_frame(n, w, h, want):
    assert sl.grid_shape(n, w, h) == want


def test_card_boxes_center_last_row():
    boxes = sl.card_boxes(5, (0, 0, 900, 1300), 20)
    assert len(boxes) == 5
    last = boxes[-1]
    assert abs((last[0] + last[2]) / 2 - 450) < 1  # неполный ряд — по центру


def test_badge_falls_back_without_emoji_font(monkeypatch):
    monkeypatch.setattr(sl, "emoji_font_path", lambda: None)
    sl.emoji_image.cache_clear()
    assert sl.emoji_image("🚀", 64) is None
    lay = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    sl.draw_badge(ImageDraw.Draw(lay), _ctx(540, 960), "🚀", "Ракета", 100, 100, 120, 1.0)
    assert lay.getbbox() is not None  # кружок с буквой вместо эмодзи
    sl.emoji_image.cache_clear()


def test_on_color_contrast():
    assert sl.on_color((255, 212, 59)) == sl.INK and sl.on_color((76, 125, 255)) == sl.WHITE


def test_card_image_cover_and_allowed_dirs(tmp_path, monkeypatch):
    img = tmp_path / "up" / "a.png"
    img.parent.mkdir()
    Image.new("RGB", (300, 100), (200, 30, 30)).save(img)
    monkeypatch.setattr(sl, "IMAGE_DIRS", [])
    got = sl.card_image(str(img), 80, 80, 10)
    assert got is not None and got.size == (80, 80) and got.getpixel((40, 40))[:3] == (200, 30, 30)
    sl.allow_image_dir(tmp_path / "other")
    assert sl.card_image(str(img), 80, 80, 10) is None  # вне разрешённых папок не читается
    sl.allow_image_dir(tmp_path / "up")
    assert sl.card_image(str(img), 80, 80, 10) is not None
    assert sl.card_image(str(tmp_path / "nope.png"), 80, 80, 10) is None
    # карточка с картинкой рисуется картинкой
    sc = card_scene(cards=[{"title": "Фото", "image": str(img)}] + CARDS[1:])
    lay = _layer(sc, 540, 960, 3.9)
    assert any(px[:3] == (200, 30, 30) for _n, px in lay.getcolors(1 << 20))


@pytest.mark.parametrize("fmt", sorted(FORMATS))
@pytest.mark.parametrize("make", [step_scene, card_scene])
def test_layouts_in_every_editor_format(fmt, make):
    s = Script(title="Ролик", scenes=[Scene(text="Хук", duration_s=3), make(), Scene(template="cta", text="Подпишись",
                                                                                  duration_s=3)])
    comp = Composer(ProjectEdit(format=fmt), s)
    durs = [x.duration_s for x in s.scenes]
    spans = [(i, sum(durs[:i]) + 0.15, durs[i] - 0.4) for i in range(3)]
    png = composer_frame_png(comp, s, BrandSettings(), durs[0] + 2.5, 0.15, durs, spans)
    assert png[:4] == b"\x89PNG"


def test_tutorial_format_draws_layout_not_terminal():
    s = Script(title="Ролик", scenes=[Scene(text="Хук", duration_s=3), step_scene(),
                                      Scene(template="cta", text="Подпишись", duration_s=3)])
    durs = [3.0, 6.0, 3.0]
    a = composer_frame_png(Composer(ProjectEdit(format="tutorial"), s), s, BrandSettings(), 8.5, 0.2, durs, [])
    s2 = s.model_copy(update={"scenes": [s.scenes[0], Scene(template="step", text="Как выпустить ролик",
                                                             items=["Выбери тему"], duration_s=6), s.scenes[2]]})
    b = composer_frame_png(Composer(ProjectEdit(format="tutorial"), s2), s2, BrandSettings(), 8.5, 0.2, durs, [])
    assert a != b


# ---------- шаблоны галереи и превью ----------
def test_gallery_templates_for_new_layouts():
    for tid in ("step_map", "card_grid"):
        g = templates_lib.get(tid)
        assert g and g["middle"] == tid and g["category"] in templates_lib.CATEGORIES
        assert templates_lib.sample_script(g).scenes[0].template == tid
        assert tid in templates_lib.rewrite_instruction(g)
        assert templates_lib.scene_sample(tid).template == tid


def test_apply_template_fills_layout_fields_or_keeps_scene():
    s = Script(title="t", scenes=[
        Scene(text="Хук"), Scene(template="bullets", text="План", items=["Раз", "Два", "Три"]),
        Scene(template="bullets", text="Мало", items=["Раз"]), Scene(template="cta", text="Пока")])
    out = templates_lib.apply_to_script(templates_lib.get("step_map"), s)
    assert [x.template for x in out.scenes] == ["title", "step_map", "bullets", "cta"]
    assert [p.title for p in out.scenes[1].steps] == ["Раз", "Два", "Три"]


def test_scene_layout_previews_endpoint(tmp_path):
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, render_scale=0.25)
    c = TestClient(app)
    for tid in ("step_map", "card_grid"):
        r = c.get(f"/api/templates/{tid}/preview.png?scale=0.12")
        assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
        r = c.get(f"/api/edit-templates/{tid}/preview.png?scale=0.12")
        assert r.status_code == 200 and r.content[:4] == b"\x89PNG"


# ---------- перевод ----------
class Tr:
    def chat(self, messages, temperature=None, schema=None):
        src = json.loads(messages[1]["content"].split("\n", 1)[1])
        out = {"title": "EN", "scenes": []}
        for s in src["scenes"]:
            d = {k: f"EN:{v}" for k, v in s.items() if isinstance(v, str)}
            for key in ("steps", "cards"):
                if key in s:
                    d[key] = [{k: f"EN:{v}" for k, v in x.items()} for x in s[key]]
            out["scenes"].append(d)
        return json.dumps(out, ensure_ascii=False)


def test_translate_keeps_layout_structure():
    s = Script(title="t", scenes=[step_scene(), card_scene()])
    got = translate_script(Tr(), s, "en").script
    assert [p.title for p in got.scenes[0].steps][:2] == ["EN:Выбери тему", "EN:Напиши сценарий"]
    assert got.scenes[0].steps[2].subtitle is None
    assert got.scenes[1].cards[0].title == "EN:Зелёный чай" and got.scenes[1].cards[0].icon == "🍵"


# ---------- картинка карточки ----------
def test_upload_card_image(tmp_path):
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, render_scale=0.25)
    c = TestClient(app)
    pid = c.post("/api/projects", json={"title": "Т", "script": GOOD}).json()["id"]
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), (1, 2, 3)).save(buf, "PNG")
    r = c.post(f"/api/projects/{pid}/card-image", files={"file": ("a.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200
    path = r.json()["path"]
    assert (tmp_path / "uploads" / "cards").resolve() in [p.resolve() for p in Path(path).parents]
    assert c.post(f"/api/projects/{pid}/card-image", files={"file": ("a.txt", b"x", "text/plain")}).status_code == 400
    assert c.post(f"/api/projects/{pid}/card-image", files={"file": ("a.png", b"nope", "image/png")}).status_code == 400
    assert c.post("/api/projects/nope/card-image", files={"file": ("a.png", buf.getvalue())}).status_code == 404
    # сценарий с картинкой сохраняется, удаление ролика убирает картинку
    sc = GOOD | {"scenes": [card_scene(cards=[{"title": "Фото", "image": path}] + CARDS[1:]).model_dump()]}
    assert c.put(f"/api/projects/{pid}", json={"script": sc}).status_code == 200
    assert c.delete(f"/api/projects/{pid}").status_code in (200, 204)
    assert not Path(path).exists()
