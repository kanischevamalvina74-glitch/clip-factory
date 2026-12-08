"""«Моушн»: план, шаблоны, поиск Node, модули движков, наложение слоя и запасной путь без модуля.

Настоящий рендер движком здесь не запускается (нужны Node.js и Chrome): движок подменяется
функцией, которая делает прозрачный слой ffmpeg-ом. Живой рендер HyperFrames/Remotion —
test_real_engine_render, включается переменной CF_MOTION_REAL_DATA (папка данных с модулями).
"""
import io
import json
import os
import subprocess
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from clipfactory.config import BrandSettings, Settings, SettingsStore
from clipfactory.edit import ProjectEdit
from clipfactory.main import create_app
from clipfactory.motion import presets
from clipfactory.motion.composite import alpha_format, overlay_cmd, video_size
from clipfactory.motion.engines import (HYPERFRAMES_VERSION, REMOTION_VERSION, NodeFinder, NodeInfo, cli_path,
                                        engine_status, ensure_browser_marker, find_node, install_commands,
                                        node_problem, parse_version, write_marker)
from clipfactory.motion.model import DEFAULT_DISCLAIMER, ProjectMotion
from clipfactory.motion.pipeline import Motion
from clipfactory.motion.plan import build_plan, group_words, sample_plan
from clipfactory.motion.render import (EngineJob, MotionCancelled, MotionError, hyperframes_argv, parse_progress,
                                       remotion_argv, render_layer, run_engine, sync_remotion_project)
from clipfactory.motion.templates import CATALOG, composition_html
from clipfactory.render import ffmpeg_exe, render_video
from clipfactory.script import Script
from conftest import GOOD, FakeLLM

NODE = NodeInfo(path="/usr/bin/node", version=(22, 20, 0), npm="/usr/bin/npm")


def script3() -> Script:
    return Script.model_validate({"title": "Т", "scenes": [
        {"text": "Хватит терять деньги", "voiceover": "Хватит терять деньги на подписках", "duration_s": 3},
        {"text": "Три шага", "voiceover": "Вот три простых шага которые помогут", "duration_s": 4},
        {"template": "cta", "text": "Подпишись", "subtext": "Новое каждый день", "voiceover": "Подпишись",
         "duration_s": 3},
    ]})


def motion_edit(**kw) -> ProjectEdit:
    return ProjectEdit.model_validate({"motion": {"enabled": True, **kw}})


# ---------- модель и план ----------
def test_project_motion_defaults_and_cleanup():
    m = ProjectMotion()
    assert m.enabled is False and m.captions == "kinetic" and m.disclaimer == DEFAULT_DISCLAIMER
    m2 = ProjectMotion(hook_text="  много   пробелов  ", cta_text="", disclaimer="  ")
    assert m2.hook_text == "много пробелов" and m2.cta_text is None and m2.disclaimer == ""
    # старые проекты без поля motion читаются
    assert ProjectEdit.model_validate({}).motion.enabled is False


def test_plan_full_tiktok():
    sc = script3()
    plan = build_plan(sc, motion_edit(), BrandSettings(accent="#FF0055"), [3, 4, 3],
                      spans=[(0, 0.15, 2.4), (1, 3.15, 3.5), (2, 7.15, 0.8)])
    assert plan["width"] == 1080 and plan["height"] == 1920 and plan["duration"] == 10
    assert plan["brand"]["accent"] == "#FF0055"
    assert plan["hook"]["text"] == "Хватит терять деньги" and plan["hook"]["end"] == 2.8
    assert 36 <= plan["hook"]["size"] <= 104
    ec = plan["endcard"]
    assert ec["cta"] == "Подпишись" and ec["sub"] == "Новое каждый день"
    assert ec["disclaimer"] == "Ася — цифровой персонаж" and ec["start"] == 7.0 and ec["end"] == 10
    caps = plan["captions"]
    assert caps["style"] == "kinetic" and caps["groups"]
    for g in caps["groups"]:
        assert 1 <= len(g["words"]) <= 3
        assert g["end"] <= ec["start"] + 1e-6           # на концовке титров нет
        assert all(w["text"] == w["text"].upper() for w in g["words"])
    # титры в безопасной зоне TikTok (снизу 480 px)
    assert caps["y"] + caps["size"] <= 1920 - 480
    assert [t["at"] for t in plan["transitions"]["items"]] == [3.0, 7.0]
    # длинное слово влезает: кегль × длина × ширина буквы ≤ доступной ширины
    for g in caps["groups"]:
        longest = max(len(w["text"]) for w in g["words"])
        assert g["size"] * longest * 0.74 <= 1080 - 60 - 150 - 80 + 1
    json.dumps(plan)  # план целиком сериализуется для движка


