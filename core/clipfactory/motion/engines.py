"""Движки «Моушн»: где лежат, чем запускаются и готовы ли (Node.js, пакет, браузер).

Пакеты ставятся в <папка данных>/modules/node/<движок> командой npm (кнопка на экране «Модули»).
Исходники движков в репозиторий не входят: только номера версий ниже.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Sequence

HYPERFRAMES_VERSION = "0.10.22"     # проверено: рендер 3 с с прозрачностью (WebM VP9 + альфа)
REMOTION_VERSION = "4.0.549"
REACT_VERSION = "19.3.1"
NODE_MIN = {"hyperframes": (22, 19, 0), "remotion": (18, 0, 0)}
ENGINES = ("hyperframes", "remotion")
NODE_DOCS = "https://nodejs.org/en/download"

REMOTION_LICENSE_NOTE = ("Remotion: бесплатно для частных лиц и компаний до 3 человек; для коммерческого "
                         "использования большей компанией нужна лицензия компании (remotion.dev/license).")
HYPERFRAMES_LICENSE_NOTE = "HyperFrames — Apache-2.0: свободно, в том числе для коммерческого использования."

# Без телеметрии и проверок обновлений: дочерние процессы движков наследуют эти переменные.
QUIET_ENV = {"HYPERFRAMES_NO_TELEMETRY": "1", "HYPERFRAMES_NO_UPDATE_CHECK": "1",
             "HYPERFRAMES_NO_AUTO_INSTALL": "1", "HYPERFRAMES_SKIP_SKILLS": "1", "DO_NOT_TRACK": "1",
             "REMOTION_DISABLE_TELEMETRY": "1"}

Runner = Callable[[Sequence[str]], "subprocess.CompletedProcess[str]"]


def _no_window() -> dict:
    if sys.platform.startswith("win"):
        return {"creationflags": 0x0800_0000}
    return {}


def _run(argv: Sequence[str]) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(list(argv), capture_output=True, text=True, timeout=30, env=engine_env(),
                          encoding="utf-8", errors="replace", **_no_window())


def engine_env(extra: Optional[dict] = None) -> dict:
    env = {**os.environ, **QUIET_ENV}
    if extra:
        env.update({k: v for k, v in extra.items() if v})
    return env


def node_root(data_dir: Path) -> Path:
    return Path(data_dir) / "modules" / "node"


def engine_dir(data_dir: Path, engine: str) -> Path:
    return node_root(data_dir) / engine


def cli_path(data_dir: Path, engine: str) -> Path:
    base = engine_dir(data_dir, engine) / "node_modules"
    if engine == "hyperframes":
        return base / "hyperframes" / "bin" / "hyperframes.mjs"
    return base / "@remotion" / "cli" / "remotion-cli.js"


def package_installed(data_dir: Path, engine: str) -> bool:
    return cli_path(data_dir, engine).is_file()


def parse_version(text: str) -> Optional[tuple[int, int, int]]:
    m = re.search(r"v?(\d+)\.(\d+)\.(\d+)", text or "")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def fmt_version(v: Sequence[int]) -> str:
    return ".".join(str(x) for x in v)


@dataclass(frozen=True)
class NodeInfo:
    path: str
    version: tuple[int, int, int]
    npm: Optional[str]


def find_node(runner: Optional[Runner] = None,
              which: Callable[[str], Optional[str]] = shutil.which) -> Optional[NodeInfo]:
    """Node.js из CLIPFACTORY_NODE или PATH; npm — рядом с ним или в PATH."""
    runner = runner or _run
    path = os.environ.get("CLIPFACTORY_NODE") or which("node")
    if not path:
        return None
    try:
        r = runner([path, "--version"])
    except (OSError, subprocess.SubprocessError):
        return None
    ver = parse_version(r.stdout) if r.returncode == 0 else None
    if not ver:
        return None
    npm = None
    folder = Path(path).parent
    for name in (("npm.cmd", "npm") if sys.platform.startswith("win") else ("npm",)):
        cand = folder / name
        if cand.is_file():
            npm = str(cand)
            break
    return NodeInfo(path=path, version=ver, npm=npm or which("npm"))


class NodeFinder:
    """Кэш поиска Node: не запускаем node --version на каждый запрос статуса."""

    def __init__(self, find: Callable[[], Optional[NodeInfo]] = find_node):
        self._find = find
        self._lock = threading.Lock()
        self._done = False
        self._value: Optional[NodeInfo] = None

    def get(self, refresh: bool = False) -> Optional[NodeInfo]:
        with self._lock:
            if refresh or not self._done:
                self._value, self._done = self._find(), True
            return self._value


def node_problem(node: Optional[NodeInfo], engine: str) -> Optional[str]:
    need = NODE_MIN[engine]
    if node is None:
        return (f"Нужен Node.js {fmt_version(need[:2])} или новее: установите версию LTS с nodejs.org "
                "(вместе с ней ставится npm) и нажмите «Проверить снова».")
    if node.version < need:
        return (f"Найден Node.js {fmt_version(node.version)}, а нужен {fmt_version(need[:2])} или новее: "
                "обновите его с nodejs.org.")
    if not node.npm:
        return "Не найден npm (обычно ставится вместе с Node.js): переустановите Node.js с nodejs.org."
    return None


# ---------- браузер ----------
def _marker(data_dir: Path, engine: str) -> Path:
    return engine_dir(data_dir, engine) / "browser.json"


def read_marker(data_dir: Path, engine: str) -> dict:
    try:
        return json.loads(_marker(data_dir, engine).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def write_marker(data_dir: Path, engine: str, info: dict) -> None:
    p = _marker(data_dir, engine)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(info, ensure_ascii=False), "utf-8")


def custom_browser(setting: str = "") -> Optional[str]:
    """Свой Chrome/Chromium/Edge: из настроек или переменных HYPERFRAMES_BROWSER_PATH / CLIPFACTORY_BROWSER."""
    for cand in (setting, os.environ.get("CLIPFACTORY_BROWSER", ""), os.environ.get("HYPERFRAMES_BROWSER_PATH", "")):
        if cand and Path(cand).is_file():
            return cand
    return None


def browser_for(data_dir: Path, engine: str, setting: str = "") -> tuple[bool, Optional[str]]:
    """(есть ли браузер, путь к своему браузеру или None — движок возьмёт скачанный)."""
    own = custom_browser(setting)
    if own:
        return True, own
    mk = read_marker(data_dir, engine)
    if engine == "hyperframes":
        path = mk.get("path")
        return bool(path and Path(path).is_file()), None
    return bool(mk.get("ok")), None


def ensure_browser_marker(data_dir: Path, engine: str, node: Optional[NodeInfo],
                          runner: Optional[Runner] = None) -> dict:
    """После установки: где движок держит Chrome (для HyperFrames — путь из «browser path»)."""
    runner = runner or _run
    if engine == "hyperframes":
        if node is None:
            return {}
        try:
            r = runner([node.path, str(cli_path(data_dir, engine)), "browser", "path"])
        except (OSError, subprocess.SubprocessError):
            return {}
        lines = [x.strip() for x in (r.stdout or "").splitlines() if x.strip()]
        path = next((x for x in reversed(lines) if Path(x).is_file()), None)
        info: dict = {"path": path} if r.returncode == 0 and path else {}
    else:
        info = {"ok": True}
    if info:
        write_marker(data_dir, engine, info)
    return info


def engine_status(data_dir: Path, engine: str, node: Optional[NodeInfo], browser_setting: str = "") -> dict:
    pkg = package_installed(data_dir, engine)
    np = node_problem(node, engine)
    has_browser, own = browser_for(data_dir, engine, browser_setting)
    reason = None
    if np:
        reason = np
    elif not pkg:
        reason = "Модуль не установлен: нажмите «Установить» на экране «Модули»."
    elif not has_browser:
        reason = ("Нет браузера для рендера: переустановите модуль (скачает Chrome) или укажите свой "
                  "Chrome/Chromium/Edge в настройках «Моушн».")
    return {
        "id": engine, "package": pkg, "browser": has_browser, "browser_path": own,
        "node": None if node is None else fmt_version(node.version),
        "node_required": fmt_version(NODE_MIN[engine]), "ready": reason is None, "reason": reason,
        "version": HYPERFRAMES_VERSION if engine == "hyperframes" else REMOTION_VERSION,
        "license": HYPERFRAMES_LICENSE_NOTE if engine == "hyperframes" else REMOTION_LICENSE_NOTE,
    }


def install_commands(data_dir: Path, engine: str, node: Optional[NodeInfo], skip_browser: bool = False) -> list[list[str]]:
    npm = (node.npm if node else None) or "npm"
    nodep = node.path if node else "node"
    target = str(engine_dir(data_dir, engine))
    common = ["install", "--prefix", target, "--no-audit", "--no-fund", "--omit=dev", "--save-exact"]
    if engine == "hyperframes":
        pkgs = [f"hyperframes@{HYPERFRAMES_VERSION}"]
    else:
        pkgs = [f"remotion@{REMOTION_VERSION}", f"@remotion/cli@{REMOTION_VERSION}",
                f"react@{REACT_VERSION}", f"react-dom@{REACT_VERSION}"]
    cmds = [[npm, *common, *pkgs]]
    if not skip_browser:
        cmds.append([nodep, str(cli_path(data_dir, engine)), "browser", "ensure"])
    return cmds
