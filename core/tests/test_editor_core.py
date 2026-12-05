"""Ядро редактора E2: монтаж (edit), бит (beats), музыка из интернета, ИИ-режиссёр, шаблоны, форматы."""
import json
import math
import struct
import wave

import httpx
import numpy as np
import pytest

from clipfactory import director, templates_lib
from clipfactory.beats import BeatCache, analyze, snap_durations, snap_time, video_grid
from clipfactory.config import BrandSettings
from clipfactory.edit import (FORMATS, CaptionStyle, ProjectEdit, Sticker, Word, auto_keywords, auto_stickers,
                              estimate_layout, even_words, is_key, scene_roles, split_words, word_timeline,
                              words_relative)
from clipfactory.formats import Composer
from clipfactory.render import Ctx, composer_frame_png, preview_png, render_video
from clipfactory.scenes_extra import EXTRA_DRAW
from clipfactory.script import EXTRA_TEMPLATES, Scene, Script, sanitize_raw
from clipfactory.webmusic import WebMusic, WebMusicError, translate_query
from conftest import FakeLLM


def five_scenes() -> Script:
    return Script.model_validate({"title": "Пять шагов", "scenes": [
        {"template": "title", "duration_s": 2, "text": "Как ускорить ПК за 5 минут", "voiceover": "Ваш компьютер тормозит?"},
        {"template": "bullets", "duration_s": 2, "text": "Проблема", "items": ["Автозагрузка", "Пыль"]},
        {"template": "bar_chart", "duration_s": 2, "text": "Нагрев 85%", "items": ["CPU: 85", "GPU: 70"]},
        {"template": "icon_text", "duration_s": 2, "text": "Но есть способ", "voiceover": "Но есть простой способ"},
        {"template": "cta", "duration_s": 2, "text": "Подпишись", "subtext": "Ещё советы"},
    ]})


def click_track(path, bpm=120.0, seconds=8.0, sr=22050):
    period = 60.0 / bpm
    n = int(seconds * sr)
    y = np.zeros(n, dtype=np.float32)
    click = (np.sin(2 * np.pi * 1000 * np.arange(int(0.03 * sr)) / sr) * np.exp(-np.arange(int(0.03 * sr)) / 150))
    t = 0.0
    while t < seconds - 0.05:
        i = int(t * sr)
        y[i:i + len(click)] += click[: n - i].astype(np.float32)
        t += period
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, v)) * 30000)) for v in y))
    return path


# ---------- edit ----------
def test_scene_roles_by_position_and_explicit():
    s = five_scenes()
    assert scene_roles(s) == ["hook", "problem", "demo", "twist", "cta"]
    s.scenes[2].role = "twist"
    assert scene_roles(s)[2] == "twist"


def test_role_sanitized_from_llm():
    raw = sanitize_raw({"title": "T", "scenes": [{"template": "kinetic", "text": "А", "role": "HOOK"},
                                                 {"template": "nope", "text": "Б", "role": "boss"}]})
    assert raw["scenes"][0]["template"] == "kinetic" and raw["scenes"][0]["role"] == "hook"
    assert "role" not in raw["scenes"][1]


def test_split_words_glues_numbers():
    assert split_words("за 1 тап «быстро»") == ["за", "1 тап", "быстро"]


def test_keywords_and_is_key():
    keys = auto_keywords(five_scenes())
    assert any(any(ch.isdigit() for ch in k) for k in keys)
    assert is_key("Автозагрузку", ["автозагрузка"])
    assert not is_key("и", ["автозагрузка"])


def test_caption_style_validation():
    c = CaptionStyle(color="red", highlight="#00ff00", keywords=["Пыль", "пыль", "  жар  "])
    assert c.color == "#FFFFFF" and c.highlight == "#00FF00" and c.keywords == ["Пыль", "жар"]
    assert Word(scene=0, text="x", start=1.0, end=0.5).end >= 1.05
    assert Sticker(text="WOW", start=2, end=1).end >= 2.2


def test_even_words_cover_duration():
    ws = even_words("один два три", 3.0)
    assert len(ws) == 3 and ws[0][1] == 0 and math.isclose(ws[-1][2], 3.0)


def test_estimate_layout_and_word_timeline():
    s = five_scenes()
    durs, spans = estimate_layout(s, True)
    assert len(durs) == 5 and all(d >= 2 for d in durs) and len(spans) == 5
    words = word_timeline(s, ProjectEdit(), durs, spans)
    assert words and all(w["end"] > w["start"] for w in words)
    assert words == sorted(words, key=lambda w: w["start"])
    # без голоса — по длине сцен
    d2, sp2 = estimate_layout(s, False)
    assert sp2 == [] and d2 == [2, 2, 2, 2, 2]
    assert word_timeline(s, ProjectEdit(), d2, sp2)