def test_plan_switches_and_texts():
    sc = script3()
    edit = motion_edit(captions="off", hook_title=False, end_card=False, transitions="off")
    plan = build_plan(sc, edit, BrandSettings(), [3, 4, 3])
    assert plan["captions"] is None and plan["hook"] is None and plan["endcard"] is None
    assert plan["transitions"] is None
    edit = motion_edit(captions="highlight", hook_text="Свой хук", cta_text="Жми", disclaimer="")
    plan = build_plan(sc, edit, BrandSettings(), [3, 4, 3])
    assert plan["captions"]["style"] == "highlight"
    assert plan["hook"]["text"] == "Свой хук" and plan["endcard"]["cta"] == "Жми"
    assert plan["endcard"]["disclaimer"] == ""


def test_plan_single_scene_and_short_last():
    one = Script.model_validate({"title": "x", "scenes": [{"text": "Одна сцена", "duration_s": 8}]})
    plan = build_plan(one, motion_edit(), BrandSettings(), [8])
    assert plan["endcard"]["start"] == 5.5 and plan["hook"]["end"] <= 5.5
    plan = build_plan(script3(), motion_edit(), BrandSettings(), [3, 4, 1.0])
    assert plan["endcard"]["start"] == 6.5


def test_sample_plan_is_three_seconds():
    p = sample_plan()
    assert p["duration"] == 3.0 and p["hook"] and p["endcard"] and p["captions"]["groups"]
    assert p["endcard"]["start"] == 1.5


def test_group_words_breaks():
    words = [
        {"scene": 0, "text": "раз", "start": 0.0, "end": 0.2},
        {"scene": 0, "text": "два", "start": 0.2, "end": 0.4},
        {"scene": 0, "text": "три", "start": 0.4, "end": 0.6},
        {"scene": 0, "text": "четыре", "start": 0.6, "end": 0.8},   # четвёртое слово — новая группа
        {"scene": 0, "text": "пауза", "start": 2.0, "end": 2.3, "key": True},  # пауза > 0,4 с
        {"scene": 1, "text": "сцена", "start": 2.35, "end": 2.6},  # новая сцена
    ]
    g = group_words(words, "title")
    assert [[w["text"] for w in x["words"]] for x in g] == [["Раз", "Два", "Три"], ["Четыре"], ["Пауза"], ["Сцена"]]
    assert g[0]["end"] == 0.6 and g[1]["end"] == pytest.approx(1.4)  # держится 0,6 с после слова
    assert g[2]["words"][0]["key"] is True and g[2]["end"] == 2.35


# ---------- шаблоны HyperFrames ----------
def test_composition_html_structure_and_escaping():
    sc = Script.model_validate({"title": "x", "scenes": [
        {"text": "<script>alert(1)</script>", "voiceover": "a & b", "duration_s": 3},
        {"text": "Конец", "duration_s": 3}]})
    plan = build_plan(sc, motion_edit(transitions="flash"), BrandSettings(), [3, 3])
    html = composition_html(plan)
    assert 'data-composition-id="root"' in html and 'data-width="1080"' in html and 'data-duration="6.000"' in html
    assert "<script>alert" not in html and "&lt;script&gt;alert" in html and ">&amp;<" in html
    assert "Ася — цифровой персонаж" in html
    assert html.count('class="clip tr flash"') == 1
    assert 'class="clip cap kinetic"' in html and 'class="clip hook"' in html and 'class="clip end"' in html
    assert "fonts/Montserrat-Variable.ttf" in html


def test_catalog_lists_builtin_templates():
    ids = {t["id"] for t in CATALOG}
    assert {"kinetic", "highlight", "hook", "endcard", "swipe", "flash"} <= ids


def test_no_unlicensed_presets_in_repo():
    """Наборы без лицензии (remotion-dev/skills, delphi-ai/animate-skill) не входят в репозиторий."""
    root = Path(__file__).resolve().parents[2]
    r = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip("нет git")
    hits = [f for f in r.stdout.splitlines() if "animate-skill/" in f or "remotion-skills/" in f
            or "remotion-dev/skills" in f]
    assert hits == []


