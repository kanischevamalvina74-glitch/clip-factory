"""Раскадровка: разбор текста (правила и модель), сценарий, голос под окно сцены, создание ролика."""
import json
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from clipfactory.config import BrandSettings, ProjectLive
from clipfactory.live.compose import ken_burns
from clipfactory.live.prompts import scene_hash, scene_prompts
from clipfactory.main import create_app
from clipfactory.render import render_video
from clipfactory.script import Script, keep_story_fields, speech_text
from clipfactory.storyboard import timing
from clipfactory.storyboard.build import match_character, to_script
from clipfactory.storyboard.parse import (StoryboardParseError, join_wrapped, parse_rules, parse_storyboard,
                                          to_text)
from conftest import GOOD, FakeLLM
from test_live import FakeLips, FakeSD, FakeTTS, make_pipeline, prof, write_wav

EXAMPLE = (Path(__file__).parent / "data" / "storyboard_bug.txt").read_text("utf-8")


# ---------- разбор правилами ----------
def test_example_exact():
    res = parse_rules(EXAMPLE)
    sb = res.storyboard
    assert res.method == "rules" and res.warnings == []
    assert sb.title == "Я сломала прод в 2 часа ночи" and sb.duration_s == 30
    assert sb.character == "Ася" and sb.disclaimer == "Ася — цифровой персонаж"
    assert sb.cta == "Расскажи в комментах свой самый дорогой баг" and sb.goal == "охват + вовлечение"
    assert [(r.start, r.end) for r in sb.rows] == [(0, 2), (2, 5), (5, 12), (12, 20), (20, 26), (26, 30)]
    r0, r2, r3, r5 = sb.rows[0], sb.rows[2], sb.rows[3], sb.rows[5]
    assert r0.voiceover == "Я сломала прод в 2 часа ночи" and r0.caption == "Я СЛОМАЛА ПРОД В 2 ЧАСА НОЧИ"
    assert r0.visual == "Тёмная комната, свет монитора, красная ошибка крупно" and r0.action == "Сидит, рука у лба"
    assert r2.caption == "3 часа. 2 чашки. 1 прод." and r2.voiceover.startswith("Я была уверена")
    assert r3.action == "Показывает пальцем, закрывает лицо рукой"  # «Показыв⏎⏎ает» склеено
    assert r3.caption == "ОДНА БУКВА" and r3.voiceover == "А оказалось — опечатка в переменной. Одна буква"
    assert r5.voiceover == "" and r5.caption == "Расскажи свой самый дорогой баг"
    assert [r.camera for r in sb.rows] == ["zoom_in", "auto", "pan", "zoom_in", "auto", "static"]


def test_round_trip_text():
    sb = parse_rules(EXAMPLE).storyboard
    again = parse_rules(to_text(sb)).storyboard
    assert again.model_dump() == sb.model_dump()


