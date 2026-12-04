# -*- mode: python ; coding: utf-8 -*-
# PyInstaller one-dir сборка ядра Clip Factory: python packaging/build_core.py
# Результат: build/desktop/core/clipfactory-core.exe + _internal/ (идёт в установщик как ресурс).
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent
CORE = ROOT / "core"

# Piper (GPLv3) сюда не входит: он собирается отдельно (piper.spec) и вызывается как процесс.
datas, binaries, hiddenimports = [], [], []
# Данные пакета (шрифты, каталоги) берём прямо из исходников: все не-.py файлы.
for f in (CORE / "clipfactory").rglob("*"):
    if f.is_file() and f.suffix not in (".py", ".pyc") and "__pycache__" not in f.parts:
        datas.append((str(f), str(f.parent.relative_to(CORE))))
# Все модули пакета, включая те, что импортируются лениво (другие ветки добавляют свои).
for f in (CORE / "clipfactory").rglob("*.py"):
    rel = f.relative_to(CORE).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    if parts and "tests" not in parts:
        hiddenimports.append(".".join(parts))
hiddenimports += collect_submodules("uvicorn")
hiddenimports += ["multipart", "python_multipart"]

# Вся стандартная библиотека Python: дополнительные модули (PyTorch и др.) ставятся потом
# в папку модулей через pip --target, а stdlib туда не доставить — она должна быть в exe.
import sys as _sys

_SKIP_STDLIB = {"tkinter", "turtle", "turtledemo", "idlelib", "test", "lib2to3", "ensurepip", "venv",
                "pydoc_data", "this", "antigravity", "__phello__", "_tkinter", "msilib", "nturl2path"}
for _name in sorted(_sys.stdlib_module_names):
    if _name in _SKIP_STDLIB or _name.startswith("_test"):
        continue
    hiddenimports.append(_name)
    hiddenimports += collect_submodules(_name, filter=lambda n: ".test" not in n and "idle_test" not in n)

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(CORE)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "torch", "mediapipe", "piper", "piper_tts", "onnxruntime",
              # ffmpeg.exe кладётся рядом отдельно (build/desktop/bin), запасной imageio-ffmpeg не нужен.
              "imageio_ffmpeg", "numpy", "matplotlib", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="clipfactory-core",
    # Консольное приложение, но оболочка запускает его со скрытой консолью
    # (CREATE_NO_WINDOW). Так ffmpeg и piper, запущенные ядром, наследуют
    # скрытую консоль и не мигают чёрными окнами.
    console=True,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="core")
