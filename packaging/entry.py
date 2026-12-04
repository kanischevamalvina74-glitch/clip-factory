"""Точка входа собранного ядра (clipfactory-core.exe, PyInstaller one-dir).

Piper сюда НЕ входит: он собран отдельной программой piper.exe (packaging/piper.spec,
лицензия GPLv3) и вызывается ядром как внешний процесс, как и ffmpeg.exe.

Режимы:
    clipfactory-core.exe                 — HTTP-ядро на 127.0.0.1:8790
    clipfactory-core.exe --selftest      — проверка, что всё нужное упаковано
    clipfactory-core.exe --try-import torch [ПАПКА_МОДУЛЕЙ]
                                         — проверить, что модуль из папки модулей
                                           (pip install --target) импортируется в собранном exe

Переменные окружения от оболочки Tauri:
    CLIPFACTORY_DATA        — папка данных пользователя
    CLIPFACTORY_PORT        — порт (по умолчанию 8790)
    CLIPFACTORY_PARENT_PID  — PID оболочки; ядро завершается, если оболочка исчезла
"""
from __future__ import annotations

import os
import sys
import threading


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass


def _watch_parent(pid: int) -> None:
    """Если оболочка упала или её убили, ядро не должно висеть и держать порт."""
    if sys.platform.startswith("win"):
        import ctypes

        SYNCHRONIZE = 0x00100000
        INFINITE = 0xFFFFFFFF
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            return
        kernel32.WaitForSingleObject(handle, INFINITE)
        os._exit(0)
    else:
        import time

        while True:
            time.sleep(2)
            try:
                os.kill(pid, 0)
            except OSError:
                os._exit(0)


def _selftest() -> int:
    import importlib.util
    import shutil

    ok = True
    for name in ("fastapi", "uvicorn", "PIL", "multipart", "numpy", "cv2", "silero_stress", "clipfactory.main"):
        found = importlib.util.find_spec(name) is not None
        print(f"{name}: {'ok' if found else 'НЕТ'}")
        ok &= found
    import importlib

    for name in ("numpy", "cv2"):  # реально импортируем: нативные библиотеки должны загрузиться
        try:
            mod = importlib.import_module(name)
            print(f"import {name}: ok {getattr(mod, '__version__', '')}")
        except Exception as e:  # noqa: BLE001
            print(f"import {name}: НЕТ ({type(e).__name__}: {e})")
            ok = False
    from clipfactory.config import DEFAULT_FONT

    print(f"font: {'ok' if DEFAULT_FONT.is_file() else 'НЕТ'} {DEFAULT_FONT}")
    ok &= DEFAULT_FONT.is_file()
    print(f"ffmpeg on PATH: {shutil.which('ffmpeg') or 'нет (будет imageio-ffmpeg)'}")
    print(f"piper on PATH: {shutil.which('piper') or 'нет'}")
    return 0 if ok else 1


def _try_import(name: str, folder: str | None) -> int:
    import importlib

    if folder:
        sys.path.append(folder)
    try:
        mod = importlib.import_module(name)
    except Exception as e:  # noqa: BLE001
        print(f"{name}: ошибка импорта: {type(e).__name__}: {e}")
        return 1
    print(f"{name}: ok {getattr(mod, '__version__', '')} из {getattr(mod, '__file__', '?')}")
    return 0


def main() -> int:
    _utf8_stdio()
    argv = sys.argv[1:]
    if argv[:1] == ["--selftest"]:
        return _selftest()
    if argv[:1] == ["--try-import"] and len(argv) >= 2:
        return _try_import(argv[1], argv[2] if len(argv) > 2 else None)

    parent = os.environ.get("CLIPFACTORY_PARENT_PID")
    if parent and parent.isdigit():
        threading.Thread(target=_watch_parent, args=(int(parent),), daemon=True).start()

    import logging

    import uvicorn

    from clipfactory.main import create_app

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    port = int(os.environ.get("CLIPFACTORY_PORT", "8790"))
    logging.getLogger("clipfactory").info(
        "Clip Factory core: data=%s port=%s", os.environ.get("CLIPFACTORY_DATA", "(по умолчанию)"), port)
    # log_config=None: у uvicorn свой dictConfig ломается без консоли; пишем через basicConfig.
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="info", log_config=None)
    return 0


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    sys.exit(main())
