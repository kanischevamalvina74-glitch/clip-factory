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


def test_all_invalid_answers_raise_human_error():
    llm = FakeLLM(["плохо", '{"title": "x", "scenes": []}'])
    with pytest.raises(LLMError) as ei:
        generate_script(llm, "сон", 10)
    assert len(llm.calls) == 4  # исходный, исправление, новая попытка, тезисы текстом
    msg = str(ei.value)
    assert "validation" not in msg and "too_short" not in msg
    assert "Перегенерировать" in msg


def test_durations_fit_target(good_script):
    llm = FakeLLM([good_script])
    s = generate_script(llm, "сон", 20)
    assert abs(s.total_s - 20) < 1


EMPTY = '{"title": "5 привычек", "scenes": []}'


def test_zero_scenes_repaired_on_second_try():
    llm = FakeLLM([EMPTY, GOOD])
    s = generate_script(llm, "сон", 10)
    assert len(s.scenes) == 2
    # в повторе — понятная причина, а не дамп pydantic
    repair = llm.calls[1][-1]["content"]
    assert "нет ни одной сцены" in repair and "validation error" not in repair
    assert llm.schemas[0] is not None  # просим строгую JSON-схему


def test_fallback_builds_scenes_from_plain_text():
    lines = "Пейте воду утром\nДелайте зарядку 10 минут\nЛожитесь спать до полуночи\n"
    llm = FakeLLM([EMPTY, EMPTY, EMPTY, lines])
    s = generate_script(llm, "Полезные привычки", 30)
    assert len(llm.calls) == 4
    assert s.scenes[0].template == "title" and s.scenes[-1].template == "cta"
    texts = [x.text for x in s.scenes]
    assert "Пейте воду утром" in texts and "Ложитесь спать до полуночи" in texts
    assert all(x.voiceover for x in s.scenes)
    assert abs(s.total_s - 30) < 2


def test_fallback_uses_prose_answer_when_plain_fails():
    prose = "Вот идеи. Первое: пейте больше воды. Второе: гуляйте каждый день."
    llm = FakeLLM([prose, prose, prose, "ок"])
    s = generate_script(llm, "здоровье", 20)
    assert any("воды" in x.text for x in s.scenes)


def test_nested_and_renamed_scenes_accepted():
    raw = {"script": {"название": "Сон", "сцены": [{"Заголовок": "Спите 8 часов", "voiceover": "Спите восемь часов"},
                                                   "Не пейте кофе вечером"]}}
    s = Script.model_validate(sanitize_raw(raw, "сон"))
    assert [x.text for x in s.scenes] == ["Спите 8 часов", "Не пейте кофе вечером"]


def test_top_level_array_and_trailing_commas():
    s = parse_script('[{"template": "title", "text": "Привет",}, {"text": "Мир"},]', "тема")
    assert len(s.scenes) == 2 and s.title == "тема"


def test_truncated_json_closed():
    cut = '{"title": "Сон", "scenes": [{"template": "title", "text": "Спите больше"}, {"template": "bullets", "text": "Сов'
    s = parse_script(cut)
    assert s.scenes[0].text == "Спите больше"


def test_think_block_ignored():
    import json
    s = parse_script("<think>{не json}</think>\n" + json.dumps(GOOD, ensure_ascii=False))
    assert s.title == "Три факта о сне"


def test_human_error_messages():
    from clipfactory.script import human_error
    assert "Ollama" in human_error(LLMError("Нет связи с моделью: ConnectError"))
    assert "вовремя" in human_error(LLMError("Нет связи с моделью: ReadTimeout"))
    assert "не найдена" in human_error(LLMError("Модель ответила 404: model not found"))
    try:
        Script.model_validate({"title": "x", "scenes": []})
    except Exception as e:  # noqa: BLE001
        assert "too_short" not in human_error(e)


def test_hint_goes_into_prompt():
    llm = FakeLLM([GOOD])
    generate_script(llm, "сон", 10, hint="сделай смешнее")
    assert "сделай смешнее" in llm.calls[0][-1]["content"]
