"""«Высокое качество» — FLUX.2 [klein] 4B. Видеокарты и diffusers в CI нет: всё на заглушках.

Проверяется: выбор движка, запасной путь на SD 1.5 с русским пояснением, передача картинки персонажа
(та же, что GET /api/characters/{id}/reference.png), регистрация набора весов, формат команд «Модулей»,
логика LocalFlux (fp16→fp32, меньший кадр при нехватке памяти, 4-битные слои в fp16, отмена).
"""
import contextlib
import io
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from clipfactory import modules as M
from clipfactory.config import ProjectLive
from clipfactory.live import catalog
from clipfactory.live import local_flux as LF
from clipfactory.live.catalog import LiveModels
from clipfactory.live.local_sd import StillJob
from clipfactory.live.vram import Cancelled, LiveUnavailable, Quirks
from clipfactory.script import Script
from conftest import GOOD, FakeLLM
from test_live import FakeLips, FakeSD, FakeTTS, app_with, make_pipeline, prof


# ---------- заглушка движка FLUX для конвейера ----------
class FakeFlux:
    calls = 0
    refs: list = []
    fail_after = None      # число кадров, после которого — LiveUnavailable (нехватка памяти)

    def __init__(self, *a, **k):
        pass

    def character_embeds(self, ref, cache):
        cache.parent.mkdir(parents=True, exist_ok=True)
        ref.save(cache)
        return cache

    def generate(self, jobs, ref_path, on_done=None):
        FakeFlux.refs.append(ref_path)
        for j in jobs:
            if j.out.is_file():
                continue
            if FakeFlux.fail_after is not None and FakeFlux.calls >= FakeFlux.fail_after:
                raise LiveUnavailable("FLUX.2 klein не поместился в видеопамять даже в уменьшенном размере кадра.")
            FakeFlux.calls += 1
            j.out.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (576, 1024), (10, 90, 200)).save(j.out)
            if on_done:
                on_done(j)


@pytest.fixture(autouse=True)
def _reset():
    FakeFlux.calls, FakeFlux.refs, FakeFlux.fail_after = 0, [], None
    FakeSD.calls = 0
    yield


def flux_pipeline(tmp, packs=None, flux_deps="", ram=16384, gpu=None):
    pl = make_pipeline(tmp, gpu or prof(), flux_factory=lambda p, c: FakeFlux(), flux_deps=lambda: flux_deps,
                       ram_mb=lambda: ram)
    if packs is not None:
        pl.models.installed = lambda pid: packs.get(pid, False)  # type: ignore[assignment]
    return pl


def character():
    from clipfactory.character.animate import CharacterUse
    from clipfactory.character.model import Character
    return Character(), CharacterUse(character_id="c1")


def run(pl, engine, **kw):
    return pl.prepare("p1", Script.model_validate(GOOD), ProjectLive(mode="live", backend="local", engine=engine,
                                                                      lipsync=False),
                      character=kw.pop("character", character()), llm=FakeLLM([{"prompts": ["room", "street"]}]), **kw)


# ---------- выбор движка ----------
def test_default_engine_is_sd15():
    assert ProjectLive().engine == "sd15"


def test_engine_selection_flux_and_sd(tmp_path):
    pl = flux_pipeline(tmp_path)
    res = run(pl, "flux2_klein")
    assert res.engine == "flux2_klein" and FakeFlux.calls == 2 and FakeSD.calls == 0
    assert not any("недоступно" in n for n in res.notices)
    res2 = run(pl, "sd15")
    assert res2.engine == "sd15" and FakeSD.calls == 2 and FakeFlux.calls == 2
    # кадры разных движков кэшируются отдельно, превью из кэша берёт кадры выбранного движка
    vis = pl.cached_visuals("p1", Script.model_validate(GOOD), ProjectLive(mode="live", engine="flux2_klein"),
                            character())
    assert vis and all(v.still for v in vis)
    assert all(Image.open(v.still).getpixel((0, 0)) == (10, 90, 200) for v in vis)
    vis_sd = pl.cached_visuals("p1", Script.model_validate(GOOD), ProjectLive(mode="live", engine="sd15"), character())
    assert all(Image.open(v.still).getpixel((0, 0)) == (200, 120, 60) for v in vis_sd)


