"""«Генерация» персонажа (character/generate.py), хранение вариантов и «портрета», API и подключение
«портрета» к «Живым сценам». Сети и видеокарты в тестах нет: облако NVIDIA — httpx.MockTransport,
SD 1.5 / FLUX.2 klein — заглушки, LLM — FakeLLM."""
import base64
import io
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from clipfactory.character.animate import CharacterUse
from clipfactory.character.generate import (DEFAULT_STYLE, FRAMINGS, NEGATIVE_GEN, SHEET, STYLE_CATALOG, STYLE_GROUPS, STYLES,
                                            CharGen, CharGenBusy, CharGenUnavailable, GenRequest, build_prompt,
                                            photo_tokens, style_look, style_negative, subject_text, translate)
from clipfactory.character.model import Character
from clipfactory.character.store import MAX_VARIANTS, CharacterStore
from clipfactory.config import ProjectLive
from clipfactory.keystore import FileBackend, SecretStore
from clipfactory.live.catalog import LiveModels
from clipfactory.live.gpu import GpuCache, GpuInfo, make_profile
from clipfactory.live.pipeline import LivePipeline
from clipfactory.live.vram import Cancelled, LiveUnavailable
from clipfactory.main import create_app
from clipfactory.script import Script
from conftest import GOOD, FakeLLM
from test_live import http_with, jpeg, prof


def png(color=(200, 120, 60), size=(576, 1024)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


# ---------- заглушки движков ----------
class RecSD:
    """SD 1.5 + IP-Adapter: запоминает картинку-опору, промпты и негатив."""
    refs: list = []
    prompts: list = []
    negatives: list = []

    def __init__(self, cancel=None):
        self.cancel = cancel or (lambda: False)

    def character_embeds(self, ref, cache):
        RecSD.refs.append(ref.copy())
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(b"emb")
        return cache

    def generate(self, jobs, emb, on_done=None):
        for j in jobs:
            if self.cancel():
                raise Cancelled()
            if j.out.is_file():
                continue
            RecSD.prompts.append(j.prompt)
            RecSD.negatives.append(j.negative)
            j.out.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (576, 1024), (200, 120, 60)).save(j.out)
            if on_done:
                on_done(j)


class RecFlux:
    refs: list = []
    fail = False

    def __init__(self, cancel=None):
        pass

    def character_embeds(self, ref, cache):
        cache.parent.mkdir(parents=True, exist_ok=True)
        ref.save(cache)
        return cache

    def generate(self, jobs, ref_path, on_done=None):
        RecFlux.refs.append(ref_path)
        if RecFlux.fail:
            raise LiveUnavailable("FLUX.2 klein не поместился в видеопамять даже в уменьшенном размере кадра.")
        for j in jobs:
            j.out.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (576, 1024), (10, 90, 200)).save(j.out)
            if on_done:
                on_done(j)


@pytest.fixture(autouse=True)
def _reset():
    RecSD.refs, RecSD.prompts, RecSD.negatives = [], [], []
    RecFlux.refs, RecFlux.fail = [], False
    yield


def pipeline(tmp, gpu=None, keys=None, http=None, packs=None, deps=True, flux_ok=False):
    models = LiveModels(tmp)
    packs = {"images": True, "lipsync": True, "flux": flux_ok} if packs is None else packs
    models.installed = lambda pid: packs.get(pid, False)  # type: ignore[assignment]
    cs = SimpleNamespace(nvidia_image_models=[], nvidia_image_model="", whisper_captions=False)
    return LivePipeline(tmp, models, GpuCache(detector=lambda: gpu or prof()), (keys or {}).get if keys else (lambda n: ""),
                        lambda: cs, cloud_http=http, sd_factory=lambda p, c: RecSD(c), flux_factory=lambda p, c: RecFlux(c),
                        deps_check=lambda: deps, flux_deps=lambda: "", ram_mb=lambda: 16384)


def no_gpu():
    return make_profile(GpuInfo())


def gen_for(tmp, pl, llm=None, analyze=None):
    store = CharacterStore(tmp)
    ch = store.save(Character(name="Аня"))
    g = CharGen(tmp, store, pl, llm=(lambda: llm), runner=lambda fn: fn(), analyze=analyze)
    return g, store, ch


