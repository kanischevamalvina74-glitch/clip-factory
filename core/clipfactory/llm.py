"""LLM-клиенты: Ollama (через OpenAI-совместимый /v1) и любой OpenAI-совместимый API."""
from __future__ import annotations

from typing import Protocol

from urllib.parse import urlparse

import httpx

from .config import LLMSettings


class LLMError(RuntimeError):
    pass


def _is_local(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def _http(url: str, timeout: float) -> httpx.Client:
    # локальная Ollama не должна ходить через системный прокси
    return httpx.Client(timeout=timeout, trust_env=not _is_local(url))


class LLMClient(Protocol):
    def chat(self, messages: list[dict], temperature: float | None = None, schema: dict | None = None) -> str: ...


class OpenAICompatClient:
    def __init__(self, base_url: str, model: str, api_key: str = "", timeout: float = 180, temperature: float = 0.7,
                 structured: str = "json_object"):
        self.base_url = base_url.rstrip("/")
        # "json_schema" (Ollama ≥ 0.5: строгая схема), "json_object" или "" — без формата
        self.structured = structured
        self.model = model
        self._api_key = api_key
        self.timeout = timeout
        self.temperature = temperature

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json", "X-Title": "Clip Factory"}
        if self._api_key:
            h["Authorization"] = f"Bearer {self._api_key}"
        return h

    def _format(self, schema: dict | None) -> dict | None:
        if schema is None or not self.structured:
            return None
        if self.structured == "json_schema":
            return {"type": "json_schema", "json_schema": {"name": "script", "strict": True, "schema": schema}}
        return {"type": "json_object"}

    def chat(self, messages: list[dict], temperature: float | None = None, schema: dict | None = None) -> str:
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature if temperature is None else temperature,
            "stream": False,
        }
        fmt = self._format(schema)
        if fmt:
            body["response_format"] = fmt
        r = self._post(body)
        if fmt and r.status_code in (400, 422):
            # сервер или модель не умеют response_format — повторяем без него и больше не просим
            self.structured = ""
            body.pop("response_format", None)
            r = self._post(body)
        if r.status_code >= 400:
            text = r.text[:300].replace(self._api_key, "***") if self._api_key else r.text[:300]
            raise LLMError(f"Модель ответила {r.status_code}: {text}")
        try:
            return r.json()["choices"][0]["message"]["content"] or ""
        except Exception:
            raise LLMError("Неожиданный формат ответа модели") from None

    def _post(self, body: dict) -> httpx.Response:
        try:
            with _http(self.base_url, self.timeout) as c:
                return c.post(f"{self.base_url}/chat/completions", json=body, headers=self._headers())
        except httpx.HTTPError as e:
            raise LLMError(f"Нет связи с моделью: {type(e).__name__}") from None


def make_client(s: LLMSettings) -> OpenAICompatClient:
    if s.provider == "ollama":
        return OpenAICompatClient(s.ollama_base_url.rstrip("/") + "/v1", s.ollama_model, "", s.timeout_s, s.temperature,
                                  structured="json_schema")
    return OpenAICompatClient(s.api_base_url, s.api_model, s.api_key, s.timeout_s, s.temperature)


def list_ollama_models(base_url: str, timeout: float = 5) -> list[str]:
    try:
        with _http(base_url, timeout) as c:
            r = c.get(base_url.rstrip("/") + "/api/tags")
        r.raise_for_status()
        return sorted(m.get("name", "") for m in r.json().get("models", []) if m.get("name"))
    except Exception as e:
        raise LLMError(f"Ollama недоступна по адресу {base_url}: {type(e).__name__}") from None


def test_connection(s: LLMSettings) -> dict:
    """Проверка подключения. Возвращает {ok, message, models?}."""
    if s.provider == "ollama":
        try:
            models = list_ollama_models(s.ollama_base_url)
        except LLMError as e:
            return {"ok": False, "message": str(e)}
        if s.ollama_model not in models and f"{s.ollama_model}:latest" not in models:
            return {"ok": False, "models": models,
                    "message": f"Ollama работает, но модели «{s.ollama_model}» нет. Выполните: ollama pull {s.ollama_model}"}
        return {"ok": True, "models": models, "message": f"Ollama работает, модель {s.ollama_model} найдена"}
    if not s.api_key:
        return {"ok": False, "message": "Не указан API-ключ"}
    try:
        out = make_client(s).chat([{"role": "user", "content": "Ответь одним словом: ок"}], temperature=0)
    except LLMError as e:
        return {"ok": False, "message": str(e)}
    return {"ok": True, "message": f"API отвечает ({s.api_model}): {out.strip()[:40]}"}
