"""Хук первых трёх секунд: правила, варианты от ИИ, замена первой сцены, «удар» в начале."""
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from clipfactory.formats import hook_punch
from clipfactory.hook import LEX, apply_hook, build_hook_messages, check_hook, lexicon, parse_hooks, suggest_hooks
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


MULTI = {
    "en": ("Hi everyone, today we will talk about sleep.", "Why do you sleep 8 hours and still feel tired?"),
    "es": ("Hola, hoy vamos a hablar del sueño.", "¿Por qué te despiertas cansado tras 8 horas?"),
    "de": ("Hallo, heute sprechen wir über Schlaf.", "Warum bist du nach 8 Stunden Schlaf müde?"),
    "fr": ("Bonjour, aujourd'hui on parle du sommeil.", "Pourquoi tu dors 8 heures et restes fatigué ?"),
    "pt": ("Olá, hoje vamos falar sobre o sono.", "Por que você dorme 8 horas e acorda cansado?"),
    "it": ("Ciao, oggi parliamo del sonno.", "Perché ti svegli stanco dopo 8 ore?"),
    "uk": ("Привіт, сьогодні поговоримо про сон.", "Чому ти спиш 8 годин і не висипаєшся?"),
}


@pytest.mark.parametrize("lang", sorted(MULTI))
def test_hook_rules_per_language(lang):
    weak, strong = MULTI[lang]
    bad = check_hook("—", weak, lang)
    good = check_hook("—", strong, lang)
    assert bad["verdict"] == "слабый" and "не цепляет" in bad["tips"][0]
    assert good["verdict"] == "сильный" and good["score"] - bad["score"] >= 40
    assert {"вопрос", "цифра", "обращение к зрителю"} <= set(good["good"][-1].rstrip(".").split(": ")[1].split(", "))


def test_hook_whole_word_openers_and_fallback():
    assert "не цепляет" not in " ".join(check_hook("History", "History of sleep in 3 facts?", "en")["tips"])
    assert lexicon("tr") is LEX["ru"] and lexicon(None) is LEX["ru"]
    tip = check_hook("Sleep", "Sleep matters a lot", "en")["tips"][-1]
    assert "you" in tip and "ты/вы" not in tip


def test_hook_prompt_language():
    s = Script.model_validate(GOOD)
    assert "Пиши на русском" in build_hook_messages(s)[0]["content"]
    sys_en = build_hook_messages(s, lang="en")[0]["content"]
    assert "English" in sys_en and "{lang_rule}" not in sys_en


def test_hook_api_uses_project_language(tmp_path):
    hooks = '{"hooks": [{"kind": "question", "text": "Why are you tired?", "voiceover": "Why are you always tired?"}]}'
    llm = FakeLLM([hooks])
    app = create_app(tmp_path, llm_factory=lambda: llm, start_worker=False)
    c = TestClient(app)
    pid = c.post("/api/projects", json={"script": GOOD}).json()["id"]
    c.put(f"/api/projects/{pid}/edit", json={"lang": "en"})
    assert c.get(f"/api/projects/{pid}/hook").json()["lang"] == "en"
    r = c.post(f"/api/projects/{pid}/hook/suggest").json()["hooks"][0]
    assert r["verdict"] == "сильный"
    assert "English" in llm.calls[-1][0]["content"]
    assert c.post("/api/hook/check", json={"text": "x", "voiceover": "Hello, today we talk", "lang": "en"}
                  ).json()["verdict"] == "слабый"