def nv_ok(seen=None):
    def h(req):
        body = json.loads(req.content)
        if seen is not None:
            seen.append(body)
        return httpx.Response(200, json={"artifacts": [{"base64": base64.b64encode(jpeg()).decode(),
                                                        "finishReason": "SUCCESS"}]})
    return h


# ---------- промпт ----------
def test_prompt_is_character_sheet_with_style():
    p = build_prompt("a young woman in a red jacket", "anime")
    assert p.startswith(STYLES["anime"].prompt) and SHEET in p and p.endswith("a young woman in a red jacket")
    for word in ("full body", "front view", "mouth closed", "plain light grey seamless studio background"):
        assert word in p
    assert "side view" in NEGATIVE_GEN and "multiple characters" in NEGATIVE_GEN
    # «свой стиль» идёт после пресета
    p2 = build_prompt("a cat", "oil", "gold leaf accents")
    assert p2.startswith(STYLES["oil"].prompt + ", gold leaf accents, ")
    assert style_look("oil", "  ") == STYLES["oil"].prompt


AVATAR = ["Мультяшный 3D-портрет", "Карикатура", "Комикс-герой", "Векторный аватар", "Ретро-мультфильм (2D)",
          "Скетч маркером", "Поп-арт"]
REQUIRED = ["Фотореализм", "Кинематографичный", "Реалистичный 3D", "3D мультфильм", "Аниме", "Манга ч/б", "Комикс",
            "Акварель", "Масло/живопись", "Карандашный скетч", "Пиксель-арт", "Глина/пластилин", "Low-poly",
            "Киберпанк", "Фэнтези-арт", "Чиби", "Плоская векторная иллюстрация", "Игрушка/фигурка"]
# товарные знаки, студии, движки и «по имени художника» в промптах недопустимы
BANNED = ["pixar", "disney", "dreamworks", "ghibli", "unreal", "octane", "marvel", "dc comics", "lego", "funko",
          "nintendo", "pokemon", "artstation", "blender", "maya", "redshift", "by ", "in the style of", "rutkowski",
          "toonme", "дисней", "пиксар"]


def test_style_catalog():
    names = [st.name for st in STYLE_CATALOG]
    assert sorted(names) == sorted(REQUIRED + AVATAR) and len(STYLE_CATALOG) == 25
    assert [st.name for st in STYLE_CATALOG if st.group == "Аватар из фото"] == AVATAR
    assert len(STYLES) == len(STYLE_CATALOG)  # id уникальны
    assert DEFAULT_STYLE == "photoreal"
    assert [st.name for st in STYLE_CATALOG if st.group == "Реализм"] == REQUIRED[:3]
    assert STYLE_GROUPS[0] == "Аватар из фото"
    for st in STYLE_CATALOG:
        assert st.id.isalnum() and st.id.islower() and st.group in STYLE_GROUPS
        assert st.prompt and st.negative and all(ord(c) < 128 for c in st.prompt + st.negative)
        low = (st.name + " " + st.prompt + " " + st.negative).lower()
        assert len(st.swatch) == 3 and all(len(c) == 7 and c.startswith("#") for c in st.swatch) and st.motif
        assert not [b for b in BANNED if b in low], st.id
        assert style_negative(st.id).startswith(NEGATIVE_GEN) and st.negative in style_negative(st.id)
    for kw in ("85mm", "natural skin texture", "studio"):
        assert kw in STYLES["photoreal"].prompt
    assert "cinematic" in STYLES["cinematic"].prompt and "film still" in STYLES["cinematic"].prompt
    assert "physically based" in STYLES["realistic3d"].prompt
    assert "monochrome" in STYLES["manga"].prompt and "color" in STYLES["manga"].negative
    assert "cartoon" in STYLES["photoreal"].negative and "photo" in STYLES["cartoon3d"].negative
    assert GenRequest().style == "photoreal"
    assert "likeness" in STYLES["toonportrait"].prompt and "exaggerated" in STYLES["caricature"].prompt
    assert "halftone" in STYLES["popart"].prompt and "1950s" in STYLES["retro2d"].prompt
    assert GenRequest(custom_style="x" * 500).clean().custom_style == "x" * 200