@pytest.mark.parametrize("text,check", [
    # табуляция, время 0:00–0:03, шапка без колонки действия
    ("Хук про кофе (15 сек)\nВремя\tВизуал\tОзвучка\tТитр\n0:00–0:03\tКухня утром\t«Кофе не бодрит»\tКОФЕ НЕ БОДРИТ\n"
     "0:03–0:10\tКрупно чашка\t«Вот почему»\tПочему?\n0:10–0:15\tПортрет\t—\tПодпишись\n",
     lambda sb: (sb.duration_s == 15 and sb.rows[1].start == 3 and sb.rows[0].caption == "КОФЕ НЕ БОДРИТ"
                 and sb.rows[2].voiceover == "" and sb.rows[1].camera == "zoom_in" and sb.rows[0].action == "")),
    # колонки через несколько пробелов, без шапки, «0-3»
    ("Тема\n0-3    Кухня утром    Пьёт кофе    «Кофе не бодрит»    КОФЕ\n3-8    Офис    Зевает    «Вот почему»    ПОЧЕМУ\n",
     lambda sb: sb.rows[1].action == "Зевает" and sb.rows[1].voiceover == "Вот почему" and sb.rows[1].end == 8),
    # каждая ячейка с новой строки, разрыв посреди слова, цель в хвосте
    ("Ролик (10 сек)\nСек\nВизуал\nДействие\nТекст (озвучка)\nТитр на экране\n0–4\nКухня\nПьёт кофе, смот\n\nрит в окно\n"
     "«Кофе не бодрит»\nКОФЕ\n4–10\nОфис\nЗевает\n«Вот почему»\nПОЧЕМУ\nЦель: охват\n",
     lambda sb: sb.rows[0].action == "Пьёт кофе, смотрит в окно" and sb.rows[1].caption == "ПОЧЕМУ"
     and sb.goal == "охват" and sb.duration_s == 10),
    # четыре колонки через «|» без шапки и заголовка
    ("0–2 | Кухня | «Привет» | ПРИВЕТ\n2–4 | Офис | — | ПОКА\n",
     lambda sb: sb.title == "Раскадровка" and sb.rows[0].visual == "Кухня" and sb.rows[1].voiceover == ""),
    # строка разорвана переносом между ячейками и словом с дефисом
    ("Заголовок\nСек | Визуал | Текст (озвучка) | Титр\n0–3 | Длинная пере-\nносимая сцена |\n«Голос» | ТИТР\n3–5 | Б | «В» | Г\n",
     lambda sb: sb.rows[0].visual == "Длинная переносимая сцена" and sb.rows[0].voiceover == "Голос"),
    # «5 советов» в заголовке — не длительность; секунды с «с»
    ("5 советов\n0с–2с | А | «Б» | В\n2с–4с | Г | «Д» | Е\n",
     lambda sb: sb.title == "5 советов" and sb.duration_s is None and sb.rows[1].start == 2),
])
def test_formats(text, check):
    assert check(parse_rules(text).storyboard)


def test_join_wrapped():
    assert join_wrapped("Показыв\n\nает пальцем") == "Показывает пальцем"
    assert join_wrapped("Сидит,\nрука у лба") == "Сидит, рука у лба"
    assert join_wrapped("Пере-\nнос") == "Перенос"
    assert join_wrapped("Слово\nОдна") == "Слово Одна"


def test_warnings_gap_total_and_short():
    text = "Ролик (20 сек)\n0–1 | А | «Б» | В\n2–6 | Г | «Д» | Е\n6–25 | Ж | «З» | И\n"
    w = parse_rules(text).warnings
    assert any("Строка 1: окно 1 с" in x for x in w)
    assert any("пропуск между 1 и 2" in x for x in w)
    assert any("длиннее 15 с" in x for x in w)
    assert any("на 20 с, а строки заканчиваются на 25 с" in x for x in w)


def test_errors():
    with pytest.raises(StoryboardParseError, match="Не нашёл строк со временем"):
        parse_rules("просто тема ролика про кофе")
    with pytest.raises(StoryboardParseError, match="позже начала"):
        parse_rules("0–2 | А | «Б» | В\n5–3 | Г | «Д» | Е\n")
    rows = "\n".join(f"{i}–{i + 1} | А | «Б» | В" for i in range(13))
    with pytest.raises(StoryboardParseError, match="до 12"):
        parse_rules(rows)


# ---------- запасной путь: модель ----------
LLM_SB = {"title": "Кофе", "duration_s": 6, "rows": [
    {"start": "0:00", "end": "0:03", "visual": "Кухня крупно", "action": "Пьёт", "voiceover": "«Кофе не бодрит»",
     "caption": "КОФЕ"},
    {"start": 3, "end": 6, "visual": "Портрет", "action": "", "voiceover": "—",
     "caption": "«Подпишись» + «Ася — цифровой персонаж»"}], "cta": "Подпишись", "goal": "охват"}


def test_llm_fallback_mocked():
    llm = FakeLLM([LLM_SB])
    res = parse_storyboard("Сцена первая: кухня, она пьёт кофе и говорит что кофе не бодрит. Потом портрет.", llm)
    sb = res.storyboard
    assert res.method == "llm" and "модель" in res.warnings[0]
    assert sb.rows[0].start == 0 and sb.rows[0].end == 3 and sb.rows[0].voiceover == "Кофе не бодрит"
    assert sb.rows[0].camera == "zoom_in" and sb.rows[1].voiceover == "" and sb.rows[1].caption == "Подпишись"
    assert sb.disclaimer == "Ася — цифровой персонаж"
    assert llm.schemas[0]["required"] == ["title", "rows"]  # строгая схема ушла в модель
    # правила справились — модель не нужна
    llm2 = FakeLLM([LLM_SB])
    assert parse_storyboard(EXAMPLE, llm2).method == "rules" and llm2.calls == []


