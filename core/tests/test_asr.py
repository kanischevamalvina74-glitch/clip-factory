"""Точное время слов: сопоставление со сценарием, кэш, порядок источников, подключение к рендеру."""
import wave
from types import SimpleNamespace

from fastapi.testclient import TestClient

from clipfactory.asr import LocalWhisper, WordTimer, align_words, model_downloaded
from clipfactory.edit import ProjectEdit, word_timeline
from clipfactory.main import create_app
from clipfactory.modules import registered
from clipfactory.script import Script


def _wav(p, sec=1.0, sr=16000):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"\x01\x00" * int(sr * sec))
    return p


def rec(*items):
    return [{"word": w, "start": a, "end": b} for w, a, b in items]


def test_align_keeps_script_words_and_takes_times():
    words = ["Ещё", "3", "факта", "о", "космосе!"]
    asr = rec(("еще", 0.1, 0.4), ("три", 0.5, 0.8), ("факта", 0.9, 1.3), ("о", 1.35, 1.4), ("космосе", 1.5, 2.1))
    got = align_words(words, asr, 2.5)
    assert [w for w, _, _ in got] == words          # на экране — текст сценария
    assert got[0][1] == 0.1 and got[1][1] == 0.5 and got[4][2] == 2.1


def test_align_fills_missed_words_between_neighbours():
    words = ["раз", "два", "три", "четыре"]
    asr = rec(("раз", 0.0, 0.3), ("четыре", 1.5, 2.0))
    got = align_words(words, asr, 2.0, min_match=0.3)
    assert got[1][1] >= 0.3 and got[2][2] <= 1.5 + 1e-6
    assert all(b >= a for _, a, b in got)
    starts = [a for _, a, _ in got]
    assert starts == sorted(starts)


def test_align_rejects_unrelated_text():
    assert align_words(["кошка", "спит", "дома"], rec(("hello", 0, 1), ("world", 1, 2)), 2.0) is None
    assert align_words([], rec(("a", 0, 1)), 1.0) is None


class FakeWhisper(LocalWhisper):
    def __init__(self, tmp, out):
        super().__init__(tmp)
        self.out, self.calls = out, 0

    def words(self, wav, model="small", language="ru", prompt=""):
        self.calls += 1
        return self.out


def test_timer_prefers_local_and_caches(tmp_path, monkeypatch):
    monkeypatch.setattr("clipfactory.asr.available", lambda: True)
    wav = _wav(tmp_path / "a.wav")
    local = FakeWhisper(tmp_path / "m", rec(("привет", 0.1, 0.5), ("мир", 0.6, 0.9)))
    groq_calls = []
    t = WordTimer(tmp_path / "c", local, True, "small", groq=lambda w, lang="ru": groq_calls.append(w) or [])
    assert t.scene(wav, ["Привет,", "мир"], 1.0) == [("Привет,", 0.1, 0.5), ("мир", 0.6, 0.9)]
    t.scene(wav, ["Привет,", "мир"], 1.0)
    assert local.calls == 1 and not groq_calls


def test_timer_falls_back_to_groq_when_module_missing(tmp_path, monkeypatch):
    monkeypatch.setattr("clipfactory.asr.available", lambda: False)
    wav = _wav(tmp_path / "a.wav")
    t = WordTimer(tmp_path / "c", FakeWhisper(tmp_path / "m", []), True, "small",
                  groq=lambda w, lang="ru": rec(("привет", 0.2, 0.6)))
    assert t.scene(wav, ["привет"], 1.0) == [("привет", 0.2, 0.6)]
    assert any("не установлен" in n for n in t.notices)


def test_timer_disabled_and_local_error(tmp_path, monkeypatch):
    wav = _wav(tmp_path / "a.wav")
    assert WordTimer(tmp_path / "c", None, False, "small").scene(wav, ["x"], 1.0) is None
    monkeypatch.setattr("clipfactory.asr.available", lambda: True)

    class Broken(LocalWhisper):
        def words(self, *a, **k):
            raise OSError("нет сети")
    t = WordTimer(tmp_path / "c", Broken(tmp_path / "m"), True, "base")
    assert t.scene(wav, ["x"], 1.0) is None
    assert "нет сети" in t.notices[0]


def test_local_whisper_reads_segments(tmp_path):
    seg = SimpleNamespace(words=[SimpleNamespace(word=" Привет", start=0.1, end=0.4),
                                 SimpleNamespace(word=" ", start=0.4, end=0.4)])
    seen = {}

    class M:
        def transcribe(self, audio, **kw):
            seen.update(kw, n=len(audio))
            return iter([seg]), None
    lw = LocalWhisper(tmp_path / "m", factory=lambda name, root: M())
    out = lw.words(_wav(tmp_path / "a.wav"), "base", prompt="Привет")
    assert out == [{"word": "Привет", "start": 0.1, "end": 0.4}]
    assert seen["word_timestamps"] is True and seen["language"] == "ru" and seen["n"] == 16000


def test_word_timeline_uses_timed():
    s = Script.model_validate({"title": "t", "scenes": [{"template": "title", "duration_s": 2, "text": "раз два"}]})
    out = word_timeline(s, ProjectEdit(format="talking"), [2.0], [(0, 0.15, 1.5)],
                        {0: [("раз", 0.2, 0.5), ("два", 1.0, 1.4)]})
    assert [(w["text"], w["start"]) for w in out] == [("раз", 0.35), ("два", 1.15)]


def test_module_registered_and_api(tmp_path):
    assert "whisper" in {m.id for m in registered()}
    c = TestClient(create_app(tmp_path, start_worker=False))
    st = c.get("/api/asr").json()
    assert st["local"] is False and st["model"] == "small"
    assert {m["id"] for m in st["models"]} == {"base", "small"}
    assert c.put("/api/settings", json={"asr": {"local": True, "model": "base"}}).status_code == 200
    st = c.get("/api/asr").json()
    assert st["local"] is True and st["model"] == "base"


def test_model_downloaded(tmp_path):
    assert not model_downloaded(tmp_path, "small")
    snap = tmp_path / "models--Systran--faster-whisper-small" / "snapshots" / "abc"
    snap.mkdir(parents=True)
    (snap / "model.bin").write_bytes(b"x")
    assert model_downloaded(tmp_path, "small")


def test_render_passes_timed_words_to_composer(tmp_path):
    from clipfactory.config import BrandSettings
    from clipfactory.formats import Composer
    from clipfactory.render import render_video

    class TTS:
        name = "fake"

        def synthesize(self, text, out):
            _wav(out, 0.8)
            return 0.8

    class Timer:
        enabled, notices = True, []

        def __init__(self):
            self.seen = []

        def scene(self, wav, words, dur):
            self.seen.append(words)
            return [(w, 0.1 * k, 0.1 * k + 0.08) for k, w in enumerate(words)]

    s = Script.model_validate({"title": "t", "scenes": [{"template": "title", "duration_s": 1.5, "text": "раз два"}]})
    comp = Composer(ProjectEdit(format="talking"), s)
    timer = Timer()
    render_video(s, BrandSettings(), tmp_path / "o.mp4", tts=TTS(), composer=comp, scale=0.15, fps=8,
                 word_timer=timer)
    assert timer.seen == [["раз", "два"]]
    assert [round(w["start"], 2) for w in comp.words] == [0.15, 0.25]