def test_framing_and_modes():
    assert {k: v[0] for k, v in FRAMINGS.items()} == {"head": "Голова", "waist": "По пояс", "full": "В полный рост"}
    head = build_prompt("a cat", "anime", framing="head")
    assert "head and shoulders portrait" in head and "full body" not in head and SHEET in head
    assert "waist-up" in build_prompt("a cat", "anime", framing="waist")
    assert "full body" in style_negative("anime", "head") and "cropped legs" in style_negative("anime", "full")
    r = GenRequest(mode="photo").clean()
    assert r.reference == "photo"
    assert GenRequest(reference="photo").clean().mode == "photo"
    with pytest.raises(ValueError, match="режим"):
        GenRequest(mode="x").clean()
    with pytest.raises(ValueError, match="кадрирование"):
        GenRequest(framing="x").clean()
    assert subject_text("", None, "photo", "round face").startswith("the person from the reference photo")
    assert photo_tokens({"face_shape": "round", "skin": "#f6d7c3"}) == "round face, fair skin"


def test_subject_uses_reference():
    ch = Character()
    assert "skin" in subject_text("", ch, "none")  # пустое описание — внешность текущего персонажа
    assert subject_text("a pirate", ch, "none") == "a pirate"
    assert "skin" in subject_text("a pirate", ch, "character")
    assert subject_text("a pirate", ch, "photo", "fair skin, glasses").endswith("a pirate, fair skin, glasses")
    t = photo_tokens({"skin": "#f6d7c3", "hair_length": "long", "hair_color": "#1f1a1c", "glasses": True})
    assert t == "fair skin, black long hair, glasses"
    assert photo_tokens({"hair_length": "none"}) == "bald or very short hair"


def test_translate_llm_cache_and_fallback(tmp_path):
    llm = FakeLLM(["A cheerful grandma in a green knitted sweater"])
    en, ok = translate("Весёлая бабушка в зелёном свитере", llm, tmp_path)
    assert ok and en.startswith("A cheerful grandma") and len(llm.calls) == 1
    en2, ok2 = translate("Весёлая бабушка в зелёном свитере", FakeLLM(["мусор"]), tmp_path)  # из кэша
    assert ok2 and en2 == en
    assert translate("a robot", None, tmp_path) == ("a robot", True)  # уже по-английски — без LLM

    class Down:
        def chat(self, *a, **k):
            raise RuntimeError("нет связи")

    assert translate("Рыжий кот", Down(), tmp_path) == ("Рыжий кот", False)
    assert translate("Рыжий кот", FakeLLM(["Рыжий кот"]), tmp_path) == ("Рыжий кот", False)  # не перевела
    assert translate("Рыжий кот", None, tmp_path) == ("Рыжий кот", False)


def test_request_validation():
    with pytest.raises(ValueError, match="стиль"):
        GenRequest(style="nope").clean()
    with pytest.raises(ValueError, match="от 1 до 8"):
        GenRequest(count=9).clean()
    with pytest.raises(ValueError, match="опора"):
        GenRequest(reference="x").clean()
    assert GenRequest(description="  кот \n в  шляпе ").clean().description == "кот в шляпе"


