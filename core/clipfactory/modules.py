"""Дополнительные модули: тяжёлые библиотеки, которых нет в установщике.

Установщик Windows включает только лёгкое ядро (FastAPI, Pillow, Piper, ffmpeg).
PyTorch (Silero, «Мой голос») весит около гигабайта, поэтому ставится
отдельно в папку модулей (NumPy, OpenCV и silero-stress уже есть в установщике):

    <папка данных>/modules/python

Эта папка добавляется в sys.path при старте ядра, так что пакеты, поставленные
туда через ``pip install --target``, видны и собранному exe, и запуску из исходников.

Другие части программы подключают свои модули через :func:`register_module`:

    from .modules import ModuleSpec, register_module
    register_module(ModuleSpec(id="silero", name="Silero TTS", imports=["torch"], ...))

API: ``GET /api/modules`` — список модулей и что из них отсутствует,
``GET /api/modules/{id}`` — один модуль, ``POST /api/modules/{id}/install`` — поставить из
приложения, ``GET /api/modules/install`` — ход установки, ``POST /api/modules/install/cancel``.

Установка из приложения запускает pip того же Python, что у ядра (3.12): в собранном exe
своего pip нет, поэтому ищется установленный Python нужной версии (``py -3.12``, ``python``).
Если его нет, экран «Модули» показывает команду и шаги, как раньше.
"""
from __future__ import annotations

import importlib
import importlib.util
import subprocess
import sys
import threading
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

from fastapi import APIRouter, HTTPException


@dataclass
class ModuleSpec:
    id: str
    name: str
    purpose: str                      # для чего нужен, по-русски
    imports: list[str]                # import-имена, которые должны находиться
    pip: list[str] = field(default_factory=list)       # пакеты для pip install
    pip_extra_args: list[str] = field(default_factory=list)  # например --index-url
    size_hint: str = ""               # примерный размер на диске
    used_by: list[str] = field(default_factory=list)   # какие функции без него не работают
    docs_url: str = ""
    check: Optional[Callable[[], bool]] = None  # своя проверка вместо imports
    # несколько команд pip подряд: [(пакеты, доп. аргументы), ...]; если задано — вместо pip/pip_extra_args
    pip_steps: list[tuple[list[str], list[str]]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)      # честные пояснения для экрана «Модули»
    # Модули не на pip (например, Node-пакеты «Моушн»): свои команды установки вместо pip.
    # commands(папка данных) -> [argv, ...]; requires() -> причина, почему поставить кнопкой нельзя, или None;
    # manual_steps — шаги для ручной установки; after_install(папка данных) — после успешных команд.
    commands: Optional[Callable[[Path], list[list[str]]]] = None
    requires: Optional[Callable[[], Optional[str]]] = None
    manual_steps: list[str] = field(default_factory=list)
    after_install: Optional[Callable[[Path], None]] = None


_REGISTRY: dict[str, ModuleSpec] = {}
_LOCK = threading.Lock()


def register_module(spec: ModuleSpec) -> None:
    """Регистрирует (или заменяет) дополнительный модуль."""
    with _LOCK:
        _REGISTRY[spec.id] = spec


def registered() -> list[ModuleSpec]:
    with _LOCK:
        return list(_REGISTRY.values())


def modules_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "modules" / "python"


def ensure_on_path(data_dir: Path) -> Path:
    """Создаёт папку модулей и добавляет её в sys.path (в конец: встроенные пакеты важнее)."""
    d = modules_dir(data_dir)
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        return d
    s = str(d)
    if s not in sys.path:
        sys.path.append(s)
        importlib.invalidate_caches()
    return d


def _installed(spec: ModuleSpec) -> tuple[bool, list[str]]:
    if spec.check is not None:
        try:
            ok = bool(spec.check())
        except Exception:  # noqa: BLE001
            ok = False
        return ok, [] if ok else list(spec.imports)
    missing = []
    for name in spec.imports:
        try:
            found = importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            missing.append(name)
    return not missing, missing


def _py_tag() -> str:
    return f"{sys.version_info.major}.{sys.version_info.minor}"


def _pip_steps(spec: ModuleSpec) -> list[tuple[list[str], list[str]]]:
    return spec.pip_steps or [(spec.pip, spec.pip_extra_args)]


