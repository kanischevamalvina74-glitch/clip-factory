"""Хук первых трёх секунд: проверка первой сцены и варианты от ИИ.

Зритель решает, листать ли дальше, за первые 2–3 секунды. Проверка — простые правила без ИИ
(работает мгновенно и без модели): сколько длится первая фраза озвучки, нет ли «пустого» начала
вроде «Привет, сегодня…», есть ли вопрос, цифра, обращение к зрителю или интрига, читается ли
текст на экране за три секунды. Варианты пишет модель по четырём приёмам, каждый проверяется
теми же правилами, лучшие идут первыми.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from .edit import CHARS_PER_S
from .llm import LLMClient, LLMError
from .script import Script, clean_text, extract_json

HOOK_S = 3.0
SCREEN_MAX = 42  # символов текста на экране, которые успевают прочитать за 3 с

WEAK_OPENERS = (
    "привет", "всем привет", "здравствуйте", "добрый день", "добро пожаловать", "сегодня", "в этом видео",
    "в этом ролике", "давайте", "итак", "сейчас я", "я хочу", "мы поговорим", "поговорим", "речь пойдёт",
    "речь пойдет", "как вы знаете", "многие знают",
)
STRONG = re.compile(
    r"\b(никогда|ошиб\w*|секрет\w*|почему|зачем|как|хватит|перестань\w*|не делай\w*|запрет\w*|стоп|правда|"
    r"миф\w*|шок\w*|опасн\w*|бесплатн\w*|быстр\w*|всего|только|никто|все|каждый|главн\w*|худш\w*|лучш\w*)\b",
    re.I | re.U)
YOU = re.compile(r"\b(ты|тебе|тебя|твой|твоя|твои|вы|вам|вас|ваш\w*)\b", re.I | re.U)
NUM = re.compile(r"\d|\b(один|два|три|четыре|пять|десять|сто|тысяч\w*|миллион\w*)\b", re.I | re.U)
_SENT = re.compile(r"(?<=[.!?…])\s+")

KINDS = {
    "question": "Вопрос, на который хочется узнать ответ",
    "number": "Неожиданная цифра или факт",
    "mistake": "Ошибка или запрет («Не делай…», «Хватит…»)",
    "intrigue": "Интрига: результат сначала, объяснение потом",
}


def first_phrase(text: str) -> str:
    text = (text or "").strip()
    return _SENT.split(text, maxsplit=1)[0] if text else ""


def speech_s(text: str) -> float:
    return round(len(text) / CHARS_PER_S, 2)


def check_hook(text: str, voiceover: Optional[str]) -> dict:
    """Оценка 0–100 и советы по-русски для первой сцены (экранный текст и озвучка)."""
    voice = (voiceover or text or "").strip()
    phrase = first_phrase(voice)
    low = phrase.lower().lstrip("«\"' ")
    score, tips, good = 60, [], []
    weak = next((w for w in WEAK_OPENERS if low.startswith(w)), None)
    if weak:
        score -= 30
        tips.append(f"Начало «{phrase[:len(weak)]}…» не цепляет: первые слова должны сразу говорить о главном.")
    dur = speech_s(phrase)
    if dur > HOOK_S + 0.5:
        score -= 20 if dur > HOOK_S + 1.5 else 10
        tips.append(f"Первая фраза звучит ≈{dur:.1f} с — сократите до 3 секунд (≈{int(HOOK_S * CHARS_PER_S)} знаков).")
    else:
        good.append(f"Первая фраза укладывается в ≈{max(dur, 0.5):.1f} с.")
    devices = []
    if "?" in phrase:
        devices.append("вопрос")
    if NUM.search(phrase):
        devices.append("цифра")
    if YOU.search(phrase):
        devices.append("обращение к зрителю")
    if STRONG.search(phrase):
        devices.append("сильное слово")
    score += min(30, 12 * len(devices))
    if devices:
        good.append("Есть: " + ", ".join(devices) + ".")
    else:
        tips.append("Добавьте приём: вопрос, неожиданную цифру, обращение «ты/вы» или запрет («Не делай…»).")
    screen = (text or "").strip()
    if len(screen) > SCREEN_MAX:
        score -= 10
        tips.append(f"Текст на экране — {len(screen)} знаков, за 3 секунды читается ≈{SCREEN_MAX}. Оставьте главное.")
    score = max(0, min(100, score))
    verdict = "сильный" if score >= 75 else "средний" if score >= 50 else "слабый"
    return {"score": score, "verdict": verdict, "speech_s": dur, "phrase": phrase, "tips": tips, "good": good}


def check_script(script: Script) -> dict:
    s0 = script.scenes[0]
    return {"scene": 0, "text": s0.text, "voiceover": s0.voiceover or "", **check_hook(s0.text, s0.voiceover)}


# ---------- варианты от ИИ ----------
HOOK_SCHEMA = {
    "type": "object",
    "properties": {"hooks": {"type": "array", "items": {
        "type": "object",
        "properties": {"kind": {"type": "string", "enum": list(KINDS)}, "text": {"type": "string"},
                       "voiceover": {"type": "string"}},
        "required": ["kind", "text", "voiceover"]}}},
    "required": ["hooks"],
}

HOOK_PROMPT = """Ты пишешь хуки — первые 3 секунды коротких вертикальных роликов (Reels/Shorts/TikTok).
Хук должен остановить пролистывание: сразу о главном, без приветствий и «сегодня расскажу».
Отвечай ТОЛЬКО JSON: {"hooks": [{"kind": ..., "text": ..., "voiceover": ...}, ...]}.
- "kind": question (вопрос), number (неожиданная цифра или факт), mistake (ошибка или запрет), intrigue (интрига)
- "text": текст на экране, до 40 символов
- "voiceover": что говорит голос, до 45 символов (≈3 секунды)
Пиши на русском. Не выдумывай точную статистику: цифры — общеизвестные или явно условные.
Хук должен честно соответствовать содержанию ролика."""


def build_hook_messages(script: Script, n: int = 4) -> list[dict]:
    body = "\n".join(f"{i + 1}. {s.text} — {s.voiceover or ''}" for i, s in enumerate(script.scenes))
    return [{"role": "system", "content": HOOK_PROMPT},
            {"role": "user", "content": f"Ролик «{script.title}». Сцены:\n{body}\n\n"
                                        f"Напиши {n} разных хука для первой сцены, по одному на каждый приём. "
                                        "Верни только JSON."}]


def parse_hooks(raw: str) -> list[dict]:
    data = extract_json(raw)
    items = data.get("hooks") if isinstance(data, dict) else data
    out, seen = [], set()
    for h in items if isinstance(items, list) else []:
        if not isinstance(h, dict):
            continue
        text = clean_text(h.get("text"), 60)
        voice = clean_text(h.get("voiceover") or h.get("text"), 120)
        if not text or not voice or text.lower() in seen:
            continue
        seen.add(text.lower())
        raw_kind = str(h.get("kind") or "")
        kind = raw_kind if raw_kind in KINDS else "intrigue"
        out.append({"kind": kind, "kind_label": KINDS[kind], "text": text, "voiceover": voice,
                    **check_hook(text, voice)})
    return sorted(out, key=lambda x: -x["score"])


def suggest_hooks(llm: LLMClient, script: Script, n: int = 4) -> list[dict]:
    msgs = build_hook_messages(script, n)
    last: Exception = ValueError("пустой ответ")
    for temp in (0.9, 0.5):
        try:
            try:
                raw = llm.chat(msgs, temperature=temp, schema=HOOK_SCHEMA)
            except TypeError:
                raw = llm.chat(msgs, temperature=temp)
            hooks = parse_hooks(raw)
            if hooks:
                return hooks
        except (ValueError, json.JSONDecodeError) as e:
            last = e
    raise LLMError(f"Модель не прислала варианты хука ({str(last)[:80]}). Попробуйте ещё раз.")


def apply_hook(script: Script, text: str, voiceover: str) -> Script:
    """Первая сцена получает новый хук; длина сцены не меньше озвучки + запас."""
    text, voiceover = clean_text(text, 160), clean_text(voiceover, 600)
    if not text:
        raise ValueError("Пустой текст хука")
    s0 = script.scenes[0]
    dur = max(1.5, min(15.0, max(min(s0.duration_s, 4.0), speech_s(voiceover or text) + 0.6)))
    new0 = s0.model_copy(update={"text": text, "voiceover": voiceover or text, "role": "hook", "duration_s": dur})
    return script.model_copy(update={"scenes": [new0] + list(script.scenes[1:])})
