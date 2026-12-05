"""Редактор персонажей v2: типы и виды, «Случайно», анимация частей, два персонажа, референс, API."""
import io
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from clipfactory.character import kinds as K
from clipfactory.character.animate import CharacterLayer, CharacterUse, DuoLayer, layer_for, pose_at, speaker_spans
from clipfactory.character.api import preset_thumbs, reference_png
from clipfactory.character.assemble import character_image, character_svg
from clipfactory.character.model import Character, default_character
from clipfactory.character.randomize import random_character
from clipfactory.character.store import CharacterStore
from clipfactory.live.prompts import character_tokens
from clipfactory.main import create_app
from conftest import GOOD, FakeLLM


@pytest.mark.parametrize("species", list(K.SPECIES))
def test_every_species_renders_in_every_style(species):
    kind = K.SPECIES[species]["kind"]
    for style in ("anime", "flat", "sketch", "comic"):
        ch = default_character(kind, species, style=style)
        r = character_svg(ch)
        assert r["svg"].startswith("<svg") and len(r["svg"]) > 2000
        assert r["part_boxes"], (species, style)
    img = character_image(default_character(kind, species), height=200)
    assert img.getchannel("A").getbbox() is not None


def test_random_is_reproducible_and_varied():
    a = random_character("animal", "cat", seed=5)
    b = random_character("animal", "cat", seed=5)
    assert a.model_dump(exclude={"created", "updated"}) == b.model_dump(exclude={"created", "updated"})
    svgs = {character_svg(random_character("animal", "cat", seed=s))["svg"] for s in range(6)}
    assert len(svgs) == 6
    for kind in K.KIND_IDS:
        for s in range(3):
            ch = random_character(kind, seed=s)
            assert ch.kind == kind and ch.species in K.KIND_SPECIES[kind]
            for pid, pt in ch.parts.items():
                d = K.PARTS[pid]
                if d["shapes"]:
                    assert pt.shape in d["shapes"]
                for sl in d.get("sliders", []):
                    assert sl["min"] <= pt.p[sl["id"]] <= sl["max"]
    # человек: слои v1 согласованы с частями (их читают видео и «Живые сцены»)
    h = random_character("human", seed=11)
    assert h.head.color == h.parts["skin"].color and h.hair.variant == h.parts["hair"].shape


def test_idle_animation_and_toggles():
    fox = default_character("animal", "fox")
    tails = {round(pose_at(t / 10, [], 0, [], ch=fox).tail, 1) for t in range(20)}
    assert len(tails) > 5  # хвост покачивается
    fox.parts["tail"].anim["idle"] = 0
    fox.parts["tail"].anim["wag"] = 0
    assert all(pose_at(t / 10, [], 0, [], ch=fox).tail == 0 for t in range(20))
    happy = default_character("animal", "fox", emotion="happy")
    assert max(abs(pose_at(t / 10, [], 0, [], ch=happy).tail) for t in range(20)) > 18  # виляет при радости
    # моргание и рот
    assert pose_at(1.185, [], 3, [1.1], ch=fox).eye_open < 0.3
    fox.blink = False
    assert pose_at(1.185, [], 3, [1.1], ch=fox).eye_open == 1.0
    fox.lipsync = False
    assert pose_at(1.0, [], 3, [], ch=fox).mouth == 0
    # поза из ленты — основа анимации в ролике
    sit = default_character("animal", "fox", pose="sit")
    assert pose_at(0.5, [], 0, [], ch=sit).crouch == 1.0
    dragon = default_character("fantasy", "dragon")
    assert len({round(pose_at(t / 7, [], 0, [], ch=dragon).wings) for t in range(10)}) > 3


def test_two_characters_alternate_speakers():
    spans = speaker_spans([("title", 0, 2), ("bullets", 2, 3), ("cta", 5, 2)])
    assert spans == {"main": [(0, 2), (5, 7)], "partner": [(2, 5)]}
    a, b = default_character("animal", "cat"), default_character("mascot", "robot")
    use = CharacterUse(character_id="x", placement="right")
    use.partner = b
    lay = layer_for(a, use, 270, 480, 10, [("title", 0, 1.5), ("bullets", 1.5, 1.5)], 3.0)
    assert isinstance(lay, DuoLayer)
    assert lay.main.use.placement == "right" and lay.partner.use.placement == "left"
    lay.main.mouth = lay.partner.mouth = [3] * 30
    assert lay.main.pose(0.5).mouth == 3 and lay.partner.pose(0.5).mouth == 0
    assert lay.main.pose(2.0).mouth == 0 and lay.partner.pose(2.0).mouth == 3
    fr = Image.new("RGBA", (270, 480), "white")
    lay.draw(fr, 2.0)
    arr = np.asarray(fr)[..., :3]
    left, right = arr[:, :135].min(), arr[:, 135:].min()
    assert left < 200 and right < 200  # оба персонажа в кадре
    assert "partner" not in use.model_dump()
    one = layer_for(a, CharacterUse(character_id="x"), 270, 480, 10, [("title", 0, 1)], 1.0)
    assert isinstance(one, CharacterLayer)