# ---------- поиск Python для установки ----------

Runner = Callable[[Sequence[str]], "subprocess.CompletedProcess[str]"]


def _no_window() -> dict:
    if sys.platform.startswith("win"):
        return {"creationflags": 0x0800_0000}  # CREATE_NO_WINDOW: без мигающей консоли
    return {}


def _run(argv: Sequence[str]) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(list(argv), capture_output=True, text=True, timeout=20, **_no_window())


def python_candidates() -> list[list[str]]:
    tag = _py_tag()
    out: list[list[str]] = []
    if not getattr(sys, "frozen", False):
        out.append([sys.executable])          # запуск из исходников: тот же интерпретатор
    if sys.platform.startswith("win"):
        out.append(["py", f"-{tag}"])         # Python Launcher с python.org
    out += [["python"], [f"python{tag}"], ["python3"]]
    return out


def find_python(runner: Runner = _run, candidates: Optional[list[list[str]]] = None) -> Optional[list[str]]:
    """Python той же версии, что у ядра, и с pip. None — не найден."""
    want = _py_tag()
    for cand in candidates if candidates is not None else python_candidates():
        try:
            r = runner([*cand, "-c", "import sys, pip; print('%d.%d' % sys.version_info[:2])"])
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0 and r.stdout.strip() == want:
            return cand
    return None


class PythonFinder:
    """Кэш поиска: подпроцессы не запускаются на каждый GET /api/modules."""

    def __init__(self, find: Callable[[], Optional[list[str]]] = find_python):
        self._find = find
        self._lock = threading.Lock()
        self._done = False
        self._value: Optional[list[str]] = None

    def get(self, refresh: bool = False) -> Optional[list[str]]:
        with self._lock:
            if refresh or not self._done:
                self._value, self._done = self._find(), True
            return self._value


def _custom_instructions(spec: ModuleSpec, data_dir: Path) -> dict:
    assert spec.commands is not None
    cmds = [" ".join(f'"{a}"' if (" " in a or not a) else a for a in argv) for argv in spec.commands(data_dir)]
    why = _requires(spec)
    steps = list(spec.manual_steps) or ["Выполните команды ниже по очереди и обновите экран «Модули»."]
    if why:
        steps = [why, *steps]
    return {"command": "\n".join(cmds), "commands": cmds, "steps": steps, "target_dir": str(Path(data_dir) / "modules"),
            "python_version": _py_tag(), "auto_install": why is None, "blocked": why}


def _requires(spec: ModuleSpec) -> Optional[str]:
    if spec.requires is None:
        return None
    try:
        return spec.requires()
    except Exception as e:  # noqa: BLE001 — проверка не должна ронять список модулей
        return str(e) or type(e).__name__


def install_instructions(spec: ModuleSpec, data_dir: Path, auto: bool = False) -> dict:
    if spec.commands is not None:
        return _custom_instructions(spec, data_dir)
    target = modules_dir(data_dir)
    frozen = bool(getattr(sys, "frozen", False))
    steps_pip = _pip_steps(spec)

    def one(pkgs_l: list[str], extra_l: list[str], win: bool) -> str:
        # спецификаторы версий в кавычках: в cmd.exe символы < и > — перенаправление
        pkgs = " ".join(f'"{x}"' if any(c in x for c in "<>=!") else x for x in pkgs_l)
        extra = (" " + " ".join(extra_l)) if extra_l else ""
        if win:
            return f'py -{_py_tag()} -m pip install --target "{target}" {pkgs}{extra}'
        return f"{Path(sys.executable).name} -m pip install {pkgs}{extra}"

    win = frozen and sys.platform.startswith("win")
    # По одной команде на строку: « && » не работает в Windows PowerShell 5.1, а строки подряд
    # выполняются по очереди и в «Командной строке», и в PowerShell (можно вставить все сразу).
    commands = [one(p, e, win) for p, e in steps_pip]
    many = len(commands) > 1
    if win:
        steps = [
            f"Установите Python {_py_tag()} с python.org (галочка «Add python.exe to PATH»).",
            ("Откройте «Командную строку» или PowerShell и выполните команды ниже по очереди — каждая на своей "
             "строке (можно вставить все строки сразу — они выполнятся одна за другой)."
             if many else "Откройте «Командную строку» или PowerShell и выполните команду ниже."),
            "Перезапустите Clip Factory — модуль появится сам.",
        ]
    else:
        steps = [("Выполните команды по очереди (каждая на своей строке) в окружении, где запускается ядро, "
                  "и перезапустите ядро." if many else
                  "Выполните команду в окружении, где запускается ядро, и перезапустите ядро.")]
    return {"command": "\n".join(commands), "commands": commands, "steps": steps, "target_dir": str(target),
            "python_version": _py_tag(), "auto_install": auto}