def test_llm_fallback_repair_and_failure():
    bad = {"title": "Кофе", "rows": [{"start": 5, "end": 2, "voiceover": "а", "caption": "б"}]}
    llm = FakeLLM([bad, LLM_SB])
    res = parse_storyboard("нет таблицы", llm)
    assert res.method == "llm" and len(llm.calls) == 2 and "позже начала" in llm.calls[1][-1]["content"]
    with pytest.raises(StoryboardParseError, match="ни правилами, ни моделью"):
        parse_storyboard("нет таблицы", FakeLLM(["не JSON вовсе"]))
    with pytest.raises(StoryboardParseError):
        parse_storyboard("нет таблицы", None)


# ---------- сценарий ----------
def test_to_script_fields():
    sb = parse_rules(EXAMPLE).storyboard
    sc = to_script(sb)
    assert sc.title == sb.title and len(sc.scenes) == 6
    assert [s.duration_s for s in sc.scenes] == [2, 3, 7, 8, 6, 4]
    assert all(s.fixed for s in sc.scenes) and sc.scenes[0].role == "hook" and sc.scenes[-1].role == "cta"
    assert sc.scenes[0].text == "Я СЛОМАЛА ПРОД В 2 ЧАСА НОЧИ" and sc.scenes[0].voiceover == "Я сломала прод в 2 часа ночи"
    last = sc.scenes[-1]
    assert last.mute and speech_text(last) == "" and last.footnote == "Ася — цифровой персонаж"
    assert last.text == "Расскажи свой самый дорогой баг" and last.camera == "static"
    assert sc.scenes[3].visual == "Зум на строку с опечаткой. Ася: Показывает пальцем, закрывает лицо рукой"
    # сохраняется и перечитывается
    assert Script.model_validate(json.loads(sc.model_dump_json())) == sc


def test_keep_story_fields_after_chat_revision():
    old = to_script(parse_rules(EXAMPLE).storyboard)
    new = Script.model_validate({"title": "x", "scenes": [{"text": f"т{i}", "duration_s": 5} for i in range(6)]})
    kept = keep_story_fields(old, new)
    assert kept.scenes[3].visual == old.scenes[3].visual and kept.scenes[5].mute and kept.scenes[0].duration_s == 2
    assert kept.scenes[1].text == "т1"
    assert keep_story_fields(old, Script.model_validate(GOOD)).scenes[0].visual is None


def test_match_character():
    chars = [{"id": "c1", "name": "Астра"}, {"id": "c2", "name": "Ася"}]
    assert match_character("Ася", chars)["id"] == "c2"
    assert match_character("Аси", chars)["id"] == "c2"
    assert match_character("Боб", chars) is None and match_character("", chars) is None


def test_prompts_use_visual_and_keep_old_cache_key(tmp_path):
    plain = Script.model_validate(GOOD)
    # у обычных сценариев ключ кэша описаний кадров не изменился
    import hashlib
    raw = json.dumps([[s.text, s.subtext, s.voiceover, s.items] for s in plain.scenes], ensure_ascii=False)
    assert scene_hash(plain) == hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]
    sc = to_script(parse_rules(EXAMPLE).storyboard)
    llm = FakeLLM([{"prompts": [f"p{i}" for i in range(6)]}])
    got, ok = scene_prompts(sc, llm, tmp_path)
    user = llm.calls[0][1]["content"]
    assert ok and "[кадр: Тёмная комната, свет монитора" in user and "Портрет, спокойный свет" in user

    class Down:
        def chat(self, *a, **k):
            raise RuntimeError("нет")

    fb, ok2 = scene_prompts(sc, Down(), tmp_path / "x")
    assert not ok2 and fb[0].startswith("dark room") and "Тёмная комната" in fb[0]


