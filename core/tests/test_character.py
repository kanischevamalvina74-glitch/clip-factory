"""Персонаж: сборка частей, разбор фото, рот под звук, рендер с персонажем."""
import io
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient
from PIL import Image

from clipfactory.character import Character, character_image, character_svg
from clipfactory.character.animate import (CharacterLayer, CharacterUse, blink_times, mouth_track, plan_events,
                                           pose_at, voice_features)
from clipfactory.character.model import CATALOG, STYLES, Accessory, Arm, Pose
from clipfactory.character.photo import PhotoError, analyze, character_from_features
from clipfactory.config import BrandSettings
from clipfactory.main import create_app
from clipfactory.render import ffmpeg_exe, preview_png, render_video
from clipfactory.script import Script
from conftest import GOOD, FakeLLM

DATA = Path(__file__).parent / "data"
STYLE_IDS = ["anime", "flat", "sketch", "comic"]


def write_wav(path: Path, samples: np.ndarray, sr: int = 22050):
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm)
    return len(samples) / sr


def speechy(sr: int = 22050) -> np.ndarray:
    """0.5 с тишины, 0.8 с «речи» (тон с огибающей слогов), 0.5 с тишины."""
    t = np.arange(int(0.8 * sr)) / sr
    syll = 0.1 + 0.9 * np.sin(2 * np.pi * 4 * t) ** 2
    voice = 0.6 * syll * (np.sin(2 * np.pi * 180 * t) + 0.4 * np.sin(2 * np.pi * 900 * t))
    z = np.zeros(int(0.5 * sr))
    return np.concatenate([z, voice, z]).astype(np.float32)


# ---------- стили и части ----------
def test_styles_listed_without_realistic():
    ids = [s["id"] for s in STYLES]
    assert ids == STYLE_IDS


@pytest.mark.parametrize("style", STYLE_IDS)
def test_every_part_assembles(style):
    cat = CATALOG
    for layer in ("head", "eyes", "mouth", "hair", "body", "clothes"):
        for variant in cat[layer]["variants"]:
            ch = Character(style=style)
            getattr(ch, layer).variant = variant
            out = character_svg(ch)
            ET.fromstring(out["svg"])  # валидный SVG
            assert {"head", "eyes", "mouth", "body", "clothes"} <= set(out["boxes"])
    ch = Character(style=style, accessories=[Accessory(id=a) for a in cat["accessories"]["items"]])
    out = character_svg(ch)
    assert "accessories" in out["boxes"]
    img = character_image(ch, height=256)
    assert img.mode == "RGBA" and img.getchannel("A").getbbox() is not None


def test_styles_look_different():
    imgs = [np.asarray(character_image(Character(style=s), height=300).convert("RGB"), dtype=np.float32)
            for s in STYLE_IDS]
    for i in range(len(imgs)):
        for j in range(i + 1, len(imgs)):
            assert np.abs(imgs[i] - imgs[j]).mean() > 3, (STYLE_IDS[i], STYLE_IDS[j])


def test_layer_properties_move_and_scale():
    base = Character(style="flat")
    b0 = character_svg(base)["boxes"]
    moved = base.model_copy(deep=True)
    moved.mouth.dy = 30
    moved.head.scale = 1.3
    b1 = character_svg(moved)["boxes"]
    assert b1["mouth"][1] > b0["mouth"][1] + 5
    assert b1["head"][2] > b0["head"][2] * 1.2
    recolored = base.model_copy(deep=True)
    recolored.clothes.color = "#ff0000"
    assert "#ff0000" in character_svg(recolored)["svg"]


def test_pose_changes_mouth_eyes_and_arms():
    ch = Character(style="anime")
    rest = character_svg(ch, Pose())["boxes"]
    talk = character_svg(ch, Pose(mouth=3))["boxes"]
    assert talk["mouth"][3] > rest["mouth"][3] + 4
    shut = character_svg(ch, Pose(eye_open=0.0))["boxes"]
    assert shut["eyes"][3] < rest["eyes"][3]
    wave_ = character_svg(ch, Pose(arm_r=Arm(100, 80, "open")))["boxes"]
    assert wave_["body"][1] < rest["body"][1] or wave_["body"][2] > rest["body"][2]


def test_validation_rejects_bad_color_and_fixes_variant():
    with pytest.raises(ValidationError):
        Character(head={"variant": "oval", "color": "red"})
    ch = Character(hair={"variant": "нет-такой", "color": "#123456"})
    assert ch.hair.variant in CATALOG["hair"]["variants"]