def test_sd_pack_missing_uses_flux_with_notice(tmp_path):
    pl = flux_pipeline(tmp_path, packs={"images": False, "flux": True, "lipsync": True})
    res = run(pl, "sd15")
    assert res.engine == "flux2_klein" and FakeFlux.calls == 2
    assert any("не скачан" in n and "Высокое качество" in n for n in res.notices)


# ---------- запасной путь ----------
@pytest.mark.parametrize("kw,needle", [
    ({"flux_deps": "Для «Высокого качества» нужен обновлённый модуль"}, "обновлённый модуль"),
    ({"packs": {"images": True, "flux": False, "lipsync": True}}, "Кадры — высокое качество"),
    ({"ram": 8192}, "12 ГБ ОЗУ"),
])
def test_flux_unavailable_falls_back_to_sd_with_russian_reason(tmp_path, kw, needle):
    pl = flux_pipeline(tmp_path, **kw)
    av = pl.availability()
    assert av["flux"]["available"] is False and needle in av["flux"]["reason"]
    res = run(pl, "flux2_klein")
    assert res.engine == "sd15" and FakeFlux.calls == 0 and FakeSD.calls == 2
    note = next(n for n in res.notices if "Высокое качество" in n)
    assert needle in note and "«Быстро» (SD 1.5)" in note


def test_no_gpu_flux_reason(tmp_path):
    from clipfactory.live.gpu import GpuInfo, make_profile
    pl = flux_pipeline(tmp_path, gpu=make_profile(GpuInfo()))
    assert "NVIDIA" in pl.availability()["flux"]["reason"]


def test_flux_oom_midway_finishes_with_sd(tmp_path):
    FakeFlux.fail_after = 1
    pl = flux_pipeline(tmp_path)
    res = run(pl, "flux2_klein")
    assert FakeFlux.calls == 1 and FakeSD.calls == 1 and res.engine == "sd15"
    assert all(v.still is not None for v in res.backdrop.scenes)
    assert any("не поместился" in n and "«Быстро» (SD 1.5)" in n for n in res.notices)


def test_flux_fails_without_sd_pack_is_unavailable(tmp_path):
    FakeFlux.fail_after = 0
    pl = flux_pipeline(tmp_path, packs={"images": False, "flux": True})
    with pytest.raises(LiveUnavailable, match="SD 1.5"):
        run(pl, "flux2_klein")


def test_flux_unavailable_and_no_sd_pack(tmp_path):
    pl = flux_pipeline(tmp_path, packs={"images": False, "flux": False})
    with pytest.raises(LiveUnavailable):
        run(pl, "flux2_klein")


# ---------- картинка персонажа ----------
def test_reference_png_from_character_endpoint_is_passed(tmp_path):
    app, c, _ = app_with(tmp_path, prof())
    from clipfactory.character.model import Character
    saved = c.post("/api/characters", json=Character(name="Ника").model_dump(mode="json")).json()
    endpoint_png = c.get(f"/api/characters/{saved['id']}/reference.png").content
    ch = app.state.characters.get(saved["id"])
    from clipfactory.character.animate import CharacterUse
    pl = flux_pipeline(tmp_path)
    run(pl, "flux2_klein", character=(ch, CharacterUse(character_id=saved["id"])))
    ref = FakeFlux.refs[-1]
    assert ref is not None and Path(ref).is_file()
    got = np.asarray(Image.open(ref).convert("RGB"))
    want = np.asarray(Image.open(io.BytesIO(endpoint_png)).convert("RGB"))
    assert got.shape == want.shape and np.array_equal(got, want)


def test_no_character_no_reference(tmp_path):
    pl = flux_pipeline(tmp_path)
    run(pl, "flux2_klein", character=None)
    assert FakeFlux.refs == [None]


# ---------- набор весов ----------
def test_flux_pack_registered_pinned_and_sized():
    p = catalog.pack("flux")
    assert p is not None and p.name == "Кадры — высокое качество"
    assert 4.7e9 < p.size < 4.95e9
    m = p.models[0]
    assert m.id == LF.MODEL_ID and m.license == "Apache-2.0" and m.web_ok == "check"
    assert "hlhc/FLUX.2-klein-4B-bnb-4bit" in m.note
    names = {f.name for f in m.files}
    assert {"model_index.json", "transformer/diffusion_pytorch_model.safetensors",
            "text_encoder/model.safetensors", "vae/diffusion_pytorch_model.safetensors",
            "tokenizer/tokenizer.json", "tokenizer/chat_template.jinja"} <= names
    for f in m.files:
        assert f"/resolve/{catalog.FLUX_KLEIN_NF4_REV}/" in f.url and f.size
        if f.size > 50_000_000:
            assert f.resumable and len(f.sha256) == 64


