import hashlib
import http.server
import importlib.util
import json
import os
import re
import subprocess
import threading
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from clipfactory import tts as tts_mod
from clipfactory.assets import AssetFile, Downloader
from clipfactory.config import BrandSettings, ProjectAudio, TTSSettings
from clipfactory.main import create_app, resolve_voice
from clipfactory.music import CATALOG as MUSIC, MusicLibrary, TrackInfo
from clipfactory.render import _mix_audio, ffmpeg_exe, render_video
from clipfactory.script import Script
from clipfactory.voices import CATALOG as VOICES, VoiceInfo, VoiceManager, length_scale
from conftest import GOOD, FakeLLM

FF = ffmpeg_exe()


def tone(path: Path, freq: int, dur: float, start_silence: float = 0.0, volume: float = 0.8):
    src = f"sine=frequency={freq}:duration={dur}:sample_rate=22050"
    af = f"volume={volume}" + (f",adelay={int(start_silence * 1000)}" if start_silence else "")
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", src, "-af", af, str(path)], check=True)
    return path


def mean_volume(path: Path, start: float, dur: float, af: str = "") -> float:
    chain = (af + "," if af else "") + "volumedetect"
    r = subprocess.run([FF, "-hide_banner", "-ss", str(start), "-t", str(dur), "-i", str(path), "-vn", "-af", chain,
                        "-f", "null", "-"], capture_output=True)
    m = re.search(r"mean_volume: (-?[\d.]+) dB", r.stderr.decode("utf-8", "replace"))
    return float(m.group(1)) if m else -200.0


def audio_duration(path: Path) -> float:
    r = subprocess.run([FF, "-hide_banner", "-i", str(path), "-map", "0:a", "-f", "null", "-"], capture_output=True)
    times = re.findall(r"time=(\d+):(\d+):([\d.]+)", r.stderr.decode("utf-8", "replace"))
    h, m, s = times[-1]
    return int(h) * 3600 + int(m) * 60 + float(s)


class FakeTTS:
    name = "fake"

    def __init__(self):
        self.calls = 0

    def available(self):
        return True

    def synthesize(self, text, out_wav):
        self.calls += 1
        tone(Path(out_wav), 3000, 0.8)
        return tts_mod.wav_duration(Path(out_wav))


# ---------- каталоги ----------
def test_voice_catalog_listing(tmp_path):
    vm = VoiceManager(tmp_path)
    items = [v for v in vm.list() if v["engine"] == "piper" and v["lang"] == "ru"]
    assert [v["id"] for v in items] == ["ru_RU-irina-medium", "ru_RU-denis-medium", "ru_RU-dmitri-medium",
                                        "ru_RU-ruslan-medium"]
    assert {v["name"] for v in items} == {"Ирина", "Денис", "Дмитрий", "Руслан"}
    assert all(60_000_000 < v["size_bytes"] < 66_000_000 and not v["installed"] for v in items)
    # голоса для переводов: по языку, только свободные лицензии
    other = [v for v in vm.list() if v["lang"] != "ru"]
    assert {v["lang"] for v in other} == {"en", "es", "de", "fr", "pt", "it", "uk"}
    assert all(v["license_kind"] == "free" and v["engine"] == "piper" for v in other)
    (vm.dir / "ru_RU-denis-medium.onnx").write_bytes(b"x")
    (vm.dir / "ru_RU-denis-medium.onnx.json").write_text("{}")
    assert [v["installed"] for v in vm.list() if v["engine"] == "piper" and v["lang"] == "ru"] == [False, True, False,
                                                                                                    False]


def test_api_lists_voices_and_music(tmp_path):
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False)
    c = TestClient(app)
    v = c.get("/api/voices").json()
    assert len([x for x in v["catalog"] if x["engine"] == "piper" and x["lang"] == "ru"]) == 4 and v["default_voice"] == ""
    assert len([x for x in v["catalog"] if x["engine"] == "silero"]) == 34
    assert c.post("/api/voices/нет/download").status_code == 404
    assert c.get("/api/voices/ru_RU-dmitri-medium/preview.wav").status_code == 409  # не скачан
    m = c.get("/api/music").json()
    assert 4 <= len(m) <= 6
    assert all(t["license"].startswith("CC0") and t["source_page"].startswith("https://opengameart.org/") for t in m)
    assert len({t["mood"] for t in m}) == len(m)