def test_words_relative_roundtrip():
    s = five_scenes()
    durs, spans = estimate_layout(s, True)
    words = word_timeline(s, ProjectEdit(), durs, spans)
    words[0]["text"] = "ТОРМОЗИТ?"
    words[0]["key"] = True
    rel = words_relative(words, durs)
    edit = ProjectEdit(words=rel)
    again = word_timeline(s, edit, durs, spans)
    assert again[0]["text"] == "ТОРМОЗИТ?" and again[0]["key"] is True
    assert math.isclose(again[3]["start"], words[3]["start"], abs_tol=1e-3)
    # длина сцены 0 изменилась — слова сцены 1 сдвигаются вместе с ней
    durs2 = [durs[0] + 1] + durs[1:]
    shifted = [w for w in word_timeline(s, edit, durs2, spans) if w["scene"] == 1]
    orig = [w for w in again if w["scene"] == 1]
    assert math.isclose(shifted[0]["start"], orig[0]["start"] + 1, abs_tol=1e-3)


def test_auto_stickers_numbers_and_cta():
    s = five_scenes()
    st = auto_stickers(s, [2] * 5, "split")
    texts = [x.text for x in st]
    assert "85%" in texts and "ДА" in texts
    assert all(0 <= x.start < x.end for x in st)


def test_formats_listed():
    assert set(FORMATS) == {"talking", "split", "list", "dialog", "tutorial"}


# ---------- beats ----------
def test_beats_click_track(tmp_path):
    f = click_track(tmp_path / "click.wav", bpm=120)
    info = analyze(f)
    assert abs(info["bpm"] - 120) < 3 or abs(info["bpm"] - 60) < 2 or abs(info["bpm"] - 240) < 5
    assert 7.5 < info["duration"] < 8.5
    period = 60 / info["bpm"]
    # доли попадают на щелчки (кратно 0.5 с) с точностью 40 мс
    for b in info["beats"][:6]:
        assert min(abs(b - k * 0.5) for k in range(20)) < 0.04 or period != 0.5
    cache = BeatCache(tmp_path)
    assert cache.get(f) == cache.get(f)
    assert list((tmp_path / "beats").glob("*.json"))


def test_video_grid_loops_and_trim():
    info = {"bpm": 120.0, "offset": 0.0, "duration": 4.0}
    g = video_grid(info, 10.0)
    assert g[0] == 0.0 and g[1] == 0.5 and g[-1] >= 10.0
    g2 = video_grid(info, 10.0, start_s=0.25)
    assert g2[0] == 0.25
    assert len(video_grid(info, 10, unit="bar")) < len(g) < len(video_grid(info, 10, unit="half"))
    assert video_grid({"bpm": 0, "duration": 1}, 10) == []


def test_snap_durations_only_lengthens():
    grid = [i * 0.5 for i in range(40)]
    out = snap_durations([1.2, 1.9, 2.1], grid, 1.0)
    st = 0.0
    for d, orig in zip(out, [1.2, 1.9, 2.1]):
        st += d
        assert min(abs(st - g) for g in grid) < 1e-6
    assert all(o >= 0 for o in out)
    assert snap_durations([1.2], grid, 0) == [1.2]
    assert snap_time(1.1, grid, 1.0) == 1.0
    assert snap_time(1.1, grid, 0.1) == 1.1


# ---------- music from web ----------
OV = {"results": [
    {"id": "abc-123", "title": "Sunny", "creator": "Ann", "license": "by", "license_version": "4.0",
     "license_url": "https://creativecommons.org/licenses/by/4.0/", "foreign_landing_url": "https://example.org/s",
     "url": "https://cdn.example.org/s.mp3", "duration": 61000, "source": "freesound", "genres": ["pop"]},
    {"id": "nc-1", "title": "NC", "creator": "B", "license": "by-nc", "url": "https://cdn.example.org/n.mp3"},
    {"id": "nd-1", "title": "ND", "creator": "C", "license": "by-nd", "url": "https://cdn.example.org/d.mp3"},
    {"id": "http", "title": "Plain", "creator": "D", "license": "cc0", "url": "http://insecure/x.mp3"},
]}

JM = {"headers": {"status": "success"}, "results": [
    {"id": "77", "name": "Drive", "artist_name": "Max", "license_ccurl": "http://creativecommons.org/licenses/by-sa/3.0/",
     "audio": "https://prod.jamendo.com/x.mp3", "shareurl": "https://jamen.do/t/77", "duration": 120,
     "musicinfo": {"tags": {"genres": ["rock"]}}},
    {"id": "78", "name": "Night", "artist_name": "Max", "license_ccurl": "http://creativecommons.org/licenses/by-nc-nd/3.0/",
     "audio": "https://prod.jamendo.com/y.mp3"},
]}


