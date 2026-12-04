import pytest

from clipfactory.llm import LLMError
from clipfactory.script import Script, extract_json, generate_script, parse_script, sanitize_raw
from conftest import GOOD, FakeLLM


def test_parse_valid_json(good_script):
    s = parse_script('Вот сценарий:\n```json\n' + __import__("json").dumps(good_script, ensure_ascii=False) + "\n```")
    assert s.title == "Три факта о сне"
    assert [x.template for x in s.scenes] == ["title", "bar_chart"]


def test_sanitize_unknown_template_and_junk():
    raw = {"title": "  **Тест**  ", "scenes": [
        {"template": "fancy", "text": "Привет\x07 мир", "duration_s": 99},
        {"template": "bullets", "text": "", "items": ["Пункт 1", {"label": "Пункт", "value": 2}]},
        "мусор",
    ]}
    s = Script.model_validate(sanitize_raw(raw))
    assert s.title == "Тест"
    assert s.scenes[0].template == "icon_text"
    assert s.scenes[0].text == "Привет мир"
    assert s.scenes[0].duration_s == 15
    assert s.scenes[1].text == "Пункт 1"
    assert s.scenes[1].items == ["Пункт 1", "Пункт: 2"]


def test_extract_json_fails_without_object():
    with pytest.raises(ValueError):
        extract_json("никакого json тут нет")


def test_retry_once_on_invalid_json():
    llm = FakeLLM(["это не json", GOOD])
    s = generate_script(llm, "сон", 4)
    assert len(llm.calls) == 2
    assert s.scenes[1].items == ["Дети: 10", "Взрослые: 8"]


def test_two_invalid_answers_raise():
    llm = FakeLLM(["плохо", '{"title": "x", "scenes": []}'])
    with pytest.raises(LLMError):
        generate_script(llm, "сон", 10)
    assert len(llm.calls) == 2


def test_durations_fit_target(good_script):
    llm = FakeLLM([good_script])
    s = generate_script(llm, "сон", 20)
    assert abs(s.total_s - 20) < 1