def test_music_catalog_is_cc0_with_checksums():
    for t in MUSIC:
        assert t.license == "CC0 1.0"
        assert re.fullmatch(r"[0-9a-f]{64}", t.sha256)
        assert t.size < 5_000_000


# ---------- загрузка с фейкового HTTP-сервера ----------
@pytest.fixture
def fake_server(tmp_path, monkeypatch):
    for k in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(k, "127.0.0.1,localhost")
    root = tmp_path / "srv"
    rel = root / "ru" / "ru_RU" / "test" / "medium"
    rel.mkdir(parents=True)
    onnx = os.urandom(300_000)
    cfg = json.dumps({"audio": {"sample_rate": 22050}}).encode()
    (rel / "ru_RU-test-medium.onnx").write_bytes(onnx)
    (rel / "ru_RU-test-medium.onnx.json").write_bytes(cfg)

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(root), **kw)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    info = VoiceInfo("ru_RU-test-medium", "Тест", "женский", len(onnx), hashlib.md5(onnx).hexdigest(),
                     len(cfg), hashlib.md5(cfg).hexdigest(), "тест")
    yield f"http://127.0.0.1:{srv.server_address[1]}", info, root
    srv.shutdown()


def test_voice_download_from_fake_server(tmp_path, fake_server):
    base, info, _ = fake_server
    vm = VoiceManager(tmp_path / "data", catalog=[info], base_url=base)
    st = vm.download_sync(info.id)
    assert st["status"] == "done" and st["progress"] == 1.0
    assert vm.installed(info.id)
    assert not list(vm.dir.glob("*.part"))
    vm.delete(info.id)
    assert not vm.installed(info.id)


def test_voice_download_background_progress(tmp_path, fake_server):
    base, info, _ = fake_server
    vm = VoiceManager(tmp_path / "data", catalog=[info], base_url=base)
    vm.start_download(info.id)
    for _ in range(200):
        st = vm.dl.state(info.id)
        if st.status != "downloading":
            break
        threading.Event().wait(0.05)
    assert vm.dl.state(info.id).status == "done"
    assert vm.list()[0]["installed"]


def test_voice_download_rejects_bad_size(tmp_path, fake_server):
    base, info, _ = fake_server
    bad = VoiceInfo(info.id, info.name, info.gender, info.size + 1, info.md5_onnx, info.json_size, info.md5_json, "")
    vm = VoiceManager(tmp_path / "data", catalog=[bad], base_url=base)
    st = vm.download_sync(bad.id)
    assert st["status"] == "error" and "размер" in st["error"]
    assert not vm.installed(bad.id) and not list(vm.dir.glob("*.part"))


def test_download_stores_sha256_when_unknown(tmp_path, fake_server):
    base, info, _ = fake_server
    dl = Downloader()
    f = AssetFile(base + "/ru/ru_RU/test/medium/ru_RU-test-medium.onnx.json", "a.json", info.json_size, is_json=True)
    assert dl.run("k", [f], tmp_path / "o").status == "done"
    assert (tmp_path / "o" / "a.json.sha256").read_text() == hashlib.sha256((tmp_path / "o" / "a.json").read_bytes()).hexdigest()


def test_music_library_download_checks_sha(tmp_path, fake_server):
    base, info, root = fake_server
    data = (root / "ru/ru_RU/test/medium/ru_RU-test-medium.onnx.json").read_bytes()
    good = TrackInfo("t", "T", "A", "спокойная", 1, base + "/ru/ru_RU/test/medium/ru_RU-test-medium.onnx.json",
                     "t.ogg", len(data), hashlib.sha256(data).hexdigest(), "https://example.org")
    lib = MusicLibrary(tmp_path / "d", catalog=[good])
    assert lib.ensure("t").read_bytes() == data
    bad = TrackInfo("b", "B", "A", "x", 1, good.url, "b.ogg", len(data), "0" * 64, "https://example.org")
    lib2 = MusicLibrary(tmp_path / "d2", catalog=[bad])
    with pytest.raises(RuntimeError, match="sha256"):
        lib2.ensure("b")


