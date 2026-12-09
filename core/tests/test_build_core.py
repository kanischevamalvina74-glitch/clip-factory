"""packaging/build_core.py: раскладка ffmpeg для Linux (AppImage) без сети."""
import importlib.util
import io
import os
import tarfile
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "build_core", Path(__file__).resolve().parents[2] / "packaging" / "build_core.py"
)
bc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bc)


def _fake_tar() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as t:
        for name, data in (("ffmpeg-n8.1-latest-linux64-gpl-8.1/bin/ffmpeg", b"\x7fELF ffmpeg"),
                           ("ffmpeg-n8.1-latest-linux64-gpl-8.1/bin/ffprobe", b"\x7fELF ffprobe"),
                           ("ffmpeg-n8.1-latest-linux64-gpl-8.1/LICENSE.txt", b"GPLv3")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_fetch_ffmpeg_linux(monkeypatch, tmp_path):
    payload = _fake_tar()

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    seen = []
    monkeypatch.setattr(bc.urllib.request, "urlopen", lambda url, timeout: seen.append(url) or Resp(payload))
    monkeypatch.setattr(bc, "OUT", tmp_path)
    monkeypatch.setattr(bc.sys, "platform", "linux")
    bc.fetch_ffmpeg()
    assert seen == [bc.FFMPEG_URL_LINUX]
    exe = tmp_path / "bin" / "ffmpeg"
    assert exe.read_bytes() == b"\x7fELF ffmpeg"
    assert not (tmp_path / "bin" / "ffprobe").exists()
    if os.name == "posix":
        assert os.access(exe, os.X_OK)
    assert (tmp_path / "licenses" / "FFMPEG-LICENSE-GPLv3.txt").read_bytes() == b"GPLv3"
    src = (tmp_path / "licenses" / "FFMPEG-SOURCE.txt").read_text(encoding="utf-8")
    assert "linux64" in src and "GPL v3" in src