def test_flux_pack_download_uses_resume_and_status(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog.shutil, "disk_usage", lambda p: SimpleNamespace(free=100e9, total=200e9, used=0))
    started = {}

    class DL:
        def start(self, key, files, root):
            started.update(key=key, files=files, root=root)
            return SimpleNamespace(public=lambda: {"status": "downloading", "progress": 0.0})

        def state(self, key):
            return SimpleNamespace(public=lambda: {"status": "idle", "progress": 0.0, "key": key})

    lm = LiveModels(tmp_path, downloader=DL())
    st = {p["id"]: p for p in lm.status()}
    assert st["flux"]["installed"] is False and st["flux"]["size_bytes"] == catalog.pack("flux").size
    assert lm.start_download("flux")["status"] == "downloading"
    assert started["key"] == "live:flux"
    big = [f for f in started["files"] if f.size > 50_000_000]
    assert len(big) == 3 and all(f.resumable and f.name.startswith("flux2-klein-4b-nf4/") for f in big)
    assert lm.path(LF.MODEL_ID) == tmp_path / "live" / "models" / "flux2-klein-4b-nf4"


def test_api_status_engines_and_project_engine(tmp_path):
    app, c, _ = app_with(tmp_path, prof())
    st = c.get("/api/live/status").json()
    eng = {e["id"]: e for e in st["engines"]}
    assert eng["sd15"]["name"] == "Быстро — SD 1.5" and eng["flux2_klein"]["name"] == "Высокое качество — FLUX.2 klein"
    assert eng["flux2_klein"]["size_bytes"] > 4.7e9 and "Оценка" in eng["flux2_klein"]["speed"]
    assert eng["flux2_klein"]["available"] is False and eng["flux2_klein"]["reason"]
    assert "flux" in st["packs"] and any(p["id"] == "flux" for p in st["packs_detail"])
    p = c.post("/api/projects", json={"script": GOOD}).json()
    r = c.put(f"/api/projects/{p['id']}", json={"live": {"mode": "live", "engine": "flux2_klein"}})
    assert r.status_code == 200 and r.json()["live"]["engine"] == "flux2_klein"
    assert c.put(f"/api/projects/{p['id']}", json={"live": {"engine": "sdxl"}}).status_code == 422
    mods = {m["id"]: m for m in c.get("/api/modules").json()["modules"]}
    assert "live-hq" in mods and not mods["live-hq"]["installed"]
    assert "bitsandbytes" in mods["live-hq"]["install"]["command"]


# ---------- команды «Модулей» ----------
def _spec():
    return M.ModuleSpec(id="t", name="T", purpose="t", imports=["x"],
                        pip_steps=[(["torch==2.6.0"], ["--index-url", "https://i/cu124"]),
                                   (["diffusers>=0.37,<0.44", "peft"], ["--extra-index-url", "https://i/cu124"])])


def test_windows_commands_one_per_line(tmp_path, monkeypatch):
    monkeypatch.setattr(M.sys, "frozen", True, raising=False)
    monkeypatch.setattr(M.sys, "platform", "win32")
    ins = M.install_instructions(_spec(), tmp_path)
    assert " && " not in ins["command"] and ins["command"].count("\n") == 1
    assert ins["command"].split("\n") == ins["commands"] and len(ins["commands"]) == 2
    for line in ins["commands"]:
        assert line.startswith(f"py -{M._py_tag()} -m pip install --target \"")
        assert "&" not in line and ";" not in line
    assert '"torch==2.6.0"' in ins["commands"][0] and '"diffusers>=0.37,<0.44"' in ins["commands"][1]
    assert any("PowerShell" in s and "каждая на своей" in s for s in ins["steps"])