def module_status(spec: ModuleSpec, data_dir: Path, auto: bool = False) -> dict:
    ok, missing = _installed(spec)
    out = {
        "id": spec.id, "name": spec.name, "purpose": spec.purpose, "installed": ok,
        "missing": missing, "size_hint": spec.size_hint, "used_by": spec.used_by,
        "docs_url": spec.docs_url, "notes": spec.notes,
    }
    if not ok:
        out["install"] = install_instructions(spec, data_dir, auto)
    return out


def status_all(data_dir: Path, auto: bool = False) -> dict:
    mods = [module_status(s, data_dir, auto) for s in registered()]
    return {
        "modules_dir": str(modules_dir(data_dir)),
        "frozen": bool(getattr(sys, "frozen", False)),
        "python_version": _py_tag(),
        "modules": mods,
        "missing": [m["id"] for m in mods if not m["installed"]],
    }


# ---------- установка из приложения ----------

class Installer:
    """Одна установка за раз: pip install --target <папка модулей> по шагам модуля."""

    def __init__(self, data_dir: Path, finder: PythonFinder,
                 popen: Callable[..., subprocess.Popen] = subprocess.Popen):
        self.data_dir = Path(data_dir)
        self.finder = finder
        self._popen = popen
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._cancel = False
        self._log: deque[str] = deque(maxlen=40)
        self._state: dict = {"status": "idle", "module": None, "step": 0, "steps": 0,
                             "message": "", "error": None, "needs_restart": False}

    def state(self) -> dict:
        with self._lock:
            return {**self._state, "log": list(self._log)}

    def _set(self, **kw) -> None:
        with self._lock:
            self._state.update(kw)

    def commands(self, spec: ModuleSpec, python: Optional[list[str]]) -> list[list[str]]:
        if spec.commands is not None:
            return spec.commands(self.data_dir)
        assert python is not None
        target = str(modules_dir(self.data_dir))
        return [[*python, "-m", "pip", "install", "--target", target, "--upgrade",
                 "--disable-pip-version-check", "--no-input", "--progress-bar", "off", *pkgs, *extra]
                for pkgs, extra in _pip_steps(spec)]

    def start(self, spec: ModuleSpec, wait: bool = False) -> dict:
        python: Optional[list[str]] = None
        if spec.commands is not None:
            why = _requires(spec)
            if why:
                raise RuntimeError(why)
        else:
            python = self.finder.get(refresh=True)
        if spec.commands is None and not python:
            raise RuntimeError(f"Не найден Python {_py_tag()} с pip: установите его с python.org "
                               "(галочка «Add python.exe to PATH») или поставьте модуль командой вручную")
        with self._lock:
            if self._state["status"] == "running":
                raise RuntimeError("Уже идёт установка другого модуля")
            cmds = self.commands(spec, python)
            self._cancel = False
            self._log.clear()
            self._state = {"status": "running", "module": spec.id, "step": 0, "steps": len(cmds),
                           "message": "Запускаю npm…" if spec.commands is not None else "Запускаю pip…", "error": None, "needs_restart": False}
        t = threading.Thread(target=self._run, args=(spec, cmds), daemon=True)
        t.start()
        if wait:
            t.join()
        return self.state()

    @staticmethod
    def _phase(line: str) -> Optional[str]:
        low = line.strip().lower()
        if low.startswith(("collecting ", "downloading ")):
            return "Скачиваю: " + line.strip().split(" ", 1)[1][:80]
        if low.startswith("installing collected packages"):
            return "Устанавливаю пакеты…"
        if low.startswith("successfully installed"):
            return "Готово"
        if low.startswith(("added ", "changed ", "up to date")):  # npm
            return "Пакеты Node установлены"
        if "chrome" in low and ("download" in low or "found" in low or "ready" in low):
            return line.strip()[:100]
        return None

    def _run(self, spec: ModuleSpec, cmds: list[list[str]]) -> None:
        try:
            Path(modules_dir(self.data_dir)).mkdir(parents=True, exist_ok=True)
            for i, cmd in enumerate(cmds, 1):
                self._set(step=i)
                proc = self._popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   encoding="utf-8", errors="replace", **_no_window())
                with self._lock:
                    self._proc = proc
                for line in proc.stdout or []:
                    line = line.rstrip()
                    if not line:
                        continue
                    with self._lock:
                        self._log.append(line)
                    msg = self._phase(line)
                    if msg:
                        self._set(message=msg)
                code = proc.wait()
                if self._cancel:
                    self._set(status="cancelled", message="Установка отменена")
                    return
                if code != 0:
                    tail = [x for x in self.state()["log"] if "error" in x.lower()][-3:]
                    head = ("Команда установки завершилась с ошибкой" if spec.commands is not None
                            else "pip завершился с ошибкой")
                    self._set(status="error", error=head + (": " + " ".join(tail) if tail else ""))
                    return
            if spec.after_install is not None:
                spec.after_install(self.data_dir)
            importlib.invalidate_caches()
            ok, _ = _installed(spec)
            if spec.commands is not None:  # Node-модули запускаются отдельным процессом — перезапуск не нужен
                if ok:
                    self._set(status="done", message="Модуль установлен", needs_restart=False)
                else:
                    self._set(status="error", error="Команды прошли, но модуль не найден: " +
                              "; ".join(self.state()["log"][-2:])[:300])
                return
            # модуль с DLL (PyTorch) надёжнее подхватывается после перезапуска ядра
            self._set(status="done", message="Модуль установлен", needs_restart=not ok or "torch" in spec.imports)
        except Exception as e:  # noqa: BLE001 — причину показываем пользователю
            self._set(status="error", error=str(e) or type(e).__name__)
        finally:
            with self._lock:
                self._proc = None

    def cancel(self) -> dict:
        with self._lock:
            self._cancel = True
            proc = self._proc
        if proc is not None:
            try:
                proc.kill()
            except OSError:
                pass
        return self.state()


