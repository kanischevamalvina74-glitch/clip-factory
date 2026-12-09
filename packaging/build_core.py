"""Собирает ядро в папку для установщика и подкладывает ffmpeg и лицензии.

    python packaging/build_core.py            # ядро и piper (PyInstaller one-dir)
    python packaging/build_core.py --ffmpeg   # + скачать ffmpeg (сборка BtbN GPL static: win64 или linux64)

Работает на Windows и Linux (x86_64): PyInstaller собирает под ту систему, на которой запущен.
На Linux файлы без .exe (clipfactory-core, piper, ffmpeg). ffmpeg в AppImage кладётся из bin/,
в .deb — нет (там зависимость от системного пакета ffmpeg, см. desktop/linux-deb.conf.json).

Раскладка (все пути в .gitignore):
    build/desktop/core/      clipfactory-core(.exe) и _internal/
    build/desktop/piper/     piper(.exe) и _internal/ (Piper, GPLv3, отдельная программа)
    build/desktop/bin/       ffmpeg(.exe)
    build/desktop/licenses/  тексты лицензий сторонних компонентов
"""
from __future__ import annotations

import argparse
import io
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "desktop"
WORK = ROOT / "build" / "pyinstaller"

# Стабильная ветка ffmpeg 8.1 от BtbN (статическая, GPL: нужен libx264 для H.264).
FFMPEG_URL = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-n8.1-latest-win64-gpl-8.1.zip"
FFMPEG_URL_LINUX = ("https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
                    "ffmpeg-n8.1-latest-linux64-gpl-8.1.tar.xz")


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def pyinstaller(spec: str, name: str, exe_name: str) -> None:
    target = OUT / name
    if target.exists():
        shutil.rmtree(target)
    OUT.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", str(ROOT / "packaging" / spec),
         "--noconfirm", "--distpath", str(OUT), "--workpath", str(WORK / name)],
        cwd=ROOT, check=True,
    )
    exe = target / (exe_name + (".exe" if sys.platform == "win32" else ""))
    if not exe.exists():
        sys.exit(f"Нет {exe}")
    if sys.platform != "win32":
        exe.chmod(0o755)  # бит запуска должен дойти до .deb/AppImage (ресурсы Tauri копируются с правами)
    print(f"Собрано: {exe}")


def build_core() -> None:
    pyinstaller("clipfactory-core.spec", "core", "clipfactory-core")


def build_piper() -> None:
    pyinstaller("piper.spec", "piper", "piper")


def _ffmpeg_source_note(url: str, build: str, exe: str) -> str:
    return (
        f"{exe} — сборка BtbN FFmpeg-Builds ({build}, GPL, static), ветка 8.1.\n"
        f"Загружено из: {url}\n"
        "Исходный код FFmpeg: https://ffmpeg.org/download.html и https://git.ffmpeg.org/ffmpeg.git\n"
        "Скрипты сборки: https://github.com/BtbN/FFmpeg-Builds\n"
        "Лицензия: GNU GPL v3 (сборка включает libx264 и другие GPL-библиотеки).\n"
        f"{exe} — отдельная программа, Clip Factory вызывает её как внешний процесс.\n"
    )


def fetch_ffmpeg_linux() -> None:
    """Статический ffmpeg для AppImage (BtbN linux64: glibc >= 2.28, то есть Ubuntu 20.04+ и новее)."""
    bin_dir = OUT / "bin"
    lic_dir = OUT / "licenses"
    bin_dir.mkdir(parents=True, exist_ok=True)
    lic_dir.mkdir(parents=True, exist_ok=True)
    print(f"Скачиваю {FFMPEG_URL_LINUX}")
    with urllib.request.urlopen(FFMPEG_URL_LINUX, timeout=600) as r:
        data = r.read()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as t:
        members = {m.name: m for m in t.getmembers() if m.isfile()}
        exe = next(n for n in members if n.endswith("/bin/ffmpeg"))
        src = t.extractfile(members[exe])
        assert src is not None
        (bin_dir / "ffmpeg").write_bytes(src.read())
        lic = next((n for n in members if n.endswith("/LICENSE.txt")), None)
        if lic:
            f = t.extractfile(members[lic])
            if f is not None:
                (lic_dir / "FFMPEG-LICENSE-GPLv3.txt").write_bytes(f.read())
    (bin_dir / "ffmpeg").chmod(0o755)
    (lic_dir / "FFMPEG-SOURCE.txt").write_text(
        _ffmpeg_source_note(FFMPEG_URL_LINUX, "linux64", "bin/ffmpeg"), encoding="utf-8")
    print(f"ffmpeg: {bin_dir / 'ffmpeg'} ({(bin_dir / 'ffmpeg').stat().st_size // 2**20} МБ)")


def fetch_ffmpeg() -> None:
    if is_linux():
        fetch_ffmpeg_linux()
        return
    bin_dir = OUT / "bin"
    lic_dir = OUT / "licenses"
    bin_dir.mkdir(parents=True, exist_ok=True)
    lic_dir.mkdir(parents=True, exist_ok=True)
    print(f"Скачиваю {FFMPEG_URL}")
    with urllib.request.urlopen(FFMPEG_URL, timeout=600) as r:
        data = r.read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        exe = next(n for n in names if n.endswith("/bin/ffmpeg.exe"))
        (bin_dir / "ffmpeg.exe").write_bytes(z.read(exe))
        lic = next((n for n in names if n.endswith("/LICENSE.txt")), None)
        if lic:
            (lic_dir / "FFMPEG-LICENSE-GPLv3.txt").write_bytes(z.read(lic))
    (lic_dir / "FFMPEG-SOURCE.txt").write_text(_ffmpeg_source_note(FFMPEG_URL, "win64", "ffmpeg.exe"),
                                               encoding="utf-8")
    print(f"ffmpeg: {bin_dir / 'ffmpeg.exe'} ({(bin_dir / 'ffmpeg.exe').stat().st_size // 2**20} МБ)")


def copy_licenses() -> None:
    lic_dir = OUT / "licenses"
    lic_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "THIRD_PARTY_LICENSES.md", lic_dir / "THIRD_PARTY_LICENSES.md")
    shutil.copy2(ROOT / "LICENSE", lic_dir / "CLIP-FACTORY-LICENSE.txt")
    if (ROOT / "MUSIC_LICENSES.md").exists():
        shutil.copy2(ROOT / "MUSIC_LICENSES.md", lic_dir / "MUSIC_LICENSES.md")
    font_lic = ROOT / "core" / "clipfactory" / "fonts" / "OFL.txt"
    if font_lic.exists():
        shutil.copy2(font_lic, lic_dir / "MONTSERRAT-OFL.txt")
    try:
        import piper_tts  # noqa: F401
        dist = Path(piper_tts.__file__).resolve().parent.parent
        for cand in dist.glob("piper_tts-*.dist-info/licenses/COPYING"):
            shutil.copy2(cand, lic_dir / "PIPER-COPYING-GPLv3.txt")
            break
    except ImportError:
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ffmpeg", action="store_true", help="скачать статический ffmpeg (Windows или Linux x86_64)")
    ap.add_argument("--skip-core", action="store_true")
    ap.add_argument("--skip-piper", action="store_true")
    a = ap.parse_args()
    if not a.skip_core:
        build_core()
    if not a.skip_piper:
        build_piper()
    if a.ffmpeg:
        fetch_ffmpeg()
    copy_licenses()


if __name__ == "__main__":
    main()
