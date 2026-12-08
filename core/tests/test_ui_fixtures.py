"""Фикстуры экранных тестов фронтенда совпадают по форме с ответами ядра.

Если тест упал, ядро поменяло ответ: перезапишите фикстуры (`PYTHONPATH=.:tests python scripts/ui_fixtures.py`)
и прогоните экранные тесты фронтенда (`npx vitest run src/__tests__/screens.test.tsx` в app).
"""
import importlib.util
import json
from pathlib import Path

CORE = Path(__file__).resolve().parents[1]
# ответы зависят от машины (видеокарта, установленные модули и голоса) — сравниваем только наличие
ENV = {"GET /api/gpu", "GET /api/live/status", "GET /api/modules", "GET /api/asr", "GET /api/myvoice",
       "GET /api/voices", "GET /api/setup/status", "GET /api/cloud", "GET /api/broll/status", "GET /api/llm/pull",
       "GET /api/character/gen/options", "GET /api/motion", "GET /api/modules/motion-hyperframes",
       "GET /api/modules/motion-remotion"}


def shape(v):
    if isinstance(v, dict):
        return {k: shape(x) for k, x in sorted(v.items())}
    if isinstance(v, list):
        return [shape(v[0])] if v and isinstance(v[0], (dict, list)) else []
    return None


def test_ui_fixtures_match_core():
    spec = importlib.util.spec_from_file_location("ui_fixtures", CORE / "scripts" / "ui_fixtures.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    saved = json.loads(mod.OUT.read_text(encoding="utf-8"))
    fresh = mod.build()
    assert sorted(saved) == sorted(fresh)
    for key in sorted(set(fresh) - ENV):
        assert shape(saved[key]) == shape(fresh[key]), f"{key}: ответ ядра изменился — перезапишите фикстуры"
