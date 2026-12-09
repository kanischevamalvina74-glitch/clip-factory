"""Кадры сцен на своей видеокарте: DreamShaper 8 (SD 1.5) + LCM-LoRA + IP-Adapter Plus.

Экономия видеопамяти (профиль 4gb):
- кодировщик картинок CLIP ViT-H грузится один раз на персонажа, считает «отпечаток»
  (ip_adapter_image_embeds), сохраняет его на диск и сразу выгружается;
- SD грузится один раз на ролик, с enable_model_cpu_offload (по одной части модели на GPU),
  attention slicing и VAE slicing; при нехватке памяти — enable_sequential_cpu_offload;
- VAE всегда в fp32, латенты декодируются вручную — так fp16 UNet не даёт NaN в декодере;
- если fp16 всё же дал NaN/чёрный кадр (известно для GTX 16xx) — повтор в fp32 и отметка
  в gpu_quirks.json, чтобы в следующий раз сразу считать в fp32.
После этапа всё выгружается и кэш CUDA очищается (vram.free).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PIL import Image

from .catalog import LiveModels
from .vram import Cancelled, LiveUnavailable, Quirks, free, has_nan, is_oom, load_libs, raise_if_broken_libs

W, H = 576, 1024
IPA_WEIGHT = "ip-adapter-plus_sd15.safetensors"
LCM_WEIGHT = "pytorch_lora_weights.safetensors"


@dataclass
class StillJob:
    idx: int
    prompt: str
    negative: str
    seed: int
    out: Path


class _BadFp16(RuntimeError):
    pass


class LocalSD:
    def __init__(self, models: LiveModels, profile_id: str, gpu_name: str, quirks: Quirks, libs=None,
                 cancel: Optional[Callable[[], bool]] = None, ip_scale: float = 0.6):
        self.models, self.profile, self.gpu, self.quirks = models, profile_id, gpu_name, quirks
        self.libs = libs
        self.cancel = cancel or (lambda: False)
        self.ip_scale = ip_scale
        self.steps = 6 if profile_id == "4gb" else 8
        self.guidance = 1.5
        self.mode_used = ""

    def _l(self):
        if self.libs is None:
            self.libs = load_libs()
        if not self.libs.torch.cuda.is_available():
            raise LiveUnavailable("PyTorch не видит видеокарту NVIDIA (нужна версия с CUDA и свежий драйвер).")
        return self.libs

    # ---------- персонаж → отпечаток для IP-Adapter ----------
    def character_embeds(self, ref: Image.Image, cache: Path) -> Path:
        if cache.is_file():
            return cache
        libs = self._l()
        torch, T = libs.torch, libs.transformers
        fp32 = bool(self.quirks.get(self.gpu, "sd_fp32", False))
        dtype = torch.float32 if fp32 else torch.float16
        enc = None
        try:
            enc = T.CLIPVisionModelWithProjection.from_pretrained(
                str(self.models.path("ip-adapter-image-encoder")), torch_dtype=dtype, local_files_only=True)
            enc = enc.to("cuda")
            proc = T.CLIPImageProcessor()
            px = proc(images=ref.convert("RGB"), return_tensors="pt").pixel_values.to("cuda", dtype)
            with torch.no_grad():
                pos = enc(px, output_hidden_states=True).hidden_states[-2]
                neg = enc(torch.zeros_like(px), output_hidden_states=True).hidden_states[-2]
            if has_nan(libs, pos) and not fp32:
                self.quirks.set(self.gpu, "sd_fp32", True)
                free(libs, enc)
                enc = None
                return self.character_embeds(ref, cache)
            emb = torch.stack([neg, pos]).to("cpu", torch.float16)
            cache.parent.mkdir(parents=True, exist_ok=True)
            torch.save(emb, str(cache))
            return cache
        except Exception as e:  # noqa: BLE001
            if is_oom(e):
                raise LiveUnavailable("Не хватило видеопамяти для кодировщика персонажа. Закройте игры/браузер "
                                      "с видео и повторите.") from None
            raise
        finally:
            free(libs, enc)

    # ---------- SD ----------
    def _plan(self) -> list[tuple[bool, str]]:
        fp32 = bool(self.quirks.get(self.gpu, "sd_fp32", False))
        first = "model" if self.profile == "4gb" else "gpu"
        plan = [(False, first), (False, "sequential"), (True, "sequential" if self.profile == "4gb" else "model")]
        return [p for p in plan if p[0] or not fp32]

    def _load(self, fp32: bool, offload: str, with_ip: bool):
        libs = self.libs
        torch, D = libs.torch, libs.diffusers
        dtype = torch.float32 if fp32 else torch.float16
        pipe = D.StableDiffusionPipeline.from_pretrained(
            str(self.models.path("dreamshaper-8")), torch_dtype=dtype, variant="fp16", use_safetensors=True,
            safety_checker=None, requires_safety_checker=False, local_files_only=True)
        pipe.scheduler = D.LCMScheduler.from_config(pipe.scheduler.config)
        pipe.load_lora_weights(str(self.models.path("lcm-lora-sdv1-5")), weight_name=LCM_WEIGHT, adapter_name="lcm")
        pipe.fuse_lora()
        if with_ip:
            pipe.load_ip_adapter(str(self.models.path("ip-adapter-plus-sd15")), subfolder="", weight_name=IPA_WEIGHT,
                                 image_encoder_folder=None)
            pipe.set_ip_adapter_scale(self.ip_scale)
        pipe.vae.to(dtype=torch.float32)
        pipe.enable_attention_slicing()
        try:
            pipe.vae.enable_slicing()   # pipe.enable_vae_slicing() убран в новых diffusers
        except Exception:  # noqa: BLE001
            try:
                pipe.enable_vae_slicing()
            except Exception:  # noqa: BLE001
                pass
        if offload == "sequential":
            pipe.enable_sequential_cpu_offload()
        elif offload == "model":
            pipe.enable_model_cpu_offload()
        else:
            pipe.to("cuda")
        pipe.set_progress_bar_config(disable=True)
        return pipe, dtype

    def _one(self, pipe, dtype, job: StillJob, emb, fp32: bool) -> Image.Image:
        torch = self.libs.torch

        def on_step(_p, _i, _t, kw):
            if self.cancel():
                raise Cancelled()
            return kw

        kw = dict(prompt=job.prompt, negative_prompt=job.negative, num_inference_steps=self.steps,
                  guidance_scale=self.guidance, width=W, height=H, output_type="latent",
                  generator=torch.Generator("cpu").manual_seed(int(job.seed)), callback_on_step_end=on_step)
        if emb is not None:
            kw["ip_adapter_image_embeds"] = [emb.to("cuda", dtype)]
        lat = pipe(**kw).images
        if has_nan(self.libs, lat):
            raise _BadFp16() if not fp32 else LiveUnavailable("Видеокарта выдаёт ошибочные значения даже в fp32.")
        with torch.no_grad():
            vae = pipe.vae
            dev = getattr(pipe, "_execution_device", "cuda")
            img = vae.decode(lat.to(dev, torch.float32) / vae.config.scaling_factor).sample
        arr = ((img[0].float() / 2 + 0.5).clamp(0, 1) * 255).round().to("cpu").permute(1, 2, 0).numpy().astype(np.uint8)
        if not fp32 and float(arr.mean()) < 2.0:
            raise _BadFp16()
        return Image.fromarray(arr, "RGB")

    def generate(self, jobs: list[StillJob], embeds: Optional[Path],
                 on_done: Optional[Callable[[StillJob], None]] = None) -> None:
        """Рисует недостающие кадры (готовые в кэше пропускаются)."""
        pending = [j for j in jobs if not j.out.is_file()]
        if not pending:
            return
        libs = self._l()
        emb = libs.torch.load(str(embeds)) if embeds else None
        last_err: Optional[BaseException] = None
        skip16 = False
        for fp32, offload in self._plan():
            if skip16 and not fp32:
                continue
            pipe = None
            try:
                pipe, dtype = self._load(fp32, offload, emb is not None)
                self.mode_used = f"{'fp32' if fp32 else 'fp16'}/{offload}"
                while pending:
                    j = pending[0]
                    im = self._one(pipe, dtype, j, emb, fp32)
                    j.out.parent.mkdir(parents=True, exist_ok=True)
                    tmp = j.out.with_suffix(".tmp.png")
                    im.save(tmp)
                    tmp.replace(j.out)
                    pending.pop(0)
                    if on_done:
                        on_done(j)
                return
            except _BadFp16:
                self.quirks.set(self.gpu, "sd_fp32", True)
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
            raise LiveUnavailable("Не хватило видеопамяти даже с выгрузкой в ОЗУ. Закройте программы, "
                                  "которые используют видеокарту, и повторите.")
        raise LiveUnavailable("Не удалось нарисовать кадры на видеокарте.")