# ---------- Node.js и движки ----------
def test_parse_version_and_node_problem():
    assert parse_version("v22.19.0\n") == (22, 19, 0) and parse_version("нет") is None
    assert "Нужен Node.js 22.19" in node_problem(None, "hyperframes")
    old = NodeInfo("/n", (20, 11, 0), "/npm")
    assert "Найден Node.js 20.11.0" in node_problem(old, "hyperframes")
    assert node_problem(old, "remotion") is None
    assert "npm" in node_problem(NodeInfo("/n", (22, 20, 0), None), "hyperframes")
    assert node_problem(NODE, "hyperframes") is None


def test_find_node_with_fakes(tmp_path, monkeypatch):
    monkeypatch.delenv("CLIPFACTORY_NODE", raising=False)
    assert find_node(which=lambda n: None) is None
    ok = subprocess.CompletedProcess([], 0, stdout="v22.21.1\n", stderr="")
    info = find_node(runner=lambda a: ok, which=lambda n: f"/opt/{n}")
    assert info.version == (22, 21, 1) and info.npm == "/opt/npm"
    bad = subprocess.CompletedProcess([], 1, stdout="", stderr="boom")
    assert find_node(runner=lambda a: bad, which=lambda n: "/x/node") is None
    calls = []
    f = NodeFinder(lambda: calls.append(1) or NODE)
    f.get()
    f.get()
    f.get(refresh=True)
    assert len(calls) == 2


def test_install_commands_pinned(tmp_path):
    hf = install_commands(tmp_path, "hyperframes", NODE)
    assert hf[0][0] == "/usr/bin/npm" and f"hyperframes@{HYPERFRAMES_VERSION}" in hf[0]
    assert str(tmp_path / "modules" / "node" / "hyperframes") in hf[0]
    assert hf[1][:2] == ["/usr/bin/node", str(cli_path(tmp_path, "hyperframes"))] and hf[1][2:] == ["browser", "ensure"]
    rm = install_commands(tmp_path, "remotion", NODE, skip_browser=True)
    assert len(rm) == 1 and f"@remotion/cli@{REMOTION_VERSION}" in rm[0] and f"remotion@{REMOTION_VERSION}" in rm[0]


def fake_install(data: Path, engine: str, browser: bool = True) -> None:
    cli = cli_path(data, engine)
    cli.parent.mkdir(parents=True, exist_ok=True)
    cli.write_text("// fake")
    if browser:
        chrome = data / "chrome-bin"
        chrome.write_text("x")
        write_marker(data, engine, {"path": str(chrome)} if engine == "hyperframes" else {"ok": True})


def test_engine_status_reasons(tmp_path, monkeypatch):
    monkeypatch.delenv("HYPERFRAMES_BROWSER_PATH", raising=False)
    monkeypatch.delenv("CLIPFACTORY_BROWSER", raising=False)
    st = engine_status(tmp_path, "hyperframes", None)
    assert not st["ready"] and "Node.js" in st["reason"]
    st = engine_status(tmp_path, "hyperframes", NODE)
    assert not st["ready"] and "не установлен" in st["reason"]
    fake_install(tmp_path, "hyperframes", browser=False)
    st = engine_status(tmp_path, "hyperframes", NODE)
    assert not st["ready"] and "браузера" in st["reason"]
    own = tmp_path / "my-chrome"
    own.write_text("x")
    st = engine_status(tmp_path, "hyperframes", NODE, str(own))
    assert st["ready"] and st["browser_path"] == str(own)
    write_marker(tmp_path, "hyperframes", {"path": str(own)})
    assert engine_status(tmp_path, "hyperframes", NODE)["ready"]
    assert "3 человек" in engine_status(tmp_path, "remotion", NODE)["license"]


def test_browser_marker_from_cli(tmp_path):
    chrome = tmp_path / "headless_shell"
    chrome.write_text("x")
    out = subprocess.CompletedProcess([], 0, stdout=f"Chrome:\n{chrome}\n", stderr="")
    assert ensure_browser_marker(tmp_path, "hyperframes", NODE, runner=lambda a: out) == {"path": str(chrome)}
    fail = subprocess.CompletedProcess([], 1, stdout="", stderr="no")
    (tmp_path / "modules" / "node" / "hyperframes" / "browser.json").unlink()
    assert ensure_browser_marker(tmp_path, "hyperframes", NODE, runner=lambda a: fail) == {}
    assert ensure_browser_marker(tmp_path, "remotion", NODE) == {"ok": True}


