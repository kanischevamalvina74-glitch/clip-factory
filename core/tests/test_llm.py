import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from clipfactory.config import LLMSettings
from clipfactory.llm import LLMError, list_ollama_models, make_client, test_connection as check_connection
from clipfactory.script import generate_script
from conftest import GOOD


class FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/tags":
            self._send(200, {"models": [{"name": "qwen2.5:7b"}, {"name": "llama3.2:3b"}]})
        else:
            self._send(404, {})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        req = json.loads(self.rfile.read(n))
        assert req["model"] == "qwen2.5:7b"
        self._send(200, {"choices": [{"message": {"content": json.dumps(GOOD, ensure_ascii=False)}}]})


@pytest.fixture
def ollama():
    srv = HTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_ollama_models_and_generation(ollama):
    assert list_ollama_models(ollama) == ["llama3.2:3b", "qwen2.5:7b"]
    s = LLMSettings(provider="ollama", ollama_base_url=ollama, ollama_model="qwen2.5:7b")
    assert check_connection(s)["ok"] is True
    script = generate_script(make_client(s), "сон", 4)
    assert script.title == "Три факта о сне"


def test_missing_model_reported(ollama):
    s = LLMSettings(provider="ollama", ollama_base_url=ollama, ollama_model="nope")
    r = check_connection(s)
    assert r["ok"] is False and "ollama pull nope" in r["message"]


def test_unreachable():
    with pytest.raises(LLMError):
        list_ollama_models("http://127.0.0.1:9", timeout=1)


def test_api_requires_key():
    assert check_connection(LLMSettings(provider="openai-compatible", api_key=""))["ok"] is False