# ---------- хранение вариантов ----------
def test_store_variants_select_delete_prune(tmp_path):
    st = CharacterStore(tmp_path)
    ch = st.save(Character())
    assert st.portraits(ch.id) == {"selected": None, "variants": []} and st.portrait(ch.id) is None
    a = st.add_variant(ch.id, png(), {"style": "anime", "seed": 1})
    b = st.add_variant(ch.id, png((1, 2, 3)), {"style": "anime", "seed": 2})
    assert [v["id"] for v in st.portraits(ch.id)["variants"]] == [a["id"], b["id"]]
    assert st.select_portrait(ch.id, b["id"])["selected"] == b["id"]
    path, meta = st.portrait(ch.id)
    assert path.is_file() and meta["seed"] == 2
    with pytest.raises(KeyError):
        st.select_portrait(ch.id, "nope")
    assert st.select_portrait(ch.id, None)["selected"] is None
    st.select_portrait(ch.id, a["id"])
    assert st.delete_variant(ch.id, a["id"]) and st.portraits(ch.id)["selected"] is None
    assert not st.delete_variant(ch.id, a["id"]) and st.variant_path(ch.id, "../x") is None
    # список персонажей не видит папку вариантов, сохранение из редактора портрет не сбрасывает
    st.select_portrait(ch.id, b["id"])
    st.save(ch)
    assert len(st.list()) == 1 and st.portraits(ch.id)["selected"] == b["id"]
    # лишние варианты удаляются, выбранный остаётся
    for i in range(MAX_VARIANTS + 2):
        st.add_variant(ch.id, png(), {"seed": 100 + i})
    info = st.portraits(ch.id)
    assert len(info["variants"]) == MAX_VARIANTS and info["selected"] == b["id"]
    assert st.delete(ch.id) and not (st.dir / "portraits" / ch.id).exists()


# ---------- генерация: облако ----------
def test_cloud_generation_saves_variants_with_progress(tmp_path):
    seen = []
    pl = pipeline(tmp_path, keys={"nvidia": "nvapi-K"}, http=http_with(nv_ok(seen)))
    llm = FakeLLM(["A cheerful grandma in a green sweater", "soft pastel light"])
    g, store, ch = gen_for(tmp_path, pl, llm)
    job = g.start(ch.id, GenRequest(description="Весёлая бабушка", style="cartoon3d", count=3, seed=10,
                                    custom_style="мягкий пастельный свет"))
    assert job["status"] == "done" and job["progress"] == 1.0 and job["backend"] == "nvidia"
    assert job["model"] == "black-forest-labs/flux.1-schnell" and job["error"] is None
    assert [v["seed"] for v in job["variants"]] == [10, 11, 12] and [b["seed"] for b in seen] == [10, 11, 12]
    assert all("cheerful grandma" in b["prompt"] and "character design sheet" in b["prompt"] for b in seen)
    assert seen[0]["prompt"].startswith(STYLES["cartoon3d"].prompt + ", soft pastel light, ")
    v = store.portraits(ch.id)["variants"]
    assert len(v) == 3 and v[0]["style_name"] == "3D мультфильм" and v[0]["subject"].startswith("A cheerful")
    im = Image.open(store.variant_path(ch.id, v[0]["id"]))
    assert im.format == "PNG"
    assert not (tmp_path / "character_gen" / "jobs" / job["id"]).exists()


def test_cloud_filter_retry_and_photo_tokens(tmp_path):
    seen = []

    def h(req):
        body = json.loads(req.content)
        seen.append(body["prompt"])
        reason = "CONTENT_FILTERED" if len(seen) == 1 else "SUCCESS"
        return httpx.Response(200, json={"artifacts": [{"base64": base64.b64encode(jpeg()).decode(),
                                                        "finishReason": reason}]})

    pl = pipeline(tmp_path, keys={"nvidia": "nvapi-K"}, http=http_with(h))
    feats = {"detected": True, "features": {"skin": "#f6d7c3", "hair_length": "short", "hair_color": "#d9b37a",
                                            "glasses": True}}
    g, store, ch = gen_for(tmp_path, pl, analyze=lambda data: feats)
    job = g.start(ch.id, GenRequest(description="a knight", count=1, mode="photo", backend="nvidia", seed=5),
                  photo=png())
    assert job["status"] == "done" and len(job["variants"]) == 1
    assert seen[1].startswith("family-friendly") and "blonde short hair, glasses" in seen[0]
    assert any("сходство с фото приблизительное" in n for n in job["notices"])
    assert job["variants"][0]["reference"] == "photo" and job["variants"][0]["mode"] == "photo"


