"""Хук первых трёх секунд: правила, варианты от ИИ, замена первой сцены, «удар» в начале."""
from fastapi.testclient import TestClient
from PIL import Image

from clipfactory.formats import hook_punch
from clipfactory.hook import apply_hook, check_hook, parse_hooks, suggest_hooks
from clipfactory.llm import LLMError
from clipfactory.main import create_app
from clipfactory.script import SYSTEM_PROMPT, Script
from conftest import GOOD, FakeLLM

HOOKS = {"hooks": [
    {"kind": "intrigue", "text": "Сон и мозг", "voiceover": "Сейчас я расскажу вам про сон и мозг, это интересная тема."},
    {"kind": "question", "text": "Почему ты не высыпаешься?", "voiceover": "Почему ты спишь 8 часов и не высыпаешься?"},
    {"kind": "mistake", "text": "Не спи так", "voiceover": "Не делай эту ошибку перед сном."},
    {"kind": "question", "text": "Почему ты не высыпаешься?", "voiceover": "дубль"},
]}


def test_weak_opener_scores_low():
    bad = check_hook("Сон", "Привет всем, сегодня мы поговорим о том, как устроен сон человека и почему это важно.")
    assert bad["verdict"] == "слабый"
    assert any("не цепляет" in t for t in bad["tips"])
    assert any("сократите" in t for t in bad["tips"])


def test_strong_hook_scores_high():
    good = check_hook("Почему ты не высыпаешься?", "Почему ты спишь 8 часов и не высыпаешься?")
    assert good["verdict"] == "сильный" and good["score"] >= 75
    assert not good["tips"]
    assert "вопрос" in good["good"][-1] and "цифра" in good["good"][-1]


def test_long_screen_text_tip():
    r = check_hook("Очень длинный заголовок на экране, который никто не успеет прочитать", "Стоп! Ты делаешь это не так.")
    assert any("Текст на экране" in t for t in r["tips"])


def test_parse_hooks_sorts_and_dedupes():
    hooks = parse_hooks(__import__("json").dumps(HOOKS, ensure_ascii=False))
    assert len(hooks) == 3
    assert hooks[0]["score"] >= hooks[1]["score"] >= hooks[2]["score"]
    assert hooks[-1]["kind"] == "intrigue"
    assert hooks[0]["kind_label"]


def test_suggest_hooks_retries_then_fails():
    s = Script.model_validate(GOOD)
    llm = FakeLLM(["не json", HOOKS])
    assert suggest_hooks(llm, s)[0]["text"]
    assert llm.schemas[0] is not None and "Три факта о сне" in llm.calls[0][1]["content"]
    try:
        suggest_hooks(FakeLLM(["нет"]), s)
        raise AssertionError("ожидалась ошибка")
    except LLMError as e:
        assert "варианты хука" in str(e)


def test_apply_hook_replaces_first_scene_only():
    s = Script.model_validate(GOOD)
    new = apply_hook(s, "Почему ты не высыпаешься?", "Почему ты спишь 8 часов и не высыпаешься?")
    assert new.scenes[0].text == "Почему ты не высыпаешься?" and new.scenes[0].role == "hook"
    assert new.scenes[0].duration_s >= 3.0
    assert new.scenes[1] == s.scenes[1]


def test_prompt_asks_for_three_second_hook():
    assert "первые 3 секунды" in SYSTEM_PROMPT and "без приветствий" in SYSTEM_PROMPT


def test_hook_api(tmp_path):
    llm = FakeLLM([HOOKS])
    c = TestClient(create_app(tmp_path, llm_factory=lambda: llm, start_worker=False, render_scale=0.25))
    p = c.post("/api/projects", json={"script": GOOD}).json()
    st = c.get(f"/api/projects/{p['id']}/hook").json()
    assert st["scene"] == 0 and "score" in st
    hooks = c.post(f"/api/projects/{p['id']}/hook/suggest").json()["hooks"]
    assert len(hooks) == 3
    # правки слов субтитров первой сцены сбрасываются, остальных — остаются
    c.put(f"/api/projects/{p['id']}/edit", json={"words": [
        {"scene": 0, "text": "Три", "start": 0.1, "end": 0.4}, {"scene": 1, "text": "Сколько", "start": 0.1, "end": 0.5}]})
    r = c.post(f"/api/projects/{p['id']}/hook", json={"text": hooks[0]["text"], "voiceover": hooks[0]["voiceover"]})
    assert r.status_code == 200
    body = r.json()
    assert body["project"]["script"]["scenes"][0]["text"] == hooks[0]["text"]
    assert body["hook"]["score"] == hooks[0]["score"]
    words = (body["project"].get("edit") or {}).get("words")
    assert words and all(w["scene"] != 0 for w in words) and body["notice"]
    assert c.post(f"/api/projects/{p['id']}/hook", json={"text": ""}).status_code == 422
    assert c.get("/api/projects/nope/hook").status_code == 404
    chk = c.post("/api/hook/check", json={"text": "Сон", "voiceover": "Привет, сегодня про сон"}).json()
    assert chk["verdict"] == "слабый"


def test_hook_punch_flash_and_zoom():
    img = Image.new("RGB", (400, 800), (0, 0, 0))
    img.putpixel((0, 0), (255, 0, 0))
    first = hook_punch(img, 0.0)
    assert first.getpixel((200, 400))[0] > 100     # вспышка
    mid = hook_punch(img, 0.1)
    assert mid.size == img.size and mid.getpixel((0, 0)) != (255, 0, 0)  # наезд: угол обрезан
    assert hook_punch(img, 0.59).size == img.size