# ---------- экран «Модули» ----------
def make_app(tmp_path, node=None, render=None):
    motion = Motion(tmp_path, finder=NodeFinder(lambda: node), render=render or fake_layer)
    llm = FakeLLM([GOOD])
    app = create_app(tmp_path, llm_factory=lambda: llm, start_worker=False, render_scale=0.25, motion=motion)
    return app, TestClient(app), motion


def test_modules_screen_without_node(tmp_path):
    _, c, _ = make_app(tmp_path, node=None)
    mods = {m["id"]: m for m in c.get("/api/modules").json()["modules"]}
    hf = mods["motion-hyperframes"]
    assert hf["installed"] is False and hf["install"]["auto_install"] is False
    assert "Node.js" in hf["install"]["blocked"] and "nodejs.org" in " ".join(hf["install"]["steps"])
    assert f"hyperframes@{HYPERFRAMES_VERSION}" in hf["install"]["command"]
    assert "Remotion" in mods["motion-remotion"]["name"]
    assert any("3 человек" in n for n in mods["motion-remotion"]["notes"])
    r = c.post("/api/modules/motion-hyperframes/install")
    assert r.status_code == 409 and "Node.js" in r.json()["detail"]
    # ядро без Node работает: статус «Моушн» объясняет причину
    st = c.get("/api/motion").json()
    assert st["ready"] is False and "Node.js" in st["reason"] and st["licenses"]["hyperframes"]["license"] == "Apache-2.0"


class FakeProc:
    def __init__(self, lines, code=0):
        self.stdout = iter(lines)
        self._code = code

    def wait(self):
        return self._code

    def poll(self):
        return self._code

    def kill(self):
        pass


def test_install_button_runs_npm(tmp_path, monkeypatch):
    _, c, motion = make_app(tmp_path, node=NODE)
    mods = {m["id"]: m for m in c.get("/api/modules").json()["modules"]}
    assert mods["motion-hyperframes"]["install"]["auto_install"] is True
    ran = []
    chrome = tmp_path / "chrome"
    chrome.write_text("x")

    def popen(cmd, **kw):
        ran.append(cmd)
        if cmd[0] == "/usr/bin/npm":
            fake_install(tmp_path, "hyperframes", browser=False)
            return FakeProc(["added 79 packages in 15s"])
        return FakeProc(["Chrome ready"])

    def run(argv):  # «browser path» после установки
        return subprocess.CompletedProcess(argv, 0, stdout=str(chrome) + "\n", stderr="")

    monkeypatch.setattr("clipfactory.motion.engines._run", run)
    from clipfactory.modules import Installer, PythonFinder, registered
    spec = next(s for s in registered() if s.id == "motion-hyperframes")
    installer = Installer(tmp_path, PythonFinder(lambda: None), popen=popen)
    st = installer.start(spec, wait=True)
    assert st["status"] == "done", st
    assert st["needs_restart"] is False and st["steps"] == 2
    assert ran[0][0] == "/usr/bin/npm" and ran[1][-2:] == ["browser", "ensure"]
    assert c.get("/api/modules/motion-hyperframes").json()["installed"] is True
    assert c.get("/api/motion").json()["ready"] is True


def test_install_error_message(tmp_path):
    _, _, _ = make_app(tmp_path, node=NODE)
    from clipfactory.modules import Installer, PythonFinder, registered
    spec = next(s for s in registered() if s.id == "motion-remotion")
    inst = Installer(tmp_path, PythonFinder(lambda: None),
                     popen=lambda cmd, **kw: FakeProc(["npm ERR! network error"], code=1))
    st = inst.start(spec, wait=True)
    assert st["status"] == "error" and "Команда установки" in st["error"] and "network" in st["error"]


def test_settings_engine_switch(tmp_path):
    _, c, _ = make_app(tmp_path, node=NODE)
    assert c.get("/api/settings").json()["motion"]["engine"] == "hyperframes"
    r = c.put("/api/settings", json={"motion": {"engine": "remotion", "quality": "draft"}})
    assert r.status_code == 200 and r.json()["motion"]["engine"] == "remotion"
    assert c.get("/api/motion").json()["engine"] == "remotion"
    assert c.put("/api/settings", json={"motion": {"engine": "flash"}}).status_code in (400, 422)


