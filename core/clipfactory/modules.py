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
``GET /api/modules/{id}`` — один модуль. Реальная загрузка из приложения — позже,
сейчас отдаются инструкции по установке.
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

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


def install_instructions(spec: ModuleSpec, data_dir: Path) -> dict:
    target = modules_dir(data_dir)
    frozen = bool(getattr(sys, "frozen", False))
    steps_pip = spec.pip_steps or [(spec.pip, spec.pip_extra_args)]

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
            "python_version": _py_tag(), "auto_install": False}


def module_status(spec: ModuleSpec, data_dir: Path) -> dict:
    ok, missing = _installed(spec)
    out = {
        "id": spec.id, "name": spec.name, "purpose": spec.purpose, "installed": ok,
        "missing": missing, "size_hint": spec.size_hint, "used_by": spec.used_by,
        "docs_url": spec.docs_url, "notes": spec.notes,
    }
    if not ok:
        out["install"] = install_instructions(spec, data_dir)
    return out


def status_all(data_dir: Path) -> dict:
    mods = [module_status(s, data_dir) for s in registered()]
    return {
        "modules_dir": str(modules_dir(data_dir)),
        "frozen": bool(getattr(sys, "frozen", False)),
        "python_version": _py_tag(),
        "modules": mods,
        "missing": [m["id"] for m in mods if not m["installed"]],
    }


def make_router(data_dir: Path) -> APIRouter:
    router = APIRouter()

    @router.get("/api/modules")
    def list_modules():
        importlib.invalidate_caches()
        return status_all(data_dir)

    @router.get("/api/modules/{mid}")
    def get_module(mid: str):
        with _LOCK:
            spec = _REGISTRY.get(mid)
        if not spec:
            raise HTTPException(404, "Неизвестный модуль")
        importlib.invalidate_caches()
        return module_status(spec, data_dir)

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
