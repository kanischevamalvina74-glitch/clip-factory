"""Ветки для Linux: папка данных по умолчанию и инструкции установки модулей в собранном ядре."""
import shlex
import sys

from clipfactory import config, modules
from clipfactory.modules import ModuleSpec, _py_tag, install_instructions, python_candidates


def _linux(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("CLIPFACTORY_DATA", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))


def test_linux_data_dir_default(monkeypatch, tmp_path):
    _linux(monkeypatch, tmp_path)
    assert config.default_data_dir() == tmp_path / "ClipFactory"


def test_linux_data_dir_keeps_legacy_source_install(monkeypatch, tmp_path):
    _linux(monkeypatch, tmp_path)
    legacy = tmp_path / "clip-factory"
    legacy.mkdir()
    (legacy / "settings.json").write_text("{}", encoding="utf-8")
    assert config.default_data_dir() == legacy
    new = tmp_path / "ClipFactory"
    new.mkdir()
    (new / "settings.json").write_text("{}", encoding="utf-8")
    assert config.default_data_dir() == new


def test_linux_data_dir_env_override(monkeypatch, tmp_path):
    _linux(monkeypatch, tmp_path)
    monkeypatch.setenv("CLIPFACTORY_DATA", str(tmp_path / "x"))
    assert config.default_data_dir() == tmp_path / "x"


def test_linux_frozen_python_candidates(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    cands = python_candidates()
    assert cands[0] == [f"python{_py_tag()}"]
    assert ["py", f"-{_py_tag()}"] not in cands


def test_linux_frozen_install_instructions(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    data = tmp_path / "my data"
    spec = ModuleSpec(id="t", name="T", purpose="", imports=["t"],
                      pip_steps=[(["torch==2.6.0"], ["--index-url", "https://download.pytorch.org/whl/cpu"]),
                                 (["diffusers>=0.30,<1"], [])])
    ins = install_instructions(spec, data)
    target = modules.modules_dir(data)
    assert len(ins["commands"]) == 2
    argv = shlex.split(ins["commands"][1])
    assert argv[:5] == [f"python{_py_tag()}", "-m", "pip", "install", "--target"]
    assert argv[5] == str(target)
    assert argv[6] == "diffusers>=0.30,<1"
    assert "--index-url" in shlex.split(ins["commands"][0])
    text = " ".join(ins["steps"])
    assert "терминал" in text and "python.org" not in text
