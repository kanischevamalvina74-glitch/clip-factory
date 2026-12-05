"""«Диалог двух персонажей»: второй персонаж берётся из данных C2 (CharacterUse.partner_id),
старое поле монтажа ProjectEdit.character2_id читается для совместимости и переносится в partner_id."""
from fastapi.testclient import TestClient

from clipfactory.edit import ProjectEdit
from clipfactory.formats import Composer
from clipfactory.main import create_app
from clipfactory.config import BrandSettings
from clipfactory.render import composer_frame_png
from conftest import FakeLLM
from test_editor_core import estimate_layout, five_scenes, mock_web


def make(tmp_path):
    llm = FakeLLM([])
    app = create_app(tmp_path, llm_factory=lambda: llm, start_worker=False, render_scale=0.25,
                     webmusic=mock_web(tmp_path), preview_scale=0.6)
    c = TestClient(app)
    p = c.post("/api/projects", json={"script": five_scenes().model_dump()}).json()
    return app, c, p["id"]


def two_chars(c):
    a = c.post("/api/characters", json=c.post("/api/character/default?kind=human").json()).json()
    b = c.post("/api/characters", json=c.post("/api/character/default?kind=mascot").json()).json()
    return a, b


def test_dialog_uses_partner_id_and_alternates(tmp_path):
    app, c, pid = make(tmp_path)
    a, b = two_chars(c)
    r = c.put(f"/api/projects/{pid}", json={"character": {"character_id": a["id"], "partner_id": b["id"]}})
    assert r.status_code == 200
    c.put(f"/api/projects/{pid}/edit", json={"format": "dialog"})
    p = app.state.store.get_project(pid)
    comp = app.state.composer_for(p)
    # обе фигуры — из данных C2: главный и собеседник по partner_id
    assert comp.character[0].id == a["id"] and comp.character2.id == b["id"]
    assert [comp.speaker(i) for i in range(4)] == [0, 1, 0, 1]
    s = five_scenes()
    durs, spans = estimate_layout(s, True)
    png = composer_frame_png(comp, s, BrandSettings(), 2.5, 0.15, durs, spans)
    assert png[:4] == b"\x89PNG"
    assert comp.layers["a"].ch.id == a["id"] and comp.layers["b"].ch.id == b["id"]
    assert comp.layers["a"].use.placement == "left" and comp.layers["b"].use.placement == "right"
    # кто начинает — тоже из CharacterUse
    c.put(f"/api/projects/{pid}", json={"character": {"first_speaker": "partner"}})
    comp = app.state.composer_for(app.state.store.get_project(pid))
    assert [comp.speaker(i) for i in range(4)] == [1, 0, 1, 0]
    # голос по сценам делится по говорящему
    comp.starts, comp.durations = [0.0, 2.0, 4.0], [2.0, 2.0, 2.0]
    comp.voice = [(0.15, "w0"), (2.15, "w1"), (4.15, "w2")]
    va, vb = comp._split_voice()
    assert [w for _s, w in vb] == ["w0", "w2"] and [w for _s, w in va] == ["w1"]
    # кадр проекта рисуется
    assert c.get(f"/api/projects/{pid}/frame.png?t=2.5&scale=0.15").content[:4] == b"\x89PNG"


def test_partner_without_main_and_legacy_character2(tmp_path):
    app, c, pid = make(tmp_path)
    _a, b = two_chars(c)
    # второй персонаж при встроенном главном
    r = c.put(f"/api/projects/{pid}", json={"character": {"partner_id": b["id"]}})
    assert r.status_code == 200 and r.json()["character"]["partner_id"] == b["id"]
    c.put(f"/api/projects/{pid}/edit", json={"format": "dialog"})
    comp = app.state.composer_for(app.state.store.get_project(pid))
    assert comp.character is None and comp.character2.id == b["id"]
    # старый клиент: character2_id переносится в partner_id, в монтаже не остаётся
    _app2, c2, pid2 = make(tmp_path / "two")
    _a2, b2 = two_chars(c2)
    r = c2.put(f"/api/projects/{pid2}/edit", json={"format": "dialog", "character2_id": b2["id"]})
    assert r.status_code == 200
    assert r.json()["character"]["partner_id"] == b2["id"] and r.json()["edit"]["character2_id"] is None
    # старый проект с character2_id прямо в данных монтажа — читается как запасной путь
    app3, c3, pid3 = make(tmp_path / "three")
    _a3, b3 = two_chars(c3)
    app3.state.store.update_project(pid3, edit=ProjectEdit(format="dialog", character2_id=b3["id"]).model_dump())
    comp = app3.state.composer_for(app3.state.store.get_project(pid3))
    assert comp.character2.id == b3["id"]


def test_composer_prefers_partner_over_legacy():
    from clipfactory.character.animate import CharacterUse
    from clipfactory.formats import default_characters
    a, b = default_characters()
    legacy = a.model_copy(update={"name": "Старый"})
    use = CharacterUse(first_speaker="partner")
    use.partner = b
    comp = Composer(ProjectEdit(format="dialog"), five_scenes(), (a, use), legacy)
    assert comp.character2 is b and comp.speaker(0) == 1
