"""«Высокое качество»: кадры сцен на своей видеокарте через FLUX.2 [klein] 4B (diffusers Flux2KleinPipeline).

Модель (Black Forest Labs, Apache-2.0) — 4 млрд параметров трансформера + текстовый кодировщик Qwen3-4B.
В оригинале (BF16) это ≈16 ГБ весов и ≈13 ГБ видеопамяти, поэтому качается заранее сжатая в 4 бита копия
(bitsandbytes NF4, набор «Кадры — высокое качество», ≈4,8 ГБ), и всё считается по этапам:

1. текстовый кодировщик (NF4, ≈2,7 ГБ на видеокарте) один раз переводит описания всех сцен в векторы,
   векторы остаются в ОЗУ, кодировщик выгружается;
2. трансформер (NF4, ≈2 ГБ) + VAE с enable_model_cpu_offload (на видеокарте только то, что считает сейчас),
   VAE tiling/slicing; 4 шага, guidance_scale=1.0 (модель дистиллирована);
3. картинка персонажа (та же, что отдаёт GET /api/characters/{id}/reference.png) идёт как референс
   (multi-reference klein: ``image=[ref]``) — один и тот же персонаж во всех сценах;
4. кадр считается в 432×768 (9:16; на 6 ГБ+ — 576×1024) и увеличивается до 576×1024.

Видеокарты GTX 16xx не умеют bf16, поэтому вычисления 4-битных слоёв переводятся в fp16; если fp16 дал
NaN/чёрный кадр — повтор в fp32 (веса остаются 4-битными) и отметка в gpu_quirks.json. Нехватка видеопамяти —
сначала меньшее разрешение, потом LiveUnavailable с русским текстом: конвейер тогда рисует кадры «Быстро» (SD 1.5).

Все числа о скорости и памяти здесь — оценки, не замеры (в CI видеокарты нет).
"""
from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from PIL import Image

from .catalog import LiveModels
from .local_sd import H, W, StillJob
from .vram import Cancelled, LiveUnavailable, Quirks, free, has_nan, is_oom, load_libs, raise_if_broken_libs

MODEL_ID = "flux2-klein-4b-nf4"
STEPS = 4
GUIDANCE = 1.0
MIN_RAM_MB = 11_500          # меньше ~12 ГБ ОЗУ — выгрузка в ОЗУ не поместится вместе с Windows
MIN_DIFFUSERS = (0, 37)      # первый выпуск diffusers с Flux2KleinPipeline — 0.37.0 (2026-03-05)
MIN_TRANSFORMERS = (5, 0)    # конфиг сжатого Qwen3 сохранён transformers 5 (rope_parameters)
MAX_SEQ = 256                # описания сцен короткие; 512 по умолчанию — лишняя память

# (ширина, высота) кадра и сторона референса; кратно 16, ≈9:16. Первый — основной, дальше — при нехватке памяти
SIZES = {"4gb": [((432, 768), 384), ((368, 656), 320)], "6gb+": [((576, 1024), 512), ((432, 768), 384)]}

# оценки (не замеры) для экрана и ETA
EST = {
    "download_bytes": None,  # заполняется из каталога в status()
    "ram_gb": "≈6–8 ГБ ОЗУ во время работы (нужно 16 ГБ в компьютере)",
    "vram_gb": "≈3–3,7 ГБ видеопамяти (пик на этапе трансформера)",
    "still_4gb": "≈40–90 с на кадр (в fp32-режиме GTX 16xx — 2–4 мин)",
    "still_6gb": "≈10–25 с на кадр",
}


def _ver(name: str) -> Optional[tuple[int, int]]:
    try:
        from importlib.metadata import version
        v = version(name)
    except Exception:  # noqa: BLE001
        return None
    try:
        parts = v.split("+")[0].split(".")
        return int(parts[0]), int("".join(ch for ch in parts[1] if ch.isdigit()) or 0)
    except Exception:  # noqa: BLE001
        return None


def deps_problem() -> str:
    """Пусто, если библиотеки подходят для FLUX.2 klein, иначе — что обновить (по-русски)."""
    d, t = _ver("diffusers"), _ver("transformers")
    try:
        bnb = importlib.util.find_spec("bitsandbytes") is not None
    except (ImportError, ValueError):
        bnb = False
    need = []
    if d is None or d < MIN_DIFFUSERS:
        need.append("diffusers 0.37+")
    if t is None or t < MIN_TRANSFORMERS:
        need.append("transformers 5+")
    if not bnb:
        need.append("bitsandbytes")
    if not need:
        return ""
    return ("Для «Высокого качества» нужен обновлённый модуль «Живые сцены» (" + ", ".join(need) + "): "
            "«Настройки» → «Модули» → «Живые сцены — высокое качество».")