def test_single_command_and_dev_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(M.sys, "frozen", False, raising=False)
    one = M.install_instructions(M.ModuleSpec(id="o", name="O", purpose="o", imports=["x"], pip=["torch"]), tmp_path)
    assert "\n" not in one["command"] and one["commands"] == [one["command"]]
    two = M.install_instructions(_spec(), tmp_path)
    assert len(two["commands"]) == 2 and " && " not in two["command"] and "по очереди" in two["steps"][0]


def test_live_module_pins():
    from clipfactory.live import api as A
    pkgs = A.LIVE_STEPS[1][0]
    assert "diffusers>=0.37,<0.44" in pkgs and "bitsandbytes>=0.45" in pkgs and "torch==2.6.0" in pkgs
    assert A.LIVE_STEPS[0][0] == ["torch==2.6.0"] and A.CUDA_INDEX in A.LIVE_STEPS[1][1]


# ---------- LocalFlux на заглушках torch/diffusers ----------
class FT:
    def __init__(self, a):
        self.a = np.asarray(a, dtype=float)

    def to(self, *a, **k):
        return self

    def any(self):
        return self

    def item(self):
        return bool(self.a.any())


class Lin4:
    """Похож на bitsandbytes Linear4bit: compute_dtype и weight.quant_state.dtype."""

    def __init__(self):
        self.compute_dtype = "bf16"
        self.weight = SimpleNamespace(quant_state=SimpleNamespace(dtype="bf16"))


Lin4.__name__ = "Linear4bit"


def flux_libs(behaviour: list, bf16=False):
    """behaviour — что вернёт очередной вызов трансформера: 'ok' | 'nan' | 'oom' | 'black'."""
    log = SimpleNamespace(loads=[], encodes=[], calls=[], layers=[])

    class Pipe:
        def __init__(self, kind, dtype):
            self.kind, self.dtype = kind, dtype
            self.offload = None
            lin = Lin4()
            log.layers.append(lin)
            mod = SimpleNamespace(modules=lambda: [object(), lin], is_loaded_in_4bit=True)
            self.text_encoder = mod if kind == "te" else None
            self.transformer = mod if kind == "tr" else None
            self.vae = SimpleNamespace(enable_tiling=lambda: setattr(self, "tiled", True),
                                       enable_slicing=lambda: setattr(self, "sliced", True))

        def set_progress_bar_config(self, **k):
            pass

        def enable_model_cpu_offload(self):
            self.offload = "model"

        def encode_prompt(self, prompt, device=None, max_sequence_length=512):
            log.encodes.append((prompt, self.dtype, max_sequence_length))
            return FT(np.zeros((1, 4, 8))), None

        def __call__(self, **kw):
            log.calls.append(kw)
            kw["callback_on_step_end"](self, 0, 0, {"latents": FT(np.zeros(2))})
            b = behaviour.pop(0) if behaviour else "ok"
            if b == "oom":
                raise RuntimeError("CUDA out of memory. Tried to allocate 1.2 GiB")
            if b == "nan":
                kw["callback_on_step_end"](self, 1, 0, {"latents": FT([np.nan])})
            color = (0, 0, 0) if b == "black" else (120, 130, 140)
            return SimpleNamespace(images=[Image.new("RGB", (kw["width"], kw["height"]), color)])

    def from_pretrained(path, transformer="x", text_encoder="x", torch_dtype=None, **k):
        kind = "te" if transformer is None else "tr"
        p = Pipe(kind, torch_dtype)
        log.loads.append(p)
        return p

    torch = SimpleNamespace(
        float16="fp16", float32="fp32", bfloat16="bf16",
        cuda=SimpleNamespace(is_available=lambda: True, empty_cache=lambda: None, ipc_collect=lambda: None,
                             is_bf16_supported=lambda including_emulation=True: bf16),
        isnan=lambda t: FT(np.isnan(t.a)),
        Generator=lambda d: SimpleNamespace(manual_seed=lambda s: ("gen", s)),
        no_grad=contextlib.nullcontext,
    )
    diffusers = SimpleNamespace(Flux2KleinPipeline=SimpleNamespace(from_pretrained=from_pretrained))
    return SimpleNamespace(torch=torch, diffusers=diffusers, transformers=None), log


def fx(tmp, libs, profile="4gb", gpu="NVIDIA GeForce GTX 1650", q=None, cancel=None):
    return LF.LocalFlux(LiveModels(tmp), profile, gpu, q or Quirks(tmp), libs=libs, cancel=cancel)


