"""Облачные сервисы по ключам пользователя: Groq и NVIDIA (build.nvidia.com).

- Groq: OpenAI-совместимый LLM (https://api.groq.com/openai/v1), список моделей — GET /models
  во время работы; Whisper для точного времени слов в субтитрах.
- NVIDIA: OpenAI-совместимый LLM (https://integrate.api.nvidia.com/v1) и генерация картинок
  https://ai.api.nvidia.com/v1/genai/<модель>. Какие модели доступны конкретному ключу, заранее
  неизвестно, поэтому кнопка «Проверить ключ» пробует каждую.

Ключ уходит только в заголовке Authorization своему сервису и вычищается из текста ошибок.
На 429 — до трёх повторов с паузой (Retry-After, не больше 30 с), затем понятная ошибка.
"""
from __future__ import annotations

import base64
import io
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import httpx

GROQ_BASE = "https://api.groq.com/openai/v1"
NVIDIA_LLM_BASE = "https://integrate.api.nvidia.com/v1"
NVIDIA_GENAI_BASE = "https://ai.api.nvidia.com/v1/genai"
GROQ_WHISPER = "whisper-large-v3-turbo"
NOT_CHAT = ("whisper", "guard", "tts", "playai", "orpheus", "distil", "prompt-guard", "embed", "rerank",
            "vision-only", "parakeet")


class CloudError(RuntimeError):
    pass


class RateLimited(CloudError):
    pass


class ContentFiltered(CloudError):
    pass


@dataclass(frozen=True)
class ImageModel:
    id: str
    name: str
    kind: str        # flux | flux2 | sdxl — формат тела запроса
    width: int
    height: int
    steps: int
    verified: bool   # схема запроса сверена с API Reference на build.nvidia.com


# Схемы flux.1-schnell и flux.2-klein-4b сверены 2026-12-04 (build.nvidia.com/.../apireference.md).
# sdxl-turbo — старый формат text_prompts, страница справки не нашлась: проверяется только кнопкой.
IMAGE_MODELS: list[ImageModel] = [
    ImageModel("black-forest-labs/flux.1-schnell", "FLUX.1 [schnell]", "flux", 768, 1344, 4, True),
    ImageModel("black-forest-labs/flux.2-klein-4b", "FLUX.2 [klein] 4B", "flux2", 768, 1344, 4, True),
    ImageModel("stabilityai/sdxl-turbo", "SDXL Turbo", "sdxl", 512, 512, 2, False),
]


def image_model(mid: Optional[str]) -> Optional[ImageModel]:
    return next((m for m in IMAGE_MODELS if m.id == mid), None)


Sleep = Callable[[float], None]
ClientFactory = Callable[[float], httpx.Client]