def test_preset_thumbs_and_reference_png():
    fox = default_character("animal", "fox")
    th = preset_thumbs(fox, "tail")
    assert set(th) == set(K.PARTS["tail"]["shapes"]) and len(set(th.values())) == len(th)
    assert all('viewBox="' in v and 'width="100%"' in v for v in th.values())
    png = reference_png(fox, 512)
    im = Image.open(io.BytesIO(png))
    assert im.mode == "RGB" and im.width == im.height
    assert im.getpixel((2, 2)) == (255, 255, 255)


def test_prompt_tokens_for_non_humans():
    assert "fox" in character_tokens(default_character("animal", "fox"))
    assert "robot" in character_tokens(default_character("mascot", "robot"))
    cup = character_tokens(default_character("object", "cup"))
    assert "coffee cup" in cup and "person" not in cup
    assert "wings" in character_tokens(default_character("fantasy", "dragon"))
    assert character_tokens(default_character()).startswith("one person")


def test_store_backs_up_v1_files(tmp_path):
    st = CharacterStore(tmp_path)
    v1 = Character().model_dump(exclude={"parts", "schema_version", "kind", "species", "emotion", "pose", "blink",
                                         "lipsync", "seed"})
    v1["id"] = "old1"
    (st.dir / "old1.json").write_text(json.dumps(v1), "utf-8")
    ch = st.get("old1")
    assert ch is not None and ch.parts and ch.schema_version == 2
    bk = st.dir / "backup-v1" / "old1.json"
    assert bk.is_file() and json.loads(bk.read_text("utf-8")) == v1
    st.save(ch)
    assert json.loads(bk.read_text("utf-8")) == v1  # резервная копия не перезаписывается
    assert len(st.list()) == 1


def test_v2_api(tmp_path):
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, render_scale=0.25)
    c = TestClient(app)
    v2 = c.get("/api/character/v2").json()
    assert [k["name"] for k in v2["kinds"]] == ["Человек", "Животное", "Маскот", "Предмет", "Фэнтези"]
    assert len(v2["species"]) >= 15 and len(v2["emotions"]) == 7 and len(v2["poses"]) == 8
    r = c.post("/api/character/random", json={"kind": "object", "species": "cup", "seed": 3}).json()
    assert r["species"] == "cup" and r["kind"] == "object"
    assert c.post("/api/character/random", json={"kind": "nope"}).status_code == 422
    d = c.post("/api/character/default?kind=fantasy&species=dragon&style=comic").json()
    assert d["species"] == "dragon" and d["style"] == "comic"
    th = c.post("/api/character/presets", json={"character": d, "part": "horns"}).json()
    assert set(th["thumbs"]) == set(K.PARTS["horns"]["shapes"])
    assert c.post("/api/character/presets", json={"character": d, "part": "hair"}).status_code == 404
    view = c.post("/api/character/view", json={"character": d, "pose": "wave", "emotion": "happy"}).json()
    assert view["svg"].startswith("<svg") and "tail" in view["part_boxes"]
    saved = c.post("/api/characters", json=d).json()
    png = c.get(f"/api/characters/{saved['id']}/reference.png")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    assert c.get("/api/characters/nope00/reference.png").status_code == 404
    # проект с двумя персонажами
    partner = c.post("/api/characters", json=c.post("/api/character/default?kind=mascot").json()).json()
    p = c.post("/api/projects", json={"title": "x", "script": GOOD}).json()
    ok = c.put(f"/api/projects/{p['id']}", json={"character": {"character_id": saved["id"],
                                                               "partner_id": partner["id"]}})
    assert ok.status_code == 200 and ok.json()["character"]["partner_id"] == partner["id"]
    bad = c.put(f"/api/projects/{p['id']}", json={"character": {"character_id": saved["id"],
                                                                "partner_id": "nope00"}})
    assert bad.status_code == 404
    assert c.get(f"/api/projects/{p['id']}/scenes/0/preview.png?scale=0.2").status_code == 200
    # v1-клиент: старые поля по-прежнему принимаются и попадают в части
    v1 = c.get("/api/character/catalog").json()["default"]
    v1["hair"]["color"] = "#aa3300"
    for k in ("parts", "kind", "species"):
        v1.pop(k)
    got = c.post("/api/characters", json=v1).json()
    assert got["parts"]["hair"]["color"] == "#aa3300"


def test_v2_client_edits_human_parts(tmp_path):
    """Редактор v2 шлёт только части (без слоёв v1) — слои пересобираются, рисунок меняется."""
    c = TestClient(create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False)).post
    d = c("/api/character/default?kind=human").json()
    for k in ("head", "eyes", "mouth", "hair", "body", "clothes", "accessories"):
        d.pop(k)
    d["parts"]["hair"]["shape"] = "long"
    d["parts"]["glasses"]["on"] = True
    saved = c("/api/characters", json=d).json()
    assert saved["hair"]["variant"] == "long" and saved["accessories"][0]["id"].startswith("glasses")
    th = c("/api/character/presets", json={"character": d, "part": "hair"}).json()["thumbs"]
    assert len(set(th.values())) == len(th)
