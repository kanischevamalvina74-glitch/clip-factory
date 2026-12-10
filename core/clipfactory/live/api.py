"""HTTP API «Живых сцен», видеокарты и облачных ключей.

GET  /api/gpu                         — видеокарта и профиль (?refresh=1 — определить заново)
GET  /api/live/status                 — что доступно: профиль, модуль, наборы весов, облако, лицензии
POST /api/live/models/{pack}/download — скачать набор весов (images | lipsync | flux), с докачкой
POST /api/live/models/{pack}/cancel   — остановить загрузку (скачанная часть остаётся для докачки)
DELETE /api/live/models/{pack}        — удалить набор
GET  /api/cloud                       — облако: заданы ли ключи (без самих ключей), проверенные модели
PUT  /api/cloud/keys                  — {"groq": "...", "nvidia": "..."}; пустая строка — удалить ключ
GET  /api/cloud/groq/models           — модели Groq для сценариев (GET /models на сервере Groq)
GET  /api/cloud/nvidia/models         — модели NVIDIA для сценариев
POST /api/cloud/nvidia/check          — «Проверить ключ»: пробует каждую модель картинок
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..cloud import (GROQ_BASE, IMAGE_MODELS, NVIDIA_LLM_BASE, CloudError, CloudHTTP, list_chat_models,
                     probe_image_models)
from ..config import SettingsStore
from ..keystore import SecretStore
from ..modules import TORCH_VERSION, ModuleSpec, register_module
from .catalog import GROQ_TERMS, NVIDIA_TERMS, LiveModels
from .gpu import GpuCache
from .local_flux import deps_problem
from .pipeline import DEPS, LivePipeline, deps_installed

CUDA_INDEX = "https://download.pytorch.org/whl/cu124"
TORCH_PIN = f"torch=={TORCH_VERSION}"   # последняя сборка PyTorch под CUDA 12.4 (поддерживает GTX 16xx); accelerate 1.x просит ≥2.6
# Flux2KleinPipeline впервые вышел в diffusers 0.37.0 (2026-03-05); проверено на 0.43.0.
# transformers 5: сжатый в 4 бита Qwen3 из набора «Высокое качество» сохранён в формате transformers 5.
LIVE_PIP = [TORCH_PIN, "diffusers>=0.37,<0.44", "transformers>=5,<6", "accelerate>=1.0", "safetensors>=0.4",
            "peft>=0.12", "bitsandbytes>=0.45"]
# Второй шаг снова называет torch==2.6.0 с индексом CUDA: иначе pip подтянул бы с PyPI CPU-версию torch
# как зависимость accelerate. Уже скачанный файл берётся из кэша pip.
LIVE_STEPS = [([TORCH_PIN], ["--upgrade", "--index-url", CUDA_INDEX]),
              (LIVE_PIP, ["--upgrade", "--extra-index-url", CUDA_INDEX])]

register_module(ModuleSpec(
    id="live",
    name="Живые сцены (PyTorch CUDA + diffusers)",
    purpose="Кадры сцен на своей видеокарте NVIDIA (Stable Diffusion 1.5 и FLUX.2 klein) и губы под голос (MuseTalk)",
    imports=list(DEPS),
    pip_steps=LIVE_STEPS,
    size_hint="≈3 ГБ (PyTorch с CUDA 12.4) + веса моделей отдельно: «Быстро» ≈4,9 ГБ, губы ≈3,9 ГБ, "
              "«Высокое качество» ≈4,8 ГБ",
    used_by=["Живые сцены"],
    docs_url="https://pytorch.org/get-started/locally/",
    notes=["Нужен драйвер NVIDIA 528.33 или новее.",
           "PyTorch с CUDA заменяет CPU-версию из модуля «PyTorch (CPU)»: голоса Silero и «Мой голос» продолжат работать.",
           "Веса моделей качаются кнопками ниже, в папку данных."],
))


def _flux_libs_ok() -> bool:
    return deps_installed() and not deps_problem()


register_module(ModuleSpec(
    id="live-hq",
    name="Живые сцены — высокое качество (FLUX.2 klein)",
    purpose="Обновляет библиотеки модуля «Живые сцены» для режима «Высокое качество»: diffusers 0.37+, "
            "transformers 5 и bitsandbytes (4-битные веса)",
    imports=list(DEPS) + ["bitsandbytes"],
    check=_flux_libs_ok,
    pip_steps=LIVE_STEPS,
    size_hint="≈0,2 ГБ поверх модуля «Живые сцены» (если он уже стоит) + веса ≈4,8 ГБ отдельно",
    used_by=["Живые сцены: «Высокое качество»"],
    docs_url="https://huggingface.co/black-forest-labs/FLUX.2-klein-4B",
    notes=["Те же команды, что у модуля «Живые сцены»: если ставите с нуля — достаточно выполнить их один раз.",
           "Оценка, не замер: на 4 ГБ видеопамяти кадр ≈40–90 с (в fp32-режиме GTX 16xx — 2–4 мин), "
           "в ОЗУ занято ≈6–8 ГБ."],
))


def engines_info(av: dict, models: LiveModels) -> list[dict]:
    """Движки кадров для выбора в настройках «Живых сцен»: размер скачивания и честные оценки скорости."""
    sd, fx = models.get("images"), models.get("flux")
    prof = av.get("profile", "none")
    return [
        {"id": "sd15", "name": "Быстро — SD 1.5", "pack": "images", "size_bytes": sd.size if sd else 0,
         "installed": av["packs"]["images"], "available": bool(av["packs"]["images"] and prof != "none"),
         "speed": "Оценка: кадр ≈20–60 с на 4 ГБ (fp32-режим GTX 16xx ≈1–3 мин), ≈5–20 с на 6 ГБ+",
         "quality": "Хорошо для стилизации; персонаж держится через IP-Adapter", "reason": ""},
        {"id": "flux2_klein", "name": "Высокое качество — FLUX.2 klein", "pack": "flux",
         "size_bytes": fx.size if fx else 0, "installed": av["packs"].get("flux", False),
         "available": bool(av.get("flux", {}).get("available")),
         "speed": ("Оценка: кадр ≈40–90 с на 4 ГБ (fp32-режим GTX 16xx ≈2–4 мин), ≈10–25 с на 6 ГБ+; "
                   "ролик из 6 сцен на 4 ГБ — на 5–15 мин дольше, чем «Быстро»"),
         "quality": "Детальнее и точнее по описанию; персонаж — по его картинке (референс)",
         "memory": "Оценка: ≈3–3,7 ГБ видеопамяти и ≈6–8 ГБ ОЗУ во время работы",
         "reason": av.get("flux", {}).get("reason", "")},
    ]


def make_router(settings: SettingsStore, keys: SecretStore, models: LiveModels, gpu: GpuCache,
                pipeline: LivePipeline, http: CloudHTTP) -> APIRouter:
    r = APIRouter()

    @r.get("/api/gpu")
    def gpu_info(refresh: bool = False):
        return gpu.get(refresh).public()

    @r.get("/api/live/status")
    def live_status():
        av = pipeline.availability()
        return {**av, "gpu_profile": gpu.get().public(), "packs_detail": models.status(),
                "engines": engines_info(av, models),
                "models_dir": str(models.root), "cloud_terms": [NVIDIA_TERMS, GROQ_TERMS]}

    @r.post("/api/live/models/{pid}/download")
    def live_download(pid: str):
        if not models.get(pid):
            raise HTTPException(404, "Нет такого набора")
        try:
            return models.start_download(pid)
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from None

    @r.post("/api/live/models/{pid}/cancel")
    def live_cancel(pid: str):
        if not models.get(pid):
            raise HTTPException(404, "Нет такого набора")
        return models.cancel_download(pid)

    @r.delete("/api/live/models/{pid}")
    def live_delete(pid: str):
        if not models.get(pid):
            raise HTTPException(404, "Нет такого набора")
        models.delete(pid)
        return {"ok": True, "packs": models.status()}

    def cloud_public() -> dict:
        cs = settings.load().cloud
        return {"storage": keys.kind, "groq": {"key_set": keys.has("groq"), "terms": GROQ_TERMS},
                "nvidia": {"key_set": keys.has("nvidia"), "terms": NVIDIA_TERMS,
                           "image_models": cs.nvidia_image_models or [
                               {"id": m.id, "name": m.name, "available": None, "error": None} for m in IMAGE_MODELS],
                           "image_model": cs.nvidia_image_model},
                "whisper_captions": cs.whisper_captions}

    @r.get("/api/cloud")
    def cloud_get():
        return cloud_public()

    @r.put("/api/cloud/keys")
    def cloud_keys(body: dict):
        for name in ("groq", "nvidia"):
            if name in body:
                v = body[name]
                if v is not None and not isinstance(v, str):
                    raise HTTPException(422, "Ключ должен быть строкой")
                try:
                    keys.set(name, v or "")
                except ValueError as e:
                    raise HTTPException(422, str(e)) from None
                if name == "nvidia":  # новый ключ — старая проверка моделей больше не верна
                    settings.update({"cloud": {"nvidia_image_models": []}})
        return cloud_public()

    def models_of(service: str, base: str, name: str):
        try:
            return {"models": list_chat_models(http, service, base, keys.get(name))}
        except CloudError as e:
            raise HTTPException(502, keys.redact(str(e))) from None

    @r.get("/api/cloud/groq/models")
    def groq_models():
        return models_of("Groq", GROQ_BASE, "groq")

    @r.get("/api/cloud/nvidia/models")
    def nvidia_models():
        return models_of("NVIDIA", NVIDIA_LLM_BASE, "nvidia")

    @r.post("/api/cloud/nvidia/check")
    def nvidia_check():
        key = keys.get("nvidia")
        if not key:
            raise HTTPException(400, "Сначала введите ключ NVIDIA")
        rows = probe_image_models(http, key)
        for row in rows:
            if row.get("error"):
                row["error"] = keys.redact(row["error"])
        cs = settings.load().cloud
        ok = [x["id"] for x in rows if x["available"]]
        chosen = cs.nvidia_image_model if cs.nvidia_image_model in ok else (ok[0] if ok else "")
        settings.update({"cloud": {"nvidia_image_models": rows, "nvidia_image_model": chosen}})
        return cloud_public()

    return r