# ---------- рендер ----------
def _alpha_clip(out: Path, seconds: float, fmt: str) -> Path:
    if fmt == "webm":
        enc = ["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-deadline", "realtime", "-cpu-used", "8"]
    else:
        enc = ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le"]
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi",
           "-i", f"color=c=red@0.5:s=270x480:r=30:d={seconds:.2f},format=rgba", *enc, str(out)]
    subprocess.run(cmd, check=True, capture_output=True)
    return out


PLANS: list = []


def fake_layer(plan, job, workdir, fmt, progress=None, cancel=lambda: False):
    PLANS.append(plan)
    if progress:
        progress(0.5)
    return _alpha_clip(Path(workdir) / f"motion.{fmt}", min(plan["duration"], 2.0), fmt)


def _ready(tmp_path):
    fake_install(tmp_path, "hyperframes")


def _project(c, motion=True, fmt="talking", **mkw):
    p = c.post("/api/projects", json={"script": GOOD}).json()
    edit = {"format": fmt, "motion": {"enabled": motion, **mkw}}
    assert c.put(f"/api/projects/{p['id']}/edit", json=edit).status_code == 200
    return p["id"]


def _center_rgb(path: Path, t: float = 0.5) -> tuple:
    r = subprocess.run([ffmpeg_exe(), "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                        "-vf", "crop=4:4:iw/2:ih/2,scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    return tuple(r.stdout[:3])


def test_render_job_with_motion_layer(tmp_path):
    PLANS.clear()
    _ready(tmp_path)
    app, c, _ = make_app(tmp_path, node=NODE)
    pid = _project(c)
    c.post(f"/api/projects/{pid}/render")
    app.state.run_pending()
    p = c.get(f"/api/projects/{pid}").json()
    assert p["status"] == "done", p
    assert PLANS and PLANS[-1]["captions"]["groups"] and PLANS[-1]["duration"] == pytest.approx(4.0, abs=0.01)
    video = tmp_path / "renders" / f"{pid}.mp4"
    assert video_size(video) == (270, 480)
    r, g, b = _center_rgb(video)
    assert r > g + 40 and r > b + 40  # полупрозрачный красный слой наложен
    job = c.get("/api/jobs").json()[0]
    assert not job.get("notice")
    # обычные субтитры формата отключены только на время рендера, в проекте — как были
    assert c.get(f"/api/projects/{pid}").json()["edit"]["captions"]["enabled"] is True


def test_render_without_module_keeps_core_working(tmp_path):
    PLANS.clear()
    app, c, _ = make_app(tmp_path, node=None)
    pid = _project(c)
    c.post(f"/api/projects/{pid}/render")
    app.state.run_pending()
    p = c.get(f"/api/projects/{pid}").json()
    assert p["status"] == "done" and not PLANS
    job = c.get("/api/jobs").json()[0]
    assert "«Моушн»" in job["notice"] and "Node.js" in job["notice"]


def test_render_motion_off_and_preview_skip(tmp_path):
    PLANS.clear()
    _ready(tmp_path)
    app, c, _ = make_app(tmp_path, node=NODE)
    pid = _project(c, motion=False)
    c.post(f"/api/projects/{pid}/render")
    app.state.run_pending()
    assert c.get(f"/api/projects/{pid}").json()["status"] == "done" and not PLANS
    pid2 = _project(c)
    c.post(f"/api/projects/{pid2}/render?kind=preview")
    app.state.run_pending()
    assert c.get(f"/api/projects/{pid2}").json()["preview_job"]["status"] == "done" and not PLANS
    c.put("/api/settings", json={"motion": {"engine": "off"}})
    c.post(f"/api/projects/{pid2}/render")
    app.state.run_pending()
    assert not PLANS and "выключен" in c.get("/api/jobs").json()[0]["notice"]


def test_render_motion_failure_falls_back(tmp_path):
    _ready(tmp_path)

    def broken(*a, **kw):
        raise MotionError("Chrome упал")
    app, c, _ = make_app(tmp_path, node=NODE, render=broken)
    pid = _project(c)
    c.post(f"/api/projects/{pid}/render")
    app.state.run_pending()
    p = c.get(f"/api/projects/{pid}").json()
    assert p["status"] == "done" and p["has_video"]
    job = c.get("/api/jobs").json()[0]
    assert "Chrome упал" in job["notice"] and "без него" in job["notice"]


def test_render_video_reports_layout(tmp_path):
    from clipfactory.motion.layout import capture
    got = {}
    render_video(script3(), BrandSettings(), tmp_path / "a.mp4", scale=0.2, fps=10)  # без capture — тихо
    with capture(lambda d, s, t: got.update(d=d, s=s, t=t)):
        render_video(script3(), BrandSettings(), tmp_path / "o.mp4", scale=0.2, fps=10)
    assert got["d"] == [3, 4, 3] and got["s"] == [] and got["t"] == {}


def test_overlay_cmd_shape(tmp_path):
    cmd = overlay_cmd("ffmpeg", tmp_path / "a.mp4", tmp_path / "m.webm", tmp_path / "o.mp4", (540, 960), "webm")
    i = cmd.index("-c:v")
    assert cmd[i + 1] == "libvpx-vp9" and cmd[i + 3].endswith("m.webm")  # декодер альфы — до входа слоя
    assert "scale=540:960" in cmd[cmd.index("-filter_complex") + 1] and "0:a?" in cmd
    assert "libvpx-vp9" not in overlay_cmd("ffmpeg", Path("a"), Path("m.mov"), Path("o"), (2, 2), "mov")
    assert alpha_format() in ("webm", "mov")


def test_engine_argv(tmp_path):
    job = EngineJob("hyperframes", NODE, tmp_path, browser=None, quality="draft")
    a = hyperframes_argv(job, tmp_path / "p", tmp_path / "o.webm", "webm", 30)
    assert a[:3] == ["/usr/bin/node", str(cli_path(tmp_path, "hyperframes")), "render"]
    assert a[a.index("--format") + 1] == "webm" and a[a.index("--quality") + 1] == "draft"
    job = EngineJob("remotion", NODE, tmp_path, browser="/c/chrome")
    a = remotion_argv(job, tmp_path / "props.json", tmp_path / "o.mov", "mov")
    assert "Motion" in a and a[a.index("--codec") + 1] == "prores" and "--browser-executable" in a
    assert a[a.index("--pixel-format") + 1] == "yuva444p10le"


def test_remotion_project_synced(tmp_path):
    d = sync_remotion_project(tmp_path)
    assert (d / "src" / "index.ts").is_file() and (d / "src" / "Motion.tsx").is_file()
    assert (d / "public" / "Montserrat-Variable.ttf").is_file()
    assert "Ася" not in (d / "src" / "Motion.tsx").read_text("utf-8")  # текст приходит из плана


def test_parse_progress():
    assert parse_progress("hyperframes", '@hf-progress {"code":"encode","pct":84}') == pytest.approx(0.84)
    assert parse_progress("hyperframes", "Encoding frame 40/90") is None
    assert parse_progress("remotion", "Rendered 45/90") == pytest.approx(0.5)
    assert parse_progress("remotion", "Bundling 50%") is None


def test_run_engine_progress_error_cancel(tmp_path):
    job = EngineJob("hyperframes", NODE, tmp_path)
    seen = []
    lines = ['@hf-progress {"pct":50}', '@hf-progress {"pct":100}']
    run_engine(["x"], job, None, seen.append, lambda: False, popen=lambda *a, **k: FakeProc(lines))
    assert seen == [0.5, 1.0]
    with pytest.raises(MotionError, match="✗ Chrome"):
        run_engine(["x"], job, None, None, lambda: False, popen=lambda *a, **k: FakeProc(["✗ Chrome missing"], 1))
    with pytest.raises(MotionCancelled):
        run_engine(["x"], job, None, None, lambda: True, popen=lambda *a, **k: FakeProc([], 0))


def test_render_layer_requires_output(tmp_path):
    job = EngineJob("hyperframes", NODE, tmp_path)
    with pytest.raises(MotionError, match="не создал"):
        render_layer(sample_plan(), job, tmp_path, "webm", popen=lambda *a, **k: FakeProc(["ok"]))
    assert (tmp_path / "hf" / "index.html").is_file() and (tmp_path / "hf" / "fonts").is_dir()


def test_motion_test_endpoint(tmp_path):
    _ready(tmp_path)
    app, c, motion = make_app(tmp_path, node=NODE)
    r = c.post("/api/motion/test")
    assert r.status_code == 200
    for _ in range(200):
        st = c.get("/api/motion/test").json()
        if st["status"] != "running":
            break
        time.sleep(0.05)
    assert st["status"] == "done", st
    v = c.get("/api/motion/test/video")
    assert v.status_code == 200 and v.content[4:8] == b"ftyp"


def test_motion_test_needs_engine(tmp_path):
    _, c, _ = make_app(tmp_path, node=None)
    r = c.post("/api/motion/test")
    assert r.status_code == 409 and "Node.js" in r.json()["detail"]
    assert c.get("/api/motion/test/video").status_code == 404


# ---------- «Пресеты моушна» без лицензии: только к пользователю, по согласию ----------
def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


class Resp:
    def __init__(self, code, content=b""):
        self.status_code, self.content = code, content


def test_presets_fetch_consent_and_store(tmp_path):
    with pytest.raises(PermissionError):
        presets.fetch(tmp_path, "remotion-dev", consent=False, get=lambda u: Resp(200, b""))
    urls = []

    def get(u):
        urls.append(u)
        return Resp(404) if u.endswith("main") else Resp(200, _zip({"repo-master/README.md": "# x"}))
    st = presets.fetch(tmp_path, "remotion-dev", consent=True, get=get)
    assert st["downloaded"] and st["license"] is None and "личного" in st["notice"]
    d = presets.presets_dir(tmp_path) / "remotion-dev"
    assert (d / "README.md").read_text() == "# x" and urls[-1].endswith("master")
    assert json.loads((d / ".clipfactory.json").read_text())["personal_use_only"] is True
    presets.remove(tmp_path, "remotion-dev")
    assert not d.exists()
    with pytest.raises(RuntimeError, match="Подозрительный"):
        presets.fetch(tmp_path, "delphi-animate", True, get=lambda u: Resp(200, _zip({"r/../../evil.txt": "x"})))
    assert not (tmp_path / "evil.txt").exists()
    with pytest.raises(KeyError):
        presets.fetch(tmp_path, "nope", True)


def test_presets_api(tmp_path, monkeypatch):
    _, c, _ = make_app(tmp_path, node=None)
    body = c.get("/api/motion/presets").json()
    assert {i["id"] for i in body["items"]} == {"remotion-dev", "delphi-animate"}
    assert c.post("/api/motion/presets/delphi-animate", json={}).status_code == 400
    assert c.post("/api/motion/presets/nope", json={"consent": True}).status_code == 404
    monkeypatch.setattr(presets, "_default_get", lambda u: Resp(200, _zip({"a-main/README.md": "hi"})))
    r = c.post("/api/motion/presets/delphi-animate", json={"consent": True})
    assert r.status_code == 200 and r.json()["downloaded"]
    assert c.delete("/api/motion/presets/delphi-animate").json()["items"][1]["downloaded"] is False


# ---------- живой рендер (только вручную) ----------
@pytest.mark.skipif(not os.environ.get("CF_MOTION_REAL_DATA"), reason="нужна папка данных с модулями «Моушн»")
@pytest.mark.parametrize("engine", ["hyperframes", "remotion"])
def test_real_engine_render(tmp_path, engine):
    data = Path(os.environ["CF_MOTION_REAL_DATA"])
    node = find_node()
    assert node is not None
    st = engine_status(data, engine, node, os.environ.get("CLIPFACTORY_BROWSER", ""))
    if not st["package"]:
        pytest.skip(f"{engine} не установлен в {data}")
    job = EngineJob(engine, node, data, browser=st["browser_path"])
    fmt = alpha_format()
    layer = render_layer(sample_plan(), job, tmp_path, fmt)
    assert layer.stat().st_size > 10_000
    s = Settings()
    m = Motion(data)
    out = tmp_path / "base.mp4"
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=540x960:r=30:d=3",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
    from clipfactory.motion.composite import overlay
    overlay(out, layer, tmp_path / "mixed.mp4", fmt)
    assert video_size(tmp_path / "mixed.mp4") == (540, 960)
    assert m.status(s.motion)["engine"] == "hyperframes"
    SettingsStore(tmp_path)  # папка настроек не мешает
