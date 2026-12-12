"""Губы под голос: облегчённый запуск MuseTalk 1.5 для одного неподвижного кадра.

Что отличается от scripts/inference.py MuseTalk:
- лицо ищется OpenCV (уже есть в установщике), без mmpose/DWPose — кадр один и неподвижный;
- UNet грузится сначала в ОЗУ (mmap), переводится в fp16 и только потом идёт на видеокарту:
  оригинальный загрузчик кладёт 3,4 ГБ fp32 прямо в видеопамять, и на 4 ГБ это не влезает;
- VAE всегда fp32 (fp16 VAE даёт NaN на GTX 16xx), Whisper tiny — в dtype UNet;
- вместо модели разметки лица (face-parsing, веса только на Google Drive) — мягкая
  эллиптическая маска нижней части лица при наложении (compose.py).
Позиционное кодирование и нарезка признаков Whisper по кадрам повторяют код MuseTalk
(MIT, © 2024 Tencent Music Entertainment Group, https://github.com/TMElyralab/MuseTalk).

Результат — кадры области лица (N, h, w, 3) uint8, по одному на кадр видео, кэшируются в .npz.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
from PIL import Image

from .catalog import LiveModels
from .vram import STALE_LIBS_MESSAGE, Cancelled, LiveUnavailable, Quirks, broken_libs, free, has_nan, is_oom, load_libs

SR = 16000
AUDIO_FPS = 50
PAD_L = PAD_R = 2


class LipsyncFailed(LiveUnavailable):
    """Губы для сцены не получились — сцена остаётся без движения губ, ролик собирается дальше."""


def face_box(img: Image.Image) -> Optional[tuple[int, int, int, int]]:
    """(x1, y1, x2, y2) области лица для MuseTalk или None."""
    from ..character.photo import _cv2, detect_face
    cv2 = _cv2()
    arr = np.asarray(img.convert("RGB"))[:, :, ::-1]
    gray = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
    f = detect_face(cv2, gray)
    if not f:
        return None
    x, y, w, h = f
    if w < 48 or h < 48:
        return None
    x1, x2 = max(0, x - int(w * 0.05)), min(img.width, x + w + int(w * 0.05))
    y1, y2 = max(0, y + int(h * 0.05)), min(img.height, y + h + int(h * 0.14))  # MuseTalk 1.5: запас под подбородок
    return x1, y1, x2, y2


def positional_encoding(torch, d_model: int = 384, max_len: int = 5000):
    pe = torch.zeros(max_len, d_model)
    position = torch.arange(0, max_len, dtype=torch.float).unsqueeze(1)
    div = torch.exp(torch.arange(0, d_model, 2).float() * (-math.log(10000.0) / d_model))
    pe[:, 0::2] = torch.sin(position * div)
    pe[:, 1::2] = torch.cos(position * div)
    return pe.unsqueeze(0)


def frame_windows(n_audio: int, duration_s: float, fps: int) -> list[int]:
    """Начальный индекс окна признаков Whisper (50 в секунду) для каждого кадра видео."""
    mult = AUDIO_FPS / fps
    n = math.floor(duration_s * fps)
    return [math.floor(k * mult) for k in range(n)]


class MuseTalkLite:
    def __init__(self, models: LiveModels, quirks: Quirks, gpu_name: str, profile_id: str, libs=None,
                 cancel: Optional[Callable[[], bool]] = None, fps: int = 30):
        self.models, self.quirks, self.gpu, self.profile = models, quirks, gpu_name, profile_id
        self.libs, self.fps = libs, fps
        self.cancel = cancel or (lambda: False)
        self.batch = 4 if profile_id == "4gb" else 8
        self._m: Optional[dict[str, Any]] = None

    @property
    def _mods(self) -> dict[str, Any]:
        """Загруженные модели: методы ниже зовут только внутри with (после _load)."""
        assert self._m is not None, "MuseTalk не загружен"
        return self._m

    # ---------- загрузка/выгрузка ----------
    def __enter__(self):
        self._load(bool(self.quirks.get(self.gpu, "musetalk_fp32", False)))
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def close(self):
        if self._m is not None:
            m, self._m = self._m, None
            free(self.libs, *m.values())

    def _load(self, fp32: bool):
        if self.libs is None:
            self.libs = load_libs()
        torch, D, T = self.libs.torch, self.libs.diffusers, self.libs.transformers
        if not torch.cuda.is_available():
            raise LipsyncFailed("PyTorch не видит видеокарту — губы под голос пропущены.")
        dtype = torch.float32 if fp32 else torch.float16
        mt = self.models.path("musetalk-1.5")
        try:
            cfg = json.loads((mt / "musetalk.json").read_text("utf-8"))
            unet = D.UNet2DConditionModel(**cfg)
            try:
                state = torch.load(str(mt / "unet.pth"), map_location="cpu", weights_only=True, mmap=True)
            except TypeError:
                state = torch.load(str(mt / "unet.pth"), map_location="cpu")
            unet.load_state_dict(state)
            del state
            unet = unet.to(dtype).to("cuda").eval()
            vae = D.AutoencoderKL.from_pretrained(str(self.models.path("sd-vae-ft-mse")), torch_dtype=torch.float32,
                                                  local_files_only=True).to("cuda").eval()
            wdir = str(self.models.path("whisper-tiny"))
            fe = T.AutoFeatureExtractor.from_pretrained(wdir, local_files_only=True)
            whisper = T.WhisperModel.from_pretrained(wdir, torch_dtype=dtype, local_files_only=True).to("cuda").eval()
        except Exception as e:  # noqa: BLE001
            free(self.libs)
            if is_oom(e):
                raise LipsyncFailed("Не хватило видеопамяти для MuseTalk — губы под голос пропущены.") from None
            if broken_libs(e):
                raise LipsyncFailed(STALE_LIBS_MESSAGE) from e
            raise
        self._m = {"unet": unet, "vae": vae, "fe": fe, "whisper": whisper,
                   "pe": positional_encoding(torch).to("cuda", dtype), "dtype": dtype, "fp32": fp32}

    # ---------- звук ----------
    def audio_prompts(self, wav: Path):
        from ..character.animate import read_wav_mono
        torch = self.libs.torch
        m = self._mods
        a = read_wav_mono(Path(wav))
        dur = len(a) / SR
        feats = []
        for i in range(0, max(1, len(a)), 30 * SR):
            seg = a[i:i + 30 * SR]
            f = m["fe"](seg, return_tensors="pt", sampling_rate=SR).input_features.to("cuda", m["dtype"])
            with torch.no_grad():
                hs = m["whisper"].encoder(f, output_hidden_states=True).hidden_states
            feats.append(torch.stack(hs, dim=2))  # [1, T, layers, 384]
        wf = torch.cat(feats, dim=1)[:, : math.floor(dur * AUDIO_FPS)]
        mult = math.ceil(AUDIO_FPS / self.fps)
        wf = torch.cat([torch.zeros_like(wf[:, : mult * PAD_L]), wf, torch.zeros_like(wf[:, : mult * 3 * PAD_R])], 1)
        per = 2 * (PAD_L + PAD_R + 1)
        clips = [wf[:, s: s + per] for s in frame_windows(wf.shape[1], dur, self.fps)]
        clips = [c for c in clips if c.shape[1] == per]
        if not clips:
            return None
        x = torch.cat(clips, dim=0)  # [N, 10, layers, 384]
        return x.reshape(x.shape[0], x.shape[1] * x.shape[2], x.shape[3])  # [N, 10*layers, 384]

    # ---------- лицо ----------
    def _latents(self, crop256: np.ndarray):
        torch = self.libs.torch
        vae = self._mods["vae"]
        x = torch.from_numpy(crop256.astype(np.float32) / 255.0).permute(2, 0, 1)  # [3,256,256]
        masked = x.clone()
        masked[:, 128:, :] = 0
        norm = lambda t: ((t - 0.5) / 0.5).unsqueeze(0).to("cuda", torch.float32)  # noqa: E731
        with torch.no_grad():
            m_lat = vae.encode(norm(masked)).latent_dist.mode() * vae.config.scaling_factor
            r_lat = vae.encode(norm(x)).latent_dist.mode() * vae.config.scaling_factor
        return torch.cat([m_lat, r_lat], dim=1)

    def run(self, still: Image.Image, box: tuple[int, int, int, int], wav: Path,
            progress: Optional[Callable[[float], None]] = None) -> np.ndarray:
        torch = self.libs.torch
        x1, y1, x2, y2 = box
        crop = still.convert("RGB").crop((x1, y1, x2, y2))
        c256 = np.asarray(crop.resize((256, 256), Image.Resampling.LANCZOS))
        try:
            return self._run(c256, crop.size, wav, progress)
        except _Nan:
            if self._m and self._m["fp32"]:
                raise LipsyncFailed("MuseTalk выдаёт ошибочные значения — губы под голос пропущены.") from None
            self.quirks.set(self.gpu, "musetalk_fp32", True)
            self.close()
            self._load(True)  # fp32 (на 4 ГБ может не влезть — тогда LipsyncFailed)
            return self._run(c256, crop.size, wav, progress)
        except Exception as e:  # noqa: BLE001
            if is_oom(e):
                free(self.libs)
                raise LipsyncFailed("Не хватило видеопамяти для MuseTalk — губы под голос пропущены.") from None
            raise
        finally:
            _ = torch

    def _run(self, c256: np.ndarray, size: tuple[int, int], wav: Path, progress) -> np.ndarray:
        torch = self.libs.torch
        m = self._mods
        audio = self.audio_prompts(wav)
        if audio is None:
            return np.zeros((0, size[1], size[0], 3), np.uint8)
        lat = self._latents(c256).to(m["dtype"])
        ts = torch.tensor([0], device="cuda")
        out = np.zeros((audio.shape[0], size[1], size[0], 3), np.uint8)
        n = audio.shape[0]
        for i in range(0, n, self.batch):
            if self.cancel():
                raise Cancelled()
            a = audio[i:i + self.batch].to("cuda", m["dtype"])
            a = a + m["pe"][:, : a.shape[1], :]
            with torch.no_grad():
                pred = m["unet"](lat.repeat(a.shape[0], 1, 1, 1), ts, encoder_hidden_states=a).sample
                if has_nan(self.libs, pred):
                    raise _Nan()
                img = m["vae"].decode(pred.float() / m["vae"].config.scaling_factor).sample
            arr = ((img / 2 + 0.5).clamp(0, 1) * 255).round().permute(0, 2, 3, 1).to("cpu").numpy().astype(np.uint8)
            for k, fr in enumerate(arr):
                out[i + k] = np.asarray(Image.fromarray(fr, "RGB").resize(size, Image.Resampling.LANCZOS))
            if progress:
                progress(min(1.0, (i + self.batch) / n))
        return out


class _Nan(RuntimeError):
    pass
