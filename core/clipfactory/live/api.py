"""HTTP API «Живых сцен», видеокарты и облачных ключей.

GET  /api/gpu                         — видеокарта и профиль (?refresh=1 — определить заново)
GET  /api/live/status                 — что доступно: профиль, модуль, наборы весов, облако, лицензии
POST /api/live/models/{pack}/download — скачать набор весов (images | lipsync), с докачкой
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
from ..modules import ModuleSpec, register_module
from .catalog import GROQ_TERMS, NVIDIA_TERMS, LiveModels
from .gpu import GpuCache
from .pipeline import DEPS, LivePipeline

CUDA_INDEX = "https://download.pytorch.org/whl/cu124"

register_module(ModuleSpec(
    id="live",
    name="Живые сцены (PyTorch CUDA + diffusers)",
    purpose="Кадры сцен на своей видеокарте NVIDIA (Stable Diffusion 1.5) и губы под голос (MuseTalk)",
    imports=list(DEPS),
    pip_steps=[(["torch"], ["--upgrade", "--index-url", CUDA_INDEX]),
               (["diffusers>=0.31,<0.36", "transformers>=4.44,<5", "accelerate>=0.33", "safetensors>=0.4",
                 "peft>=0.12"], [])],
    size_hint="≈3 ГБ (PyTorch с CUDA 12.4) + веса моделей ≈8,8 ГБ отдельно",
    used_by=["Живые сцены"],
    docs_url="https://pytorch.org/get-started/locally/",
    notes=["Нужен драйвер NVIDIA 528.33 или новее.",
           "PyTorch с CUDA заменяет CPU-версию из модуля «PyTorch (CPU)»: голоса Silero и «Мой голос» продолжат работать.",
           "Веса моделей качаются кнопками ниже, в папку данных."],
))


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
                "models_dir": str(models.root), "cloud_terms": [NVIDIA_TERMS, GROQ_TERMS]}

    @r.post("/api/live/models/{pid}/download")
    def live_download(pid: str):
        if not models.get(pid):
            raise HTTPException(404, "Нет такого набора")
        try:
            return models.start_download(pid)
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from None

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