# ---------- фото ----------
def test_photo_analysis_sample_face():
    r = analyze((DATA / "astronaut.jpg").read_bytes())
    assert r["detected"] is True
    f = r["features"]
    assert f["face_shape"] in ("oval", "heart", "round", "square", "long")
    from clipfactory.character.geom import luminance
    assert luminance(f["skin"]) > 0.55           # светлая кожа
    assert f["hair_color"] and luminance(f["hair_color"]) < luminance(f["skin"])
    assert f["hair_length"] in ("short", "medium")  # короткая стрижка
    assert f["glasses"] is False
    ch = character_from_features(f, "comic")
    assert ch.style == "comic" and ch.head.variant == f["face_shape"]
    assert ch.hair.variant in ("short", "bob")
    assert not any(a.id.startswith("glasses") for a in ch.accessories)


def test_photo_glasses_detected_on_synthetic_overlay():
    import cv2
    img = cv2.imdecode(np.frombuffer((DATA / "astronaut.jpg").read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    H, W = img.shape[:2]
    bx, by, bw, bh = analyze((DATA / "astronaut.jpg").read_bytes())["face_box"]
    x, y, w, h = int(bx * W), int(by * H), int(bw * W), int(bh * H)
    for cx in (x + int(0.31 * w), x + int(0.69 * w)):
        cv2.ellipse(img, (cx, y + int(0.43 * h)), (int(0.16 * w), int(0.12 * w)), 0, 0, 360, (40, 40, 45), 2)
    cv2.line(img, (x + int(0.47 * w), y + int(0.42 * h)), (x + int(0.53 * w), y + int(0.42 * h)), (40, 40, 45), 2)
    ok, buf = cv2.imencode(".jpg", img)
    r = analyze(buf.tobytes())
    assert r["detected"] and r["features"]["glasses"] is True
    assert any(a.id == "glasses_round" for a in character_from_features(r["features"]).accessories)


def test_photo_no_face_fallback_and_bad_file():
    noise = (np.random.RandomState(3).rand(240, 240, 3) * 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(noise).save(buf, "PNG")
    r = analyze(buf.getvalue())
    assert r["detected"] is False and "Лицо не найдено" in r["message"]
    with pytest.raises(PhotoError):
        analyze(b"not an image")


# ---------- рот под звук ----------
def test_mouth_sync_follows_voice(tmp_path):
    wav = tmp_path / "v.wav"
    write_wav(wav, speechy())
    rms, zcr = voice_features([(0.0, wav)], 1.8, 30)
    track = mouth_track(rms, zcr)
    assert len(track) == 54
    silent_a, speech, silent_b = track[:13], track[17:37], track[44:]
    assert max(silent_a) == 0 and max(silent_b) == 0
    assert sum(m > 0 for m in speech) > len(speech) * 0.7
    assert len(set(speech)) >= 2  # форма рта меняется по слогам


def test_mouth_sync_respects_offset(tmp_path):
    wav = tmp_path / "v.wav"
    write_wav(wav, speechy())
    rms, _ = voice_features([(1.0, wav)], 3.0, 30)
    track = mouth_track(rms)
    assert max(track[:40]) == 0 and max(track[48:68]) > 0


def test_gesture_plan_and_blinks():
    use = CharacterUse(placement="right")
    ev = plan_events([("title", 0, 3), ("bullets", 3, 4)], use)
    kinds = [e.kind for e in ev]
    assert kinds[0] == "enter" and "wave" in kinds and "point" in kinds and "nod" in kinds
    point = next(e for e in ev if e.kind == "point")
    assert point.arm == "l"  # персонаж справа показывает влево, на текст
    p = pose_at(point.start + point.dur / 2, ev, 0, [])
    assert p.arm_l.upper > 90 and p.arm_l.hand == "point"
    b = blink_times(20)
    assert 3 <= len(b) <= 12
    assert pose_at(b[0] + 0.085, [], 0, b).eye_open < 0.3
    assert not [e for e in plan_events([("bullets", 0, 4)], CharacterUse(gestures=False)) if e.kind != "enter"]


# ---------- рендер ----------
class ToneTTS:
    name = "fake"

    def synthesize(self, text, out_wav):
        return write_wav(Path(out_wav), speechy()[: int(22050 * 1.4)])


def probe(path):
    import subprocess
    return subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(path)], capture_output=True).stderr.decode(
        "utf-8", "replace")


def test_render_with_character_voice_and_music(tmp_path):
    import subprocess
    music = tmp_path / "m.wav"
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=330:duration=2",
                    str(music)], check=True)
    script = Script.model_validate(GOOD)
    out = render_video(script, BrandSettings(), tmp_path / "c.mp4", tts=ToneTTS(), music=music, scale=0.25,
                       character=(Character(style="comic"), CharacterUse(placement="left", size="l")))
    info = probe(out)
    assert "Audio: aac" in info and "270x480" in info