def test_photo_mode_auto_prefers_gpu_for_likeness(tmp_path):
    pl = pipeline(tmp_path, keys={"nvidia": "nvapi-K"}, http=http_with(nv_ok()))
    g, store, ch = gen_for(tmp_path, pl, analyze=lambda d: {"detected": False})
    job = g.start(ch.id, GenRequest(mode="photo", style="toonportrait", framing="head", count=1),
                  photo=png((40, 40, 40), (320, 400)))
    assert job["backend"] == "local" and job["status"] == "done"
    assert RecSD.refs[0].size == (320, 400)  # селфи — в IP-Adapter
    assert "head and shoulders" in RecSD.prompts[0] and "likeness" in RecSD.prompts[0]
    assert job["variants"][0]["framing"] == "head"
    # описание без фото — облако, как и раньше
    job2 = g.start(ch.id, GenRequest(description="a cat", count=1))
    assert job2["backend"] == "nvidia"


def test_cloud_down_falls_back_to_gpu_in_auto(tmp_path):
    pl = pipeline(tmp_path, keys={"nvidia": "nvapi-K"},
                  http=http_with(lambda r: httpx.Response(404, json={"detail": "Function not found"})))
    g, store, ch = gen_for(tmp_path, pl)
    job = g.start(ch.id, GenRequest(description="a cat", count=2, seed=1))
    assert job["status"] == "done" and job["backend"] == "nvidia+local" and job["engine"] == "sd15"
    assert len(job["variants"]) == 2 and all(v["backend"] == "local" for v in job["variants"])
    assert any("своя видеокарта" in n for n in job["notices"])
    assert RecSD.negatives and RecSD.negatives[0] == style_negative("photoreal")


def test_cloud_only_failure_is_error_in_russian(tmp_path):
    pl = pipeline(tmp_path, gpu=no_gpu(), keys={"nvidia": "nvapi-K"}, deps=False,
                  http=http_with(lambda r: httpx.Response(401)))
    g, store, ch = gen_for(tmp_path, pl)
    job = g.start(ch.id, GenRequest(description="a cat", count=2))
    assert job["status"] == "error" and "Ни один вариант" in job["error"] and "ключ не подходит" in job["error"]
    assert "nvapi-K" not in json.dumps(job)


# ---------- генерация: своя видеокарта ----------
def test_local_sd_uses_flat_character_as_reference(tmp_path):
    pl = pipeline(tmp_path)
    g, store, ch = gen_for(tmp_path, pl)
    job = g.start(ch.id, GenRequest(description="a pirate", count=2, reference="character", backend="local", seed=3))
    assert job["status"] == "done" and job["engine"] == "sd15" and len(job["variants"]) == 2
    assert len(RecSD.refs) == 1 and RecSD.refs[0].size[0] > 100
    assert "skin" in RecSD.prompts[0] and "a pirate" in RecSD.prompts[0]
    assert not (tmp_path / "character_gen" / "jobs").exists() or not any((tmp_path / "character_gen" / "jobs").iterdir())


def test_local_flux_photo_reference_and_sd_fallback(tmp_path):
    pl = pipeline(tmp_path, flux_ok=True)
    g, store, ch = gen_for(tmp_path, pl, analyze=lambda d: {"detected": False})
    job = g.start(ch.id, GenRequest(count=2, reference="photo", backend="local"), photo=png((5, 200, 5), (300, 400)))
    assert job["status"] == "done" and job["engine"] == "flux2_klein" and RecFlux.refs[0] is not None
    assert any("лицо" in n for n in job["notices"])
    RecFlux.fail = True
    job2 = g.start(ch.id, GenRequest(count=2, reference="photo", backend="local"), photo=png())
    assert job2["status"] == "done" and job2["engine"] == "sd15" and len(job2["variants"]) == 2
    assert any("«Быстро»" in n for n in job2["notices"])
    # фото-опора не остаётся на диске
    assert not list((tmp_path / "character_gen").rglob("ref-*")) and not list((tmp_path / "character_gen").rglob("emb-*"))