def total_ram_mb() -> int:
    """Объём ОЗУ компьютера в МБ (0 — не удалось узнать)."""
    try:
        if sys.platform == "win32":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MS()
            st.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):  # type: ignore[attr-defined]
                return int(st.ullTotalPhys // (1024 * 1024))
            return 0
        import os
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // (1024 * 1024))
    except Exception:  # noqa: BLE001
        return 0


def set_4bit_dtype(model, dtype) -> int:
    """Переводит вычисления 4-битных слоёв bitsandbytes (сохранены с bf16) в dtype. Возвращает число слоёв."""
    n = 0
    if model is None:
        return 0
    for m in model.modules():
        if type(m).__name__ not in ("Linear4bit", "LinearNF4", "LinearFP4"):
            continue
        m.compute_dtype = dtype
        qs = getattr(getattr(m, "weight", None), "quant_state", None)
        if qs is not None and hasattr(qs, "dtype"):
            qs.dtype = dtype  # распакованные веса сразу в нужном типе (bf16 на GTX 16xx нет)
        n += 1
    return n


@dataclass
class _Attempt:
    fp32: bool
    size: tuple[int, int]
    ref_side: int


class _BadFp16(RuntimeError):
    pass


class LocalFlux:
    """Тот же интерфейс, что у LocalSD: character_embeds(...) → путь, generate(jobs, ref, on_done)."""

    engine = "flux2_klein"

    def __init__(self, models: LiveModels, profile_id: str, gpu_name: str, quirks: Quirks, libs=None,
                 cancel: Optional[Callable[[], bool]] = None, device: str = "cuda"):
        self.models, self.profile, self.gpu, self.quirks = models, profile_id, gpu_name, quirks
        self.libs = libs
        self.cancel = cancel or (lambda: False)
        self.device = device
        self.mode_used = ""
        self.ref_used: Optional[Path] = None

    def _l(self):
        if self.libs is None:
            self.libs = load_libs()
        if self.device == "cuda" and not self.libs.torch.cuda.is_available():
            raise LiveUnavailable("PyTorch не видит видеокарту NVIDIA (нужна версия с CUDA и свежий драйвер).")
        if not hasattr(self.libs.diffusers, "Flux2KleinPipeline"):
            raise LiveUnavailable("В установленной версии diffusers нет FLUX.2 klein (нужна 0.37 или новее): "
                                  "обновите модуль в «Настройках» → «Модули».")
        return self.libs

    # ---------- персонаж → картинка-референс ----------
    def character_embeds(self, ref: Image.Image, cache: Path) -> Path:
        """Для klein «отпечаток» не нужен: сохраняется сама картинка персонажа (PNG), она и есть референс."""
        if not cache.is_file():
            cache.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache.with_suffix(".tmp.png")
            ref.convert("RGB").save(tmp)
            tmp.replace(cache)
        return cache

    # ---------- план попыток ----------
    def _fast_dtype(self):
        torch = self.libs.torch
        try:
            if torch.cuda.is_bf16_supported(including_emulation=False):
                return torch.bfloat16, "bf16"
        except Exception:  # noqa: BLE001 — старый torch без параметра / нет CUDA
            pass
        return torch.float16, "fp16"

    def plan(self) -> list[_Attempt]:
        sizes = SIZES.get(self.profile, SIZES["4gb"])
        fp32 = bool(self.quirks.get(self.gpu, "flux_fp32", False))
        out = [] if fp32 else [_Attempt(False, s, r) for s, r in sizes]
        out.append(_Attempt(True, sizes[-1][0], sizes[-1][1]))
        return out

    # ---------- этап 1: описания → векторы ----------
    def _encode(self, prompts: list[str], fp32: bool):
        libs = self.libs
        torch, D = libs.torch, libs.diffusers
        dtype = torch.float32 if fp32 else self._fast_dtype()[0]
        pipe = None
        try:
            pipe = D.Flux2KleinPipeline.from_pretrained(
                str(self.models.path(MODEL_ID)), transformer=None, vae=None, torch_dtype=dtype,
                local_files_only=True)
            set_4bit_dtype(pipe.text_encoder, dtype)
            if self.device == "cuda" and not _is_4bit(pipe.text_encoder):
                pipe.text_encoder.to("cuda")   # 4-битный кодировщик bitsandbytes сам грузится на видеокарту
            pipe.set_progress_bar_config(disable=True)
            dev = self.device
            out = []
            for p in prompts:
                if self.cancel():
                    raise Cancelled()
                with torch.no_grad():
                    emb, _ids = pipe.encode_prompt(prompt=p, device=dev, max_sequence_length=MAX_SEQ)
                if has_nan(libs, emb):
                    raise _BadFp16()
                out.append(emb.to("cpu"))
            return out
        finally:
            free(libs, pipe)

    # ---------- этап 2: трансформер ----------
    def _load_transformer(self, fp32: bool):
        libs = self.libs
        torch, D = libs.torch, libs.diffusers
        dtype = torch.float32 if fp32 else self._fast_dtype()[0]
        pipe = D.Flux2KleinPipeline.from_pretrained(
            str(self.models.path(MODEL_ID)), text_encoder=None, tokenizer=None, torch_dtype=dtype,
            local_files_only=True)
        set_4bit_dtype(pipe.transformer, dtype)
        for fn in ("enable_tiling", "enable_slicing"):
            try:
                getattr(pipe.vae, fn)()
            except Exception:  # noqa: BLE001
                pass
        if self.device == "cuda":
            pipe.enable_model_cpu_offload()   # 4-битные слои: последовательная выгрузка bitsandbytes не поддерживает
        pipe.set_progress_bar_config(disable=True)
        return pipe, dtype

    def _one(self, pipe, dtype, job: StillJob, emb, ref: Optional[Image.Image], a: _Attempt) -> Image.Image:
        torch = self.libs.torch

        def on_step(_p, _i, _t, kw):
            if self.cancel():
                raise Cancelled()
            lat = kw.get("latents")
            if lat is not None and has_nan(self.libs, lat):
                raise _BadFp16()
            return kw

        w, h = a.size
        kw = dict(prompt_embeds=emb.to(self.device, dtype), height=h, width=w, num_inference_steps=STEPS,
                  guidance_scale=GUIDANCE, generator=torch.Generator("cpu").manual_seed(int(job.seed)),
                  callback_on_step_end=on_step, output_type="pil", max_sequence_length=MAX_SEQ)
        if ref is not None:
            kw["image"] = [ref]
        img = pipe(**kw).images[0]
        if not a.fp32 and _is_black(img):
            raise _BadFp16()
        return img.convert("RGB").resize((W, H), Image.Resampling.LANCZOS) if img.size != (W, H) else img.convert("RGB")

    def generate(self, jobs: list[StillJob], ref_path: Optional[Path],
                 on_done: Optional[Callable[[StillJob], None]] = None) -> None:
        """Рисует недостающие кадры (готовые в кэше пропускаются). ref_path — PNG персонажа или None."""
        pending = [j for j in jobs if not j.out.is_file()]
        if not pending:
            return
        libs = self._l()
        ref_full = Image.open(ref_path).convert("RGB") if ref_path else None
        self.ref_used = ref_path
        embs: dict[bool, dict[int, object]] = {False: {}, True: {}}   # fp32? → {номер сцены: векторы}
        last_err: Optional[BaseException] = None
        skip16 = False
        for a in self.plan():
            if skip16 and not a.fp32:
                continue
            pipe = None
            try:
                need = [j for j in pending if j.idx not in embs[a.fp32]]
                if need:
                    try:
                        for j, e in zip(need, self._encode([j.prompt for j in need], a.fp32)):
                            embs[a.fp32][j.idx] = e
                    except Exception as e:  # noqa: BLE001
                        if is_oom(e):
                            raise LiveUnavailable("Текстовый кодировщик FLUX.2 klein (Qwen3-4B, 4 бита) не поместился "
                                                  "в видеопамять.") from None
                        raise
                ref = _fit_ref(ref_full, a.ref_side) if ref_full is not None else None
                pipe, dtype = self._load_transformer(a.fp32)
                self.mode_used = f"{'fp32' if a.fp32 else self._fast_dtype()[1]}/{a.size[0]}x{a.size[1]}"
                while pending:
                    j = pending[0]
                    im = self._one(pipe, dtype, j, embs[a.fp32][j.idx], ref, a)
                    j.out.parent.mkdir(parents=True, exist_ok=True)
                    tmp = j.out.with_suffix(".tmp.png")
                    im.save(tmp)
                    tmp.replace(j.out)
                    pending.pop(0)
                    if on_done:
                        on_done(j)
                return
            except _BadFp16:
                self.quirks.set(self.gpu, "flux_fp32", True)
                skip16, last_err = True, None
            except (Cancelled, LiveUnavailable):
                raise
            except Exception as e:  # noqa: BLE001
                if not is_oom(e):
                    raise_if_broken_libs(e)
                    raise
                last_err = e
            finally:
                free(libs, pipe)
        if last_err is not None and is_oom(last_err):
            raise LiveUnavailable("FLUX.2 klein не поместился в видеопамять даже в уменьшенном размере кадра.")
        raise LiveUnavailable("FLUX.2 klein не смог нарисовать кадры на этой видеокарте.")


def _is_4bit(model) -> bool:
    try:
        return bool(getattr(model, "is_loaded_in_4bit", False) or getattr(model, "quantization_method", None))
    except Exception:  # noqa: BLE001
        return False


def _is_black(img: Image.Image) -> bool:
    try:
        from PIL import ImageStat
        return max(ImageStat.Stat(img.convert("L")).mean) < 2.0
    except Exception:  # noqa: BLE001
        return False


def _fit_ref(img: Image.Image, side: int) -> Image.Image:
    """Референс персонажа ужимается до side по большей стороне (кратно 16): меньше токенов — меньше памяти."""
    k = side / max(img.width, img.height)
    w = max(16, int(round(img.width * k / 16)) * 16)
    h = max(16, int(round(img.height * k / 16)) * 16)
    return img.resize((w, h), Image.Resampling.LANCZOS)
