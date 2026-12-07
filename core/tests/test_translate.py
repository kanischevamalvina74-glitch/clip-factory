"""Перевод роликов и серий: структура сценария сохраняется, переводятся только тексты."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from clipfactory.main import create_app
from clipfactory.script import Script
from clipfactory.translate import LANGS, TranslateError, translate_script
from clipfactory.voices import CATALOG, preview_text
from conftest import GOOD


class Translator:
    """«Переводит», дописывая EN: к каждому тексту; режимы портят ответ для проверки восстановления."""

    def __init__(self, mode="ok"):
        self.mode, self.calls = mode, []

    def chat(self, messages, temperature=None, schema=None):
        self.calls.append((messages, schema))
        if self.mode == "bad" or (self.mode == "bad_once" and len(self.calls) == 1):
            return json.dumps({"title": "X", "scenes": [{"text": "одна"}]})
        src = json.loads(messages[1]["content"].split("\n", 1)[1])
        tr = lambda x: f"EN:{x}"  # noqa: E731
        out = {"title": tr(src["title"]), "scenes": []}
        for s in src["scenes"]:
            d = {k: tr(v) for k, v in s.items() if isinstance(v, str)}
            if "items" in s:
                d["items"] = [tr(i) for i in s["items"]] if self.mode != "items" else ["один"]
            out["scenes"].append(d)
        if "cover_title" in src:
            out["cover_title"] = tr(src["cover_title"])
        if "stickers" in src:
            out["stickers"] = [tr(x)[:24] for x in src["stickers"]]
        return json.dumps(out, ensure_ascii=False)


def test_translate_keeps_structure():
    sc = Script.model_validate(GOOD)
    llm = Translator()
    res = translate_script(llm, sc, "en", "Обложка", ["Вау"])
    assert res.script.title == "EN:Три факта о сне"
    assert [s.template for s in res.script.scenes] == [s.template for s in sc.scenes]
    assert [s.duration_s for s in res.script.scenes] == [s.duration_s for s in sc.scenes]
    assert res.script.scenes[0].subtext == "EN:Коротко"
    assert res.script.scenes[1].items == ["EN:Дети: 10", "EN:Взрослые: 8"]
    assert res.cover_title == "EN:Обложка" and res.stickers == ["EN:Вау"]
    msgs, schema = llm.calls[0]
    assert "English" in msgs[1]["content"] and schema["properties"]["scenes"]["minItems"] == 2


def test_translate_repairs_and_fails():
    sc = Script.model_validate(GOOD)
    llm = Translator("bad_once")
    assert translate_script(llm, sc, "de").script.title.startswith("EN:")
    assert "нужно ровно 2 сцен" in llm.calls[1][0][-1]["content"]
    with pytest.raises(TranslateError, match="не смогла"):
        translate_script(Translator("bad"), sc, "de")
    with pytest.raises(TranslateError, match="не поддерживается"):
        translate_script(Translator(), sc, "zz")
    # пункты диаграммы не совпали по числу — оставляем оригинал
    assert translate_script(Translator("items"), sc, "en").script.scenes[1].items == ["Дети: 10", "Взрослые: 8"]


def test_voice_catalog_for_langs():
    ids = {v.id: v for v in CATALOG}
    for lang, (_, _, voice) in LANGS.items():
        v = ids[voice]
        assert v.lang == lang and v.license_kind == "free"
    v = ids["en_US-joe-medium"]
    assert v.files()[1].url == "en/en_US/joe/medium/en_US-joe-medium.onnx"
    assert ids["ru_RU-denis-medium"].files()[1].url == "ru/ru_RU/denis/medium/ru_RU-denis-medium.onnx"
    assert preview_text("en").startswith("Hi!") and preview_text("xx").startswith("Привет")


def wait(c, pids, state="draft"):
    for _ in range(200):
        ps = [c.get(f"/api/projects/{p}").json() for p in pids]
        if all(p["state"] == state for p in ps):
            return ps
        time.sleep(0.03)
    raise AssertionError([p["state"] for p in ps])


def make(tmp_path, llm):
    app = create_app(tmp_path, llm_factory=lambda: llm, start_worker=False, render_scale=0.25)
    return app, TestClient(app)


def test_translate_project_and_series(tmp_path):
    _, c = make(tmp_path, Translator())
    assert {x["id"] for x in c.get("/api/translate/langs").json()["langs"]} == set(LANGS)
    pid = c.post("/api/projects", json={"script": GOOD}).json()["id"]
    c.put(f"/api/projects/{pid}/edit", json={"format": "list", "cover": {"title": "Спи лучше"},
                                            "stickers": [{"text": "Вау", "start": 0, "end": 1}],
                                            "words": [{"text": "Три", "start": 0, "end": 0.3, "scene": 0}]})
    assert c.get(f"/api/projects/{pid}/edit").json()["words"]
    (tmp_path / "uploads").mkdir(exist_ok=True)
    (tmp_path / "uploads" / f"music_{pid}.mp3").write_bytes(b"x" * 10)
    r = c.post(f"/api/projects/{pid}/translate", json={"lang": "en"})
    assert r.status_code == 200
    np = wait(c, [r.json()["id"]])[0]
    assert np["title"] == "EN:Три факта о сне · EN" and np["script"]["scenes"][0]["text"] == "EN:Три факта о сне"
    assert np["audio"]["voice_id"] == "en_US-joe-medium"
    ed = c.get(f"/api/projects/{np['id']}/edit").json()
    assert ed["lang"] == "en" and ed["source_id"] == pid and ed["format"] == "list" and ed["words"] is None
    assert ed["cover"]["title"] == "EN:Спи лучше" and ed["stickers"][0]["text"] == "EN:Вау"
    assert (tmp_path / "uploads" / f"music_{np['id']}.mp3").is_file()
    # исходник не тронут
    assert c.get(f"/api/projects/{pid}").json()["script"]["title"] == "Три факта о сне"
    assert c.post(f"/api/projects/{pid}/translate", json={"lang": "zz"}).status_code == 400
    assert c.post(f"/api/projects/{pid}/translate", json={"lang": "en", "voice": "nope"}).status_code == 404
    assert c.post("/api/projects/nope/translate", json={"lang": "en"}).status_code == 404


def test_translate_series(tmp_path):
    _, c = make(tmp_path, Translator())
    sr = c.post("/api/series", json={"theme": "Сон", "count": 1, "length_s": 10}).json()
    pid = sr["projects"][0]["id"]
    # сценарий серии — готовый GOOD вместо генерации
    c.put(f"/api/projects/{pid}", json={"script": GOOD})
    r = c.post(f"/api/series/{sr['id']}/translate", json={"lang": "de", "voice": "none"}).json()
    assert r["theme"] == "Сон · DE" and r["voice_installed"] is True and len(r["projects"]) == 1
    p = wait(c, [r["projects"][0]["id"]])[0]
    assert p["series_id"] == r["id"] and p["audio"]["voice_id"] == "none"
    assert c.post("/api/series/nope/translate", json={"lang": "de"}).status_code == 404


def test_translate_error_marks_project(tmp_path):
    _, c = make(tmp_path, Translator("bad"))
    pid = c.post("/api/projects", json={"script": GOOD}).json()["id"]
    nid = c.post(f"/api/projects/{pid}/translate", json={"lang": "fr"}).json()["id"]
    p = wait(c, [nid], "error")[0]
    assert "не смогла" in p["error"]


def test_revise_keeps_language(tmp_path):
    from clipfactory.script import lang_rule
    assert lang_rule("ru") == "" and "English" in lang_rule("en")
    seen = []

    class Rec(Translator):
        def chat(self, messages, temperature=None, schema=None):
            seen.append(messages[-1]["content"])
            if "Translate into" in messages[1]["content"]:
                return super().chat(messages, temperature, schema)
            return json.dumps(GOOD, ensure_ascii=False)

    _, c = make(tmp_path, Rec())
    pid = c.post("/api/projects", json={"script": GOOD}).json()["id"]
    nid = c.post(f"/api/projects/{pid}/translate", json={"lang": "en"}).json()["id"]
    wait(c, [nid])
    assert c.post(f"/api/projects/{nid}/chat", json={"message": "короче"}).status_code == 200
    assert "на языке English" in seen[-1]
    c.post(f"/api/projects/{pid}/chat", json={"message": "короче"})
    assert "Важно: тексты сценария на языке" not in seen[-1]
