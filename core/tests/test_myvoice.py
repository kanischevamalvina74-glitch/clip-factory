"""«Мой голос»: своя запись (микрофон/файл) и клон тембра на мок-конвертере.
Настоящая модель OpenVoice проверяется только локально: CF_OPENVOICE_DIR=папка с config.json и checkpoint.pth,
CF_OPENVOICE_REF=образец 10–60 с."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from clipfactory import myvoice as mv
from clipfactory.config import BrandSettings
from clipfactory.main import create_app
from clipfactory.myvoice import ClonedTTS, MyVoice, Recordings, to_wav
from clipfactory.render import ffmpeg_exe, fit_full_recording, render_video
from clipfactory.script import Script
from clipfactory.tts import wav_duration
from conftest import GOOD, FakeLLM

FF = ffmpeg_exe()


def tone(path: Path, dur: float, fmt_args=()):
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}",
                    *fmt_args, str(path)], check=True)
    return path


class FakeConverter:
    def __init__(self):
        self.converted = 0

    def embedding(self, path):
        return [0.5, 0.25]

    def convert(self, src, tgt_se, out, tau=0.3):
        assert tgt_se == [0.5, 0.25]
        self.converted += 1
        shutil.copy(src, out)


class FakeTTS:
    name = "fake"

    def available(self):
        return True

    def synthesize(self, text, out_wav):
        tone(Path(out_wav), 1.0)
        return wav_duration(Path(out_wav))


def mvoice(tmp_path, conv=None):
    conv = conv or FakeConverter()
    m = MyVoice(tmp_path, converter_factory=lambda d, dev: conv)
    m.model_dir.mkdir(parents=True, exist_ok=True)
    for f in mv.OV_FILES:
        (m.model_dir / f.name).write_bytes(b"x")
    return m, conv


# ---------- своя запись ----------
def test_to_wav_converts_webm_like_input(tmp_path):
    src = tone(tmp_path / "a.ogg", 1.5)
    d = to_wav(src, tmp_path / "o.wav")
    assert 1.4 < d < 1.6
    with pytest.raises(ValueError):
        (tmp_path / "bad.webm").write_bytes(b"not audio")
        to_wav(tmp_path / "bad.webm", tmp_path / "b.wav")


def test_recordings_store(tmp_path):
    r = Recordings(tmp_path)
    r.save("p1", "full", tone(tmp_path / "f.mp3", 3.0))
    r.save("p1", "1", tone(tmp_path / "s.wav", 1.0))
    lst = r.list("p1")
    assert 2.9 < lst["full"] < 3.2 and "1" in lst["scenes"]
    assert r.for_render("p1", "full")["full"].name == "full.wav"
    assert 1 in r.for_render("p1", "scenes")["scenes"]
    with pytest.raises(ValueError):
        r.key_name("../x")
    r.delete("p1", "1")
    assert r.list("p1")["scenes"] == {}


def test_fit_full_recording(good_script):
    s = Script.model_validate(good_script)
    out = fit_full_recording(s, [x.duration_s for x in s.scenes], 20.0)
    assert sum(out) == pytest.approx(20.6, abs=1.3) and len(out) == len(s.scenes)


def test_render_with_scene_recordings_stretches_scene(tmp_path, good_script):
    s = Script.model_validate(good_script)
    long = tone(tmp_path / "long.wav", s.scenes[0].duration_s + 2.0)
    out = render_video(s, BrandSettings(), tmp_path / "o.mp4", scale=0.25, fps=8,
                       recording={"scenes": {0: long}})
    r = subprocess.run([FF, "-hide_banner", "-i", str(out)], capture_output=True).stderr.decode()
    assert "Audio:" in r
    total = sum(x.duration_s for x in s.scenes) + 2.0
    import re
    h, m, sec = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r).groups()
    assert float(sec) + int(m) * 60 >= total


def test_api_recording_flow(tmp_path):
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False)
    c = TestClient(app)
    p = c.post("/api/projects", json={"theme": "тест"}).json()
    pid = p["id"]
    with open(tone(tmp_path / "mic.ogg", 2.0), "rb") as f:
        r = c.post(f"/api/projects/{pid}/recordings/full", files={"file": ("mic.ogg", f, "audio/ogg")})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["project"]["audio"]["voice_id"] == "recorded" and j["project"]["audio"]["recording_mode"] == "full"
    assert c.get(f"/api/projects/{pid}/recordings/full.wav").content[:4] == b"RIFF"
    assert c.post(f"/api/projects/{pid}/recordings/bad", files={"file": ("a.ogg", b"x", "audio/ogg")}).status_code == 400
    assert c.delete(f"/api/projects/{pid}/recordings/full").json()["full"] is None


# ---------- клон тембра ----------
def test_profile_requires_consent_and_length(tmp_path):
    m, _ = mvoice(tmp_path)
    with pytest.raises(PermissionError):
        m.create_profile("Я", False, tone(tmp_path / "s.wav", 12))
    with pytest.raises(ValueError, match="от 10"):
        m.create_profile("Я", True, tone(tmp_path / "short.wav", 4))
    assert m.profiles() == []
    p = m.create_profile("Я", True, tone(tmp_path / "ok.wav", 12))
    assert m.get(p.id).name == "Я" and 11.5 < p.sample_s < 12.5 and "разрешение" in p.consent
    m.delete_profile(p.id)
    assert m.get(p.id) is None


def test_sample_longer_than_60s_is_cut(tmp_path):
    m, _ = mvoice(tmp_path)
    p = m.create_profile("Я", True, tone(tmp_path / "long.wav", 70))
    assert p.sample_s <= 60.6


def test_cloned_tts_converts(tmp_path):
    m, conv = mvoice(tmp_path)
    p = m.create_profile("Я", True, tone(tmp_path / "ok.wav", 11))
    eng = m.wrap(FakeTTS(), p.id)
    assert isinstance(eng, ClonedTTS)
    d = eng.synthesize("привет", tmp_path / "out.wav")
    assert 0.9 < d < 1.1 and conv.converted == 1


def test_hints_without_torch_and_model(tmp_path, monkeypatch):
    monkeypatch.setattr(mv, "torch_available", lambda: False)
    m = MyVoice(tmp_path)
    st = m.status()
    assert "download.pytorch.org/whl/cpu" in st["needs"] and not st["model_installed"]
    assert st["device"] == "cpu" and st["models_dir"].endswith("models")
    with pytest.raises(RuntimeError, match="не скачана"):
        m.converter()
    m.set_models_dir(str(tmp_path / "hdd"))
    assert m.model_dir == tmp_path / "hdd" / "openvoice_v2"


def test_api_profiles_and_render_with_clone(tmp_path):
    m, conv = mvoice(tmp_path)
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, myvoice=m)
    c = TestClient(app)
    smp = tone(tmp_path / "me.ogg", 12)
    with open(smp, "rb") as f:
        assert c.post("/api/myvoice/profiles", data={"name": "Ника", "consent": "false"},
                      files={"file": ("me.ogg", f, "audio/ogg")}).status_code == 400
    with open(smp, "rb") as f:
        r = c.post("/api/myvoice/profiles", data={"name": "Ника", "consent": "true"},
                   files={"file": ("me.ogg", f, "audio/ogg")})
    assert r.status_code == 200, r.text
    prof = r.json()["id"]
    st = c.get("/api/myvoice").json()
    assert [p["name"] for p in st["profiles"]] == ["Ника"] and st["model_installed"]
    p = c.post("/api/projects", json={"theme": "тест"}).json()
    assert c.put(f"/api/projects/{p['id']}", json={"audio": {"voice_profile": "000000000000"}}).status_code == 404
    assert c.put(f"/api/projects/{p['id']}", json={"audio": {"voice_profile": prof}}).status_code == 200
    r = c.put("/api/myvoice/settings", json={"models_dir": str(tmp_path / "hdd"), "use_gpu": False}).json()
    assert r["models_dir"] == str(tmp_path / "hdd") and not r["model_installed"]
    assert c.delete(f"/api/myvoice/profiles/{prof}").json()["ok"]


@pytest.mark.skipif(not (os.environ.get("CF_OPENVOICE_DIR") and os.environ.get("CF_OPENVOICE_REF")),
                    reason="нужна настоящая модель OpenVoice V2")
def test_real_openvoice(tmp_path):
    from clipfactory.myvoice import OpenVoiceConverter
    conv = OpenVoiceConverter(Path(os.environ["CF_OPENVOICE_DIR"]), "cpu")
    se = conv.embedding(Path(os.environ["CF_OPENVOICE_REF"]))
    src = tone(tmp_path / "src.wav", 2.0)
    conv.convert(src, se, tmp_path / "o.wav")
    assert 1.8 < wav_duration(tmp_path / "o.wav") < 2.2
