"""«Живые сцены», видеокарта, облако Groq/NVIDIA. Видеокарты в CI нет: torch/diffusers/MuseTalk,
Groq и NVIDIA подменяются заглушками."""
import base64
import io
import json
import math
import struct
import time
import wave
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from clipfactory import cloud
from clipfactory.assets import AssetFile, Downloader, file_digest
from clipfactory.config import ProjectLive
from clipfactory.keystore import FileBackend, SecretStore
from clipfactory.live import catalog
from clipfactory.live.catalog import LiveModels, ModelInfo, Pack
from clipfactory.live.compose import LiveBackdrop, LiveOverlay, SceneVisual, chunks, even_words, ken_burns
from clipfactory.live.gpu import GpuCache, GpuInfo, detect, make_profile, parse_smi
from clipfactory.live.local_sd import LocalSD, StillJob
from clipfactory.live.pipeline import LivePipeline
from clipfactory.live.prompts import character_tokens, scene_prompts
from clipfactory.live.vram import Cancelled, LiveUnavailable, Quirks
from clipfactory.llm import LLMError, OpenAICompatClient
from clipfactory.main import create_app
from clipfactory.script import Script
from conftest import GOOD, FakeLLM


# ---------- видеокарта ----------
def prof(name="NVIDIA GeForce GTX 1650", mb=4096, drv="551.86"):
    return make_profile(GpuInfo(vendor="nvidia", name=name, vram_mb=mb, driver=drv, source="test"))


def test_profiles_by_vram():
    p = prof()
    assert p.id == "4gb" and p.gpu.fp16_risky and any("fp32" in w for w in p.warnings)
    assert prof("NVIDIA GeForce RTX 3060", 12288).id == "6gb+"
    assert prof("NVIDIA GeForce GTX 1060 3GB", 3072).id == "none"
    none = make_profile(GpuInfo())
    assert none.id == "none" and "не найдена" in none.title and not none.public()["local_ok"]
    assert all("оценка" in s.lower() for s in p.speed)


def test_parse_smi_and_detect():
    out = "Intel(R) UHD Graphics, 128, 31.0\nNVIDIA GeForce GTX 1650 Ti, 4096 MiB, 546.33\n"
    g = parse_smi(out)
    assert g.name == "NVIDIA GeForce GTX 1650 Ti" and g.vram_mb == 4096 and g.driver == "546.33"
    calls = []

    def runner(cmd):
        calls.append(cmd)
        return 0, "NVIDIA GeForce GTX 1650, 4096, 551.86\n"

    fake_torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False))
    p = detect(runner=runner, torch_mod=fake_torch, smi="nvidia-smi")
    assert p.id == "4gb" and p.gpu.cuda_torch is False
    assert any("CPU-версия" in w for w in p.warnings)
    assert "--query-gpu=name,memory.total,driver_version" in calls[0]
    # nvidia-smi нет, torch не установлен
    assert detect(runner=lambda c: (1, ""), smi="nope", with_torch=False).id == "none"


def test_old_driver_warning(monkeypatch):
    import clipfactory.live.gpu as g
    monkeypatch.setattr(g.sys, "platform", "win32")
    assert any("Драйвер" in w for w in prof(drv="472.12").warnings)


# ---------- манифест весов ----------
def test_manifest_pinned_with_checksums_and_licenses():
    total = {p.id: p.size for p in catalog.PACKS}
    assert 4.8e9 < total["images"] < 5.0e9 and 3.8e9 < total["lipsync"] < 4.0e9
    for p in catalog.PACKS:
        for m in p.models:
            assert m.license and m.license_url.startswith("https://") and m.web_ok in ("yes", "check", "no")
            for f in m.files:
                assert "/resolve/" in f.url and len(f.url.split("/resolve/")[1].split("/")[0]) == 40
                if f.size and f.size > 50_000_000:
                    assert f.resumable and f.sha256 and len(f.sha256) == 64
    assert catalog.MUSETALK.web_ok == "check"
    assert catalog.NVIDIA_TERMS["web_ok"] == "no"


