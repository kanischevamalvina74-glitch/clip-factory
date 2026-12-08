"""Установка модуля, когда его DLL заняты ядром (Windows): python.pending и перенос при старте."""
import json
import os
import sys
import types

import pytest
from fastapi.testclient import TestClient

from clipfactory import modules as M
from clipfactory.main import create_app
from clipfactory.modules import (
    LOCKED_HINT,
    PENDING_MARK,
    RESTART_MESSAGE,
    Installer,
    ModuleSpec,
    PythonFinder,
    apply_pending,
    ensure_on_path,
    modules_dir,
    needs_staging,
    pending_dir,
    pending_modules,
    register_module,
)

LOCKED_LINES = [
    "Installing collected packages: torch",
    "ERROR: Could not install packages due to an OSError: [WinError 5] Отказано в доступе: "
    "'C:\\CF Test\\data\\modules\\python\\torch\\lib\\c10.dll'",
    "PermissionError: [WinError 5] Отказано в доступе",
]


class FakeProc:
    def __init__(self, lines, code=0):
        self.stdout = iter(line + "\n" for line in lines)
        self._code = code

    def wait(self):
        return self._code

    def kill(self):
        pass


def _installer(tmp_path, procs):
    argvs = []

    def popen(cmd, **kw):
        argvs.append(cmd)
        return procs.pop(0)

    return Installer(tmp_path, PythonFinder(lambda: ["py", "-3.12"]), popen=popen), argvs


def _target(argv):
    return argv[argv.index("--target") + 1]


def _torch_spec(mid="t-live"):
    return ModuleSpec(id=mid, name="Живые", purpose="тест", imports=["torch", "cf_never_diffusers"],
                      pip_steps=[(["torch==2.6.0"], ["--upgrade", "--index-url", "X"]),
                                 (["torch==2.6.0", "cf-never-diffusers>=0.37"], ["--upgrade"])])