def make_router(data_dir: Path, installer: Optional[Installer] = None) -> APIRouter:
    router = APIRouter()
    inst = installer or Installer(data_dir, PythonFinder())

    def auto() -> bool:
        return inst.finder.get() is not None

    def must(mid: str) -> ModuleSpec:
        with _LOCK:
            spec = _REGISTRY.get(mid)
        if not spec:
            raise HTTPException(404, "Неизвестный модуль")
        return spec

    @router.get("/api/modules")
    def list_modules(refresh: bool = False):
        importlib.invalidate_caches()
        if refresh:
            inst.finder.get(refresh=True)
        return {**status_all(data_dir, auto()), "install": inst.state()}

    # объявлено до /api/modules/{mid}, иначе «install» примется за id модуля
    @router.get("/api/modules/install")
    def install_state():
        return inst.state()

    @router.post("/api/modules/install/cancel")
    def install_cancel():
        return inst.cancel()

    @router.get("/api/modules/{mid}")
    def get_module(mid: str):
        spec = must(mid)
        importlib.invalidate_caches()
        return module_status(spec, data_dir, auto())

    @router.post("/api/modules/{mid}/install")
    def install(mid: str):
        spec = must(mid)
        try:
            return inst.start(spec)
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from None

    return router


# ---------- встроенные описания ----------
# Ветки, которые добавляют функции, могут заменить запись своим register_module с тем же id.
register_module(ModuleSpec(
    id="torch",
    name="PyTorch (CPU)",
    purpose="Нейросетевые голоса Silero (с ударениями silero-stress) и «Мой голос» (перенос тембра OpenVoice)",
    imports=["torch"],
    pip=["torch"],
    pip_extra_args=["--index-url", "https://download.pytorch.org/whl/cpu"],
    size_hint="≈1 ГБ",
    used_by=["Голоса Silero", "Мой голос"],
    docs_url="https://pytorch.org/get-started/locally/",
))