def test_local_flux_fp16_on_gtx16_with_reference(tmp_path):
    libs, log = flux_libs([])
    f = fx(tmp_path, libs)
    ref = f.character_embeds(Image.new("RGB", (900, 900), (1, 2, 3)), tmp_path / "refs" / "c.png")
    jobs = [StillJob(0, "a fox", "", 7, tmp_path / "a.png"), StillJob(1, "a city", "", 7, tmp_path / "b.png")]
    done = []
    f.generate(jobs, ref, on_done=lambda j: done.append(j.idx))
    assert done == [0, 1] and Image.open(tmp_path / "a.png").size == (576, 1024)
    assert f.mode_used == "fp16/432x768"
    te, tr = log.loads
    assert te.kind == "te" and tr.kind == "tr" and tr.offload == "model" and tr.tiled and tr.sliced
    assert [e[0] for e in log.encodes] == ["a fox", "a city"] and all(e[2] == LF.MAX_SEQ for e in log.encodes)
    assert all(lin.compute_dtype == "fp16" and lin.weight.quant_state.dtype == "fp16" for lin in log.layers)
    c0 = log.calls[0]
    assert c0["num_inference_steps"] == 4 and c0["guidance_scale"] == 1.0
    assert (c0["width"], c0["height"]) == (432, 768) and c0["width"] % 16 == 0 and c0["height"] % 16 == 0
    assert isinstance(c0["image"], list) and len(c0["image"]) == 1 and max(c0["image"][0].size) == 384
    assert "prompt_embeds" in c0 and "prompt" not in c0


def test_local_flux_bf16_when_supported_and_no_ref(tmp_path):
    libs, log = flux_libs([], bf16=True)
    f = fx(tmp_path, libs, profile="6gb+", gpu="RTX 3060")
    f.generate([StillJob(0, "x", "", 1, tmp_path / "a.png")], None)
    assert f.mode_used == "bf16/576x1024" and "image" not in log.calls[0]


def test_local_flux_nan_switches_to_fp32_and_remembers(tmp_path):
    q = Quirks(tmp_path)
    libs, log = flux_libs(["nan", "ok"])
    f = fx(tmp_path, libs, q=q)
    f.generate([StillJob(0, "x", "", 1, tmp_path / "a.png")], None)
    assert f.mode_used.startswith("fp32/") and q.get("NVIDIA GeForce GTX 1650", "flux_fp32") is True
    assert [p.dtype for p in log.loads if p.kind == "te"] == ["fp16", "fp32"]  # векторы пересчитаны в fp32
    libs2, log2 = flux_libs([])
    fx(tmp_path, libs2, q=q).generate([StillJob(0, "x", "", 1, tmp_path / "b.png")], None)
    assert [p.dtype for p in log2.loads] == ["fp32", "fp32"]


def test_local_flux_black_frame_counts_as_bad_fp16(tmp_path):
    libs, _ = flux_libs(["black", "ok"])
    f = fx(tmp_path, libs)
    f.generate([StillJob(0, "x", "", 1, tmp_path / "a.png")], None)
    assert f.mode_used.startswith("fp32/")


def test_local_flux_oom_uses_smaller_frame_then_gives_up(tmp_path):
    libs, log = flux_libs(["oom", "ok"])
    f = fx(tmp_path, libs)
    f.generate([StillJob(0, "x", "", 1, tmp_path / "a.png")], None)
    assert f.mode_used == "fp16/368x656" and Image.open(tmp_path / "a.png").size == (576, 1024)
    assert len([p for p in log.loads if p.kind == "te"]) == 1  # векторы описаний не пересчитывались
    libs3, _ = flux_libs(["oom", "oom", "oom"])
    with pytest.raises(LiveUnavailable, match="видеопамять"):
        fx(tmp_path, libs3).generate([StillJob(0, "x", "", 1, tmp_path / "c.png")], None)