def _write(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")


@pytest.fixture
def fake_torch(monkeypatch):
    """В процессе «импортирован» torch, а в папке модулей лежит его CPU-версия."""
    monkeypatch.setitem(sys.modules, "torch", types.ModuleType("torch"))


# ---------- выбор python.pending ----------

def test_staging_when_torch_imported(tmp_path, linux, fake_torch):
    _write(modules_dir(tmp_path) / "torch" / "__init__.py")
    spec = _torch_spec()
    assert needs_staging(spec, tmp_path)
    inst, argvs = _installer(tmp_path, [FakeProc(["Successfully installed torch-2.6.0"]),
                                        FakeProc(["Successfully installed cf-never-diffusers"])])
    st = inst.start(spec, wait=True)
    assert st["status"] == "restart" and st["needs_restart"] is True and st["staged"] is True
    assert st["message"] == RESTART_MESSAGE
    assert all(_target(a) == str(pending_dir(tmp_path)) for a in argvs)
    assert pending_modules(tmp_path) == ["t-live"]
    # живая папка не тронута
    assert (modules_dir(tmp_path) / "torch" / "__init__.py").exists()


def test_no_staging_when_not_imported(tmp_path, linux, monkeypatch):
    monkeypatch.delitem(sys.modules, "torch", raising=False)
    _write(modules_dir(tmp_path) / "torch" / "__init__.py")
    spec = _torch_spec()
    assert not needs_staging(spec, tmp_path)
    inst, argvs = _installer(tmp_path, [FakeProc(["ok"]), FakeProc(["ok"])])
    st = inst.start(spec, wait=True)
    assert st["status"] == "done" and st["staged"] is False
    assert _target(argvs[0]) == str(modules_dir(tmp_path))
    assert not pending_dir(tmp_path).exists()


def test_staging_on_windows_when_anything_loaded_from_modules(tmp_path, monkeypatch):
    live = modules_dir(tmp_path)
    _write(live / "cf_some_pkg" / "__init__.py")
    mod = types.ModuleType("cf_some_pkg")
    mod.__file__ = str(live / "cf_some_pkg" / "__init__.py")
    monkeypatch.setitem(sys.modules, "cf_some_pkg", mod)
    spec = ModuleSpec(id="t-other", name="Другой", purpose="тест", imports=["cf_never_x"], pip=["cf-never-x"])
    monkeypatch.setattr(sys, "platform", "linux")
    assert not needs_staging(spec, tmp_path)
    monkeypatch.setattr(sys, "platform", "win32")
    assert needs_staging(spec, tmp_path)


def test_staging_when_other_module_waits_for_restart(tmp_path, linux):
    pend = pending_dir(tmp_path)
    _write(pend / PENDING_MARK, json.dumps({"modules": ["live"]}))
    spec = ModuleSpec(id="t-two", name="Второй", purpose="тест", imports=["cf_never_y"], pip=["y"])
    assert needs_staging(spec, tmp_path)
    inst, argvs = _installer(tmp_path, [FakeProc(["ok"])])
    assert inst.start(spec, wait=True)["status"] == "restart"
    assert _target(argvs[0]) == str(pend)
    assert pending_modules(tmp_path) == ["live", "t-two"]   # прежний модуль не потерян


def test_unfinished_pending_is_wiped_before_new_staging(tmp_path, linux, fake_torch):
    _write(modules_dir(tmp_path) / "torch" / "__init__.py")
    _write(pending_dir(tmp_path) / "half_done" / "__init__.py")   # прошлая установка без отметки
    inst, _ = _installer(tmp_path, [FakeProc(["ok"]), FakeProc(["ok"])])
    assert inst.start(_torch_spec(), wait=True)["status"] == "restart"
    assert not (pending_dir(tmp_path) / "half_done").exists()


# ---------- занятые файлы при обычной установке ----------

def test_permission_error_falls_back_to_pending(tmp_path, linux, monkeypatch):
    monkeypatch.delitem(sys.modules, "torch", raising=False)
    spec = _torch_spec()
    inst, argvs = _installer(tmp_path, [FakeProc(LOCKED_LINES, code=1),
                                        FakeProc(["ok"]), FakeProc(["ok"])])
    st = inst.start(spec, wait=True)
    assert _target(argvs[0]) == str(modules_dir(tmp_path))
    assert [_target(a) for a in argvs[1:]] == [str(pending_dir(tmp_path))] * 2
    assert st["status"] == "restart" and st["message"] == RESTART_MESSAGE
    assert pending_modules(tmp_path) == ["t-live"]


def test_permission_error_hint_when_pending_also_locked(tmp_path, linux, monkeypatch):
    monkeypatch.delitem(sys.modules, "torch", raising=False)
    inst, _ = _installer(tmp_path, [FakeProc(LOCKED_LINES, code=1), FakeProc(LOCKED_LINES, code=1)])
    st = inst.start(_torch_spec(), wait=True)
    assert st["status"] == "error" and st["error"] == LOCKED_HINT
    assert "Закройте программу" in st["error"]
    assert pending_modules(tmp_path) == []   # незаконченное не перенесётся при запуске


def test_permission_error_exception_gives_hint(tmp_path, linux, monkeypatch):
    monkeypatch.delitem(sys.modules, "torch", raising=False)

    def popen(cmd, **kw):
        raise PermissionError(13, "Отказано в доступе")

    inst = Installer(tmp_path, PythonFinder(lambda: ["py"]), popen=popen)
    st = inst.start(ModuleSpec(id="t-perm", name="П", purpose="т", imports=["cf_never_p"], pip=["p"]), wait=True)
    assert st["status"] == "error" and st["error"] == LOCKED_HINT


def test_other_pip_errors_unchanged(tmp_path, linux):
    inst, argvs = _installer(tmp_path, [FakeProc(["ERROR: No matching distribution found for zz"], code=1)])
    st = inst.start(ModuleSpec(id="t-zz", name="З", purpose="т", imports=["cf_never_z"], pip=["zz"]), wait=True)
    assert st["status"] == "error" and "No matching distribution" in st["error"]
    assert len(argvs) == 1


# ---------- перенос при запуске ----------

def _old_torch(live):
    _write(live / "torch" / "__init__.py", "cpu")
    _write(live / "torch" / "lib" / "c10.dll", "cpu-dll")
    _write(live / "torch" / "only_in_old.py", "old")
    _write(live / "torch-2.5.1+cpu.dist-info" / "METADATA", "Name: torch\nVersion: 2.5.1+cpu")
    _write(live / "silero_stress" / "__init__.py", "keep")
    _write(live / "bin" / "old-tool", "keep")


def _new_torch(pend, mods=("live",)):
    _write(pend / "torch" / "__init__.py", "cuda")
    _write(pend / "torch" / "lib" / "c10.dll", "cuda-dll")
    _write(pend / "torch-2.6.0+cu124.dist-info" / "METADATA", "Name: torch\nVersion: 2.6.0+cu124")
    _write(pend / "diffusers" / "__init__.py", "new")
    _write(pend / "bin" / "diffusers-cli", "new")
    _write(pend / PENDING_MARK, json.dumps({"modules": list(mods)}))


def test_merge_on_startup_replaces_old_torch(tmp_path):
    live, pend = modules_dir(tmp_path), pending_dir(tmp_path)
    _old_torch(live)
    _new_torch(pend)
    ensure_on_path(tmp_path)
    assert (live / "torch" / "__init__.py").read_text(encoding="utf-8") == "cuda"
    assert (live / "torch" / "lib" / "c10.dll").read_text(encoding="utf-8") == "cuda-dll"
    assert not (live / "torch" / "only_in_old.py").exists()       # старая папка заменена целиком
    assert not (live / "torch-2.5.1+cpu.dist-info").exists()       # устаревший dist-info удалён
    assert (live / "torch-2.6.0+cu124.dist-info").is_dir()
    assert (live / "diffusers" / "__init__.py").exists()
    assert (live / "silero_stress" / "__init__.py").exists()       # чужое не тронуто
    assert (live / "bin" / "old-tool").exists() and (live / "bin" / "diffusers-cli").exists()
    assert not pend.exists()
    assert not (tmp_path / "modules" / "python.old").exists()
    assert not (live / PENDING_MARK).exists()


def test_unfinished_pending_dropped_on_startup(tmp_path):
    live, pend = modules_dir(tmp_path), pending_dir(tmp_path)
    _old_torch(live)
    _write(pend / "torch" / "__init__.py", "half")   # без отметки — pip не дошёл до конца
    out = apply_pending(tmp_path)
    assert out["dropped"] and not pend.exists()
    assert (live / "torch" / "__init__.py").read_text(encoding="utf-8") == "cpu"


def test_partial_failure_keeps_old_and_retries(tmp_path, monkeypatch):
    live, pend = modules_dir(tmp_path), pending_dir(tmp_path)
    _old_torch(live)
    _new_torch(pend)
    real = os.replace

    def flaky(src, dst):
        if str(src) == str(pend / "torch"):
            raise PermissionError(13, "занят")
        return real(src, dst)

    monkeypatch.setattr(M.os, "replace", flaky)
    out = apply_pending(tmp_path)
    assert out["failed"] == ["torch"] and "diffusers" in out["moved"]
    # старая версия вернулась на место — не осталось папки без torch
    assert (live / "torch" / "__init__.py").read_text(encoding="utf-8") == "cpu"
    assert (pend / "torch").is_dir() and (pend / PENDING_MARK).exists()
    monkeypatch.setattr(M.os, "replace", real)
    out = apply_pending(tmp_path)   # следующий запуск доделывает
    assert out["failed"] == [] and "torch" in out["moved"]
    assert (live / "torch" / "__init__.py").read_text(encoding="utf-8") == "cuda"
    assert not (live / "torch-2.5.1+cpu.dist-info").exists()
    assert not pend.exists()


def test_interrupted_merge_restored_from_trash(tmp_path):
    """Прошлый запуск упал между «старое в корзину» и «новое на место»."""
    live = modules_dir(tmp_path)
    trash = tmp_path / "modules" / "python.old" / "20261208-000000"
    _write(live / "silero_stress" / "__init__.py")
    _write(trash / "torch" / "__init__.py", "cpu")
    _write(trash / "torch-2.5.1+cpu.dist-info" / "METADATA")
    apply_pending(tmp_path)  # pending нет — просто вернуть
    assert (live / "torch" / "__init__.py").read_text(encoding="utf-8") == "cpu"
    assert (live / "torch-2.5.1+cpu.dist-info").is_dir()
    assert not (tmp_path / "modules" / "python.old").exists()


def test_interrupted_merge_with_pending_ends_with_new(tmp_path):
    live, pend = modules_dir(tmp_path), pending_dir(tmp_path)
    _write(tmp_path / "modules" / "python.old" / "20261208-000000" / "torch" / "__init__.py", "cpu")
    _new_torch(pend)
    live.mkdir(parents=True, exist_ok=True)
    ensure_on_path(tmp_path)
    assert (live / "torch" / "__init__.py").read_text(encoding="utf-8") == "cuda"
    assert not pend.exists() and not (tmp_path / "modules" / "python.old").exists()


def test_worker_does_not_merge_and_api_reports_pending(tmp_path):
    _new_torch(pending_dir(tmp_path), mods=("t-pend",))
    register_module(ModuleSpec(id="t-pend", name="Ждёт", purpose="тест", imports=["cf_never_pend"], pip=["x"]))
    c = TestClient(create_app(tmp_path, start_worker=False, worker_mode=True))
    assert pending_dir(tmp_path).exists()            # воркер не переносит
    body = c.get("/api/modules").json()
    assert body["pending_restart"] == ["t-pend"]
    assert next(m for m in body["modules"] if m["id"] == "t-pend")["pending_restart"] is True
    create_app(tmp_path, start_worker=False)          # основное ядро — переносит
    assert not pending_dir(tmp_path).exists()
    assert (modules_dir(tmp_path) / "torch" / "__init__.py").exists()