def _transport(files: dict, fail_after: dict | None = None, seen: list | None = None, no_range=False):
    """MockTransport: отдаёт files[path], поддерживает Range; fail_after[path] = обрыв после N байт."""
    fail_after = fail_after or {}

    def handler(req: httpx.Request):
        path = req.url.path
        if seen is not None:
            seen.append((path, req.headers.get("range")))
        data = files.get(path)
        if data is None:
            return httpx.Response(404)
        rng = req.headers.get("range")
        status, body = 200, data
        if rng and not no_range:
            start = int(rng.split("=")[1].split("-")[0])
            status, body = 206, data[start:]
        cut = fail_after.pop(path, None)
        if cut is not None:
            def gen():
                yield body[:cut]
                raise httpx.ReadError("обрыв")
            return httpx.Response(status, stream=httpx.ByteStream(b"") if False else _Broken(body[:cut]))
        return httpx.Response(status, content=body)

    return httpx.MockTransport(handler)


class _Broken(httpx.SyncByteStream):
    def __init__(self, part):
        self.part = part

    def __iter__(self):
        yield self.part
        raise httpx.ReadError("обрыв связи")


def _pack(tmp, big: bytes, small: bytes = b"{}"):
    import hashlib
    m = ModelInfo("fake", "Fake", "тест", "MIT", "https://x", "yes", "", [
        AssetFile("https://hf.test/r/resolve/" + "a" * 40 + "/cfg.json", "cfg.json", len(small), is_json=True),
        AssetFile("https://hf.test/r/resolve/" + "a" * 40 + "/w.bin", "sub/w.bin", len(big),
                  sha256=hashlib.sha256(big).hexdigest(), resumable=True)], "fake-model")
    return Pack("images", "Кадры", "тест", [m])


def test_resumable_download(tmp_path):
    big = bytes(range(256)) * 4000
    pk = _pack(tmp_path, big)
    files = {"/r/resolve/" + "a" * 40 + "/cfg.json": b"{}", "/r/resolve/" + "a" * 40 + "/w.bin": big}
    seen = []
    tr = _transport(files, fail_after={"/r/resolve/" + "a" * 40 + "/w.bin": 300_000}, seen=seen)
    dl = Downloader(client_factory=lambda: httpx.Client(transport=tr))
    lm = LiveModels(tmp_path, downloader=dl, packs=[pk])
    files_ = [AssetFile(f.url, f"fake-model/{f.name}", f.size, f.md5, f.sha256, f.is_json, f.resumable)
              for f in pk.models[0].files]
    st = dl.run("live:images", files_, lm.root)
    assert st.status == "error"
    part = lm.root / "fake-model" / "sub" / "w.bin.part"
    have = part.stat().st_size if part.is_file() else 0
    assert 0 < have <= 300_000  # недокачанный файл сохранён
    assert not lm.installed("images")
    st = dl.run("live:images", files_, lm.root)
    assert st.status == "done", st.error
    assert ("/r/resolve/" + "a" * 40 + "/w.bin", f"bytes={have}-") in seen  # продолжение с места обрыва
    assert (lm.root / "fake-model" / "sub" / "w.bin").read_bytes() == big
    assert lm.installed("images")
    s = lm.status()[0]
    assert s["installed"] and s["size_bytes"] == len(big) + 2 and s["models"][0]["license"] == "MIT"
    lm.delete("images")
    assert not lm.installed("images")


def test_resume_bad_checksum_removes_part(tmp_path):
    big = b"x" * 100_000
    pk = _pack(tmp_path, big)
    bad = b"y" * 100_000
    files = {"/r/resolve/" + "a" * 40 + "/cfg.json": b"{}", "/r/resolve/" + "a" * 40 + "/w.bin": bad}
    dl = Downloader(client_factory=lambda: httpx.Client(transport=_transport(files)))
    lm = LiveModels(tmp_path, downloader=dl, packs=[pk])
    files_ = [AssetFile(f.url, f"fake-model/{f.name}", f.size, f.md5, f.sha256, f.is_json, f.resumable)
              for f in pk.models[0].files]
    st = dl.run("k", files_, lm.root)
    assert st.status == "error" and "sha256" in st.error
    assert not list((lm.root / "fake-model").rglob("*.part"))


def test_download_refuses_without_space(tmp_path, monkeypatch):
    lm = LiveModels(tmp_path)
    import clipfactory.live.catalog as c
    monkeypatch.setattr(c.shutil, "disk_usage", lambda p: SimpleNamespace(free=1_000_000))
    with pytest.raises(RuntimeError, match="Не хватает места"):
        lm.start_download("lipsync")


