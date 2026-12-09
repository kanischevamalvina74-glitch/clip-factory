"""Лишние *.dist-info после pip install --target: «cannot import name 'AuxRequest'» на Windows.

pip --target --upgrade заменяет папку torch/, но «torch-2.10.0+cpu.dist-info» от прежней CPU-версии
остаётся рядом с «torch-2.6.0+cu124.dist-info». importlib.metadata берёт первую по алфавиту (2.10),
transformers решает, что torch ≥ 2.9, и импортирует AuxRequest, которого в 2.6 нет.
"""
import importlib
import importlib.metadata as md
import os
import sys
import time
import types

import pytest

from clipfactory import modules as M
from clipfactory.live import vram
from clipfactory.live.api import TORCH_PIN
from clipfactory.live.vram import STALE_LIBS_MESSAGE, LiveUnavailable, broken_libs, raise_if_broken_libs
from clipfactory.modules import (
    TORCH_VERSION,
    Installer,
    PythonFinder,
    ModuleSpec,
    dist_snapshot,
    ensure_on_path,
    heal_dist_info,
    modules_dir,
    pending_dir,
    prune_dist_info,
    stale_dist_info,
)


def _write(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _dist(root, name, version, mtime=None, top_level=None):
    d = root / f"{name}-{version}.dist-info"
    _write(d / "METADATA", f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n\nописание\n")
    _write(d / "RECORD", "")
    if top_level:
        _write(d / "top_level.txt", top_level + "\n")
    if mtime is not None:
        os.utime(d, (mtime, mtime))
    return d


def _torch_files(root, version):
    _write(root / "torch" / "__init__.py", "from .version import __version__ as __version__\n")
    _write(root / "torch" / "version.py",
           f"from typing import Optional\n__all__ = ['__version__']\n__version__ = '{version}'\n")


def _names(root):
    return sorted(x.name for x in root.iterdir() if x.name.endswith(".dist-info"))


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")


# ---------- воспроизведение: две записи torch — метаданные врут ----------

def test_repro_two_torch_dist_infos_metadata_reports_newer(tmp_path):
    live = tmp_path / "python"
    _torch_files(live, "2.6.0+cu124")
    _dist(live, "torch", "2.10.0+cpu")
    _dist(live, "torch", "2.6.0+cu124")
    # Windows (NTFS) и большинство ФС отдают имена по алфавиту: «torch-2.10…» раньше «torch-2.6…»
    dists = sorted(md.distributions(path=[str(live)]), key=lambda d: d._path.name)  # noqa: SLF001
    assert [d.version for d in dists] == ["2.10.0+cpu", "2.6.0+cu124"]
    # после уборки остаётся одна — совпадающая с torch/version.py
    prune_dist_info(live)
    importlib.invalidate_caches()  # importlib.metadata кэширует список папки (новый процесс ядра — без кэша)
    assert [d.version for d in md.distributions(path=[str(live)])] == ["2.6.0+cu124"]


# ---------- выбор, какая запись остаётся ----------

def test_keeps_dist_matching_torch_version_py_even_if_older(tmp_path):
    live = tmp_path / "python"
    _torch_files(live, "2.6.0+cu124")
    now = time.time()
    _dist(live, "torch", "2.6.0+cu124", mtime=now - 3600)
    _dist(live, "torch", "2.10.0+cpu", mtime=now)  # новее по времени, но файлы — от 2.6
    stale = stale_dist_info(live)
    assert [d.name for d in stale] == ["torch-2.10.0+cpu.dist-info"]


def test_cpu_and_cuda_same_version_distinguished_by_local_tag(tmp_path):
    live = tmp_path / "python"
    _torch_files(live, "2.6.0+cu124")
    _dist(live, "torch", "2.6.0+cpu")
    _dist(live, "torch", "2.6.0+cu124")
    assert prune_dist_info(live) == ["torch-2.6.0+cpu.dist-info"]
    assert _names(live) == ["torch-2.6.0+cu124.dist-info"]


def test_version_from_init_and_top_level(tmp_path):
    live = tmp_path / "python"
    _write(live / "PIL" / "__init__.py", "x = 1\n")
    _write(live / "PIL" / "_version.py", '__version__ = "11.0.0"\n')
    now = time.time()
    _dist(live, "pillow", "11.0.0", mtime=now - 50, top_level="PIL")
    _dist(live, "pillow", "11.3.0", mtime=now, top_level="PIL")
    assert prune_dist_info(live) == ["pillow-11.3.0.dist-info"]


def test_fresh_wins_when_no_version_in_code(tmp_path):
    live = tmp_path / "python"
    _write(live / "nvidia" / "__init__.py", "")
    now = time.time()
    _dist(live, "nvidia_cublas_cu12", "12.8.4.1", mtime=now, top_level="nvidia")
    _dist(live, "nvidia_cublas_cu12", "12.4.5.8", mtime=now - 10, top_level="nvidia")
    # эта установка записала 12.4 (например, файлы перенесены с сохранением времени) — она и остаётся
    assert prune_dist_info(live, fresh={"nvidia_cublas_cu12-12.4.5.8.dist-info"}) == [
        "nvidia_cublas_cu12-12.8.4.1.dist-info"]


def test_newest_mtime_fallback(tmp_path):
    live = tmp_path / "python"
    now = time.time()
    _dist(live, "safetensors", "0.4.5", mtime=now - 100)
    _dist(live, "safetensors", "0.5.3", mtime=now)
    assert prune_dist_info(live) == ["safetensors-0.4.5.dist-info"]


def test_single_dist_infos_untouched_and_name_normalized(tmp_path):
    live = tmp_path / "python"
    _dist(live, "silero_stress", "1.5")
    _dist(live, "numpy", "2.1.0")
    (live / "Silero_Stress-1.4.egg-info").mkdir()
    _write(live / "Silero_Stress-1.4.egg-info" / "PKG-INFO", "Name: silero-stress\nVersion: 1.4\n")
    os.utime(live / "Silero_Stress-1.4.egg-info", (1, 1))
    # «Silero_Stress-1.4.egg-info» (регистр другой) и «silero_stress-1.5.dist-info» — один дистрибутив
    assert prune_dist_info(live) == ["Silero_Stress-1.4.egg-info"]
    assert _names(live) == ["numpy-2.1.0.dist-info", "silero_stress-1.5.dist-info"]


def test_prune_into_trash_cleans_trash(tmp_path):
    live = modules_dir(tmp_path)
    _torch_files(live, "2.6.0+cu124")
    _dist(live, "torch", "2.10.0+cpu")
    _dist(live, "torch", "2.6.0+cu124")
    assert prune_dist_info(live, M._trash_dir(tmp_path)) == ["torch-2.10.0+cpu.dist-info"]
    assert not M._trash_dir(tmp_path).exists()  # убранное удалено, пустая корзина не остаётся
    assert (live / "torch" / "version.py").exists()


# ---------- самолечение при запуске ----------

def test_heal_on_startup_via_ensure_on_path(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(sys, "path", list(sys.path))
    live = modules_dir(tmp_path)
    _torch_files(live, "2.6.0+cu124")
    _dist(live, "torch", "2.10.0+cpu")
    _dist(live, "torch", "2.6.0+cu124")
    with caplog.at_level("WARNING", logger="clipfactory.modules"):
        ensure_on_path(tmp_path)
    assert _names(live) == ["torch-2.6.0+cu124.dist-info"]
    assert "torch-2.10.0+cpu.dist-info" in caplog.text


def test_worker_mode_does_not_touch_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))
    live = modules_dir(tmp_path)
    _torch_files(live, "2.6.0+cu124")
    _dist(live, "torch", "2.10.0+cpu")
    _dist(live, "torch", "2.6.0+cu124")
    ensure_on_path(tmp_path, apply_pending_install=False)
    assert len(_names(live)) == 2  # воркеры рендера папку не меняют — это делает основное ядро


def test_heal_after_pending_apply(tmp_path, monkeypatch):
    """Старый перенос не трогал записи, которых нет в pending; heal доводит до одной на дистрибутив."""
    monkeypatch.setattr(sys, "path", list(sys.path))
    live, pend = modules_dir(tmp_path), pending_dir(tmp_path)
    _torch_files(live, "2.6.0+cu124")
    _dist(live, "torch", "2.10.0+cpu")
    _dist(live, "torch", "2.6.0+cu124")
    _write(pend / "diffusers" / "__init__.py", '__version__ = "0.43.0"\n')
    _dist(pend, "diffusers", "0.43.0")
    _write(pend / M.PENDING_MARK, '{"modules": ["live"]}')
    ensure_on_path(tmp_path)
    assert _names(live) == ["diffusers-0.43.0.dist-info", "torch-2.6.0+cu124.dist-info"]
    assert not pend.exists()


def test_heal_without_folder(tmp_path):
    assert heal_dist_info(tmp_path) == []


# ---------- уборка сразу после pip --target ----------

class PipProc:
    """«pip»: при запуске раскладывает файлы новой версии так же, как pip --target --upgrade."""

    def __init__(self, act, lines=("Successfully installed torch-2.6.0+cu124",), code=0):
        self.act, self._code = act, code
        self.stdout = iter(x + "\n" for x in lines)

    def wait(self):
        return self._code

    def kill(self):
        pass


def _installer(tmp_path, procs):
    argvs = []

    def popen(cmd, **kw):
        argvs.append(cmd)
        p = procs.pop(0)
        p.act(cmd[cmd.index("--target") + 1])
        return p

    return Installer(tmp_path, PythonFinder(lambda: ["py", "-3.12"]), popen=popen), argvs


def _pip_torch(version, mtime=None):
    def act(target):
        from pathlib import Path
        t = Path(target)
        _torch_files(t, version)  # папка torch/ заменена целиком
        _dist(t, "torch", version, mtime=mtime)  # новая запись; старая с другим именем осталась
    return act


def test_direct_install_prunes_old_cpu_torch_dist_info(tmp_path, linux, monkeypatch):
    monkeypatch.delitem(sys.modules, "torch", raising=False)
    live = modules_dir(tmp_path)
    _torch_files(live, "2.10.0+cpu")
    _dist(live, "torch", "2.10.0+cpu")  # модуль «PyTorch (CPU)» ставили раньше без закреплённой версии
    spec = ModuleSpec(id="t-live", name="Живые", purpose="тест", imports=["cf_never_x"],
                      pip_steps=[(["torch==2.6.0"], ["--index-url", "X"])])
    inst, argvs = _installer(tmp_path, [PipProc(_pip_torch("2.6.0+cu124"))])
    st = inst.start(spec, wait=True)
    assert argvs[0][argvs[0].index("--target") + 1] == str(live)
    assert _names(live) == ["torch-2.6.0+cu124.dist-info"]
    assert any("torch-2.10.0+cpu.dist-info" in x for x in st["log"])
    assert not M._trash_dir(tmp_path).exists()


def test_install_keeps_fresh_dist_even_if_mtime_older(tmp_path, linux, monkeypatch):
    """pip перенёс папку с прежним временем изменения: свежесть видна по «отпечатку», а не по времени."""
    monkeypatch.delitem(sys.modules, "torch", raising=False)
    live = modules_dir(tmp_path)
    now = time.time()
    _write(live / "nvidia" / "__init__.py", "")
    _dist(live, "nvidia_cudnn_cu12", "9.5.0", mtime=now)

    def act(target):
        from pathlib import Path
        _dist(Path(target), "nvidia_cudnn_cu12", "9.1.0.70", mtime=now - 1000)

    spec = ModuleSpec(id="t-n", name="n", purpose="тест", imports=["cf_never_x"], pip=["nvidia-cudnn-cu12==9.1.0.70"])
    inst, _ = _installer(tmp_path, [PipProc(act)])
    inst.start(spec, wait=True)
    assert _names(live) == ["nvidia_cudnn_cu12-9.1.0.70.dist-info"]


def test_staged_install_prunes_inside_pending(tmp_path, linux, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", types.ModuleType("torch"))  # torch занят → python.pending
    live, pend = modules_dir(tmp_path), pending_dir(tmp_path)
    _torch_files(live, "2.10.0+cpu")
    _dist(live, "torch", "2.10.0+cpu")
    # в pending уже ждёт другая версия torch от прошлого скачанного модуля
    _torch_files(pend, "2.10.0+cpu")
    _dist(pend, "torch", "2.10.0+cpu")
    _write(pend / M.PENDING_MARK, '{"modules": ["torch"]}')
    spec = ModuleSpec(id="t-live", name="Живые", purpose="тест", imports=["torch"], pip=["torch==2.6.0"])
    inst, argvs = _installer(tmp_path, [PipProc(_pip_torch("2.6.0+cu124"))])
    assert inst.start(spec, wait=True)["status"] == "restart"
    assert argvs[0][argvs[0].index("--target") + 1] == str(pend)
    assert _names(pend) == ["torch-2.6.0+cu124.dist-info"]
    assert _names(live) == ["torch-2.10.0+cpu.dist-info"]  # живая папка не тронута до перезапуска


def test_failed_pip_step_does_not_prune(tmp_path, linux, monkeypatch):
    monkeypatch.delitem(sys.modules, "torch", raising=False)
    live = modules_dir(tmp_path)
    _torch_files(live, "2.10.0+cpu")
    _dist(live, "torch", "2.10.0+cpu")
    spec = ModuleSpec(id="t-f", name="f", purpose="тест", imports=["cf_never_x"], pip=["torch==2.6.0"])
    inst, _ = _installer(tmp_path, [PipProc(lambda t: _dist(__import__("pathlib").Path(t), "torch", "2.6.0"),
                                            lines=["ERROR: no space"], code=1)])
    assert inst.start(spec, wait=True)["status"] == "error"
    assert len(_names(live)) == 2  # уборку доделает запуск ядра


def test_snapshot_lists_only_metadata(tmp_path):
    _write(tmp_path / "torch" / "__init__.py")
    _dist(tmp_path, "torch", "2.6.0")
    assert list(dist_snapshot(tmp_path)) == ["torch-2.6.0.dist-info"]


# ---------- одна версия torch у обоих модулей ----------

def test_cpu_torch_module_pinned_to_live_version():
    cpu = next(s for s in M.registered() if s.id == "torch")
    live = next(s for s in M.registered() if s.id == "live")
    assert cpu.pip == [f"torch=={TORCH_VERSION}"] == [TORCH_PIN]
    assert "https://download.pytorch.org/whl/cpu" in cpu.pip_extra_args
    live_torch = {p for pkgs, _ in live.pip_steps for p in pkgs if p.startswith("torch")}
    assert live_torch == {TORCH_PIN}


def test_voice_hints_name_pinned_torch():
    from clipfactory import myvoice, silero
    assert f"torch=={TORCH_VERSION}" in silero.TORCH_HINT
    assert f"torch=={TORCH_VERSION}" in myvoice.CLONE_HINT


# ---------- понятная ошибка вместо «cannot import name 'AuxRequest'» ----------

AUX = ImportError("cannot import name 'AuxRequest' from 'torch.nn.attention.flex_attention' "
                  "(C:\\CF Test\\data\\modules\\python\\torch\\nn\\attention\\flex_attention.py)")


def test_broken_libs_detects_aux_request_and_chains():
    assert broken_libs(AUX)
    try:
        try:
            raise AUX
        except ImportError as e:
            raise RuntimeError("Failed to import transformers.models.clip.modeling_clip") from e
    except RuntimeError as wrapped:
        assert broken_libs(wrapped)
    assert broken_libs(ImportError("cannot import name 'foo' from 'torch._C'"))
    assert not broken_libs(ModuleNotFoundError("No module named 'diffusers'"))
    assert not broken_libs(RuntimeError("CUDA out of memory"))


def test_raise_if_broken_libs():
    with pytest.raises(LiveUnavailable, match="Перезапустите Clip Factory"):
        raise_if_broken_libs(AUX)
    raise_if_broken_libs(ValueError("другое"))  # не трогает
    assert "«Живые сцены»" in STALE_LIBS_MESSAGE


def test_load_libs_reports_version_mismatch(monkeypatch):
    def imp(name):
        if name == "transformers":
            raise AUX
        return types.ModuleType(name)

    monkeypatch.setattr(vram.importlib, "import_module", imp)
    with pytest.raises(LiveUnavailable) as ei:
        vram.load_libs()
    assert str(ei.value) == STALE_LIBS_MESSAGE


def test_local_sd_generate_turns_aux_error_into_live_unavailable(tmp_path):
    from clipfactory.live import local_sd
    from clipfactory.live.local_sd import LocalSD, StillJob

    sd = LocalSD.__new__(LocalSD)
    sd._l = lambda: types.SimpleNamespace(torch=types.SimpleNamespace(load=lambda p: None))
    sd._plan = lambda: [(False, "none")]

    def boom(*a, **k):
        raise AUX

    sd._load = boom
    orig_free = local_sd.free
    local_sd.free = lambda *a, **k: None
    try:
        with pytest.raises(LiveUnavailable, match="не сходятся по версиям"):
            sd.generate([StillJob(0, "p", "n", 1, tmp_path / "a.png")], None)
    finally:
        local_sd.free = orig_free