def _client(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": "ClipFactory/0.1 (+local app)"})


class CloudHTTP:
    def __init__(self, client_factory: ClientFactory = _client, sleep: Sleep = time.sleep, retries: int = 3):
        self.client_factory, self.sleep, self.retries = client_factory, sleep, retries

    def request(self, service: str, key: str, method: str, url: str, timeout: float = 60, **kw) -> httpx.Response:
        headers = {**kw.pop("headers", {}), "Authorization": f"Bearer {key}", "Accept": "application/json"}
        last: Optional[httpx.Response] = None
        for attempt in range(self.retries + 1):
            try:
                with self.client_factory(timeout) as c:
                    r = c.request(method, url, headers=headers, **kw)
            except httpx.HTTPError as e:
                raise CloudError(f"{service}: нет связи ({type(e).__name__}). Проверьте интернет.") from None
            if r.status_code != 429:
                return r
            last = r
            if attempt < self.retries:
                try:
                    wait = float(r.headers.get("retry-after", "") or 0)
                except ValueError:
                    wait = 0.0
                self.sleep(min(30.0, max(wait, 2.0 * (2 ** attempt))))
        raise RateLimited(f"{service}: превышен лимит бесплатных запросов. Подождите минуту и повторите "
                          f"(ответ {last.status_code if last else 429}).")


def _err(service: str, r: httpx.Response, key: str) -> CloudError:
    body = r.text[:200].replace(key, "***") if key else r.text[:200]
    if r.status_code in (401, 403):
        return CloudError(f"{service}: ключ не подходит или отозван ({r.status_code}). Проверьте его в «Настройках».")
    if r.status_code == 404:
        return CloudError(f"{service}: модель недоступна для этого ключа (404). {body}")
    return CloudError(f"{service}: ошибка {r.status_code}. {body}")


# ---------- LLM ----------
def list_chat_models(http: CloudHTTP, service: str, base: str, key: str) -> list[dict]:
    if not key:
        raise CloudError(f"{service}: не указан ключ")
    r = http.request(service, key, "GET", base.rstrip("/") + "/models", timeout=20)
    if r.status_code >= 400:
        raise _err(service, r, key)
    out = []
    for m in (r.json().get("data") or []):
        mid = str(m.get("id") or "")
        if not mid or m.get("active") is False or any(x in mid.lower() for x in NOT_CHAT):
            continue
        out.append({"id": mid, "owned_by": m.get("owned_by") or "", "context_window": m.get("context_window")})
    return sorted(out, key=lambda x: x["id"])


# ---------- Groq Whisper: время слов ----------
def groq_words(http: CloudHTTP, key: str, wav: Path, language: str = "ru", model: str = GROQ_WHISPER) -> list[dict]:
    """[{word, start, end}] для файла. Нужен для субтитров «по словам»."""
    if not key:
        raise CloudError("Groq: не указан ключ")
    data = Path(wav).read_bytes()
    if len(data) > 24_000_000:
        raise CloudError("Groq: файл озвучки сцены больше 25 МБ")
    files = {"file": (Path(wav).name, data, "audio/wav")}
    form = {"model": model, "response_format": "verbose_json", "language": language,
            "timestamp_granularities[]": ["word"], "temperature": "0"}
    r = http.request("Groq", key, "POST", GROQ_BASE + "/audio/transcriptions", timeout=120, files=files, data=form)
    if r.status_code >= 400:
        raise _err("Groq", r, key)
    words = []
    for w in (r.json().get("words") or []):
        try:
            words.append({"word": str(w["word"]).strip(), "start": float(w["start"]), "end": float(w["end"])})
        except (KeyError, TypeError, ValueError):
            continue
    return [w for w in words if w["word"]]


# ---------- NVIDIA: картинки ----------
def _body(m: ImageModel, prompt: str, seed: int, steps: Optional[int] = None) -> dict:
    st = steps or m.steps
    if m.kind == "flux":
        return {"prompt": prompt, "width": m.width, "height": m.height, "seed": seed, "steps": st, "cfg_scale": 0}
    if m.kind == "flux2":
        return {"prompt": prompt, "mode": "Image Generation", "width": m.width, "height": m.height,
                "seed": seed, "steps": st, "cfg_scale": 0}
    return {"text_prompts": [{"text": prompt, "weight": 1}], "seed": seed, "steps": st, "sampler": "K_EULER_ANCESTRAL"}


def looks_blank(jpeg: bytes) -> bool:
    """Почти однотонная белая картинка — так FLUX иногда отвечает 200 на отфильтрованный запрос."""
    try:
        from PIL import Image, ImageStat
        im = Image.open(io.BytesIO(jpeg)).convert("L").resize((64, 64))
        st = ImageStat.Stat(im)
        return st.mean[0] > 245 and st.stddev[0] < 4
    except Exception:  # noqa: BLE001
        return False


def nvidia_image(http: CloudHTTP, key: str, model: Optional[str], prompt: str, seed: int = 0,
                 steps: Optional[int] = None) -> bytes:
    """JPEG/PNG-байты. ContentFiltered — если сработал фильтр (в т.ч. «200 + белая картинка»)."""
    m = image_model(model)
    if not m:
        raise CloudError(f"NVIDIA: неизвестная модель {model}")
    if not key:
        raise CloudError("NVIDIA: не указан ключ")
    r = http.request("NVIDIA", key, "POST", f"{NVIDIA_GENAI_BASE}/{m.id}", timeout=180,
                     json=_body(m, prompt[:2000], int(seed) % 2_147_483_647, steps))
    if r.status_code >= 400:
        raise _err("NVIDIA", r, key)
    try:
        art = (r.json().get("artifacts") or [])[0]
    except Exception:  # noqa: BLE001
        raise CloudError("NVIDIA: неожиданный ответ без картинки") from None
    reason = str(art.get("finishReason") or "SUCCESS").upper()
    if reason == "CONTENT_FILTERED":
        raise ContentFiltered("NVIDIA: фильтр содержимого отклонил описание сцены")
    if reason not in ("SUCCESS", ""):
        raise CloudError(f"NVIDIA: генерация не удалась ({reason})")
    try:
        raw = base64.b64decode(art.get("base64") or "")
    except Exception:  # noqa: BLE001
        raw = b""
    if not raw:
        raise CloudError("NVIDIA: пустая картинка")
    if looks_blank(raw):
        raise ContentFiltered("NVIDIA: вернулась пустая белая картинка (похоже, сработал фильтр)")
    return raw


SOFTEN = ("blood", "gun", "weapon", "kill", "dead", "naked", "nude", "sexy", "violent", "fight", "drunk", "drug",
          "knife", "war", "bomb", "smoking", "cigarette", "beer", "wine", "alcohol")


def soften_prompt(prompt: str) -> str:
    """Переписывает описание для повторной попытки после фильтра: убирает рискованные слова."""
    words = [w for w in prompt.replace(",", " , ").split() if w.strip(".,!?").lower() not in SOFTEN]
    text = " ".join(words).replace(" , ", ", ")
    return "family-friendly, wholesome, safe for work, " + text


def probe_image_models(http: CloudHTTP, key: str) -> list[dict]:
    """Пробует каждую модель маленьким запросом. Доступны только ответившие картинкой."""
    out = []
    for m in IMAGE_MODELS:
        row = {"id": m.id, "name": m.name, "available": False, "error": None, "verified_schema": m.verified,
               "checked_at": time.time()}
        try:
            nvidia_image(http, key, m.id, "a small blue ceramic cup on a wooden table, studio photo", seed=1, steps=1)
            row["available"] = True
        except ContentFiltered:
            row["available"] = True  # модель отвечает; фильтр на безобидный запрос — редкость
        except RateLimited as e:
            row["error"] = str(e)
        except CloudError as e:
            msg = str(e)
            if "404" in msg:
                msg = "Недоступна для вашего ключа (только для скачивания или не включена в аккаунте)"
            row["error"] = msg[:200]
        out.append(row)
    return out
