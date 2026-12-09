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


def test_linux_appimage(tmp_path):
    appimage = tmp_path / "appimage"
    appimage.mkdir()
    (appimage / "Clip Factory_0.2.0_amd64.AppImage").write_bytes(b"elf")
    (appimage / "Clip Factory_0.2.0_amd64.AppImage.sig").write_text("LSIG\n", encoding="utf-8")
    data = mlj.build(appimage, "v0.2.0", "o/r", tmp_path / "out", platform="linux-x86_64")
    lin = data["platforms"]["linux-x86_64"]
    assert lin["signature"] == "LSIG"
    assert lin["url"] == "https://github.com/o/r/releases/download/v0.2.0/ClipFactory_0.2.0_amd64.AppImage"
    assert (tmp_path / "out" / "ClipFactory_0.2.0_amd64.AppImage.sig").is_file()
    assert list(data["platforms"]) == ["linux-x86_64"]


def test_merge_keeps_other_platform_same_version(tmp_path):
    nsis = tmp_path / "nsis"
    nsis.mkdir()
    (nsis / "Clip Factory_0.2.0_x64-setup.exe").write_bytes(b"exe")
    (nsis / "Clip Factory_0.2.0_x64-setup.exe.sig").write_text("WSIG", encoding="utf-8")
    win = mlj.build(nsis, "v0.2.0", "o/r", tmp_path / "w", "заметки")
    appimage = tmp_path / "appimage"
    appimage.mkdir()
    (appimage / "Clip Factory_0.2.0_amd64.AppImage").write_bytes(b"elf")
    (appimage / "Clip Factory_0.2.0_amd64.AppImage.sig").write_text("LSIG", encoding="utf-8")
    both = mlj.build(appimage, "v0.2.0", "o/r", tmp_path / "l", platform="linux-x86_64",
                     merge=tmp_path / "w" / "latest.json")
    assert both["platforms"]["windows-x86_64"] == win["platforms"]["windows-x86_64"]
    assert both["platforms"]["linux-x86_64"]["signature"] == "LSIG"
    assert both["notes"] == "заметки"


def test_merge_drops_other_version(tmp_path):
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"version": "0.1.0", "platforms": {"windows-x86_64": {"url": "x", "signature": "s"}}}))
    (tmp_path / "Clip Factory_0.2.0_amd64.AppImage").write_bytes(b"elf")
    (tmp_path / "Clip Factory_0.2.0_amd64.AppImage.sig").write_text("LSIG", encoding="utf-8")
    data = mlj.build(tmp_path, "v0.2.0", "o/r", tmp_path / "out", platform="linux-x86_64", merge=old)
    assert list(data["platforms"]) == ["linux-x86_64"]


def test_cli_compatible_with_windows_workflow(tmp_path, capsys):
    (tmp_path / "Clip Factory_0.3.0_x64-setup.exe").write_bytes(b"exe")
    (tmp_path / "Clip Factory_0.3.0_x64-setup.exe.sig").write_text("S", encoding="utf-8")
    mlj.main([str(tmp_path), "v0.3.0", "o/r", str(tmp_path / "out")])
    assert "windows-x86_64" in json.loads((tmp_path / "out" / "latest.json").read_text(encoding="utf-8"))["platforms"]


def test_unknown_platform(tmp_path):
    with pytest.raises(SystemExit, match="платформа"):
        mlj.build(tmp_path, "v0.2.0", "o/r", tmp_path / "out", platform="darwin-aarch64")