def test_unavailable_messages_mirror_live(tmp_path):
    pl = pipeline(tmp_path, gpu=no_gpu(), deps=False, packs={})
    g, store, ch = gen_for(tmp_path, pl)
    assert not g.options()["availability"]["available"]
    with pytest.raises(CharGenUnavailable, match="Ключ NVIDIA не введён"):
        g.start(ch.id, GenRequest(description="кот"))
    with pytest.raises(CharGenUnavailable, match="Видеокарта|Модули"):
        g.start(ch.id, GenRequest(description="кот", backend="local"))
    with pytest.raises(CharGenUnavailable, match="Ключ NVIDIA"):
        g.start(ch.id, GenRequest(description="кот", backend="nvidia"))
    with pytest.raises(ValueError, match="фото"):
        g.start(ch.id, GenRequest(reference="photo"))
    with pytest.raises(KeyError):
        g.start("nope", GenRequest())


def test_cancel_and_busy(tmp_path):
    pl = pipeline(tmp_path)
    store = CharacterStore(tmp_path)
    ch = store.save(Character())
    pending = []
    g = CharGen(tmp_path, store, pl, runner=pending.append)
    job = g.start(ch.id, GenRequest(count=3, backend="local"))
    assert job["status"] == "running"
    with pytest.raises(CharGenBusy):
        g.start(ch.id, GenRequest(backend="local"))
    g.cancel(job["id"])
    pending[0]()
    assert g.job(job["id"])["status"] == "cancelled" and g.cancel("nope") is None


# ---------- «портрет» в «Живых сценах» ----------
def test_live_uses_selected_portrait_as_reference_and_cache_key(tmp_path):
    pl = pipeline(tmp_path)
    store = CharacterStore(tmp_path)
    ch = store.save(Character())
    pl.portrait_of = lambda c: store.portrait(c.id)
    use = (ch, CharacterUse(character_id=ch.id))
    script = Script.model_validate(GOOD)
    live = ProjectLive(mode="live", backend="local", lipsync=False)
    pl.prepare("p1", script, live, character=use, llm=FakeLLM([{"prompts": ["room", "street"]}]))
    assert len(RecSD.prompts) == 2 and RecSD.refs[-1].size != (300, 500)
    flat_ref_size = RecSD.refs[-1].size
    v = store.add_variant(ch.id, png((250, 10, 10), (300, 500)),
                          {"subject": "a knight in silver armor", "look": "3d cartoon character render"})
    store.select_portrait(ch.id, v["id"])
    res = pl.prepare("p1", script, live, character=use, llm=FakeLLM([{"prompts": ["room", "street"]}]))
    assert len(RecSD.prompts) == 4  # другой ключ кэша — кадры перерисованы
    assert RecSD.refs[-1].size == (300, 500) and RecSD.refs[-1].getpixel((5, 5)) == (250, 10, 10)
    assert flat_ref_size != (300, 500)
    assert "a knight in silver armor" in RecSD.prompts[-1] and RecSD.prompts[-1].startswith("3d cartoon")
    assert all(sv.still for sv in res.backdrop.scenes)
    vis = pl.cached_visuals("p1", script, live, use)
    assert vis and all(sv.still for sv in vis)
    # снятый «портрет» — снова старые кадры из кэша, без перерисовки
    store.select_portrait(ch.id, None)
    pl.prepare("p1", script, live, character=use, llm=FakeLLM([{"prompts": ["room", "street"]}]))
    assert len(RecSD.prompts) == 4
    assert pl.char_hash(ch, None) == pl.char_hash(ch, pl.portrait(ch))


# ---------- API ----------
def app_with(tmp_path, pl):
    ks = SecretStore(tmp_path, backend=FileBackend(tmp_path, use_dpapi=False))
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM(["A brave knight"]), start_worker=False, keystore=ks,
                     live_pipeline=pl)
    app.state.char_gen.runner = lambda fn: fn()
    return app, TestClient(app)


