"""«Скилы»: встроенные рецепты, свои скилы (CRUD), генерация раскадровки моделью и «Сохранить как скил»."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from clipfactory.main import create_app
from clipfactory.storyboard.parse import parse_rules
from clipfactory.storyboard.skills import BUILTIN, SkillStore, build_messages, skill_from_storyboard
from conftest import FakeLLM

EXAMPLE = (Path(__file__).parent / "data" / "storyboard_bug.txt").read_text("utf-8")


def test_builtins_are_valid_and_examples_parse():
    names = [s.name for s in BUILTIN]
    assert len(BUILTIN) == 8 and len({s.id for s in BUILTIN}) == 8
    for want in ("Факап-история (я сломал(а)…)", "Хук + 3 факта", "До / после", "Миф vs правда",
                 "Туториал за 30 сек", "Реакция / POV", "Сторителлинг с выводом", "Вопрос к аудитории"):
        assert want in names
    for s in BUILTIN:
        sb = parse_rules(s.example).storyboard
        assert s.goal and s.beats and s.tone and s.cta_patterns and s.caption_style
        assert abs(sb.total_s - s.length_s) < 0.01, s.id  # пример совпадает со структурой по длине
    fakap = next(s for s in BUILTIN if s.id == "fakap")
    assert parse_rules(fakap.example).storyboard == parse_rules(EXAMPLE).storyboard


def test_store_crud_and_builtin_protection(tmp_path):
    st = SkillStore(tmp_path)
    with pytest.raises(PermissionError):
        st.save(BUILTIN[0])
    with pytest.raises(PermissionError):
        st.delete("fakap")
    cp = st.duplicate("fakap")
    assert cp and cp.id != "fakap" and not cp.builtin and cp.name.endswith("(копия)")
    cp2 = st.save(cp.model_copy(update={"name": "Мой факап"}))
    assert st.get(cp.id).name == "Мой факап" and cp2.id == cp.id
    assert [s.id for s in st.list()][:8] == [s.id for s in BUILTIN] and st.list()[-1].id == cp.id
    # у каждого аккаунта веб-версии — свои скилы
    assert SkillStore(tmp_path, "user1").get(cp.id) is None
    (st.dir / "broken.json").write_text("{", "utf-8")
    assert len(st.list()) == 9  # битый файл пропущен
    assert st.delete(cp.id) and st.get(cp.id) is None and not st.delete(cp.id)
    assert st.get("../etc") is None


def test_skill_from_storyboard():
    sb = parse_rules(EXAMPLE).storyboard
    sk = skill_from_storyboard(sb, "Мой факап")
    assert sk.name == "Мой факап" and [b.duration_s for b in sk.beats] == [2, 3, 7, 8, 6, 4]
    assert sk.beats[0].name.startswith("Хук: Я СЛОМАЛА") and sk.beats[-1].name.startswith("Финал:")
    assert "без голоса" in sk.beats[-1].hint and "Портрет" in sk.beats[-1].hint
    assert sk.goal == ["охват", "вовлечение"] and sk.cta_patterns == [sb.cta]
    assert "ЗАГЛАВНЫМИ" in sk.caption_style and parse_rules(sk.example).storyboard == sb


def test_prompt_contains_skill_parts():
    sk = next(s for s in BUILTIN if s.id == "hook3facts")
    msgs = build_messages(sk, "кофе и сон", "Ася", 50)
    sys, user = msgs[0]["content"], msgs[1]["content"]
    assert "Сек | Визуал | Действие <имя> | Текст (озвучка) | Титр на экране" in sys
    assert "Хук + 3 факта" in sys and "Факт 3 — самый сильный — ≈14 с" in sys  # биты растянуты под 50 с
    assert "Сохрани, чтобы не забыть" in sys and "ФАКТ 1" in sys
    assert "Тема: кофе и сон" in user and "Персонаж: Ася" in user and "50 секунд" in user


GENERATED = """«Кофе после обеда» (12 сек)
Сек | Визуал | Действие Аси | Текст (озвучка) | Титр на экране
0–4 | Кухня, крупно чашка | Держит чашку | «Кофе в четыре — и сна нет» | КОФЕ В 16:00?
4–9 | Спальня ночью | Ворочается | «Кофеин держится до восьми часов» | 8 ЧАСОВ
9–12 | Портрет | Смотрит в камеру | — | «Когда твой последний кофе?» + «Ася — цифровой персонаж»
CTA: «Когда твой последний кофе?». Цель: вовлечение."""


def test_api_crud_generate_and_save(tmp_path):
    llm = FakeLLM(["```\n" + GENERATED + "\n```"])
    c = TestClient(create_app(tmp_path, llm_factory=lambda: llm, start_worker=False))
    got = c.get("/api/skills").json()
    assert len(got["skills"]) == 8 and got["skills"][0]["length_s"] == 30 and got["templates"]
    body = {"name": "Мой рецепт", "description": "Проверка", "goal": "охват; продажи",
            "beats": [{"name": "Хук", "duration_s": 3}, {"name": "Суть", "duration_s": 10}],
            "tone": ["Коротко"], "caption_style": "КАПС", "cta_patterns": ["Подпишись"], "example": "",
            "template_id": "quiz"}
    sk = c.post("/api/skills", json=body).json()
    assert sk["id"] and not sk["builtin"] and sk["goal"] == ["охват", "продажи"] and sk["length_s"] == 13
    assert c.post("/api/skills", json={**body, "template_id": "nope"}).status_code == 422
    assert c.post("/api/skills", json={**body, "beats": []}).status_code == 422
    upd = c.put(f"/api/skills/{sk['id']}", json={**body, "name": "Новое имя"}).json()
    assert upd["name"] == "Новое имя" and upd["id"] == sk["id"]
    assert c.put("/api/skills/fakap", json=body).status_code == 403
    assert c.delete("/api/skills/fakap").status_code == 403
    dup = c.post("/api/skills/fakap/duplicate").json()
    assert dup["name"] == "Факап-история (я сломал(а)…) (копия)" and dup["example"]
    assert c.post("/api/skills/nope/duplicate").status_code == 404
    # раскадровка по скилу → тот же разбор, что и у вставленной
    r = c.post("/api/skills/fakap/generate", json={"topic": "кофе после обеда", "character": "Ася", "length_s": 12})
    assert r.status_code == 200, r.text
    g = r.json()
    assert g["method"] == "rules" and g["skill_id"] == "fakap" and len(g["storyboard"]["rows"]) == 3
    assert g["storyboard"]["disclaimer"] == "Ася — цифровой персонаж" and g["timing"][2]["status"] == "silent"
    assert "Факап-история" in llm.calls[-1][0]["content"] and "12 секунд" in llm.calls[-1][1]["content"]
    assert c.post("/api/skills/fakap/generate", json={"topic": " "}).status_code in (400, 422)
    # модель ответила не по формату и не смогла починить
    bad = TestClient(create_app(tmp_path / "b", llm_factory=lambda: FakeLLM(["просто текст без таблицы"]),
                                start_worker=False))
    r = bad.post("/api/skills/fakap/generate", json={"topic": "кофе"})
    assert r.status_code == 422 and "не по формату" in r.json()["detail"]
    # «Сохранить как скил»
    saved = c.post("/api/skills/from-storyboard", json={"name": "Кофе-рецепт", "storyboard": g["storyboard"]}).json()
    assert saved["name"] == "Кофе-рецепт" and len(saved["beats"]) == 3
    ids = [s["id"] for s in c.get("/api/skills").json()["skills"]]
    assert saved["id"] in ids and dup["id"] in ids
    assert c.delete(f"/api/skills/{saved['id']}").json() == {"ok": True}
    assert c.delete(f"/api/skills/{saved['id']}").status_code == 404
    # ролик из раскадровки скила с шаблоном галереи (без «Живых сцен») получает его формат
    p = c.post("/api/storyboard/create", json={"storyboard": g["storyboard"], "live": False,
                                               "skill_id": sk["id"]}).json()
    assert p["edit"]["template_id"] == "quiz" and p["meta"]["skill_id"] == sk["id"] and p["live"] == {}