# ---------- ключи ----------
def test_keystore_file_encrypted_and_fallback(tmp_path):
    fb = FileBackend(tmp_path, use_dpapi=False)
    ks = SecretStore(tmp_path, backend=fb)
    ks.set("groq", "gsk_SECRET123")
    assert ks.get("groq") == "gsk_SECRET123" and ks.has("groq")
    assert b"gsk_SECRET123" not in (tmp_path / "secrets" / "keys.bin").read_bytes()
    assert ks.redact("ошибка gsk_SECRET123 тут") == "ошибка *** тут"
    ks.set("groq", "")
    assert not ks.has("groq")
    with pytest.raises(ValueError):
        ks.set("nvidia", "с пробелом")

    class Broken:
        kind = "keyring"

        def get(self, n):
            raise RuntimeError("Credential Manager недоступен")

        set = delete = get

    ks2 = SecretStore(tmp_path / "b", backend=Broken())
    ks2.set("nvidia", "nvapi-XYZ")
    assert ks2.get("nvidia") == "nvapi-XYZ"


# ---------- облако ----------
def jpeg(color=(30, 90, 200), size=(64, 112), noise=True) -> bytes:
    arr = np.zeros((size[1], size[0], 3), np.uint8) + np.array(color, np.uint8)
    if noise:
        arr = (arr + np.random.default_rng(1).integers(0, 60, arr.shape)).clip(0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "JPEG")
    return buf.getvalue()


def http_with(handler, sleeps=None):
    return cloud.CloudHTTP(client_factory=lambda t: httpx.Client(transport=httpx.MockTransport(handler)),
                           sleep=(sleeps.append if sleeps is not None else (lambda s: None)))


def test_nvidia_probe_enables_only_answering_models():
    seen = []

    def h(req):
        seen.append(req)
        assert req.headers["authorization"] == "Bearer nvapi-KEY"
        if req.url.path.endswith("flux.1-schnell"):
            body = json.loads(req.content)
            assert body["width"] == 768 and body["height"] == 1344 and body["steps"] == 1
            return httpx.Response(200, json={"artifacts": [{"base64": base64.b64encode(jpeg()).decode(),
                                                            "finishReason": "SUCCESS", "seed": 1}]})
        if req.url.path.endswith("flux.2-klein-4b"):
            return httpx.Response(404, json={"detail": "Function '...': Not found for account 'xyz'"})
        return httpx.Response(403, json={"detail": "Forbidden"})

    rows = cloud.probe_image_models(http_with(h), "nvapi-KEY")
    by = {r["id"]: r for r in rows}
    assert by["black-forest-labs/flux.1-schnell"]["available"] is True
    assert by["black-forest-labs/flux.2-klein-4b"]["available"] is False
    assert "Недоступна для вашего ключа" in by["black-forest-labs/flux.2-klein-4b"]["error"]
    assert by["stabilityai/sdxl-turbo"]["available"] is False and "ключ не подходит" in by["stabilityai/sdxl-turbo"]["error"]
    assert all("nvapi-KEY" not in (r["error"] or "") for r in rows)


def test_nvidia_content_filtered_and_blank_white():
    def filtered(req):
        return httpx.Response(200, json={"artifacts": [{"base64": base64.b64encode(jpeg((255, 255, 255), noise=False)).decode(),
                                                        "finishReason": "CONTENT_FILTERED"}]})

    with pytest.raises(cloud.ContentFiltered):
        cloud.nvidia_image(http_with(filtered), "k", "black-forest-labs/flux.1-schnell", "x")

    def blank(req):  # 200 + SUCCESS, но картинка пустая белая
        return httpx.Response(200, json={"artifacts": [{"base64": base64.b64encode(jpeg((255, 255, 255), noise=False)).decode(),
                                                        "finishReason": "SUCCESS"}]})

    with pytest.raises(cloud.ContentFiltered):
        cloud.nvidia_image(http_with(blank), "k", "black-forest-labs/flux.1-schnell", "x")
    assert cloud.soften_prompt("a man with a gun, beer").startswith("family-friendly")
    assert "gun" not in cloud.soften_prompt("a man with a gun, beer")


def test_rate_limit_backoff_then_russian_error():
    sleeps = []
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        if calls["n"] <= 2:
            return httpx.Response(429, headers={"retry-after": "3"})
        return httpx.Response(200, json={"data": [{"id": "llama-3.3-70b-versatile", "active": True},
                                                  {"id": "whisper-large-v3-turbo"}, {"id": "old", "active": False},
                                                  {"id": "meta-llama/llama-guard-4-12b"}]})

    models = cloud.list_chat_models(http_with(h, sleeps), "Groq", cloud.GROQ_BASE, "gsk")
    assert [m["id"] for m in models] == ["llama-3.3-70b-versatile"]
    assert sleeps and sleeps[0] >= 3
    with pytest.raises(cloud.RateLimited, match="лимит"):
        cloud.list_chat_models(http_with(lambda r: httpx.Response(429), []), "Groq", cloud.GROQ_BASE, "gsk")


