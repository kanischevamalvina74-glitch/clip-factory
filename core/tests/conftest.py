import json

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
