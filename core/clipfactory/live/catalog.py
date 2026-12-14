"""Веса нейросетей «Живых сцен»: что качать, откуда, сколько весит, под какой лицензией.

Всё качается по требованию в <папка данных>/live/models (папка данных — та, что выбрана
в настройках приложения), с докачкой и проверкой sha256 (sha256 — это LFS-хэш Hugging Face,
сверено с API huggingface.co 2026-12-04). Ревизии репозиториев закреплены.

Лицензии проверены по карточкам моделей 2026-12-04. ``web_ok``:
  "yes"   — лицензия разрешает коммерческое использование (с её условиями);
  "check" — разрешает, но есть оговорки, которые надо проверить до платной веб-версии;
  "no"    — только личное/некоммерческое использование: для будущей веб-версии не годится.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ..assets import AssetFile, Downloader

HF = "https://huggingface.co"

DREAMSHAPER_REV = "a7e52b98680b1ba8ff7bce97c7f9f2e2e5337917"
LCM_REV = "cf2fced511dbe7e26c8d1d397e728fbab875db4b"
IPA_REV = "018e402774aeeddd60609b4ecdb7e298259dc729"
MUSETALK_REV = "c9ac4cdcedcae22c186fbbf67261961e246c4760"
SDVAE_REV = "31f26fdeee1355a5c34592e401dd41e45d25a493"
WHISPER_REV = "169d4a4341b33bc18d8881c4b69c2e104e1cc0af"
# FLUX.2 [klein] 4B, заранее сжатый в 4 бита (bitsandbytes NF4): сообщество, Apache-2.0, сверено 2026-12-06
FLUX_KLEIN_NF4_REV = "199c1411ab9dc4111e9fe7e8e3dc3fc4e63c2648"
FLUX_KLEIN_REV = "e7b7dc27f91deacad38e78976d1f2b499d76a294"   # оригинал BFL — для сверки VAE (тот же sha256)


def _hf(repo: str, rev: str, path: str, name: str, size: Optional[int] = None, sha256: Optional[str] = None,
        is_json: bool = False) -> AssetFile:
    big = bool(size and size > 50_000_000)
    return AssetFile(f"{HF}/{repo}/resolve/{rev}/{path}", name, size, sha256=sha256, is_json=is_json,
                     resumable=big)


@dataclass
class ModelInfo:
    id: str
    name: str
    role: str                    # для чего, по-русски
    license: str
    license_url: str
    web_ok: str                  # yes | check | no
    note: str
    files: list[AssetFile]
    subdir: str                  # папка внутри live/models

    @property
    def size(self) -> int:
        return sum(f.size or 0 for f in self.files)


@dataclass
class Pack:
    id: str
    name: str
    purpose: str
    models: list[ModelInfo] = field(default_factory=list)

    @property
    def size(self) -> int:
        return sum(m.size for m in self.models)


DS = "Lykon/dreamshaper-8"
DREAMSHAPER = ModelInfo(
    id="dreamshaper-8", name="DreamShaper 8 (Stable Diffusion 1.5)",
    role="Рисует кадр сцены 576×1024 по описанию: и реалистично, и стилизованно",
    license="CreativeML OpenRAIL-M", license_url=f"{HF}/{DS}",
    web_ok="yes",
    note="Коммерческое использование разрешено, но с запретами из приложения A лицензии "
         "(их нужно передать пользователям веб-версии в условиях сервиса). Безопасный фильтр SD не качается.",
    subdir="dreamshaper-8",
    files=[
        _hf(DS, DREAMSHAPER_REV, "model_index.json", "model_index.json", 642, is_json=True),
        _hf(DS, DREAMSHAPER_REV, "scheduler/scheduler_config.json", "scheduler/scheduler_config.json", 614, is_json=True),
        _hf(DS, DREAMSHAPER_REV, "tokenizer/merges.txt", "tokenizer/merges.txt", 524619),
        _hf(DS, DREAMSHAPER_REV, "tokenizer/special_tokens_map.json", "tokenizer/special_tokens_map.json", 472, is_json=True),
        _hf(DS, DREAMSHAPER_REV, "tokenizer/tokenizer_config.json", "tokenizer/tokenizer_config.json", 737, is_json=True),
        _hf(DS, DREAMSHAPER_REV, "tokenizer/vocab.json", "tokenizer/vocab.json", 1059962, is_json=True),
        _hf(DS, DREAMSHAPER_REV, "text_encoder/config.json", "text_encoder/config.json", 724, is_json=True),
        _hf(DS, DREAMSHAPER_REV, "text_encoder/model.fp16.safetensors", "text_encoder/model.fp16.safetensors",
            246144152, "fda1f312e49f667179f53878e6ac717d8f37d6119cc5adb76fba88895b94d0a7"),
        _hf(DS, DREAMSHAPER_REV, "unet/config.json", "unet/config.json", 1868, is_json=True),
        _hf(DS, DREAMSHAPER_REV, "unet/diffusion_pytorch_model.fp16.safetensors",
            "unet/diffusion_pytorch_model.fp16.safetensors",
            1719125304, "ac0a7f112b9485d3e0c492fad89891ba82c60d7b09653bf5083b5a2b592828f3"),
        _hf(DS, DREAMSHAPER_REV, "vae/config.json", "vae/config.json", 756, is_json=True),
        _hf(DS, DREAMSHAPER_REV, "vae/diffusion_pytorch_model.fp16.safetensors",
            "vae/diffusion_pytorch_model.fp16.safetensors",
            167335342, "ff38c7ec66a4ae76f466a3ade876522bff4fea8add1981cc433f518666cea33d"),
    ])

LCM = ModelInfo(
    id="lcm-lora-sdv1-5", name="LCM-LoRA для SD 1.5",
    role="Ускорение: 4–8 шагов вместо 25–30", license="OpenRAIL++-M",
    license_url=f"{HF}/latent-consistency/lcm-lora-sdv1-5", web_ok="yes",
    note="Коммерческое использование разрешено с запретами из лицензии.", subdir="lcm-lora",
    files=[_hf("latent-consistency/lcm-lora-sdv1-5", LCM_REV, "pytorch_lora_weights.safetensors",
               "pytorch_lora_weights.safetensors", 134621556,
               "8f90d840e075ff588a58e22c6586e2ae9a6f7922996ee6649a7f01072333afe4")])

IPA = ModelInfo(
    id="ip-adapter-plus-sd15", name="IP-Adapter Plus (SD 1.5)",
    role="Тот же персонаж во всех сценах: подмешивает картинку из «Персонажа»",
    license="Apache-2.0", license_url=f"{HF}/h94/IP-Adapter", web_ok="yes",
    note="Свободная лицензия.", subdir="ip-adapter",
    files=[_hf("h94/IP-Adapter", IPA_REV, "models/ip-adapter-plus_sd15.safetensors", "ip-adapter-plus_sd15.safetensors",
               98183288, "a1c250be40455cc61a43da1201ec3f1edaea71214865fb47f57927e06cbe4996")])

IPA_ENC = ModelInfo(
    id="ip-adapter-image-encoder", name="Кодировщик картинок CLIP ViT-H/14 (для IP-Adapter)",
    role="Один раз на персонажа переводит картинку в «отпечаток», который понимает IP-Adapter",
    license="Apache-2.0 (репозиторий h94/IP-Adapter; веса OpenCLIP ViT-H/14 — MIT)",
    license_url=f"{HF}/h94/IP-Adapter", web_ok="yes",
    note="Самый большой файл набора (2,5 ГБ), на видеокарте занимает ≈1,3 ГБ и сразу выгружается.",
    subdir="ip-image-encoder",
    files=[_hf("h94/IP-Adapter", IPA_REV, "models/image_encoder/config.json", "config.json", 560, is_json=True),
           _hf("h94/IP-Adapter", IPA_REV, "models/image_encoder/model.safetensors", "model.safetensors",
               2528373448, "6ca9667da1ca9e0b0f75e46bb030f7e011f44f86cbfb8d5a36590fcd7507b030")])

MUSETALK = ModelInfo(
    id="musetalk-1.5", name="MuseTalk 1.5",
    role="Двигает губы персонажа под голос сцены", license="MIT (код и веса)",
    license_url=f"{HF}/TMElyralab/MuseTalk", web_ok="check",
    note="MIT, но веса обучены на датасете HDTF и закрытых данных: авторы просят согласовать коммерческое "
         "использование с владельцами HDTF. Для личного использования — без ограничений; для платной веб-версии — проверить.",
    subdir="musetalk",
    files=[_hf("TMElyralab/MuseTalk", MUSETALK_REV, "musetalkV15/musetalk.json", "musetalk.json", 748, is_json=True),
           _hf("TMElyralab/MuseTalk", MUSETALK_REV, "musetalkV15/unet.pth", "unet.pth", 3400074924,
               "7ebf6c98c181e20838e4c0054e96e944ac60d5d692cc01db42839fe11b787007")])

SDVAE = ModelInfo(
    id="sd-vae-ft-mse", name="SD VAE ft-MSE (для MuseTalk)", role="Кодирует и восстанавливает область лица",
    license="MIT", license_url=f"{HF}/stabilityai/sd-vae-ft-mse", web_ok="yes", note="Свободная лицензия.",
    subdir="musetalk-vae",
    files=[_hf("stabilityai/sd-vae-ft-mse", SDVAE_REV, "config.json", "config.json", 547, is_json=True),
           _hf("stabilityai/sd-vae-ft-mse", SDVAE_REV, "diffusion_pytorch_model.safetensors",
               "diffusion_pytorch_model.safetensors", 334643276,
               "a1d993488569e928462932c8c38a0760b874d166399b14414135bd9c42df5815")])

WHISPER = ModelInfo(
    id="whisper-tiny", name="Whisper tiny (для MuseTalk)", role="Признаки звука для движения губ",
    license="Apache-2.0", license_url=f"{HF}/openai/whisper-tiny", web_ok="yes", note="Свободная лицензия.",
    subdir="musetalk-whisper",
    files=[_hf("openai/whisper-tiny", WHISPER_REV, "config.json", "config.json", 1983, is_json=True),
           _hf("openai/whisper-tiny", WHISPER_REV, "preprocessor_config.json", "preprocessor_config.json", 184990,
               is_json=True),
           _hf("openai/whisper-tiny", WHISPER_REV, "model.safetensors", "model.safetensors", 151061672,
               "7ebd0e69e78190ffe1438491fa05cc1f5c1aa3a4c4db3bc1723adbb551ea2395")])

FK = "hlhc/FLUX.2-klein-4B-bnb-4bit"
FLUX_KLEIN = ModelInfo(
    id="flux2-klein-4b-nf4", name="FLUX.2 [klein] 4B (сжатие NF4)",
    role="«Высокое качество»: рисует кадр по описанию и по картинке персонажа (несколько референсов)",
    license="Apache-2.0", license_url=f"{HF}/black-forest-labs/FLUX.2-klein-4B",
    web_ok="check",
    note="Модель Black Forest Labs под Apache-2.0 (коммерческое использование разрешено). Сжатую в 4 бита копию "
         f"выложил участник сообщества ({HF}/{FK}, тоже Apache-2.0): для личного использования — без ограничений, "
         "для платной веб-версии — проверить происхождение или сжать оригинал самим. VAE совпадает с оригиналом "
         "байт в байт (sha256).",
    subdir="flux2-klein-4b-nf4",
    files=[
        _hf(FK, FLUX_KLEIN_NF4_REV, "model_index.json", "model_index.json", 493, is_json=True),
        _hf(FK, FLUX_KLEIN_NF4_REV, "scheduler/scheduler_config.json", "scheduler/scheduler_config.json", 481,
            is_json=True),
        _hf(FK, FLUX_KLEIN_NF4_REV, "tokenizer/chat_template.jinja", "tokenizer/chat_template.jinja", 4168),
        _hf(FK, FLUX_KLEIN_NF4_REV, "tokenizer/tokenizer.json", "tokenizer/tokenizer.json", 11422650,
            "be75606093db2094d7cd20f3c2f385c212750648bd6ea4fb2bf507a6a4c55506", is_json=True),
        _hf(FK, FLUX_KLEIN_NF4_REV, "tokenizer/tokenizer_config.json", "tokenizer/tokenizer_config.json", 377,
            is_json=True),
        _hf(FK, FLUX_KLEIN_NF4_REV, "text_encoder/config.json", "text_encoder/config.json", 2074, is_json=True),
        _hf(FK, FLUX_KLEIN_NF4_REV, "text_encoder/generation_config.json", "text_encoder/generation_config.json", 214,
            is_json=True),
        _hf(FK, FLUX_KLEIN_NF4_REV, "text_encoder/model.safetensors", "text_encoder/model.safetensors",
            2653133899, "343a6e1fa77194b4fcc9e8a336ea18159c73c54cd223c35d50090c05f827a135"),
        _hf(FK, FLUX_KLEIN_NF4_REV, "transformer/config.json", "transformer/config.json", 999, is_json=True),
        _hf(FK, FLUX_KLEIN_NF4_REV, "transformer/diffusion_pytorch_model.safetensors",
            "transformer/diffusion_pytorch_model.safetensors",
            1999511936, "cef148dda6860f07a7ffd83b47fb4feec4980c9bc5067f3087fb933a9778ba3b"),
        _hf(FK, FLUX_KLEIN_NF4_REV, "vae/config.json", "vae/config.json", 952, is_json=True),
        _hf(FK, FLUX_KLEIN_NF4_REV, "vae/diffusion_pytorch_model.safetensors", "vae/diffusion_pytorch_model.safetensors",
            168120878, "ca70d2202afe6415bdbcb8793ba8cd99fd159cfe6192381504d6c4d3036e0f04"),
    ])

PACKS: list[Pack] = [
    Pack("images", "Кадры сцен", "Stable Diffusion 1.5 + LCM + IP-Adapter: рисует сцены с вашим персонажем",
         [DREAMSHAPER, LCM, IPA, IPA_ENC]),
    Pack("lipsync", "Губы под голос", "MuseTalk 1.5: персонаж говорит в кадре", [MUSETALK, SDVAE, WHISPER]),
    Pack("flux", "Кадры — высокое качество", "FLUX.2 [klein] 4B: детальнее и точнее по описанию, тот же персонаж "
         "по его картинке; на 4 ГБ заметно медленнее «Быстро»", [FLUX_KLEIN]),
]

# Облако NVIDIA: условия бесплатного ключа (API Trial Terms of Service, разделы 1.2 и 1.4)
NVIDIA_TERMS = {
    "name": "NVIDIA API Catalog (build.nvidia.com), бесплатный ключ",
    "license": "NVIDIA API Trial Terms of Service",
    "license_url": "https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf",
    "web_ok": "no",
    "note": "Только пробное использование, тестирование и оценка — не «production». Для личных экспериментов "
            "в настольной программе — на ваше усмотрение; для платной веб-версии — нельзя без подписки NVIDIA AI "
            "Enterprise. NVIDIA может сохранять запросы.",
}
GROQ_TERMS = {
    "name": "Groq (GroqCloud), бесплатный уровень", "license": "Groq Services Agreement",
    "license_url": "https://console.groq.com/docs/legal", "web_ok": "check",
    "note": "Лимиты бесплатного уровня маленькие; для платной веб-версии проверить условия и тариф.",
}


def pack(pid: str) -> Optional[Pack]:
    return next((p for p in PACKS if p.id == pid), None)


class LiveModels:
    """Скачивание/удаление наборов весов и пути к ним."""

    def __init__(self, data_dir: Path, downloader: Optional[Downloader] = None, packs: Optional[list[Pack]] = None):
        self.root = Path(data_dir) / "live" / "models"
        self.root.mkdir(parents=True, exist_ok=True)
        self.dl = downloader or Downloader(timeout=120)
        self.packs = packs if packs is not None else PACKS

    def get(self, pid: str) -> Optional[Pack]:
        return next((p for p in self.packs if p.id == pid), None)

    def model_dir(self, m: ModelInfo) -> Path:
        return self.root / m.subdir

    def path(self, model_id: str) -> Path:
        for p in self.packs:
            for m in p.models:
                if m.id == model_id:
                    return self.model_dir(m)
        raise KeyError(model_id)

    def model_installed(self, m: ModelInfo) -> bool:
        d = self.model_dir(m)
        for f in m.files:
            fp = d / f.name
            if not fp.is_file():
                return False
            if f.size is not None and fp.stat().st_size != f.size:
                return False
            if f.resumable and not (d / (f.name + ".ok")).is_file():
                return False  # большой файл без отметки проверки sha256
        return True

    def installed(self, pid: str) -> bool:
        p = self.get(pid)
        return p is not None and all(self.model_installed(m) for m in p.models)

    def _files(self, p: Pack) -> list[tuple[ModelInfo, list[AssetFile]]]:
        return [(m, m.files) for m in p.models]

    def start_download(self, pid: str) -> dict:
        p = self._must(pid)
        files = [AssetFile(f.url, f"{m.subdir}/{f.name}", f.size, f.md5, f.sha256, f.is_json, f.resumable)
                 for m, fs in self._files(p) for f in fs]
        free = shutil.disk_usage(self.root).free
        need = p.size - self._have_bytes(p)
        if need > free:
            raise RuntimeError(f"Не хватает места на диске: нужно ≈{need / 1e9:.1f} ГБ, свободно {free / 1e9:.1f} ГБ. "
                               "Выберите другую папку данных в «Настройках».")
        return self.dl.start(f"live:{pid}", files, self.root).public()

    def _have_bytes(self, p: Pack) -> int:
        n = 0
        for m in p.models:
            for f in m.files:
                for cand in (self.model_dir(m) / f.name, self.model_dir(m) / (f.name + ".part")):
                    if cand.is_file():
                        n += cand.stat().st_size
                        break
        return n

    def cancel_download(self, pid: str) -> dict:
        self._must(pid)
        return self.dl.cancel(f"live:{pid}").public()

    def delete(self, pid: str) -> None:
        p = self._must(pid)
        for m in p.models:
            shutil.rmtree(self.model_dir(m), ignore_errors=True)

    def _must(self, pid: str) -> Pack:
        p = self.get(pid)
        if not p:
            raise KeyError(pid)
        return p

    def status(self) -> list[dict]:
        out = []
        for p in self.packs:
            st = self.dl.state(f"live:{p.id}").public()
            out.append({
                "id": p.id, "name": p.name, "purpose": p.purpose, "size_bytes": p.size,
                "have_bytes": self._have_bytes(p), "installed": self.installed(p.id), "download": st,
                "models": [{"id": m.id, "name": m.name, "role": m.role, "size_bytes": m.size, "license": m.license,
                            "license_url": m.license_url, "web_ok": m.web_ok, "personal_only": m.web_ok == "no",
                            "note": m.note, "installed": self.model_installed(m)} for m in p.models],
            })
        return out
