"""Перевод сценария ролика на другой язык через ту же LLM, что пишет сценарии.

Переводятся только тексты (заголовок, текст и подпись сцены, пункты, озвучка, заголовок обложки); шаблоны,
длительности, иконки, анимации и роли сцен остаются как были — ролик собирается так же, как оригинал.
Модель отвечает JSON с тем же числом сцен; при сбое одна попытка исправить ответ, затем ошибка.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

from .llm import LLMClient
from .script import Scene, Script, _chat, clean_text, extract_json

# язык → (название по-русски, название для модели, голос Piper по умолчанию)
LANGS: dict[str, tuple[str, str, str]] = {
    "en": ("Английский", "English", "en_US-joe-medium"),
    "es": ("Испанский", "Spanish (Spain)", "es_ES-davefx-medium"),
    "de": ("Немецкий", "German", "de_DE-thorsten-medium"),
    "fr": ("Французский", "French", "fr_FR-siwis-medium"),
    "pt": ("Португальский", "Brazilian Portuguese", "pt_BR-faber-medium"),
    "it": ("Итальянский", "Italian", "it_IT-paola-medium"),
    "uk": ("Украинский", "Ukrainian", "uk_UA-ukrainian_tts-medium"),
}
LANG_TAGS = {k: k.upper() for k in LANGS}


class TranslateError(ValueError):
    pass


@dataclass
class Translated:
    script: Script
    cover_title: Optional[str] = None
    stickers: list[str] = field(default_factory=list)   # тексты наклеек по порядку


def langs_public() -> list[dict]:
    return [{"id": k, "name": v[0], "voice": v[2]} for k, v in LANGS.items()]


SYSTEM = ("You translate scripts of short vertical videos (TikTok, Reels, Shorts) from Russian. "
          "Write the way native creators speak in that language: short, punchy, natural; adapt idioms instead of "
          "translating word for word. Keep numbers, names and emojis. Never add or remove scenes, list items, steps or cards. "
          "In list items of the form «Label: number» keep the colon and the number. Answer with JSON only.")


def _payload(script: Script, cover_title: Optional[str], stickers: list[str]) -> dict:
    scenes = []
    for s in script.scenes:
        d: dict[str, Any] = {"text": s.text}
        if s.subtext:
            d["subtext"] = s.subtext
        if s.items:
            d["items"] = list(s.items)
        if s.steps:  # «Карта шагов»
            d["steps"] = [st.model_dump(exclude_none=True) for st in s.steps]
        if s.cards:  # «Сетка карточек»: значок и картинка не переводятся
            d["cards"] = [c.model_dump(include={"title", "text"}, exclude_none=True) for c in s.cards]
        if s.voiceover:
            d["voiceover"] = s.voiceover
        scenes.append(d)
    out: dict[str, Any] = {"title": script.title, "scenes": scenes}
    if cover_title:
        out["cover_title"] = cover_title
    if stickers:
        out["stickers"] = stickers
    return out


def _schema(n: int, cover: bool, stickers: int) -> dict:
    scene = {"type": "object", "properties": {"text": {"type": "string"}, "subtext": {"type": "string"},
                                              "items": {"type": "array", "items": {"type": "string"}},
                                              "steps": {"type": "array", "items": {"type": "object", "properties": {
                                                  "title": {"type": "string"}, "subtitle": {"type": "string"}}}},
                                              "cards": {"type": "array", "items": {"type": "object", "properties": {
                                                  "title": {"type": "string"}, "text": {"type": "string"}}}},
                                              "voiceover": {"type": "string"}}, "required": ["text"]}
    props: dict[str, Any] = {"title": {"type": "string"},
                             "scenes": {"type": "array", "items": scene, "minItems": n, "maxItems": n}}
    if cover:
        props["cover_title"] = {"type": "string"}
    if stickers:
        props["stickers"] = {"type": "array", "items": {"type": "string"}, "minItems": stickers, "maxItems": stickers}
    return {"type": "object", "properties": props, "required": ["title", "scenes"]}


def _apply(script: Script, data: Any, cover_title: Optional[str], stickers: list[str]) -> Translated:
    if not isinstance(data, dict):
        raise TranslateError("ответ не объект JSON")
    raw = data.get("scenes")
    if not isinstance(raw, list) or len(raw) != len(script.scenes):
        raise TranslateError(f"нужно ровно {len(script.scenes)} сцен, пришло "
                             f"{len(raw) if isinstance(raw, list) else 0}")
    scenes: list[Scene] = []
    for src, tr in zip(script.scenes, raw):
        if not isinstance(tr, dict):
            raise TranslateError("сцена не объект")
        text = clean_text(tr.get("text"), 160)
        if not text:
            raise TranslateError("пустой текст сцены")
        upd: dict[str, Any] = {"text": text}
        upd["subtext"] = (clean_text(tr.get("subtext"), 200) or None) if src.subtext else None
        if src.items:
            items = tr.get("items")
            if not isinstance(items, list) or len(items) != len(src.items):
                items = src.items  # пункты не совпали по числу — оставляем оригинал, а не ломаем диаграмму
            upd["items"] = [clean_text(str(x), 60) or o for x, o in zip(items, src.items)]
        if src.steps:
            upd["steps"] = _merge(src.steps, tr.get("steps"), ("title", "subtitle"))
        if src.cards:
            upd["cards"] = _merge(src.cards, tr.get("cards"), ("title", "text"))
        upd["voiceover"] = (clean_text(tr.get("voiceover"), 600) or None) if src.voiceover else None
        scenes.append(Scene.model_validate({**src.model_dump(), **upd}))
    title = clean_text(data.get("title"), 120) or script.title
    cover = (clean_text(data.get("cover_title"), 90) or None) if cover_title else None
    st = data.get("stickers")
    if not isinstance(st, list) or len(st) != len(stickers):
        st = stickers  # наклейки не совпали по числу — остаются как были
    st_out = [clean_text(str(x), 24) or o for x, o in zip(st, stickers)]
    return Translated(Script(title=title, scenes=scenes), cover, st_out)


def _merge(src: list, tr: Any, keys: tuple[str, ...]) -> list[dict]:
    """Переведённые шаги/карточки поверх исходных: число не совпало или поле пустое — остаётся оригинал
    (значки и картинки карточек не трогаются)."""
    out = [x.model_dump() for x in src]
    if not isinstance(tr, list) or len(tr) != len(src):
        return out
    for o, t in zip(out, tr):
        if not isinstance(t, dict):
            continue
        for k in keys:
            if o.get(k) and isinstance(t.get(k), str) and clean_text(t[k], 200):
                o[k] = t[k]
    return out


def translate_script(llm: LLMClient, script: Script, lang: str, cover_title: Optional[str] = None,
                     stickers: Optional[list[str]] = None) -> Translated:
    """Сценарий, заголовок обложки и тексты наклеек на языке lang."""
    stickers = list(stickers or [])
    if lang not in LANGS:
        raise TranslateError("Этот язык пока не поддерживается")
    target = LANGS[lang][1]
    n = len(script.scenes)
    schema = _schema(n, bool(cover_title), len(stickers))
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Translate into {target}. Keep the same JSON shape and exactly {n} scenes.\n"
                                    + json.dumps(_payload(script, cover_title, stickers), ensure_ascii=False)},
    ]
    raw = _chat(llm, messages, temperature=0.3, schema=schema)
    try:
        return _apply(script, extract_json(raw), cover_title, stickers)
    except (TranslateError, ValueError) as e:
        why = str(e)
    repair = messages + [
        {"role": "assistant", "content": raw[:6000]},
        {"role": "user", "content": f"The answer failed validation: {why}. Return only the corrected JSON with "
                                    f"title and exactly {n} scenes."},
    ]
    raw = _chat(llm, repair, temperature=0.2, schema=schema)
    try:
        return _apply(script, extract_json(raw), cover_title, stickers)
    except (TranslateError, ValueError) as e:
        raise TranslateError(f"Модель не смогла перевести сценарий: {e}") from None