def test_camera_moves():
    assert ken_burns(0.5, 0, "static") == (1.0, 0.0, 0.0)
    z0, z1 = ken_burns(0.0, 0, "zoom_in")[0], ken_burns(1.0, 0, "zoom_in")[0]
    assert z0 == 1.0 and z1 > 1.15
    assert ken_burns(0.0, 0, "zoom_out")[0] > 1.15 and ken_burns(1.0, 0, "zoom_out")[0] == 1.0
    a, b = ken_burns(0.0, 0, "pan"), ken_burns(1.0, 0, "pan")
    assert a[0] == b[0] > 1.0 and a[1] < 0 < b[1]
    assert ken_burns(0.3, 1) == ken_burns(0.3, 1, "auto")


# ---------- голос под окно ----------
def test_estimate():
    assert timing.estimate("", 3)["status"] == "silent"
    assert timing.estimate("Окей, разбираемся", 3)["status"] == "ok"
    st = timing.estimate("Я сломала прод в 2 часа ночи", 2)
    assert st["status"] == "faster" and 1.0 < st["speed"] <= 1.3
    long = timing.estimate("Очень длинная фраза " * 5, 2)
    assert long["status"] == "too_long" and "не помещается" in long["message"]
    # проект уже на максимальной скорости: короткая фраза помещается, длинная — нет, ускорять некуда
    assert timing.estimate("Я сломала прод в 2 часа ночи", 2, 1.3)["status"] == "ok"
    assert timing.estimate("Я была уверена, что дело в конфиге", 2, 1.3)["status"] == "too_long"
    assert timing.max_tempo(1.3) == 1.0 and abs(timing.max_tempo(1.0) - 1.3) < 1e-9


def _dur(p):
    with wave.open(str(p), "rb") as w:
        return w.getnframes() / w.getframerate()


def test_fit_wav(tmp_path):
    src = tmp_path / "v.wav"
    write_wav(src, 2.0)
    out, d, why = timing.fit_wav(src, 2.0, 2.0, 1.3, tmp_path / "f.wav")  # нужно ×1.25 — помещается
    assert out != src and why == "" and abs(d - 1.6) < 0.05 and abs(_dur(out) - 1.6) < 0.05
    out, d, why = timing.fit_wav(src, 2.0, 1.8, 1.3, tmp_path / "g.wav")  # нужно ×1.43 — максимум ×1.3
    assert why == "не помещается" and abs(d - 2.0 / 1.3) < 0.05
    out, d, why = timing.fit_wav(src, 2.0, 5.0, 1.3, tmp_path / "h.wav")  # и так помещается
    assert out == src and why == "" and not (tmp_path / "h.wav").exists()


def test_render_fixed_and_mute(tmp_path):
    sc = to_script(parse_rules("Р\n0–2 | А | «Раз два три» | РАЗ\n2–4 | Б | — | ДВА\n4–6 | В | «Четыре» | ТРИ\n"
                               ).storyboard)
    tts = FakeTTS(dur=1.9)  # окно 2 с: нужно ×1.27 — помещается
    notes: list = []
    out = render_video(sc, BrandSettings(), tmp_path / "o.mp4", scale=0.2, fps=10, tts=tts, voice_fit_max=1.3,
                       notices=notes)
    assert out.is_file() and tts.calls == 2 and notes == []  # немая сцена не озвучивается
    tts = FakeTTS(dur=3.0)  # не помещается даже на ×1.3
    render_video(sc, BrandSettings(), tmp_path / "o2.mp4", scale=0.2, fps=10, tts=tts, voice_fit_max=1.3,
                 notices=notes)
    assert notes and "1, 3" in notes[0]


def test_pipeline_fits_voice_and_skips_mute(tmp_path, monkeypatch):
    import clipfactory.live.pipeline as P
    monkeypatch.setattr(P, "face_box", lambda img: None)
    sc = to_script(parse_rules(EXAMPLE).storyboard)
    pl = make_pipeline(tmp_path, prof())
    tts = FakeTTS(dur=1.9)
    res = pl.prepare("p", sc, ProjectLive(mode="live", backend="local", lipsync=False), tts=tts, voice_key="v",
                     voice_fit_max=1.3, llm=FakeLLM([{"prompts": [f"p{i}" for i in range(6)]}]))
    assert tts.calls == 5 and 5 not in res.recording["scenes"]
    assert abs(_dur(res.recording["scenes"][0]) - 1.9 / (1.9 / 1.6)) < 0.05  # первая сцена ускорена в окно 2 с
    assert [sv.camera for sv in res.backdrop.scenes] == ["zoom_in", "auto", "pan", "zoom_in", "auto", "static"]