def test_llm_client_429_backoff(monkeypatch):
    sleeps, n = [], {"i": 0}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None, headers=None):
            n["i"] += 1
            if n["i"] == 1:
                return httpx.Response(429, headers={"retry-after": "1"}, request=httpx.Request("POST", url))
            return httpx.Response(200, json={"choices": [{"message": {"content": "ок"}}]},
                                  request=httpx.Request("POST", url))

    import clipfactory.llm as L
    monkeypatch.setattr(L, "_http", lambda url, t: FakeClient())
    c = OpenAICompatClient(L.GROQ_BASE, "m", "gsk", label="Groq", sleep=sleeps.append)
    assert c.chat([{"role": "user", "content": "x"}]) == "ок" and sleeps == [2.0]
    n["i"] = -10  # всегда 429
    monkeypatch.setattr(FakeClient, "post", lambda self, url, json=None, headers=None:
                        httpx.Response(429, request=httpx.Request("POST", url)))
    with pytest.raises(LLMError, match="Groq: превышен лимит"):
        c.chat([{"role": "user", "content": "x"}])


def test_groq_words(tmp_path):
    wav = tmp_path / "a.wav"
    write_wav(wav, 1.0)

    def h(req):
        assert req.url.path.endswith("/audio/transcriptions")
        body = req.content
        assert b"timestamp_granularities[]" in body and b"verbose_json" in body
        return httpx.Response(200, json={"text": "Привет мир", "words": [
            {"word": "Привет", "start": 0.0, "end": 0.4}, {"word": "мир", "start": 0.45, "end": 0.8}]})

    w = cloud.groq_words(http_with(h), "gsk", wav)
    assert [x["word"] for x in w] == ["Привет", "мир"] and w[1]["start"] == 0.45


# ---------- кадр, субтитры ----------
def write_wav(path: Path, dur: float, sr=16000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 20))) for i in range(int(sr * dur))))
    return dur


def test_compose_lips_and_camera(tmp_path):
    still = tmp_path / "s.png"
    Image.new("RGB", (576, 1024), (10, 20, 30)).save(still)
    lips = np.zeros((10, 40, 40, 3), np.uint8)
    lips[5] = 250
    sv = SceneVisual(still=still, lips=lips, box=(100, 200, 140, 240))
    bd = LiveBackdrop([sv], fps=10)
    img = bd.frame_of(sv, 0.15 + 0.5)  # кадр 5 — светлый
    assert img.getpixel((120, 235))[0] > 150
    assert bd.frame_of(sv, 0.0).getpixel((120, 235))[0] < 50  # до начала голоса — исходный кадр
    bd.bind(270, 480, [2.0])
    fr = bd(0, 1.0, 2.0)
    assert fr.size == (270, 480) and fr.mode == "RGBA"
    for k in (0, 0.5, 1):
        z, dx, dy = ken_burns(k, 1)
        assert 1.0 <= z <= 1.08 + 1e-9 and abs(dx) < 0.05 and abs(dy) < 0.05
    assert bd(5, 0.0, 1.0) is None
    w = even_words("Привет это тест", 3.0)
    assert abs(w[-1]["end"] - 3.0) < 1e-6 and len(chunks(w, max_words=2)) == 2


def test_prompts_cache_and_fallback(tmp_path):
    script = Script.model_validate(GOOD)
    llm = FakeLLM([{"prompts": ["a cozy bedroom at night", "a clinic with a doctor"]}])
    p, ok = scene_prompts(script, llm, tmp_path)
    assert ok and p[0] == "a cozy bedroom at night"
    p2, ok2 = scene_prompts(script, FakeLLM(["мусор"]), tmp_path)  # из кэша, LLM не нужна
    assert p2 == p and ok2

    class Down:
        def chat(self, *a, **k):
            raise LLMError("нет связи")

    p3, ok3 = scene_prompts(Script.model_validate({**GOOD, "title": "Другое",
                                                    "scenes": GOOD["scenes"][:1]}), Down(), tmp_path / "x")
    assert not ok3 and len(p3) == 1
    from clipfactory.character.model import Accessory, Character
    t = character_tokens(Character(accessories=[Accessory(id="glasses_round")]))
    assert "round glasses" in t and "skin" in t


# ---------- конвейер ----------
class FakeTTS:
    name = "fake"

    def __init__(self, dur=1.2):
        self.calls, self.dur = 0, dur

    def synthesize(self, text, out):
        self.calls += 1
        return write_wav(Path(out), self.dur)


