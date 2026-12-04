"""Голоса Silero: каталог, загрузка общей модели, синтез на мок-модели, подсказки установки.
Настоящая модель проверяется только локально: CF_SILERO_REAL=путь_к_v5_cis_base.pt (или v5_6_ru.pt)."""
import hashlib
import http.server
import math
import os
import threading
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from clipfactory import silero
from clipfactory.config import BrandSettings, ProjectAudio, TTSSettings
from clipfactory.main import create_app, resolve_voice
from clipfactory.render import render_video
from clipfactory.script import Script
from clipfactory.silero import CIS_SPEAKERS, MODELS, SileroModel, SileroTTS, silero_catalog, split_text
from clipfactory.voices import VoiceManager
from conftest import GOOD, FakeLLM


class FakeModel:
    """Мок модели Silero: возвращает синусоиду длиной, пропорциональной тексту."""

    def __init__(self):
        self.calls = []

    def apply_tts(self, text, speaker, sample_rate):
        self.calls.append((text, speaker, sample_rate))
        n = int(sample_rate * 0.05 * max(1, len(text) // 3))
        return [0.3 * math.sin(2 * math.pi * 220 * i / sample_rate) for i in range(n)]


def fake_stress(text):
    return text.replace("о", "+о", 1)


def wav_len(p: Path) -> float:
    with wave.open(str(p)) as w:
        return w.getnframes() / w.getframerate()


def test_catalog_counts_and_licences():
    cat = silero_catalog()
    assert len(cat) == 34 and len({v.id for v in cat}) == 34
    ru = [v for v in cat if v.model == "v5_6_ru"]
    cis = [v for v in cat if v.model == "v5_cis_base"]
    assert {v.speaker for v in ru} == {"aidar", "baya", "kseniya", "xenia", "eugene"}
    assert len(cis) == 29 and all(v.speaker.startswith("ru_") for v in cis)
    assert all(v.license_kind == "noncommercial" and "личного" in v.note for v in ru)
    assert all(v.license == "MIT" and v.accent_lang and "акцент" in v.note for v in cis)
    assert MODELS["v5_cis_base"].needs_stress and not MODELS["v5_6_ru"].needs_stress


def test_merged_catalog_fields(tmp_path):
    vm = VoiceManager(tmp_path)
    items = vm.list()
    assert {v["engine"] for v in items} == {"piper", "silero"}
    xen = next(v for v in items if v["id"] == "silero-xenia")
    assert xen["personal_only"] and xen["license_kind"] == "noncommercial" and not xen["installed"]
    igor = next(v for v in items if v["id"] == "silero-ru_igor")
    assert igor["accent"] and not igor["personal_only"] and igor["gender_verified"] is False


def test_hint_when_torch_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(silero, "torch_available", lambda: False)
    vm = VoiceManager(tmp_path)
    xen = next(v for v in vm.list() if v["id"] == "silero-xenia")
    assert "download.pytorch.org/whl/cpu" in xen["needs"]
    (vm.silero_dir).mkdir(parents=True, exist_ok=True)
    (vm.silero_dir / "v5_6_ru.pt").write_bytes(b"x")
    with pytest.raises(RuntimeError, match="pip install torch"):
        vm.engine("silero-xenia", 1.0, None)


def test_stress_hint(tmp_path, monkeypatch):
    monkeypatch.setattr(silero, "torch_available", lambda: True)
    monkeypatch.setattr(silero, "stress_available", lambda: False)
    vm = VoiceManager(tmp_path)
    items = {v["id"]: v for v in vm.list()}
    assert "silero-stress" in items["silero-ru_igor"]["needs"]
    assert items["silero-xenia"]["needs"] is None


def test_split_text():
    t = "Первое предложение. " * 100
    parts = split_text(t, 120)
    assert all(len(p) <= 120 for p in parts) and "".join(parts).count("Первое") == 100
    assert split_text("") == []
    assert split_text("а" * 300, 100)[0] == "а" * 100


def test_synth_with_mock_model_and_stress(tmp_path):
    m = FakeModel()
    v = next(x for x in silero_catalog() if x.id == "silero-ru_igor")
    model = tmp_path / "v5_cis_base.pt"
    model.write_bytes(b"x")
    eng = SileroTTS(str(model), v, 1.0, model_loader=lambda p: m, stresser=fake_stress)
    d = eng.synthesize("Хорошо. Это голос.", tmp_path / "o.wav")
    assert d > 0.1 and m.calls[0][1] == "ru_igor" and "+о" in m.calls[0][0]


def test_speed_uses_atempo(tmp_path):
    m = FakeModel()
    v = next(x for x in silero_catalog() if x.id == "silero-xenia")
    model = tmp_path / "v5_6_ru.pt"
    model.write_bytes(b"x")
    slow = SileroTTS(str(model), v, 1.0, model_loader=lambda p: m).synthesize("Тест скорости речи", tmp_path / "a.wav")
    fast = SileroTTS(str(model), v, 1.25, model_loader=lambda p: m).synthesize("Тест скорости речи", tmp_path / "b.wav")
    assert fast == pytest.approx(slow / 1.25, rel=0.08)
    assert "+" not in m.calls[0][0]  # v5_6_ru ставит ударения сам


@pytest.fixture
def silero_server(tmp_path, monkeypatch):
    for k in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(k, "127.0.0.1,localhost")
    root = tmp_path / "srv"
    root.mkdir()
    blob = os.urandom(200_000)
    (root / "v5_6_ru.pt").write_bytes(blob)

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(root), **kw)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setitem(MODELS, "v5_6_ru", SileroModel("v5_6_ru", "v5_6_ru.pt", len(blob), "CC BY-NC 4.0",
                                                       "noncommercial", False))
    yield f"http://127.0.0.1:{srv.server_address[1]}", blob
    srv.shutdown()


def test_shared_model_download_sha_and_delete(tmp_path, silero_server):
    base, blob = silero_server
    vm = VoiceManager(tmp_path / "d", silero_base=base, silero_loader=lambda p: FakeModel())
    st = vm.download_sync("silero-baya")
    assert st["status"] == "done"
    inst = {v["id"]: v["installed"] for v in vm.list()}
    assert all(inst[f"silero-{s}"] for s in ("aidar", "baya", "kseniya", "xenia", "eugene"))
    assert not inst["silero-ru_igor"]
    sha = (vm.silero_dir / "v5_6_ru.pt.sha256").read_text()
    assert sha == hashlib.sha256(blob).hexdigest()
    gone = vm.delete("silero-xenia")
    assert len(gone) == 5 and not vm.installed("silero-baya")


def test_bad_size_rejected(tmp_path, silero_server, monkeypatch):
    base, blob = silero_server
    monkeypatch.setitem(MODELS, "v5_6_ru", SileroModel("v5_6_ru", "v5_6_ru.pt", len(blob) + 5, "x", "noncommercial", False))
    vm = VoiceManager(tmp_path / "d", silero_base=base)
    st = vm.download_sync("silero-baya")
    assert st["status"] == "error" and not vm.installed("silero-baya")


def test_api_preview_and_project_voice(tmp_path):
    m = FakeModel()
    vm = VoiceManager(tmp_path, silero_loader=lambda p: m, silero_stresser=fake_stress)
    vm.silero_dir.mkdir(parents=True, exist_ok=True)
    (vm.silero_dir / "v5_cis_base.pt").write_bytes(b"x")
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, voices=vm)
    c = TestClient(app)
    r = c.get("/api/voices/silero-ru_oksana/preview.wav?speed=1.0")
    assert r.status_code == 200 and r.content[:4] == b"RIFF"
    assert c.get("/api/voices/silero-xenia/preview.wav").status_code == 409  # модель не скачана
    eng = resolve_voice(ProjectAudio(voice_id="silero-ru_oksana", voice_speed=1.1), TTSSettings(), vm)
    assert eng.name == "silero" and eng.speed == 1.1
    assert c.delete("/api/voices/silero-ru_oksana").json()["removed"][0].startswith("silero-ru_")


def test_render_with_mock_silero(tmp_path, good_script):
    m = FakeModel()
    v = next(x for x in silero_catalog() if x.id == "silero-ru_marat")
    model = tmp_path / "v5_cis_base.pt"
    model.write_bytes(b"x")
    eng = SileroTTS(str(model), v, 1.0, model_loader=lambda p: m, stresser=fake_stress)
    script = Script.model_validate(good_script)
    out = render_video(script, BrandSettings(), tmp_path / "o.mp4", tts=eng, scale=0.25, fps=8)
    assert out.is_file() and out.stat().st_size > 1000 and len(m.calls) >= len(script.scenes)


@pytest.mark.skipif(not os.environ.get("CF_SILERO_REAL"), reason="нужен путь к настоящей модели в CF_SILERO_REAL")
def test_real_silero_model(tmp_path):
    path = Path(os.environ["CF_SILERO_REAL"])
    model = "v5_cis_base" if "cis" in path.name else "v5_6_ru"
    v = next(x for x in silero_catalog() if x.model == model)
    d = SileroTTS(str(path), v, 1.0).synthesize("Привет! Это проверка настоящей модели.", tmp_path / "r.wav")
    assert 1.0 < d < 8.0
