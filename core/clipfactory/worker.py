"""Отдельный процесс рендера: `python -m clipfactory worker [--threads N] [--kinds full,preview] [--data DIR]`.

Для веб-версии и мощных машин: сервер API запускается с CLIPFACTORY_EXTERNAL_WORKERS=1 (свой воркер не стартует),
а рендер ведут один или несколько таких процессов с общей папкой данных. Задачи разбираются атомарно, держатся
арендой с пульсом; задачи упавшего воркера возвращаются в очередь (после 3 обрывов подряд — ошибка).

Остановка: Ctrl+C, SIGTERM (на Windows — Ctrl+Break) — воркер перестаёт брать задачи и дорендеривает текущие; повторный сигнал —
выход сразу (текущие задачи вернутся в очередь, когда истечёт аренда).
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import socket
import sys
import threading
import uuid
from pathlib import Path
from typing import Optional

log = logging.getLogger("clipfactory.worker")
KINDS = ("full", "preview")


def parse(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="python -m clipfactory worker", description="Воркер рендера Clip Factory")
    ap.add_argument("--data", help="папка данных (по умолчанию CLIPFACTORY_DATA или папка приложения)")
    ap.add_argument("--threads", type=int, default=None, help="рендеров одновременно (по умолчанию "
                                                                "CLIPFACTORY_RENDER_THREADS или 1)")
    ap.add_argument("--kinds", default="", help="только эти задачи: full, preview (через запятую)")
    ap.add_argument("--id", default="", help="постоянный id воркера; по умолчанию — имя машины и случайный хвост")
    a = ap.parse_args(argv)
    kinds = [k.strip() for k in a.kinds.split(",") if k.strip()]
    bad = [k for k in kinds if k not in KINDS]
    if bad:
        ap.error(f"неизвестный вид задач: {', '.join(bad)}")
    a.kinds = kinds or None
    if a.threads is not None and not 1 <= a.threads <= 8:
        ap.error("--threads: от 1 до 8")
    return a


def main(argv: Optional[list[str]] = None, stop: Optional[threading.Event] = None) -> int:
    from .main import create_app, render_threads

    a = parse(list(sys.argv[2:] if argv is None else argv))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = create_app(Path(a.data) if a.data else None, start_worker=False, worker_mode=True)
    wid = a.id or f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:4]}"
    threads = a.threads or render_threads()
    store = app.state.store
    if a.id:
        store.release(wid)
    stop = stop or threading.Event()
    hits = [0]

    def on_signal(*_: object) -> None:
        hits[0] += 1
        if hits[0] > 1:
            log.warning("второй сигнал — выхожу сразу")
            store.worker_gone(wid)
            os._exit(130)
        log.info("останавливаюсь: новые задачи не беру, дорендериваю текущие")
        stop.set()
        app.state.wake.set()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, on_signal)
        signal.signal(signal.SIGTERM, on_signal)
        if hasattr(signal, "SIGBREAK"):  # Windows: Ctrl+Break — мягкая остановка (SIGTERM там убивает сразу)
            signal.signal(signal.SIGBREAK, on_signal)
    log.info("воркер %s: потоков %d, задачи %s", wid, threads, ",".join(a.kinds or KINDS))
    ts = app.state.work(wid, stop, threads=threads, kinds=a.kinds)
    for t in ts:
        while t.is_alive():
            t.join(0.5)
            if stop.is_set():
                app.state.wake.set()
    store.worker_gone(wid)
    log.info("воркер %s остановлен", wid)
    return 0