def test_local_flux_text_encoder_oom_is_unavailable(tmp_path):
    libs, log = flux_libs([])

    def boom(*a, **k):
        raise RuntimeError("CUDA out of memory")

    orig = libs.diffusers.Flux2KleinPipeline.from_pretrained

    def fp(path, transformer="x", **k):
        if transformer is None:
            p = orig(path, transformer=None, **k)
            p.encode_prompt = boom
            return p
        return orig(path, transformer=transformer, **k)

    libs.diffusers.Flux2KleinPipeline.from_pretrained = fp
    with pytest.raises(LiveUnavailable, match="кодировщик"):
        fx(tmp_path, libs).generate([StillJob(0, "x", "", 1, tmp_path / "a.png")], None)


def test_local_flux_cancel_and_cache_skip(tmp_path):
    libs, log = flux_libs([])
    with pytest.raises(Cancelled):
        fx(tmp_path, libs, cancel=lambda: True).generate([StillJob(0, "x", "", 1, tmp_path / "a.png")], None)
    (tmp_path / "done.png").write_bytes(b"x")
    libs2, log2 = flux_libs([])
    fx(tmp_path, libs2).generate([StillJob(0, "x", "", 1, tmp_path / "done.png")], None)
    assert log2.loads == []


def test_local_flux_needs_new_diffusers(tmp_path):
    libs, _ = flux_libs([])
    libs.diffusers = SimpleNamespace()
    with pytest.raises(LiveUnavailable, match="0.37"):
        fx(tmp_path, libs).generate([StillJob(0, "x", "", 1, tmp_path / "a.png")], None)


def test_deps_problem_names_what_to_update(monkeypatch):
    vers = {"diffusers": "0.35.2", "transformers": "4.57.1"}
    monkeypatch.setattr(LF, "_ver", lambda n: tuple(int(x) for x in vers[n].split(".")[:2]) if n in vers else None)
    monkeypatch.setattr(LF.importlib.util, "find_spec", lambda n: None)
    msg = LF.deps_problem()
    assert "diffusers 0.37+" in msg and "transformers 5+" in msg and "bitsandbytes" in msg and "Модули" in msg
    vers.update(diffusers="0.43.0", transformers="5.26.0")
    monkeypatch.setattr(LF.importlib.util, "find_spec", lambda n: object())
    assert LF.deps_problem() == ""


def test_fit_ref_multiple_of_16():
    r = LF._fit_ref(Image.new("RGB", (900, 700)), 384)
    assert max(r.size) == 384 and r.size[0] % 16 == 0 and r.size[1] % 16 == 0


def test_total_ram_is_number():
    assert isinstance(LF.total_ram_mb(), int)


# ---------- загрузка набора: отмена и оценка времени ----------
def test_download_cancel_keeps_part_and_resumes(tmp_path):
    import hashlib

    import httpx

    from clipfactory.assets import AssetFile, Downloader
    big = bytes(range(256)) * 4000
    url = "https://hf.test/r/resolve/" + "a" * 40 + "/w.bin"
    files = [AssetFile(url, "m/w.bin", len(big), sha256=hashlib.sha256(big).hexdigest(), resumable=True)]
    holder = {}

    def handler(req):
        if holder.get("cancel"):
            holder["dl"].cancel("k")
        return httpx.Response(200, content=big)

    dl = Downloader(client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    holder.update(dl=dl, cancel=True)
    st = dl.run("k", files, tmp_path)
    assert st.status == "cancelled" and st.error is None
    assert not (tmp_path / "m" / "w.bin").exists()
    holder["cancel"] = False
    st = dl.run("k", files, tmp_path)
    assert st.status == "done" and (tmp_path / "m" / "w.bin").read_bytes() == big
    assert dl.cancel("nothing").status == "idle"


def test_download_eta_from_speed(monkeypatch):
    from clipfactory import assets as A
    dl = A.Downloader()
    now = [1000.0]
    monkeypatch.setattr(A.time, "time", lambda: now[0])
    dl._states["k"] = A.DownloadState(status="downloading", total_bytes=10_000_000)
    dl._set("k", done_bytes=1_000_000)
    now[0] += 10
    dl._set("k", done_bytes=3_000_000)          # 2 МБ за 10 с → 200 КБ/с
    pub = dl.state("k").public()
    assert pub["speed_bps"] == 200_000 and pub["eta_s"] == 35


def test_api_cancel_endpoint(tmp_path):
    app, c, _ = app_with(tmp_path, prof())
    assert c.post("/api/live/models/flux/cancel").status_code == 200
    assert c.post("/api/live/models/nope/cancel").status_code == 404
