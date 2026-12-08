"""Рендер прозрачного слоя «Моушн» внешним движком (отдельный процесс Node.js)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

from ..config import DEFAULT_FONT
from .engines import NodeInfo, cli_path, engine_dir, engine_env
from .templates import composition_html

PACKAGE_DIR = Path(__file__).resolve().parent
REMOTION_PROJECT = PACKAGE_DIR / "remotion_project"

ProgressCb = Callable[[float], None]


class MotionCancelled(Exception):
    """Рендер слоя отменён пользователем."""


class MotionError(RuntimeError):
    """Движок не смог нарисовать слой (сообщение — для человека, хвост вывода — в журнал)."""


@dataclass
class EngineJob:
    engine: str
    node: NodeInfo
    data_dir: Path
    browser: Optional[str] = None       # свой Chrome; None — скачанный движком
    quality: str = "standard"
    log: list[str] = field(default_factory=list)


_HF_PROGRESS = re.compile(r"@hf-progress\s+(\{.*\})")
_RM_PROGRESS = re.compile(r"(?:Rendered|Encoded|Rendering frames?)\D*(\d+)\s*/\s*(\d+)", re.I)


def parse_progress(engine: str, line: str) -> Optional[float]:
    if engine == "hyperframes":
        m = _HF_PROGRESS.search(line)
        if m:
            try:
                return max(0.0, min(1.0, float(json.loads(m.group(1)).get("pct", 0)) / 100))
            except (ValueError, TypeError, AttributeError):
                return None
        return None
    m = _RM_PROGRESS.search(line)
    if m and int(m.group(2)) > 0:
        return min(1.0, int(m.group(1)) / int(m.group(2)))
    return None


# ---------- подготовка проекта ----------
def write_hyperframes_project(plan: dict, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "fonts").mkdir(exist_ok=True)
    if DEFAULT_FONT.is_file():
        shutil.copyfile(DEFAULT_FONT, folder / "fonts" / DEFAULT_FONT.name)
    (folder / "index.html").write_text(composition_html(plan), "utf-8")
    return folder


def sync_remotion_project(data_dir: Path) -> Path:
    """Копия своего проекта Remotion рядом с node_modules движка (так находятся react и remotion)."""
    dst = engine_dir(data_dir, "remotion") / "project"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(REMOTION_PROJECT, dst, ignore=shutil.ignore_patterns("node_modules", "out", "*.md"))
    pub = dst / "public"
    pub.mkdir(exist_ok=True)
    if DEFAULT_FONT.is_file():
        shutil.copyfile(DEFAULT_FONT, pub / DEFAULT_FONT.name)
    return dst


def hyperframes_argv(job: EngineJob, project: Path, out: Path, fmt: str, fps: int) -> list[str]:
    return [job.node.path, str(cli_path(job.data_dir, "hyperframes")), "render", str(project),
            "--format", fmt, "--output", str(out), "--fps", str(fps),
            "--quality", "draft" if job.quality == "draft" else "standard"]


def remotion_argv(job: EngineJob, props: Path, out: Path, fmt: str) -> list[str]:
    codec = ["--codec", "vp9", "--pixel-format", "yuva420p"] if fmt == "webm" else \
        ["--codec", "prores", "--prores-profile", "4444", "--pixel-format", "yuva444p10le"]
    argv = [job.node.path, str(cli_path(job.data_dir, "remotion")), "render", "src/index.ts", "Motion", str(out),
            "--props", str(props), "--image-format", "png", *codec, "--log", "info"]
    if job.browser:
        argv += ["--browser-executable", job.browser]
    return argv


# ---------- запуск ----------
Popen = Callable[..., "subprocess.Popen[str]"]


def run_engine(argv: Sequence[str], job: EngineJob, cwd: Optional[Path], progress: Optional[ProgressCb],
               cancel: Callable[[], bool], popen: Popen = subprocess.Popen, timeout_s: float = 3600) -> None:
    env = engine_env({"HYPERFRAMES_BROWSER_PATH": job.browser} if job.engine == "hyperframes" and job.browser else None)
    kw: dict = {}
    import sys
    if sys.platform.startswith("win"):
        kw["creationflags"] = 0x0800_0000
    proc = popen(list(argv), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                 errors="replace", cwd=str(cwd) if cwd else None, env=env, **kw)
    killed = {"v": False}

    def watchdog() -> None:  # отмена и предельное время — даже если движок молчит
        import time
        t0 = time.monotonic()
        while proc.poll() is None:
            if cancel() or time.monotonic() - t0 > timeout_s:
                killed["v"] = True
                try:
                    proc.kill()
                except OSError:
                    pass
                return
            time.sleep(0.3)
    threading.Thread(target=watchdog, daemon=True).start()
    for line in proc.stdout or []:
        line = line.rstrip()
        if not line:
            continue
        job.log.append(line)
        del job.log[:-60]
        f = parse_progress(job.engine, line)
        if f is not None and progress:
            progress(f)
    code = proc.wait()
    if cancel():
        raise MotionCancelled()
    if killed["v"]:
        raise MotionError("Движок «Моушн» не уложился во время и был остановлен.")
    if code != 0:
        tail = [x for x in job.log if "error" in x.lower() or "✗" in x][-2:] or job.log[-2:]
        raise MotionError(f"Движок {job.engine} завершился с ошибкой: " + " ".join(tail)[:400])


def render_layer(plan: dict, job: EngineJob, workdir: Path, fmt: str, progress: Optional[ProgressCb] = None,
                 cancel: Callable[[], bool] = lambda: False, popen: Popen = subprocess.Popen) -> Path:
    """Рисует прозрачный слой по плану. fmt — «webm» или «mov» (см. composite.alpha_format)."""
    out = Path(workdir) / f"motion.{fmt}"
    if job.engine == "hyperframes":
        project = write_hyperframes_project(plan, Path(workdir) / "hf")
        run_engine(hyperframes_argv(job, project, out, fmt, int(plan.get("fps", 30))), job, None, progress, cancel,
                   popen)
    elif job.engine == "remotion":
        project = sync_remotion_project(job.data_dir)
        props = Path(workdir) / "props.json"
        props.write_text(json.dumps({"plan": plan}, ensure_ascii=False), "utf-8")
        run_engine(remotion_argv(job, props, out, fmt), job, project, progress, cancel, popen)
    else:
        raise MotionError(f"Неизвестный движок: {job.engine}")
    if not out.is_file() or out.stat().st_size == 0:
        raise MotionError("Движок не создал файл слоя: " + " ".join(job.log[-2:])[:300])
    return out
