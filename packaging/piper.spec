# -*- mode: python ; coding: utf-8 -*-
# PyInstaller one-dir сборка Piper (piper-tts, GPLv3) как отдельной программы piper.exe.
# Результат: build/desktop/piper/piper.exe + _internal/ (голоса .onnx сюда не входят).
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parent

datas, binaries, hiddenimports = [], [], []
for pkg in ("piper_tts", "onnxruntime"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(ROOT / "packaging" / "piper_entry.py")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "torch", "matplotlib", "IPython", "pytest", "flask", "piper_tts.train",
              "onnxruntime.quantization", "onnxruntime.transformers", "onnxruntime.tools", "onnx"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="piper", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="piper")
