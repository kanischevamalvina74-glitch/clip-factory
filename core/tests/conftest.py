import json
import os

import pytest

GOOD = {
    "title": "Три факта о сне",
    "scenes": [
        {"template": "title", "duration_s": 2, "text": "Три факта о сне", "subtext": "Коротко"},
        {"template": "bar_chart", "duration_s": 2, "text": "Сколько спим", "items": ["Дети: 10", "Взрослые: 8"]},
    ],
}


class FakeLLM:
    """Отдаёт заранее заданные ответы по очереди и запоминает запросы."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, messages, temperature=None, schema=None):
        self.calls.append(messages)
        self.schemas = getattr(self, "schemas", []) + [schema]
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)


@pytest.fixture
def good_script():
    return json.loads(json.dumps(GOOD))


# Прогон всего набора на PostgreSQL: CLIPFACTORY_TEST_DATABASE_URL=postgresql://… python -m pytest
# (в CI — отдельная задача с сервисом postgres). Каждый тест получает пустую базу.
PG_TEST_URL = os.environ.get("CLIPFACTORY_TEST_DATABASE_URL")


@pytest.fixture(autouse=True)
def _postgres_db(monkeypatch):
    if not PG_TEST_URL:
        yield
        return
    import psycopg

    with psycopg.connect(PG_TEST_URL, autocommit=True) as c:
        c.execute("DROP TABLE IF EXISTS jobs, projects, series, workers, users, sessions")
    monkeypatch.setenv("CLIPFACTORY_DATABASE_URL", PG_TEST_URL)
    yield