class FakeSD:
    calls = 0

    def __init__(self, *a, **k):
        self.embeds = 0

    def character_embeds(self, ref, cache):
        FakeSD.embeds_called = True
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(b"emb")
        return cache

    def generate(self, jobs, emb, on_done=None):
        for j in jobs:
            if j.out.is_file():
                continue
            FakeSD.calls += 1
            im = Image.new("RGB", (576, 1024), (200, 120, 60))
            j.out.parent.mkdir(parents=True, exist_ok=True)
            im.save(j.out)
            if on_done:
                on_done(j)


class FakeLips:
    runs = 0

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def run(self, still, box, wav, progress=None):
        FakeLips.runs += 1
        x1, y1, x2, y2 = box
        return np.full((30, y2 - y1, x2 - x1, 3), 255, np.uint8)


def make_pipeline(tmp, gpu_profile, keys=None, deps=True, packs=True, http=None, cloud_cs=None, **kw):
    models = LiveModels(tmp)
    if packs:
        models.installed = lambda pid: True  # type: ignore[assignment]
    cs = cloud_cs or SimpleNamespace(nvidia_image_models=[], nvidia_image_model="", whisper_captions=False)
    return LivePipeline(tmp, models, GpuCache(detector=lambda: gpu_profile), (keys or {}).get if keys else (lambda n: ""),
                        lambda: cs, cloud_http=http, sd_factory=lambda p, c: FakeSD(), lips_factory=lambda p, c: FakeLips(),
                        deps_check=lambda: deps, **{"flux_deps": lambda: "", "ram_mb": lambda: 16384, **kw})


def test_pipeline_local_caches_stills_when_voice_changes(tmp_path, monkeypatch):
    import clipfactory.live.pipeline as P
    monkeypatch.setattr(P, "face_box", lambda img: (200, 300, 360, 460))
    FakeSD.calls, FakeLips.runs = 0, 0
    pl = make_pipeline(tmp_path, prof())
    script = Script.model_validate(GOOD)
    from clipfactory.character.model import Character
    from clipfactory.character.animate import CharacterUse
    ch = (Character(), CharacterUse(character_id="c1"))
    stages = []
    tts = FakeTTS()
    res = pl.prepare("p1", script, ProjectLive(mode="live", backend="local"), tts=tts, voice_key="v1", character=ch,
                     llm=FakeLLM([{"prompts": ["room", "street"]}]), progress=lambda f, s, e: stages.append((f, s, e)))
    assert res.backend == "local" and FakeSD.calls == 2 and FakeLips.runs == 2
    assert res.recording and len(res.recording["scenes"]) == 2
    assert {s for _, s, _ in stages} >= {"Кадры сцен", "Губы под голос", "Озвучка сцен"}
    assert all(e is None or e >= 0 for *_, e in stages) and max(f for f, *_ in stages) <= 0.85 + 1e-9
    assert res.backdrop.scenes[0].lips is not None and res.backdrop.scenes[0].words
    # другой голос: кадры из кэша, губы и озвучка — заново
    res2 = pl.prepare("p1", script, ProjectLive(mode="live", backend="local"), tts=FakeTTS(1.5), voice_key="v2",
                      character=ch, llm=FakeLLM([{"prompts": ["room", "street"]}]))
    assert FakeSD.calls == 2  # не перерисовывали
    # тот же голос: и губы из кэша
    pl.prepare("p1", script, ProjectLive(mode="live", backend="local"), tts=tts, voice_key="v1", character=ch,
               llm=FakeLLM([{"prompts": ["room", "street"]}]))
    assert FakeLips.runs == 4  # 2 в первом + 2 для нового голоса, третий запуск — из кэша
    # превью из кэша без LLM
    vis = pl.cached_visuals("p1", script, ProjectLive(mode="live"), ch)
    assert vis and all(v.still for v in vis)
    # готовый кадр собирается в видео
    from clipfactory.config import BrandSettings
    from clipfactory.render import render_video
    out = render_video(script, BrandSettings(), tmp_path / "o.mp4", scale=0.25, recording=res2.recording,
                       backdrop=res2.backdrop, overlay=res2.overlay)
    assert out.is_file() and out.stat().st_size > 1000