# ---------- API: от текста до ролика ----------
def test_api_parse_create_render(tmp_path, monkeypatch):
    import clipfactory.live.pipeline as P
    import clipfactory.main as M
    monkeypatch.setattr(P, "face_box", lambda img: None)
    FakeSD.calls, FakeLips.runs = 0, 0
    tts = FakeTTS(dur=1.5)
    monkeypatch.setattr(M, "resolve_voice", lambda audio, s, voices: tts)
    pl = make_pipeline(tmp_path, prof())
    llm = FakeLLM([{"prompts": [f"scene {i}" for i in range(6)]}])
    app = create_app(tmp_path, llm_factory=lambda: llm, start_worker=False, render_scale=0.2, live_pipeline=pl)
    c = TestClient(app)
    asya = c.post("/api/characters", json={"name": "Ася"}).json()
    r = c.post("/api/storyboard/parse", json={"text": EXAMPLE})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["method"] == "rules" and got["character_match"] == {"id": asya["id"], "name": "Ася"}
    assert [t["status"] for t in got["timing"]][:2] == ["faster", "ok"] and got["timing"][5]["status"] == "silent"
    assert got["total_s"] == 30 and got["text"].startswith("«Я сломала прод")
    assert c.post("/api/storyboard/parse", json={"text": "просто тема", "llm": False}).status_code == 422
    # правки в таблице — перепроверка
    sb = got["storyboard"]
    sb["rows"][1]["voiceover"] = "Очень длинная фраза, которая никак не влезет в три секунды окна сцены"
    chk = c.post("/api/storyboard/check", json={"storyboard": sb}).json()
    assert chk["timing"][1]["status"] == "too_long"
    sb["rows"][1]["voiceover"] = "Окей, разбираемся"
    r = c.post("/api/storyboard/create", json={"storyboard": sb, "character_id": asya["id"], "engine": "sd15",
                                               "skill_id": "fakap"})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["title"] == "Я сломала прод в 2 часа ночи" and p["series_id"] and p["warnings"] == []
    assert p["live"]["mode"] == "live" and p["live"]["engine"] == "sd15"
    assert p["character"]["character_id"] == asya["id"]
    assert p["meta"]["cta"].startswith("Расскажи") and p["meta"]["goal"] == "охват + вовлечение"
    assert p["meta"]["skill_id"] == "fakap" and p["meta"]["source"] == "storyboard"
    assert len(p["script"]["scenes"]) == 6 and p["script"]["scenes"][5]["footnote"] == "Ася — цифровой персонаж"
    series = c.get("/api/series").json()
    assert any(s["id"] == p["series_id"] and len(s["projects"]) == 1 for s in series)
    # рендер «Живыми сценами» с поддельными TTS и видеокартой
    c.post(f"/api/projects/{p['id']}/render")
    app.state.run_pending()
    job = c.get(f"/api/projects/{p['id']}").json()["job"]
    assert job["status"] == "done", job
    assert tts.calls == 5 and FakeSD.calls == 6
    user = llm.calls[-1][1]["content"]
    assert "[кадр: Тёмная комната, свет монитора, красная ошибка крупно. Ася: Сидит, рука у лба]" in user
    # ошибки
    assert c.post("/api/storyboard/create", json={"storyboard": sb, "voice": "нет-такого"}).status_code == 404
    assert c.post("/api/storyboard/create", json={"storyboard": sb, "skill_id": "nope"}).status_code == 404
    assert c.post("/api/storyboard/create", json={"storyboard": sb, "character_id": "zzz"}).status_code == 404


def test_export_description_has_cta(tmp_path):
    from clipfactory.editor_api import describe
    sb = parse_rules(EXAMPLE).storyboard
    from clipfactory.storyboard.build import meta_of
    text = describe({"title": "t", "script": to_script(sb).model_dump(), "meta": meta_of(sb)}, "01 t")
    assert "Призыв: Расскажи в комментах" in text and "Пометка: Ася — цифровой персонаж" in text