def test_api_generate_list_select_delete(tmp_path):
    pl = pipeline(tmp_path, keys={"nvidia": "nvapi-K"}, http=http_with(nv_ok()))
    app, c = app_with(tmp_path, pl)
    opts = c.get("/api/character/gen/options").json()
    ph = next(st for st in opts["styles"] if st["id"] == "photoreal")
    assert ph["name"] == "Фотореализм" and ph["group"] == "Реализм" and len(ph["swatch"]) == 3 and ph["motif"]
    assert opts["default_style"] == "photoreal" and len(opts["styles"]) == 25 and opts["availability"]["available"]
    assert [m["name"] for m in opts["modes"]] == ["По описанию", "Из фото"]
    assert [f["name"] for f in opts["framings"]] == ["Голова", "По пояс", "В полный рост"]
    cid = c.post("/api/characters", json=Character(name="Рыцарь").model_dump()).json()["id"]
    r = c.post(f"/api/characters/{cid}/generate", data={"description": "Храбрый рыцарь", "style": "anime", "custom_style": "steampunk",
                                                         "count": "2", "seed": "7"})
    assert r.status_code == 200, r.text
    job = r.json()
    assert job["status"] == "done" and len(job["variants"]) == 2
    j2 = c.get(f"/api/character/gen/jobs/{job['id']}").json()
    assert j2["variants"][0]["url"] == f"/api/characters/{cid}/portraits/{j2['variants'][0]['id']}.png"
    lst = c.get(f"/api/characters/{cid}/portraits").json()
    assert lst["selected"] is None and len(lst["variants"]) == 2 and lst["variants"][0]["subject"].startswith("A brave")
    vid = lst["variants"][0]["id"]
    img = c.get(lst["variants"][0]["url"])
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    sel = c.put(f"/api/characters/{cid}/portrait", json={"variant_id": vid}).json()
    assert sel["selected"] == vid
    assert app.state.live.portrait(app.state.characters.get(cid))[1]["id"] == vid
    assert c.put(f"/api/characters/{cid}/portrait", json={"variant_id": "zzz"}).status_code == 404
    after = c.delete(f"/api/characters/{cid}/portraits/{vid}").json()
    assert after["selected"] is None and len(after["variants"]) == 1
    assert c.delete(f"/api/characters/{cid}/portraits/{vid}").status_code == 404
    assert c.get(f"/api/characters/{cid}/portraits/{vid}.png").status_code == 404
    assert c.post(f"/api/character/gen/jobs/{job['id']}/cancel").status_code == 200
    assert c.get("/api/character/gen/jobs/nope").status_code == 404
    # удаление персонажа удаляет и варианты
    assert c.delete(f"/api/characters/{cid}").status_code == 200
    assert not (tmp_path / "characters" / "portraits" / cid).exists()


def test_api_errors_in_russian(tmp_path):
    pl = pipeline(tmp_path, gpu=no_gpu(), deps=False, packs={})
    app, c = app_with(tmp_path, pl)
    cid = c.post("/api/characters", json=Character().model_dump()).json()["id"]
    r = c.post(f"/api/characters/{cid}/generate", data={"description": "кот"})
    assert r.status_code == 409 and "Ключ NVIDIA не введён" in r.json()["detail"]
    assert c.post(f"/api/characters/{cid}/generate", data={"style": "nope"}).status_code == 422
    r = c.post(f"/api/characters/{cid}/generate", data={"reference": "photo"})
    assert r.status_code == 422 and "фото" in r.json()["detail"]
    assert c.post("/api/characters/nope/generate", data={}).status_code == 404
    assert c.get("/api/characters/nope/portraits").status_code == 404


def test_api_photo_upload_reference(tmp_path):
    pl = pipeline(tmp_path)
    app, c = app_with(tmp_path, pl)
    app.state.char_gen._analyze = lambda d: {"detected": False}
    cid = c.post("/api/characters", json=Character().model_dump()).json()["id"]
    r = c.post(f"/api/characters/{cid}/generate", data={"reference": "photo", "count": "1", "backend": "local"},
               files={"photo": ("me.png", png((9, 9, 9), (200, 260)), "image/png")})
    assert r.status_code == 200 and r.json()["status"] == "done"
    assert RecSD.refs and RecSD.refs[0].size == (200, 260)
    bad = c.post(f"/api/characters/{cid}/generate", data={"reference": "photo"},
                 files={"photo": ("x.png", b"not an image", "image/png")})
    assert bad.status_code == 422 and "фото" in bad.json()["detail"]