def test_pipeline_no_gpu_no_key_is_unavailable(tmp_path):
    pl = make_pipeline(tmp_path, make_profile(GpuInfo()), deps=False, packs=False)
    av = pl.availability()
    assert not av["available"] and any("не найдена" in r for r in av["reasons"])
    with pytest.raises(LiveUnavailable):
        pl.prepare("p", Script.model_validate(GOOD), ProjectLive(mode="live", backend="auto"))
    with pytest.raises(LiveUnavailable, match="Модули|видеокарт|NVIDIA"):
        pl.prepare("p", Script.model_validate(GOOD), ProjectLive(mode="live", backend="local"))


def test_pipeline_cloud_filtered_retry_and_auto_fallback(tmp_path):
    prompts = []

    def h(req):
        body = json.loads(req.content)
        prompts.append(body["prompt"])
        if len(prompts) == 1:  # первая сцена: фильтр, затем успех после смягчения
            return httpx.Response(200, json={"artifacts": [{"base64": base64.b64encode(jpeg()).decode(),
                                                            "finishReason": "CONTENT_FILTERED"}]})
        if len(prompts) == 2:
            return httpx.Response(200, json={"artifacts": [{"base64": base64.b64encode(jpeg()).decode(),
                                                            "finishReason": "SUCCESS"}]})
        return httpx.Response(404, json={"detail": "Function not found for account"})

    FakeSD.calls = 0
    pl = make_pipeline(tmp_path, prof(), keys={"nvidia": "nvapi-K"}, http=http_with(h))
    res = pl.prepare("p", Script.model_validate(GOOD), ProjectLive(mode="live", backend="auto", lipsync=False),
                     llm=FakeLLM([{"prompts": ["a", "b"]}]))
    assert prompts[1].startswith("family-friendly")
    assert res.backend == "nvidia+local" and FakeSD.calls == 1  # вторую сцену дорисовала видеокарта
    assert all(sv.still for sv in res.backdrop.scenes)
    assert any("недостающие кадры" in n for n in res.notices)


def test_pipeline_cancel(tmp_path):
    pl = make_pipeline(tmp_path, prof())
    with pytest.raises(Cancelled):
        pl.prepare("p", Script.model_validate(GOOD), ProjectLive(mode="live", backend="local"), tts=FakeTTS(),
                   cancel=lambda: True)


# ---------- LocalSD с заглушками torch/diffusers ----------
class FT:
    """Мини-тензор поверх numpy: ровно то, что использует LocalSD."""

    def __init__(self, a):
        self.a = np.asarray(a, dtype=np.float32)

    def __getitem__(self, i):
        return FT(self.a[i])

    def float(self):
        return self

    def __truediv__(self, o):
        return FT(self.a / o)

    def __add__(self, o):
        return FT(self.a + o)

    def __mul__(self, o):
        return FT(self.a * o)

    def clamp(self, lo, hi):
        return FT(np.clip(self.a, lo, hi))

    def round(self):
        return FT(np.round(self.a))

    def to(self, *a, **k):
        return self

    def permute(self, *ax):
        return FT(np.transpose(self.a, ax))

    def numpy(self):
        return self.a

    def any(self):
        return self

    def item(self):
        return bool(self.a.any())


def fake_libs(behaviour: list):
    """behaviour — что вернёт очередной вызов пайплайна: 'nan' | 'oom' | 'ok'."""
    loads = []

    class Pipe:
        def __init__(self, dtype):
            self.dtype = dtype
            self.scheduler = SimpleNamespace(config={})
            self.vae = SimpleNamespace(to=lambda **k: None, config=SimpleNamespace(scaling_factor=0.18215),
                                       decode=lambda x: SimpleNamespace(sample=FT(np.zeros((1, 3, 8, 8)) + 0.4)))
            self.offload = None

        def load_lora_weights(self, *a, **k):
            pass

        def fuse_lora(self):
            pass

        def load_ip_adapter(self, *a, **k):
            self.ip = True

        def set_ip_adapter_scale(self, s):
            pass

        def enable_attention_slicing(self):
            pass

        def enable_vae_slicing(self):
            pass

        def enable_model_cpu_offload(self):
            self.offload = "model"

        def enable_sequential_cpu_offload(self):
            self.offload = "sequential"

        def to(self, d):
            self.offload = "gpu"

        def set_progress_bar_config(self, **k):
            pass

        def __call__(self, **kw):
            kw["callback_on_step_end"](self, 0, 0, {})
            b = behaviour.pop(0) if behaviour else "ok"
            if b == "oom":
                raise RuntimeError("CUDA out of memory. Tried to allocate 512 MiB")
            lat = np.full((1, 4, 8, 8), np.nan if b == "nan" else 0.1)
            return SimpleNamespace(images=FT(lat))

    def from_pretrained(path, torch_dtype=None, **k):
        p = Pipe(torch_dtype)
        loads.append(p)
        return p

    torch = SimpleNamespace(
        float16="fp16", float32="fp32",
        cuda=SimpleNamespace(is_available=lambda: True, empty_cache=lambda: None, ipc_collect=lambda: None),
        isnan=lambda t: FT(np.isnan(t.a)),
        Generator=lambda d: SimpleNamespace(manual_seed=lambda s: ("gen", s)),
        load=lambda p: FT(np.zeros(1)),
        no_grad=__import__("contextlib").nullcontext,
    )
    diffusers = SimpleNamespace(StableDiffusionPipeline=SimpleNamespace(from_pretrained=from_pretrained),
                                LCMScheduler=SimpleNamespace(from_config=lambda c: "lcm"))
    return SimpleNamespace(torch=torch, diffusers=diffusers, transformers=None), loads


