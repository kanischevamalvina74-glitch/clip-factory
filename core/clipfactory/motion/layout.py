"""Раскладка готового ролика для слоя «Моушн» без изменения сигнатуры render_video.

render_video зовёт report(durations, spans, timed) один раз — до рисования кадров. Кто хочет
получить раскладку (run_job в main.py), оборачивает вызов рендера в ``with capture(cb):``.
Контекстная переменная своя у каждого потока/задачи, поэтому параллельные рендеры не путаются.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable, Iterator, Optional

LayoutCb = Callable[[list, list, dict], None]
_CB: ContextVar[Optional[LayoutCb]] = ContextVar("cf_motion_layout", default=None)


@contextmanager
def capture(cb: LayoutCb) -> Iterator[None]:
    token = _CB.set(cb)
    try:
        yield
    finally:
        _CB.reset(token)


def report(durations, spans, timed) -> None:
    cb = _CB.get()
    if cb is not None:
        cb(list(durations), list(spans), dict(timed or {}))