def test_character_layer_draws_and_animates(tmp_path):
    wav = tmp_path / "v.wav"
    write_wav(wav, speechy())
    layer = CharacterLayer(Character(style="flat"), CharacterUse(placement="right", framing="half"), 270, 480, 30,
                           [("title", 0.0, 2.0)], 2.0, voice=[(0.0, wav)])
    frames = []
    for t in (0.1, 1.0):
        f = Image.new("RGBA", (270, 480), (20, 20, 24, 255))
        layer.draw(f, t)
        frames.append(np.asarray(f, dtype=np.int16))
    assert np.abs(frames[1] - 20).sum() > 0  # персонаж нарисован
    right = frames[1][:, 135:].sum() - 0
    left = frames[1][:, :135].sum()
    assert right > left  # справа
    assert layer.pose(1.0).mouth > 0  # во время речи рот открыт
    assert layer.pose(0.2).mouth == 0


def test_preview_with_character_differs():
    sc = Script.model_validate(GOOD).scenes[0]
    a = preview_png(sc, BrandSettings(), scale=0.25)
    b = preview_png(sc, BrandSettings(), scale=0.25, character=(Character(), CharacterUse()))
    assert a != b


# ---------- API ----------
def test_character_api_crud_project_and_photo(tmp_path):
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, render_scale=0.25)
    c = TestClient(app)
    cat = c.get("/api/character/catalog").json()
    assert [s["name"] for s in cat["styles"]] == ["Аниме", "Плоский рисунок", "Скетч (карандаш)", "Комикс"]
    svg = c.post("/api/character/svg", json={"character": cat["default"], "pose": {"mouth": 2}}).json()
    assert svg["svg"].startswith("<svg") and "mouth" in svg["boxes"]
    ch = c.post("/api/characters", json={**cat["default"], "name": "Ника", "style": "anime"}).json()
    assert ch["id"] and ch["name"] == "Ника"
    ch2 = c.post("/api/characters", json={**cat["default"], "name": "Второй"}).json()
    assert len(c.get("/api/characters").json()) == 2
    ch["hair"]["color"] = "#aa3300"
    assert c.put(f"/api/characters/{ch['id']}", json=ch).json()["hair"]["color"] == "#aa3300"
    # проект с персонажем
    p = c.post("/api/projects", json={"title": "x", "script": GOOD}).json()
    r = c.put(f"/api/projects/{p['id']}", json={"character": {"character_id": ch["id"], "placement": "left"}})
    assert r.status_code == 200 and r.json()["character"]["placement"] == "left"
    assert c.put(f"/api/projects/{p['id']}", json={"character": {"character_id": "nope00"}}).status_code == 404
    png = c.get(f"/api/projects/{p['id']}/scenes/0/preview.png?scale=0.2")
    assert png.status_code == 200
    # серия с персонажем
    sr = c.post("/api/series", json={"theme": "Тема", "count": 1, "length_s": 10,
                                     "character": {"character_id": ch2["id"]}}).json()
    assert sr["projects"][0]["character"]["character_id"] == ch2["id"]
    # фото: разбор без сохранения файла
    before = {q for q in tmp_path.rglob("*") if q.is_file()}
    res = c.post("/api/character/from-photo?style=sketch",
                 files={"file": ("me.jpg", (DATA / "astronaut.jpg").read_bytes(), "image/jpeg")}).json()
    assert res["detected"] and res["character"]["style"] == "sketch"
    after = {q for q in tmp_path.rglob("*") if q.is_file()}
    assert not [q for q in after - before if q.suffix.lower() in (".jpg", ".jpeg", ".png")]
    bad = c.post("/api/character/from-photo", files={"file": ("x.jpg", b"xx", "image/jpeg")})
    assert bad.status_code == 400
    assert c.delete(f"/api/characters/{ch2['id']}").json()["ok"]
    assert c.get(f"/api/characters/{ch2['id']}").status_code == 404