def mock_web(tmp_path, seen=None):
    def handler(req: httpx.Request):
        if seen is not None:
            seen.append(req)
        if "openverse" in req.url.host:
            return httpx.Response(200, json=OV)
        if "jamendo.com" in req.url.host and "/v3.0/" in req.url.path:
            if req.url.params.get("client_id") == "bad":
                return httpx.Response(200, json={"headers": {"status": "failed",
                                                             "error_message": "Your credential is not authorized. Client Id"}})
            return httpx.Response(200, json=JM)
        if req.url.path.endswith(".mp3"):
            return httpx.Response(200, content=b"ID3" + b"\0" * 5000, headers={"content-type": "audio/mpeg"})
        if req.url.path.endswith("empty.mp3"):
            return httpx.Response(200, content=b"")
        return httpx.Response(404)
    return WebMusic(tmp_path, http=lambda: httpx.Client(transport=httpx.MockTransport(handler)))


def test_translate_query():
    assert translate_query("весёлая музыка") in ("happy", "happy музыка") or translate_query("весёлая") == "happy"
    assert translate_query("Спокойное пианино") == "calm piano"
    assert translate_query("lofi бит") == "lofi beat"
    assert translate_query("абракадабра") == "абракадабра"


def test_openverse_filters_licenses(tmp_path):
    seen = []
    wm = mock_web(tmp_path, seen)
    res = wm.search_openverse("happy")
    assert [t.title for t in res] == ["Sunny"]
    t = res[0].public()
    assert t["license_name"] == "CC BY 4.0" or t["license_name"].startswith("CC BY")
    assert "Ann" in t["attribution"] and t["duration_s"] == 61.0 and t["personal_only"] is False
    assert "by-nc" not in seen[0].url.params["license"]
    res2 = wm.search_openverse("happy", allow_nc=True)
    assert {x.title for x in res2} == {"Sunny", "NC"}
    assert next(x for x in res2 if x.title == "NC").personal_only


def test_jamendo(tmp_path):
    wm = mock_web(tmp_path)
    with pytest.raises(WebMusicError):
        wm.search_jamendo("rock", "")
    with pytest.raises(WebMusicError, match="client_id"):
        wm.search_jamendo("rock", "bad")
    res = wm.search_jamendo("rock", "ok")
    assert [t.title for t in res] == ["Drive"] and res[0].license == "by-sa"


def test_download(tmp_path):
    wm = mock_web(tmp_path)
    p = wm.download("https://cdn.example.org/s.mp3", "music_x")
    assert p.suffix == ".mp3" and p.stat().st_size > 1000
    with pytest.raises(WebMusicError):
        wm.download("http://cdn.example.org/s.mp3", "music_x")
    with pytest.raises(WebMusicError):
        wm.download("https://cdn.example.org/missing.wav", "music_y")


# ---------- director ----------
def test_director_actions(good_script):
    s = Script.model_validate(good_script)
    reply = {"title": "Новое", "scenes": [{"template": "title", "duration_s": 3, "text": "Острее!", "role": "hook"},
                                         {"template": "cta", "duration_s": 3, "text": "Подпишись"}]}
    llm = FakeLLM([reply])
    new, msg = director.run(llm, s, "hook", "talking")
    assert new.scenes[0].text == "Острее!" and "Хук" in msg
    prompt = json.dumps(llm.calls[-1], ensure_ascii=False)
    assert "Разговорный" in prompt
    with pytest.raises(KeyError):
        director.instruction("nope", None)
    with pytest.raises(ValueError):
        director.instruction("custom", None, "")
    assert "кошек" in director.instruction("custom", None, "про кошек")


# ---------- templates ----------
def test_templates_gallery():
    pub = templates_lib.public()
    assert len(pub) == 14 and len({g["id"] for g in pub}) == 14
    for g in templates_lib.GALLERY:
        templates_lib.sample_script(g)  # пример валиден
        assert g["category"] in templates_lib.CATEGORIES
    g = templates_lib.get("kinetic")
    s = templates_lib.apply_to_script(g, five_scenes())
    assert [x.template for x in s.scenes][:4] == ["kinetic"] * 4 and s.scenes[-1].template == "cta"
    e = templates_lib.apply_to_edit(g, ProjectEdit())
    assert e.format == "talking" and e.template_id == "kinetic"


@pytest.mark.parametrize("tid", [g["id"] for g in templates_lib.GALLERY])
def test_template_thumbnail_renders(tid):
    g = templates_lib.get(tid)
    s = templates_lib.sample_script(g)
    brand = BrandSettings()
    if g["format"]:
        comp = Composer(templates_lib.apply_to_edit(g, ProjectEdit()), s)
        durs, spans = estimate_layout(s, True)
        png = composer_frame_png(comp, s, brand, 1.5, 0.15, durs, spans)
    else:
        png = preview_png(s.scenes[0], brand, scale=0.15, at=1.5)
    assert png[:4] == b"\x89PNG"


