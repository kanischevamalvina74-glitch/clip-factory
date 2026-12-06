"""Видеокарта: определение NVIDIA (nvidia-smi, затем torch.cuda) и профиль для «Живых сцен».

Профили:
  none  — нет NVIDIA или меньше ~3.5 ГБ видеопамяти: локально «Живые сцены» не работают;
  4gb   — 3.5–5.5 ГБ (GTX 1650 / 1650 Ti, RTX 3050 Laptop 4 ГБ): SD 1.5 с выгрузкой в ОЗУ;
  6gb+  — от 5.5 ГБ: те же модели быстрее и без выгрузки.

torch импортируется только по запросу (он тяжёлый и ставится через «Модули»).
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional

MIN_DRIVER_CUDA12 = 528.33   # минимальный драйвер Windows для сборок PyTorch с CUDA 12.x
PROFILE_4GB_MIN_MB = 3500
PROFILE_6GB_MIN_MB = 5500


@dataclass
class GpuInfo:
    vendor: str = ""            # "nvidia" | ""
    name: str = ""
    vram_mb: int = 0
    driver: str = ""
    source: str = ""            # nvidia-smi | torch | ""
    cuda_torch: Optional[bool] = None   # None — torch не установлен
    fp16_risky: bool = False    # GTX 16xx: fp16 в SD иногда даёт NaN/чёрные кадры
    error: str = ""


@dataclass
class GpuProfile:
    id: str                      # none | 4gb | 6gb+
    gpu: GpuInfo
    title: str
    works: list[str] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)
    speed: list[str] = field(default_factory=list)   # оценки, не измерения
    warnings: list[str] = field(default_factory=list)

    def public(self) -> dict:
        d = asdict(self)
        d["local_ok"] = self.id != "none"
        return d


def _no_window() -> int:
    return 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW


def _find_smi() -> Optional[str]:
    exe = shutil.which("nvidia-smi")
    if exe:
        return exe
    if sys.platform == "win32":
        for p in (r"C:\Windows\System32\nvidia-smi.exe",
                  r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe"):
            try:
                from pathlib import Path
                if Path(p).is_file():
                    return p
            except OSError:
                pass
    return None


Runner = Callable[[list[str]], tuple[int, str]]


def _run(cmd: list[str]) -> tuple[int, str]:
    r = subprocess.run(cmd, capture_output=True, timeout=10, creationflags=_no_window())
    return r.returncode, r.stdout.decode("utf-8", "replace")


def parse_smi(out: str) -> Optional[GpuInfo]:
    """Строки «name, memory.total [MiB], driver_version». Берётся карта с наибольшей памятью."""
    best: Optional[GpuInfo] = None
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 3:
            continue
        name, mem, drv = parts[0], parts[1], parts[2]
        m = re.search(r"\d+", mem)
        if not m:
            continue
        info = GpuInfo(vendor="nvidia", name=name, vram_mb=int(m.group(0)), driver=drv, source="nvidia-smi")
        if best is None or info.vram_mb > best.vram_mb:
            best = info
    return best


def detect_nvidia_smi(runner: Runner = _run, smi: Optional[str] = None) -> Optional[GpuInfo]:
    exe = smi or _find_smi()
    if not exe:
        return None
    try:
        code, out = runner([exe, "--query-gpu=name,memory.total,driver_version",
                            "--format=csv,noheader,nounits"])
    except (OSError, subprocess.SubprocessError):
        return None
    if code != 0:
        return None
    return parse_smi(out)


def detect_torch(torch_mod=None) -> tuple[Optional[bool], Optional[GpuInfo]]:
    """(cuda доступна?, GpuInfo из torch) или (None, None), если torch не установлен."""
    try:
        torch = torch_mod
        if torch is None:
            import importlib.util
            if importlib.util.find_spec("torch") is None:
                return None, None
            import torch  # type: ignore[no-redef]
        if not torch.cuda.is_available():
            return False, None
        props = torch.cuda.get_device_properties(0)
        return True, GpuInfo(vendor="nvidia", name=str(props.name), vram_mb=int(props.total_memory // (1024 * 1024)),
                             source="torch")
    except Exception:  # noqa: BLE001 — сломанная установка torch не должна ронять ядро
        return False, None


def is_fp16_risky(name: str) -> bool:
    return bool(re.search(r"GTX\s*16\d\d", name or "", re.I))


def _driver_num(drv: str) -> Optional[float]:
    try:
        return float(re.match(r"\d+(\.\d+)?", drv).group(0))  # type: ignore[union-attr]
    except Exception:  # noqa: BLE001
        return None


def make_profile(gpu: GpuInfo) -> GpuProfile:
    gpu.fp16_risky = is_fp16_risky(gpu.name)
    warn: list[str] = []
    drv = _driver_num(gpu.driver) if gpu.driver else None
    if drv is not None and sys.platform == "win32" and drv < MIN_DRIVER_CUDA12:
        warn.append(f"Драйвер NVIDIA {gpu.driver} устарел для CUDA 12 — обновите его до {MIN_DRIVER_CUDA12} или новее "
                    "(GeForce Experience или nvidia.com).")
    if gpu.cuda_torch is False and gpu.vendor == "nvidia":
        warn.append("PyTorch установлен без поддержки видеокарты (CPU-версия). Модуль «Живые сцены» ставит версию с CUDA.")
    if gpu.fp16_risky:
        warn.append("Карты GTX 16xx иногда выдают чёрные кадры в режиме fp16. Программа заметит это сама и "
                    "перейдёт на fp32 — кадры будут считаться в 2–3 раза дольше.")
    if gpu.vendor != "nvidia" or gpu.vram_mb < PROFILE_4GB_MIN_MB:
        why = ("Видеокарта NVIDIA не найдена" if gpu.vendor != "nvidia"
               else f"У {gpu.name} {gpu.vram_mb // 1024 if gpu.vram_mb >= 1024 else 0} ГБ видеопамяти — нужно от 4 ГБ")
        return GpuProfile(
            id="none", gpu=gpu, title=why,
            works=["Обычные ролики (2D-графика, персонаж, голос, музыка) — как раньше",
                   "«Живые сцены» с кадрами из «Облака NVIDIA» (нужен ключ), без движения губ"],
            limits=["Локальная генерация кадров и липсинк MuseTalk на этом компьютере недоступны"],
            speed=[], warnings=warn)
    if gpu.vram_mb < PROFILE_6GB_MIN_MB:
        return GpuProfile(
            id="4gb", gpu=gpu, title=f"{gpu.name}, {round(gpu.vram_mb / 1024)} ГБ — режим экономии видеопамяти",
            works=["Кадры сцен 576×1024: Stable Diffusion 1.5 (DreamShaper 8) + LCM, 6 шагов",
                   "Тот же персонаж во всех сценах: IP-Adapter по картинке из «Персонажа» + общий seed",
                   "Губы под голос: MuseTalk 1.5 (fp16)",
                   "«Высокое качество» по желанию: FLUX.2 klein 4B в 4 битах, кадр 432×768 с увеличением до 576×1024",
                   "Плавный наезд камеры, титры и музыка — как в обычных роликах"],
            limits=["Модели грузятся по одной и частично выгружаются в ОЗУ — это медленнее, но влезает в 4 ГБ",
                    "SDXL и генерация настоящего видео (Wan 2.1) не поддерживаются на 4 ГБ"],
            speed=["Оценка, не замер: кадр сцены ≈ 20–60 с (fp32-режим GTX 16xx ≈ 1–3 мин)",
                   "Оценка: губы под 8 с речи ≈ 3–8 мин",
                   "Оценка, не замер: «Высокое качество» (FLUX.2 klein) — кадр ≈ 40–90 с (fp32-режим GTX 16xx ≈ 2–4 мин)",
                   "Оценка: ролик 30 с из 6 сцен ≈ 20–45 мин; повторный рендер с тем же сценарием — быстрее (кадры в кэше)"],
            warnings=warn)
    return GpuProfile(
        id="6gb+", gpu=gpu, title=f"{gpu.name}, {round(gpu.vram_mb / 1024)} ГБ",
        works=["Кадры сцен 576×1024: Stable Diffusion 1.5 (DreamShaper 8) + LCM, 8 шагов",
               "Тот же персонаж во всех сценах: IP-Adapter + общий seed",
               "Губы под голос: MuseTalk 1.5 (fp16)", "Наезд камеры, титры и музыка"],
        limits=["Генерация настоящего видео (Wan 2.1) пока не включена"],
        speed=["Оценка, не замер: кадр ≈ 5–20 с", "Оценка: губы под 8 с речи ≈ 1–3 мин",
               "Оценка: ролик 30 с ≈ 8–20 мин"],
        warnings=warn)


def detect(runner: Runner = _run, torch_mod=None, smi: Optional[str] = None, with_torch: bool = True) -> GpuProfile:
    gpu = detect_nvidia_smi(runner, smi)
    cuda, tinfo = (detect_torch(torch_mod) if with_torch else (None, None))
    if gpu is None and tinfo is not None:
        gpu = tinfo
    if gpu is None:
        gpu = GpuInfo()
    gpu.cuda_torch = cuda
    return make_profile(gpu)


class GpuCache:
    """Определение раз в 10 минут: nvidia-smi на ноутбуке может будить дискретную карту."""

    def __init__(self, ttl: float = 600, detector: Callable[[], GpuProfile] = detect):
        self.ttl, self.detector = ttl, detector
        self._v: Optional[GpuProfile] = None
        self._t = 0.0
        self._lock = threading.Lock()

    def get(self, refresh: bool = False) -> GpuProfile:
        with self._lock:
            if refresh or self._v is None or time.time() - self._t > self.ttl:
                self._v = self.detector()
                self._t = time.time()
            return self._v