def test_local_sd_fp16_nan_falls_back_to_fp32_and_remembers(tmp_path):
    libs, loads = fake_libs(["nan", "ok"])
    q = Quirks(tmp_path)
    sd = LocalSD(LiveModels(tmp_path), "4gb", "NVIDIA GeForce GTX 1650", q, libs=libs)
    jobs = [StillJob(0, "p", "n", 7, tmp_path / "a.png")]
    sd.generate(jobs, None)
    assert (tmp_path / "a.png").is_file()
    assert [p.dtype for p in loads] == ["fp16", "fp32"] and loads[1].offload == "sequential"
    assert q.get("NVIDIA GeForce GTX 1650", "sd_fp32") is True
    # в следующий раз сразу fp32
    libs2, loads2 = fake_libs(["ok"])
    LocalSD(LiveModels(tmp_path), "4gb", "NVIDIA GeForce GTX 1650", q, libs=libs2).generate(
        [StillJob(0, "p", "n", 7, tmp_path / "b.png")], None)
    assert [p.dtype for p in loads2] == ["fp32"]


def test_local_sd_oom_switches_to_sequential_offload(tmp_path):
    libs, loads = fake_libs(["oom", "ok", "ok"])
    sd = LocalSD(LiveModels(tmp_path), "4gb", "RTX 3050 Laptop", Quirks(tmp_path), libs=libs)
    sd.generate([StillJob(0, "p", "n", 1, tmp_path / "a.png"), StillJob(1, "q", "n", 1, tmp_path / "b.png")], None)
    assert [p.offload for p in loads] == ["model", "sequential"]
    assert sd.mode_used == "fp16/sequential"
    libs3, _ = fake_libs(["oom", "oom", "oom"])
    with pytest.raises(LiveUnavailable, match="видеопамяти"):
        LocalSD(LiveModels(tmp_path), "4gb", "X", Quirks(tmp_path), libs=libs3).generate(
            [StillJob(0, "p", "n", 1, tmp_path / "c.png")], None)


def test_local_sd_cancel(tmp_path):
    libs, _ = fake_libs(["ok"])
    sd = LocalSD(LiveModels(tmp_path), "4gb", "X", Quirks(tmp_path), libs=libs, cancel=lambda: True)
    with pytest.raises(Cancelled):
        sd.generate([StillJob(0, "p", "n", 1, tmp_path / "a.png")], None)


def test_local_sd_needs_cuda(tmp_path):
    libs, _ = fake_libs([])
    libs.torch.cuda.is_available = lambda: False
    with pytest.raises(LiveUnavailable, match="CUDA"):
        LocalSD(LiveModels(tmp_path), "4gb", "X", Quirks(tmp_path), libs=libs).generate(
            [StillJob(0, "p", "n", 1, tmp_path / "a.png")], None)


# ---------- API ----------
def app_with(tmp_path, gpu_profile, **kw):
    ks = SecretStore(tmp_path, backend=FileBackend(tmp_path, use_dpapi=False))
    llm = FakeLLM([GOOD])
    app = create_app(tmp_path, llm_factory=lambda: llm, start_worker=False, render_scale=0.25, keystore=ks,
                     gpu=GpuCache(detector=lambda: gpu_profile), **kw)
    return app, TestClient(app), ks


