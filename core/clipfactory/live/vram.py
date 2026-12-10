"""Дисциплина видеопамяти: одна модель за раз, выгрузка и очистка кэша CUDA между этапами."""
from __future__ import annotations

import gc
import importlib
import json
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Optional


class LiveUnavailable(RuntimeError):
    """«Живые сцены» сейчас невозможны — ролик собирается обычным способом. Текст — для человека."""


class Cancelled(RuntimeError):
    pass


# Библиотеки стоят, но не сходятся по версиям: например, в папке модулей остались метаданные
# torch 2.10 рядом с файлами torch 2.6, и transformers ищет то, чего в 2.6 нет («AuxRequest»).
# При запуске ядро само убирает лишние метаданные (modules.heal_dist_info), поэтому сначала — перезапуск.
STALE_LIBS_MESSAGE = ("Библиотеки модуля «Живые сцены» не сходятся по версиям (в папке модулей остались файлы "
                      "прежней версии PyTorch). Перезапустите Clip Factory — при запуске это исправится само. "
                      "Если ошибка повторится, переустановите модуль «Живые сцены»: «Настройки» → «Модули».")


def broken_libs(e: BaseException) -> bool:
    """Ошибка импорта из-за несовпадения версий torch / transformers / diffusers (а не отсутствия модуля)."""
    seen: set[int] = set()
    x: Optional[BaseException] = e
    while x is not None and id(x) not in seen and len(seen) < 8:
        seen.add(id(x))
        low = str(x).lower()
        if "auxrequest" in low:
            return True
        if isinstance(x, ImportError) and "cannot import name" in low and "torch" in low:
            return True
        x = x.__cause__ or x.__context__
    return False


def raise_if_broken_libs(e: BaseException) -> None:
    """Превращает такую ошибку в LiveUnavailable с понятным текстом; другие — не трогает."""
    if broken_libs(e):
        raise LiveUnavailable(STALE_LIBS_MESSAGE) from e


def load_libs() -> SimpleNamespace:
    """torch + diffusers + transformers из папки модулей. LiveUnavailable, если их нет."""
    try:
        torch = importlib.import_module("torch")
        diffusers = importlib.import_module("diffusers")
        transformers = importlib.import_module("transformers")
    except Exception as e:  # noqa: BLE001
        raise_if_broken_libs(e)
        raise LiveUnavailable("Не установлен модуль «Живые сцены» (PyTorch с CUDA и diffusers). "
                              "Откройте «Настройки» → «Модули».") from None
    return SimpleNamespace(torch=torch, diffusers=diffusers, transformers=transformers)


def is_oom(e: BaseException) -> bool:
    name = type(e).__name__
    return name == "OutOfMemoryError" or "out of memory" in str(e).lower()


def free(libs: Optional[SimpleNamespace], *objs) -> None:
    for o in objs:
        try:
            del o
        except Exception:  # noqa: BLE001
            pass
    gc.collect()
    if libs is not None:
        try:
            if libs.torch.cuda.is_available():
                libs.torch.cuda.empty_cache()
                libs.torch.cuda.ipc_collect()
        except Exception:  # noqa: BLE001
            pass


def has_nan(libs, t) -> bool:
    try:
        return bool(libs.torch.isnan(t).any().item())
    except Exception:  # noqa: BLE001
        return False


class Quirks:
    """Что выяснилось про эту видеокарту (например, fp16 даёт NaN) — запоминается в папке данных."""

    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "live" / "gpu_quirks.json"
        self._lock = threading.Lock()

    def load(self) -> dict:
        try:
            return json.loads(self.path.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            return {}

    def get(self, gpu: str, key: str, default=None):
        return self.load().get(gpu or "?", {}).get(key, default)

    def set(self, gpu: str, key: str, value) -> None:
        with self._lock:
            d = self.load()
            d.setdefault(gpu or "?", {})[key] = value
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
