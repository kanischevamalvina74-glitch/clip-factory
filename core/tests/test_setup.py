import json

import httpx
from fastapi.testclient import TestClient

from clipfactory.main import create_app
from clipfactory.setup_api import OllamaPull
from clipfactory.store import Store
from conftest import GOOD, FakeLLM


def _pull_with(handler):
    return OllamaPull(client_factory=lambda url: httpx.Client(transport=httpx.MockTransport(handler)))


def _ndjson(*events):
    return httpx.Response(200, content="\n".join(json.dumps(e) for e in events).encode())


def make(tmp_path, pull=None):
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, ollama_pull=pull)
    return TestClient(app)


def test_status_and_done(tmp_path, monkeypatch):
    monkeypatch.setattr("clipfactory.setup_api.test_connection", lambda s, k: {"ok": False, "message": "нет Ollama"})
    c = make(tmp_path)
    st = c.get("/api/setup/status").json()
    assert st["done"] is False
    assert st["llm"]["provider"] == "ollama" and st["llm"]["ok"] is False
    assert st["voice"]["recommended"]["id"] == "ru_RU-denis-medium"
    assert st["voice"]["installed"] == []
    assert c.post("/api/setup/done").json() == {"ok": True}
    assert c.get("/api/setup/status?check_llm=false").json()["done"] is True
    assert c.get("/api/settings").json()["ui"]["first_run_done"] is True


def test_existing_series_means_done(tmp_path, monkeypatch):
    monkeypatch.setattr("clipfactory.setup_api.test_connection", lambda s, k: {"ok": True, "message": ""})
    c = make(tmp_path)
    Store(tmp_path / "clipfactory.sqlite3").create_series("Космос", 1, 30, None)
    assert c.get("/api/setup/status").json()["done"] is True


def test_pull_progress_and_success():
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        seen["url"] = str(req.url)
        return _ndjson({"status": "pulling manifest"},
                       {"status": "downloading", "total": 100, "completed": 40},
                       {"status": "success"})

    p = _pull_with(handler)
    st = p.run("http://127.0.0.1:11434/", "qwen2.5:7b")
    assert st["status"] == "done" and st["progress"] == 1.0
    assert seen["url"] == "http://127.0.0.1:11434/api/pull"
    assert seen["body"] == {"model": "qwen2.5:7b", "stream": True}


def test_pull_error_from_ollama():
    p = _pull_with(lambda req: _ndjson({"status": "pulling"}, {"error": "pull model manifest: file does not exist"}))
    st = p.run("http://127.0.0.1:11434", "nope")
    assert st["status"] == "error" and "does not exist" in st["error"]


def test_pull_ollama_down():
    def handler(req):
        raise httpx.ConnectError("refused")

    st = _pull_with(handler).run("http://127.0.0.1:11434", "qwen2.5:7b")
    assert st["status"] == "error" and "Ollama недоступна" in st["error"]


def test_pull_endpoint_only_for_ollama(tmp_path):
    p = _pull_with(lambda req: _ndjson({"status": "success"}))
    c = make(tmp_path, pull=p)
    r = c.post("/api/llm/pull", json={})
    assert r.status_code == 200
    c.put("/api/settings", json={"llm": {"provider": "groq"}})
    assert c.post("/api/llm/pull", json={}).status_code == 409
