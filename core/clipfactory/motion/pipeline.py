"""«Моушн» в рендере ролика: готов ли движок, слой поверх готового видео, пример на 3 секунды.

Ядро без модуля работает как раньше: check() возвращает (None, причина), и run_job собирает
ролик обычным способом, а причину показывает подсказкой у задачи.
"""
from __future__ import annotations

import logging
import os
import tempfile
import threading
from pathlib import Path
from typing import Callable, Optional, Sequence

from ..config import MotionSettings, Settings
from ..edit import ProjectEdit
from ..script import Script
from .composite import alpha_format, overlay, preview_over_color
from .engines import NodeFinder, engine_status
from .plan import build_plan, sample_plan
from .render import EngineJob, MotionCancelled, render_layer

log = logging.getLogger("clipfactory.motion")

ENGINE_LABEL = {"hyperframes": "HyperFrames", "remotion": "Remotion"}


class Motion:
    """Состояние «Моушн» в процессе ядра: поиск Node, проверка движка, рендер слоя."""

    def __init__(self, data_dir: Path, finder: Optional[NodeFinder] = None,
                 render: Callable[..., Path] = render_layer):
        self.data_dir = Path(data_dir)
        self.finder = finder or NodeFinder()
        self._render = render
        self._test_lock = threading.Lock()
        self._test: dict = {"status": "idle", "progress": 0.0, "error": None, "engine": None, "seconds": None}

    # ---------- статус ----------
    def status(self, ms: MotionSettings, refresh: bool = False) -> dict:
        node = self.finder.get(refresh=refresh)
        engines = [engine_status(self.data_dir, e, node, ms.browser_path) for e in ("hyperframes", "remotion")]
        cur = next((e for e in engines if e["id"] == ms.engine), None)
        reason = "«Моушн» выключен в настройках." if ms.engine == "off" else (cur or {}).get("reason")
        return {"engine": ms.engine, "engines": engines, "ready": bool(cur and cur["ready"]), "reason": reason,
                "node": None if node is None else ".".join(map(str, node.version))}

    def check(self, settings: Settings, edit: ProjectEdit) -> tuple[Optional[str], Optional[str]]:
        """(движок, None) — можно рисовать; (None, причина) — ролик без «Моушн»; (None, None) — не включён."""
        if not edit.motion.enabled:
            return None, None
        ms = settings.motion
        if ms.engine == "off":
            return None, "«Моушн» выключен в настройках — ролик собран без него."
        st = self.status(ms)
        if not st["ready"]:
            return None, f"«Моушн» ({ENGINE_LABEL[ms.engine]}) недоступен: {st['reason']} Ролик собран без него."
        return ms.engine, None

    def job(self, settings: Settings, engine: str) -> EngineJob:
        node = self.finder.get()
        assert node is not None
        st = engine_status(self.data_dir, engine, node, settings.motion.browser_path)
        return EngineJob(engine=engine, node=node, data_dir=self.data_dir, browser=st["browser_path"],
                         quality=settings.motion.quality)

    # ---------- рендер ролика ----------
    def apply(self, engine: str, settings: Settings, script: Script, edit: ProjectEdit, video: Path,
              durations: Sequence[float], spans: Sequence[tuple[int, float, float]], timed: Optional[dict],
              fps: int, progress: Optional[Callable[[float], None]] = None,
              cancel: Callable[[], bool] = lambda: False) -> Path:
        """Рисует слой по раскладке готового рендера и накладывает его на video (файл заменяется)."""
        plan = build_plan(script, edit, settings.brand, durations, spans, timed, fps=min(int(fps), 30))
        job = self.job(settings, engine)
        fmt = alpha_format()
        with tempfile.TemporaryDirectory(prefix="cf_motion_") as tmp:
            tmpd = Path(tmp)
            layer = self._render(plan, job, tmpd, fmt,
                                 progress=(lambda f: progress(0.9 * f)) if progress else None, cancel=cancel)
            if cancel():
                raise MotionCancelled()
            # рядом с роликом, а не во временной папке: os.replace не переносит файл между дисками
            mixed = Path(video).with_name(Path(video).stem + ".motion.tmp.mp4")
            try:
                overlay(Path(video), layer, mixed, fmt)
                os.replace(mixed, video)
            finally:
                mixed.unlink(missing_ok=True)
        if progress:
            progress(1.0)
        return Path(video)

    # ---------- пример на 3 секунды (кнопка «Проверить») ----------
    def test_state(self) -> dict:
        with self._test_lock:
            return dict(self._test)

    def test_video(self) -> Path:
        return self.data_dir / "motion" / "test.mp4"

    def start_test(self, settings: Settings, wait: bool = False) -> dict:
        ms = settings.motion
        if ms.engine == "off":
            raise RuntimeError("Выберите движок «Моушн» в настройках.")
        st = self.status(ms, refresh=True)
        if not st["ready"]:
            raise RuntimeError(st["reason"] or "Движок не готов")
        with self._test_lock:
            if self._test["status"] == "running":
                raise RuntimeError("Пример уже рисуется")
            self._test = {"status": "running", "progress": 0.0, "error": None, "engine": ms.engine, "seconds": None}

        def run() -> None:
            import time
            t0 = time.monotonic()
            try:
                out = self.test_video()
                out.parent.mkdir(parents=True, exist_ok=True)
                fmt = alpha_format()
                with tempfile.TemporaryDirectory(prefix="cf_motion_test_") as tmp:
                    job = self.job(settings, ms.engine)

                    def cb(f: float) -> None:
                        with self._test_lock:
                            self._test["progress"] = round(0.95 * f, 3)
                    try:
                        layer = self._render(sample_plan(settings.brand), job, Path(tmp), fmt, progress=cb)
                    except Exception:
                        log.warning("motion test failed; engine log tail:\n%s", "\n".join(job.log[-20:]))
                        raise
                    preview_over_color(layer, out, fmt, settings.brand.background2)
                with self._test_lock:
                    self._test.update(status="done", progress=1.0, seconds=round(time.monotonic() - t0, 1))
            except Exception as e:  # noqa: BLE001 — причину показываем в настройках
                with self._test_lock:
                    self._test.update(status="error", error=str(e) or type(e).__name__)

        t = threading.Thread(target=run, name="cf-motion-test", daemon=True)
        t.start()
        if wait:
            t.join()
        return self.test_state()
