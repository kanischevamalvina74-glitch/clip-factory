import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "make_latest_json", Path(__file__).resolve().parents[2] / "packaging" / "make_latest_json.py"
)
mlj = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mlj)


def test_latest_json(tmp_path):
    nsis = tmp_path / "nsis"
    nsis.mkdir()
    (nsis / "Clip Factory_0.2.0_x64-setup.exe").write_bytes(b"exe")
    (nsis / "Clip Factory_0.2.0_x64-setup.exe.sig").write_text("SIG\n", encoding="utf-8")
    out = tmp_path / "out"
    data = mlj.build(nsis, "v0.2.0", "o/r", out, "заметки")
    assert data["version"] == "0.2.0"
    win = data["platforms"]["windows-x86_64"]
    assert win["signature"] == "SIG"
    assert win["url"] == "https://github.com/o/r/releases/download/v0.2.0/ClipFactory_0.2.0_x64-setup.exe"
    assert (out / "ClipFactory_0.2.0_x64-setup.exe").read_bytes() == b"exe"
    assert json.loads((out / "latest.json").read_text(encoding="utf-8"))["notes"] == "заметки"


def test_no_signature_fails(tmp_path):
    (tmp_path / "Clip Factory_0.2.0_x64-setup.exe").write_bytes(b"exe")
    with pytest.raises(SystemExit, match="подписи"):
        mlj.build(tmp_path, "v0.2.0", "o/r", tmp_path / "out")


def test_wrong_version_fails(tmp_path):
    (tmp_path / "Clip Factory_0.1.0_x64-setup.exe").write_bytes(b"exe")
    with pytest.raises(SystemExit, match="0.2.0"):
        mlj.build(tmp_path, "v0.2.0", "o/r", tmp_path / "out")