# ---------- прослушивание и скорость ----------
def test_preview_cache(tmp_path):
    vm = VoiceManager(tmp_path)
    vid = VOICES[0].id
    (vm.dir / f"{vid}.onnx").write_bytes(b"model")
    (vm.dir / f"{vid}.onnx.json").write_text("{}")
    made = []

    def factory(model, ls):
        made.append(ls)
        return FakeTTS()

    a = vm.preview(vid, 1.0, factory)
    b = vm.preview(vid, 1.0, factory)
    c = vm.preview(vid, 1.25, factory)
    assert a == b and a != c and a.is_file()
    assert made == [1.0, 0.8]


def test_speed_passed_to_piper(monkeypatch, tmp_path):
    model = tmp_path / "v.onnx"
    model.write_bytes(b"x")
    seen = {}

    def fake_run(args, **kw):
        seen["args"] = args
        out = Path(args[args.index("--output_file") + 1])
        with wave.open(str(out), "wb") as w:  # subprocess.run подменён, поэтому без ffmpeg
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(22050)
            w.writeframes(b"\0\0" * 2205)
        return subprocess.CompletedProcess(args, 0, b"", b"")

    monkeypatch.setattr(tts_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(tts_mod.PiperTTS, "_cmd", lambda self: ["piper"])
    tts_mod.PiperTTS("piper", str(model), length_scale(1.25)).synthesize("тест", tmp_path / "o.wav")
    assert seen["args"][seen["args"].index("--length_scale") + 1] == "0.800"
    assert length_scale(0.8) == 1.25 and length_scale(5) == length_scale(1.3)


def test_resolve_voice_uses_project_voice_and_speed(tmp_path, monkeypatch):
    vm = VoiceManager(tmp_path)
    vid = "ru_RU-dmitri-medium"
    with pytest.raises(RuntimeError, match="не скачан"):
        resolve_voice(ProjectAudio(voice_id=vid), TTSSettings(), vm)
    (vm.dir / f"{vid}.onnx").write_bytes(b"x")
    (vm.dir / f"{vid}.onnx.json").write_text("{}")
    monkeypatch.setattr(tts_mod.PiperTTS, "_cmd", lambda self: ["piper"])
    eng = resolve_voice(ProjectAudio(voice_id=vid, voice_speed=1.25), TTSSettings(), vm)
    assert eng.model.endswith(f"{vid}.onnx") and eng.length_scale == 0.8
    assert resolve_voice(ProjectAudio(voice_id="none"), TTSSettings(engine="piper"), vm) is None
    assert resolve_voice(ProjectAudio(), TTSSettings(engine="none"), vm) is None
    eng = resolve_voice(ProjectAudio(), TTSSettings(engine="piper", default_voice=vid, default_speed=0.8), vm)
    assert eng.length_scale == 1.25


# ---------- музыка: дакинг, зацикливание ----------
def test_music_ducking_lowers_music_under_voice(tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=4:r=10",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)], check=True)
    music = tone(tmp_path / "m.wav", 220, 4.0, volume=0.5)
    voice = tone(tmp_path / "vo.wav", 3000, 1.5)
    low = "lowpass=f=500,lowpass=f=500"
    res = {}
    for duck in (True, False):
        out = tmp_path / f"o_{duck}.mp4"
        _mix_audio(video, out, [(0.2, voice)], music, 4.0, 0.8, ducking=duck, fade_s=0.0)
        assert "Audio: aac" in subprocess.run([FF, "-hide_banner", "-i", str(out)], capture_output=True).stderr.decode()
        res[duck] = (mean_volume(out, 0.7, 0.8, low), mean_volume(out, 2.6, 0.8, low))
    under_voice, after_voice = res[True]
    assert under_voice < after_voice - 4, res   # музыка приглушена под голосом
    assert abs(res[False][0] - res[False][1]) < 2, res  # без дакинга — ровно


def test_music_loops_to_video_length_with_trim(tmp_path, good_script):
    music = tone(tmp_path / "short.wav", 330, 1.0)
    script = Script.model_validate(good_script)  # 4 секунды
    out = render_video(script, BrandSettings(), tmp_path / "loop.mp4", music=music, music_volume=0.8,
                       music_fade=0.5, music_start=0.3, scale=0.25)
    assert abs(audio_duration(out) - 4.0) < 0.15
    assert mean_volume(out, 2.6, 0.6) > -40  # музыка звучит и после конца исходного файла


# ---------- реальный Piper (только если голос есть локально) ----------
VOICE_DIR = Path(os.environ.get("CLIPFACTORY_TEST_VOICES", "/workspace/work/voices"))


@pytest.mark.skipif(not (VOICE_DIR / "ru_RU-irina-medium.onnx").is_file() or importlib.util.find_spec("piper") is None,
                    reason="нет локального голоса Ирина или piper-tts")
def test_render_with_selected_real_voice(tmp_path):
    data = tmp_path / "data"
    app = create_app(data, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, render_scale=0.2)
    vm = app.state.voices
    for ext in (".onnx", ".onnx.json"):
        os.symlink(VOICE_DIR / f"ru_RU-irina-medium{ext}", vm.dir / f"ru_RU-irina-medium{ext}")
    c = TestClient(app)
    script = {"title": "Тест", "scenes": [{"template": "title", "duration_s": 1.5, "text": "Привет",
                                           "voiceover": "Привет, это тест."}]}
    pid = c.post("/api/projects", json={"script": script}).json()["id"]
    r = c.put(f"/api/projects/{pid}", json={"audio": {"voice_id": "ru_RU-irina-medium", "voice_speed": 1.2}})
    assert r.status_code == 200 and r.json()["audio"]["voice_id"] == "ru_RU-irina-medium"
    c.post(f"/api/projects/{pid}/render")
    app.state.run_pending()
    p = c.get(f"/api/projects/{pid}").json()
    assert p["status"] == "done", p.get("job")
    out = data / "renders" / f"{pid}.mp4"
    assert "Audio: aac" in subprocess.run([FF, "-hide_banner", "-i", str(out)], capture_output=True).stderr.decode()
    assert mean_volume(out, 0.2, 1.0) > -45
    wav = c.get("/api/voices/ru_RU-irina-medium/preview.wav?speed=1.1")
    assert wav.status_code == 200 and wav.content[:4] == b"RIFF"


def test_voice_download_uses_fresh_manifest(tmp_path, fake_server):
    """Голос переобучили в источнике: встроенные размер и md5 устарели, voices.json свежий."""
    base, info, _ = fake_server
    stale = VoiceInfo(info.id, info.name, info.gender, info.size - 7, "0" * 32, info.json_size - 3, "1" * 32, "")
    urls = [af.url for af in info.files()]
    manifest = {info.id: {"files": {
        urls[0]: {"size_bytes": info.json_size, "md5_digest": info.md5_json},
        urls[1]: {"size_bytes": info.size, "md5_digest": info.md5_onnx},
    }}}
    seen = []
    vm = VoiceManager(tmp_path / "data", catalog=[stale], base_url=base,
                      manifest_loader=lambda u: (seen.append(u), manifest)[1])
    st = vm.download_sync(stale.id)
    assert st["status"] == "done", st
    assert seen == [base + "/voices.json"]
    assert vm.installed(stale.id)


def test_voice_download_manifest_unavailable_falls_back(tmp_path, fake_server):
    base, info, _ = fake_server

    def boom(url):
        raise OSError("нет сети")

    vm = VoiceManager(tmp_path / "data", catalog=[info], base_url=base, manifest_loader=boom)
    assert vm.download_sync(info.id)["status"] == "done"


def test_irina_catalog_matches_retrained_voice():
    from clipfactory.voices import CATALOG
    irina = next(v for v in CATALOG if v.id == "ru_RU-irina-medium")
    assert (irina.size, irina.json_size) == (63221984, 6142)
    assert irina.md5_onnx == "a7e61525daefc165af950d664ce644dd"
