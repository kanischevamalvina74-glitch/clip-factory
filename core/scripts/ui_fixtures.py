"""Ответы настоящего ядра для экранных тестов фронтенда (app/src/__tests__/fixtures/core.json).

Запуск из core: `PYTHONPATH=.:tests python scripts/ui_fixtures.py`. Перезапускайте, когда меняются ответы API:
экранные тесты получают ровно то, что отдаёт ядро, а не написанные от руки заглушки.
Ядро поднимается на пустой временной папке без сети: серия «Сон» из двух роликов (один со сценарием), id
заменены на стабильные p1, p2, s1. Ответы, которые ходят в сеть или отдают картинки и звук, не записываются;
полный каталог персонажей (≈100 КБ) тоже: для экрана «Персонаж» пишется урезанный каталог (только виды «Человек»
и «Лиса» и их части) и персонаж c1. Для панели «Генерация» записываются её ответы: у c1 один готовый вариант v1
(картинка-заглушка, без генерации).
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from clipfactory.main import create_app
from conftest import GOOD, FakeLLM

OUT = Path(__file__).resolve().parents[2] / "app" / "src" / "__tests__" / "fixtures" / "core.json"
SKIP = re.compile(r"\.(png|jpg|wav|zip)$|/preview$|/video$|/search$|/(groq|nvidia)/models$|^/api/llm/models$|"
                  r"/thumb$|/reference\.png$")


def build() -> dict:
    data = Path(tempfile.mkdtemp())
    # сеть ПК для «Доступ с телефона» — постоянная, чтобы файл не зависел от машины
    net = {"hostname": "home-pc", "addresses": [{"interface": "eth0", "address": "192.168.1.10",
                                                 "mac": "AA:BB:CC:DD:EE:FF", "broadcast": "192.168.1.255",
                                                 "tailscale": False, "private": True}],
           "macs": ["AA:BB:CC:DD:EE:FF"], "broadcasts": ["192.168.1.255"]}
    app = create_app(data, llm_factory=lambda: FakeLLM([]), start_worker=False, remote_net=lambda: net)
    st = app.state.store
    sr = st.create_series("Сон", 2, 30, None)
    p1 = st.create_project(title=GOOD["title"], theme="Сон", series_id=sr["id"], script=GOOD, length_s=30)
    p2 = st.create_project(title="Как засыпать быстрее", theme="Сон", series_id=sr["id"], state="draft", length_s=30)
    ids = {p1["id"]: "p1", p2["id"]: "p2", sr["id"]: "s1"}
    c = TestClient(app, client=("127.0.0.1", 50000))  # как окно программы на ПК («Доступ с телефона» — только с ПК)
    paths = ["/api/health", "/api/settings", "/api/setup/status", "/api/templates", "/api/voices", "/api/music",
             "/api/series", "/api/series/{s1}", "/api/series/{s1}/export", "/api/projects", "/api/projects/{p1}",
             "/api/projects/{p2}", "/api/projects/{p1}/edit", "/api/projects/{p1}/export", "/api/projects/{p1}/timeline", "/api/projects/{p1}/hook",
             "/api/projects/{p1}/recordings", "/api/projects/{p1}/beats", "/api/projects/{p1}/safe",
             "/api/editor/meta", "/api/jobs", "/api/workers", "/api/translate/langs", "/api/asr", "/api/modules",
             "/api/cloud", "/api/live/status", "/api/gpu", "/api/myvoice", "/api/characters",
             "/api/broll/status", "/api/llm/pull", "/api/auth/me", "/api/motion", "/api/motion/presets",
             "/api/modules/motion-hyperframes", "/api/modules/motion-remotion", "/api/remote"]
    back = {v: k for k, v in ids.items()}
    out: dict = {}
    for tpl in paths:
        url = tpl.format(**back)
        if SKIP.search(url):
            continue
        r = c.get(url)
        if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
            print(f"пропуск {tpl}: {r.status_code}", file=sys.stderr)
            continue
        text = r.text
        for real, stable in ids.items():
            text = text.replace(real, stable)
        text = text.replace(str(data), "/data")
        out["GET " + tpl.replace("{", "").replace("}", "")] = json.loads(text)
    # «Генерация» персонажа: после записи /api/characters (там остаётся пустой список)
    import io

    from PIL import Image

    from clipfactory.character.model import Character
    chars = app.state.characters
    chars.save(Character(id="c1", name="Аня"))
    buf = io.BytesIO()
    Image.new("RGB", (8, 14), (120, 140, 200)).save(buf, "PNG")
    v = chars.add_variant("c1", buf.getvalue(), {
        "description": "Весёлая бабушка в зелёном свитере", "style": "cartoon3d", "style_name": "3D мультфильм",
        "subject": "a cheerful grandma in a green sweater", "look": "3d cartoon character render",
        "prompt": "3d cartoon character render, character design sheet, a cheerful grandma in a green sweater",
        "custom_style": "", "mode": "description", "framing": "full", "reference": "none", "seed": 7, "backend": "nvidia", "engine": "", "model": "black-forest-labs/flux.1-schnell"})
    for tpl in ["/api/character/gen/options", "/api/characters/{c1}/portraits"]:
        r = c.get(tpl.replace("{c1}", "c1"))
        if r.status_code != 200:
            print(f"пропуск {tpl}: {r.status_code}", file=sys.stderr)
            continue
        text = r.text.replace(v["id"], "v1")
        data_ = json.loads(text)
        for row in data_.get("variants", []):
            row["created"] = 1765000000.0
        out["GET " + tpl.replace("{", "").replace("}", "")] = data_
    # экран «Персонаж»: персонаж c1 и каталог, урезанный до двух видов
    ch = c.get("/api/characters/c1").json()
    ch["created"] = ch["updated"] = 1765000000.0
    out["GET /api/characters/c1"] = ch
    out["GET /api/character/v2"] = trim_catalog(c.get("/api/character/v2").json(), ["person", "fox"])
    return out


def trim_catalog(cat: dict, keep: list[str]) -> dict:
    """Каталог только с нужными видами: их типы, части и значки (остальное без изменений)."""
    species = {k: v for k, v in cat["species"].items() if k in keep}
    kinds = {v["kind"] for v in species.values()}
    parts = {p for v in species.values() for p in v["parts"]}
    return {
        **cat,
        "kinds": [k for k in cat["kinds"] if k["id"] in kinds],
        "species": species,
        "kind_species": {k: [s for s in v if s in species] for k, v in cat["kind_species"].items() if k in kinds},
        "default_species": {k: v for k, v in cat["default_species"].items() if k in kinds},
        "parts": {k: v for k, v in cat["parts"].items() if k in parts},
        "badges": {k: v for k, v in cat["badges"].items() if k in kinds},
    }


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(build(), ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"записано {OUT}")


if __name__ == "__main__":
    main()