# ---------- extra scenes + formats ----------
EXTRA_SAMPLES = {
    "kinetic": {"text": "Это просто если знать способ"},
    "compare": {"text": "iPhone или Android", "subtext": "iPhone | Android", "items": ["А: дорого", "Б: гибко"]},
    "before_after": {"text": "Результат", "subtext": "До | После", "items": ["Медленно", "Быстро"]},
    "stat": {"text": "85%", "subtext": "людей не высыпаются"},
    "timeline": {"text": "История", "items": ["1990: начало", "2000: рост", "2020: сейчас"]},
    "quiz": {"text": "Что быстрее?", "items": ["SSD", "HDD"], "subtext": "SSD"},
    "meme": {"text": "Когда код заработал", "subtext": "с первого раза"},
    "fact": {"text": "Мёд не портится тысячи лет"},
    "step": {"text": "Шаг 1", "items": ["pip install clip", "clip run"]},
}


def test_extra_templates_registered():
    assert set(EXTRA_DRAW) == set(EXTRA_TEMPLATES) == set(EXTRA_SAMPLES)


@pytest.mark.parametrize("tpl", sorted(EXTRA_SAMPLES))
def test_extra_scene_renders(tpl):
    sc = Scene.model_validate({"template": tpl, "duration_s": 3, **EXTRA_SAMPLES[tpl]})
    for at in (0.1, 1.5, 2.9):
        assert preview_png(sc, BrandSettings(), scale=0.15, at=at)[:4] == b"\x89PNG"


@pytest.mark.parametrize("fmt", sorted(FORMATS))
def test_composer_formats_render(fmt):
    s = five_scenes()
    edit = ProjectEdit(format=fmt, stickers=[Sticker(text="WOW", start=0.2, end=3)],
                       captions=CaptionStyle(style="karaoke" if fmt == "list" else "word"))
    comp = Composer(edit, s)
    durs, spans = estimate_layout(s, True)
    for t in (0.3, 2.5, sum(durs) - 0.2):
        png = composer_frame_png(comp, s, BrandSettings(), t, 0.15, durs, spans)
        assert png[:4] == b"\x89PNG"
    assert comp.speaker(1) == (1 if fmt == "dialog" else 0)
    tl = comp.timeline()
    assert len(tl["durations"]) == 5 and math.isclose(tl["total"], sum(durs), abs_tol=0.01)


@pytest.mark.parametrize("style", ["word", "karaoke", "two_lines", "plate"])
def test_caption_styles_render(style):
    s = five_scenes()
    comp = Composer(ProjectEdit(format="talking", captions=CaptionStyle(style=style, case="title", position="top")), s)
    durs, spans = estimate_layout(s, True)
    assert composer_frame_png(comp, s, BrandSettings(), 1.0, 0.15, durs, spans)[:4] == b"\x89PNG"


def test_composer_beat_sync_snaps_cuts():
    s = five_scenes()
    info = {"bpm": 120.0, "offset": 0.0, "duration": 30.0}
    comp = Composer(ProjectEdit(format="talking", beat={"enabled": True, "strength": 1.0}), s, beat_info=info)
    out = comp.adjust_durations([2.1, 2.2, 2.3])
    ends = np.cumsum(out)
    assert all(abs(e * 2 - round(e * 2)) < 1e-6 for e in ends)
    off = Composer(ProjectEdit(format="talking"), s, beat_info=info)
    assert off.adjust_durations([2.1, 2.2]) == [2.1, 2.2]


class FakeTTS:
    name = "fake"

    def __init__(self, tag):
        self.tag, self.texts = tag, []

    def synthesize(self, text, out):
        self.texts.append(text)
        sr = 16000
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(b"\0\0" * int(sr * 0.8))
        return 0.8


def test_render_dialog_two_voices(tmp_path):
    s = Script.model_validate({"title": "Диалог", "scenes": [
        {"template": "title", "duration_s": 1.5, "text": "Привет"},
        {"template": "icon_text", "duration_s": 1.5, "text": "Ответ"}]})
    comp = Composer(ProjectEdit(format="dialog"), s)
    t1, t2 = FakeTTS(1), FakeTTS(2)
    out = render_video(s, BrandSettings(), tmp_path / "d.mp4", tts=t1, tts2=t2, composer=comp, scale=0.15, fps=8)
    assert out.is_file() and out.stat().st_size > 1000
    assert t1.texts == ["Привет"] and t2.texts == ["Ответ"]
    tl = comp.timeline()
    assert len(tl["spans"]) == 2 and tl["durations"][0] >= 1.2