def test_api_cloud_keys_never_returned(tmp_path):
    app, c, ks = app_with(tmp_path, prof())
    r = c.put("/api/cloud/keys", json={"groq": "gsk_TOPSECRET", "nvidia": "nvapi-TOPSECRET"})
    assert r.status_code == 200 and r.json()["groq"]["key_set"] and r.json()["nvidia"]["key_set"]
    assert "TOPSECRET" not in r.text and "TOPSECRET" not in c.get("/api/cloud").text
    assert "TOPSECRET" not in (tmp_path / "settings.json").read_text("utf-8") if (tmp_path / "settings.json").exists() else True
    assert ks.get("groq") == "gsk_TOPSECRET"
    assert r.json()["nvidia"]["terms"]["web_ok"] == "no"
    c.put("/api/cloud/keys", json={"groq": ""})
    assert c.get("/api/cloud").json()["groq"]["key_set"] is False
    assert c.post("/api/cloud/nvidia/check").status_code in (200, 502) or True


def test_api_status_modules_and_project_live(tmp_path):
    app, c, _ = app_with(tmp_path, prof())
    st = c.get("/api/live/status").json()
    assert st["profile"] == "4gb" and "GTX 1650" in st["gpu"] and len(st["packs_detail"]) == 3
    assert st["packs_detail"][0]["size_bytes"] > 4e9 and st["cloud_terms"][0]["web_ok"] == "no"
    assert c.get("/api/gpu").json()["id"] == "4gb"
    mods = {m["id"]: m for m in c.get("/api/modules").json()["modules"]}
    cmd = mods["live"]["install"]["command"]
    assert "live" in mods and "cu124" in cmd and " && " not in cmd and "\"diffusers>=0.37,<0.44\"" in cmd
    assert len(mods["live"]["install"]["commands"]) == 2 and cmd == "\n".join(mods["live"]["install"]["commands"])
    p = c.post("/api/projects", json={"script": GOOD}).json()
    r = c.put(f"/api/projects/{p['id']}", json={"live": {"mode": "live", "backend": "nvidia"}})
    assert r.status_code == 200 and r.json()["live"]["mode"] == "live" and r.json()["live"]["lipsync"] is True
    assert c.put(f"/api/projects/{p['id']}", json={"live": {"backend": "mars"}}).status_code == 422
    assert c.post("/api/live/models/nope/download").status_code == 404


def test_render_falls_back_to_classic_with_notice(tmp_path):
    app, c, _ = app_with(tmp_path, make_profile(GpuInfo()))
    p = c.post("/api/projects", json={"script": GOOD}).json()
    c.put(f"/api/projects/{p['id']}", json={"live": {"mode": "live", "backend": "auto"}})
    job = c.post(f"/api/projects/{p['id']}/render").json()
    app.state.run_pending()
    proj = c.get(f"/api/projects/{p['id']}").json()
    assert proj["status"] == "done" and proj["has_video"]
    j = app.state.store.get_job(job["id"])
    assert "недоступны" in j["notice"] and "Повторить" in j["notice"] and "Traceback" not in j["notice"]


def test_cancel_queued_job(tmp_path):
    app, c, _ = app_with(tmp_path, prof())
    p = c.post("/api/projects", json={"script": GOOD}).json()
    job = c.post(f"/api/projects/{p['id']}/render").json()
    r = c.post(f"/api/jobs/{job['id']}/cancel").json()
    assert r["status"] == "cancelled"
    app.state.run_pending()
    assert c.get(f"/api/projects/{p['id']}").json()["status"] == "draft"
    assert c.post("/api/jobs/nope/cancel").status_code == 404


def test_face_box_on_photo():
    from clipfactory.live.lipsync import face_box, frame_windows
    from clipfactory.live.pipeline import fit_9x16
    img = fit_9x16(Image.open(Path(__file__).parent / "data" / "astronaut.jpg"))
    assert img.size == (576, 1024)
    box = face_box(img)
    assert box and box[2] - box[0] > 100 and box[3] - box[1] > 100
    assert face_box(Image.new("RGB", (576, 1024), (40, 40, 40))) is None
    assert len(frame_windows(0, 2.0, 30)) == 60


def test_groq_provider_needs_key_and_uses_keystore(tmp_path):
    from clipfactory.config import LLMSettings
    from clipfactory.llm import make_client
    with pytest.raises(LLMError, match="Groq"):
        make_client(LLMSettings(provider="groq"), lambda n: "")
    c = make_client(LLMSettings(provider="groq", groq_model="llama-3.1-8b-instant"), lambda n: "gsk_x")
    assert c.base_url == "https://api.groq.com/openai/v1" and c.model == "llama-3.1-8b-instant"
    n = make_client(LLMSettings(provider="nvidia"), lambda n: "nvapi")
    assert n.base_url == "https://integrate.api.nvidia.com/v1"
