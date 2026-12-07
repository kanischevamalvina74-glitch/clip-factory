"""Хук первых трёх секунд: проверка первой сцены и варианты от ИИ.

Зритель решает, листать ли дальше, за первые 2–3 секунды. Проверка — простые правила без ИИ на языке ролика
(русский, английский, испанский, немецкий, французский, португальский, итальянский, украинский; советы — по-русски)
(работает мгновенно и без модели): сколько длится первая фраза озвучки, нет ли «пустого» начала
вроде «Привет, сегодня…», есть ли вопрос, цифра, обращение к зрителю или интрига, читается ли
текст на экране за три секунды. Варианты пишет модель по четырём приёмам, каждый проверяется
теми же правилами, лучшие идут первыми.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional

from .edit import CHARS_PER_S
from .llm import LLMClient, LLMError
from .script import Script, clean_text, extract_json

HOOK_S = 3.0
SCREEN_MAX = 42  # символов текста на экране, которые успевают прочитать за 3 с

def _rx(words: str) -> re.Pattern[str]:
    return re.compile(rf"\b({words})\b", re.I | re.U)


@dataclass(frozen=True)
class Lexicon:
    """Признаки хука для одного языка: «пустые» начала, сильные слова, обращение к зрителю, числительные."""
    weak: tuple[str, ...]
    strong: re.Pattern[str]
    you: re.Pattern[str]
    num: re.Pattern[str]
    you_hint: str      # как выглядит обращение и запрет на этом языке — для совета
    name: str = ""


LEX: dict[str, Lexicon] = {
    "ru": Lexicon(
        weak=("привет", "всем привет", "здравствуйте", "добрый день", "добро пожаловать", "сегодня", "в этом видео",
              "в этом ролике", "давайте", "итак", "сейчас я", "я хочу", "мы поговорим", "поговорим", "речь пойдёт",
              "речь пойдет", "как вы знаете", "многие знают"),
        strong=_rx(r"никогда|ошиб\w*|секрет\w*|почему|зачем|как|хватит|перестань\w*|не делай\w*|запрет\w*|стоп|"
                   r"правда|миф\w*|шок\w*|опасн\w*|бесплатн\w*|быстр\w*|всего|только|никто|все|каждый|главн\w*|"
                   r"худш\w*|лучш\w*"),
        you=_rx(r"ты|тебе|тебя|твой|твоя|твои|вы|вам|вас|ваш\w*"),
        num=re.compile(r"\d|\b(один|два|три|четыре|пять|десять|сто|тысяч\w*|миллион\w*)\b", re.I | re.U),
        you_hint="обращение «ты/вы» или запрет («Не делай…»)"),
    "en": Lexicon(
        weak=("hi", "hello", "hey guys", "hey everyone", "welcome", "today", "in this video", "in today's video",
              "let's", "so,", "so today", "i want to", "i'm going to", "we're going to", "we will talk",
              "let me tell you", "as you know"),
        strong=_rx(r"never|mistakes?|secrets?|why|how|stop|quit|don'?t|avoid|truth|myths?|shocking|dangerous|"
                   r"free|fast|only|nobody|no one|everyone|every|worst|best|biggest|wrong"),
        you=_rx(r"you|your|you'?re|yours|yourself"),
        num=re.compile(r"\d|\b(one|two|three|four|five|ten|hundred|thousands?|millions?)\b", re.I),
        you_hint="обращение «you» или запрет («Stop…», «Don't…»)"),
    "es": Lexicon(
        weak=("hola", "bienvenid*", "buenos días", "hoy", "en este vídeo", "en este video", "vamos a", "bueno",
              "quiero", "os voy a", "te voy a contar", "como sabéis", "como sabes"),
        strong=_rx(r"nunca|errore?s?|error|secretos?|por qué|cómo|como|basta|deja de|no hagas|evita|verdad|mitos?|"
                   r"peligros\w*|gratis|rápido|solo|nadie|todos|cada|peor|mejor"),
        you=_rx(r"tú|tu|tus|te|ti|usted|vosotros|os|vuestr\w*"),
        num=re.compile(r"\d|\b(uno|dos|tres|cuatro|cinco|diez|cien|mil|millon\w*)\b", re.I | re.U),
        you_hint="обращение «tú» или запрет («No hagas…», «Deja de…»)"),
    "de": Lexicon(
        weak=("hallo", "hi", "herzlich willkommen", "willkommen", "heute", "in diesem video", "lass uns", "lasst uns",
              "also", "ich möchte", "ich will", "wir sprechen", "wie ihr wisst", "wie du weißt"),
        strong=_rx(r"nie|niemals|fehler|geheim\w*|warum|wieso|wie|stopp|hör auf|hört auf|vermeide\w*|wahrheit|"
                   r"mythos|mythen|gefährlich\w*|kostenlos|schnell\w*|nur|niemand|alle|jeder|schlimmst\w*|best\w*"),
        you=_rx(r"du|dich|dir|dein\w*|ihr|euch|euer\w*|sie|ihnen"),
        num=re.compile(r"\d|\b(eins|zwei|drei|vier|fünf|zehn|hundert|tausend|million\w*)\b", re.I | re.U),
        you_hint="обращение «du» или запрет («Hör auf…», «Mach nie…»)"),
    "fr": Lexicon(
        weak=("salut", "bonjour", "coucou", "bienvenue", "aujourd'hui", "aujourd’hui", "dans cette vidéo", "on va",
              "alors", "je vais", "je veux", "nous allons", "parlons", "comme vous le savez", "comme tu le sais"),
        strong=_rx(r"jamais|erreurs?|secrets?|pourquoi|comment|arrête\w*|stop|évite\w*|ne fais|vérité|mythes?|"
                   r"choquant|dangereu\w*|gratuit\w*|rapide\w*|seulement|personne|tous|chaque|pire|meilleur\w*"),
        you=_rx(r"tu|toi|te|t'|ton|ta|tes|vous|votre|vos"),
        num=re.compile(r"\d|\b(un|deux|trois|quatre|cinq|dix|cent|mille|million\w*)\b", re.I | re.U),
        you_hint="обращение «tu/vous» или запрет («Arrête…», «Ne fais jamais…»)"),
    "pt": Lexicon(
        weak=("oi", "olá", "ola", "fala pessoal", "bem-vind*", "hoje", "neste vídeo", "nesse vídeo", "neste video",
              "vamos", "então", "eu quero", "vou falar", "como vocês sabem", "como você sabe"),
        strong=_rx(r"nunca|erros?|segredos?|por que|porque|como|pare|chega|não faça|evite|verdade|mitos?|"
                   r"perigos\w*|grátis|rápido|só|apenas|ninguém|todos|cada|pior|melhor"),
        you=_rx(r"você|voce|vocês|te|tu|seu|sua|seus|suas|teu|tua"),
        num=re.compile(r"\d|\b(um|dois|três|quatro|cinco|dez|cem|mil|milh\w*)\b", re.I | re.U),
        you_hint="обращение «você» или запрет («Pare de…», «Nunca faça…»)"),
    "it": Lexicon(
        weak=("ciao", "salve", "buongiorno", "benvenut*", "oggi", "in questo video", "vediamo", "allora", "voglio",
              "parliamo", "vi parlo", "come sapete", "come sai"),
        strong=_rx(r"mai|errori|errore|segret\w*|perché|come|basta|smetti\w*|non fare|evita|verità|miti|mito|"
                   r"pericolos\w*|gratis|veloce|solo|nessuno|tutti|ogni|peggior\w*|miglior\w*"),
        you=_rx(r"tu|te|ti|tuo|tua|tuoi|tue|voi|vi|vostr\w*"),
        num=re.compile(r"\d|\b(uno|due|tre|quattro|cinque|dieci|cento|mille|milion\w*)\b", re.I | re.U),
        you_hint="обращение «tu» или запрет («Smetti di…», «Non fare…»)"),
    "uk": Lexicon(
        weak=("привіт", "всім привіт", "вітаю", "доброго дня", "ласкаво просимо", "сьогодні", "у цьому відео",
              "в цьому відео", "давайте", "отже", "я хочу", "ми поговоримо", "поговоримо", "як ви знаєте"),
        strong=_rx(r"ніколи|помилк\w*|секрет\w*|чому|навіщо|як|досить|припини\w*|не роби\w*|стоп|правда|міф\w*|"
                   r"шок\w*|небезпечн\w*|безкоштовн\w*|швидк\w*|лише|тільки|ніхто|всі|кожен|головн\w*|"
                   r"найгірш\w*|найкращ\w*"),
        you=_rx(r"ти|тобі|тебе|твій|твоя|твої|ви|вам|вас|ваш\w*"),
        num=re.compile(r"\d|\b(один|два|три|чотири|п'?ять|десять|сто|тисяч\w*|мільйон\w*)\b", re.I | re.U),
        you_hint="обращение «ти/ви» или запрет («Не роби…»)"),
}


def lexicon(lang: Optional[str]) -> Lexicon:
    """Неизвестный язык — правила русского (так было до переводов)."""
    return LEX.get((lang or "ru").lower(), LEX["ru"])


# совместимость: русские наборы под прежними именами
WEAK_OPENERS = LEX["ru"].weak
STRONG, YOU, NUM = LEX["ru"].strong, LEX["ru"].you, LEX["ru"].num
_SENT = re.compile(r"(?<=[.!?…])\s+")

KINDS = {
    "question": "Вопрос, на который хочется узнать ответ",
    "number": "Неожиданная цифра или факт",
    "mistake": "Ошибка или запрет («Не делай…», «Хватит…»)",
    "intrigue": "Интрига: результат сначала, объяснение потом",
}


def _opens(low: str, w: str) -> bool:
    """Фраза начинается с «пустого» слова целиком: «hi» не совпадает с «history», «oggi» — с «oggetti»."""
    if not low.startswith(w):
        return False
    rest = low[len(w):]
    return not rest or not rest[0].isalnum() or not w[-1].isalnum() or w.endswith(("bienvenid*", "bem-vind*",
                                                                                        "benvenut*"))


def first_phrase(text: str) -> str:
    text = (text or "").strip()
    return _SENT.split(text, maxsplit=1)[0] if text else ""


def speech_s(text: str) -> float:
    return round(len(text) / CHARS_PER_S, 2)


def check_hook(text: str, voiceover: Optional[str], lang: Optional[str] = "ru") -> dict:
    """Оценка 0–100 и советы по-русски для первой сцены (экранный текст и озвучка) на языке ролика lang."""
    lx = lexicon(lang)
    voice = (voiceover or text or "").strip()
    phrase = first_phrase(voice)
    low = phrase.lower().lstrip("«»\"'¡¿„“ ")
    score, tips, good = 60, [], []
    weak = next((w for w in lx.weak if _opens(low, w)), None)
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
    if lx.num.search(phrase):
        devices.append("цифра")
    if lx.you.search(phrase):
        devices.append("обращение к зрителю")
    if lx.strong.search(phrase):
        devices.append("сильное слово")
    score += min(30, 12 * len(devices))
    if devices:
        good.append("Есть: " + ", ".join(devices) + ".")
    else:
        tips.append(f"Добавьте приём: вопрос, неожиданную цифру, {lx.you_hint}.")
    screen = (text or "").strip()
    if len(screen) > SCREEN_MAX:
        score -= 10
        tips.append(f"Текст на экране — {len(screen)} знаков, за 3 секунды читается ≈{SCREEN_MAX}. Оставьте главное.")
    score = max(0, min(100, score))
    verdict = "сильный" if score >= 75 else "средний" if score >= 50 else "слабый"
    return {"score": score, "verdict": verdict, "speech_s": dur, "phrase": phrase, "tips": tips, "good": good}


def check_script(script: Script, lang: Optional[str] = "ru") -> dict:
    s0 = script.scenes[0]
    return {"scene": 0, "text": s0.text, "voiceover": s0.voiceover or "", "lang": (lang or "ru") if (lang or "ru") in LEX else "ru",
            **check_hook(s0.text, s0.voiceover, lang)}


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
{lang_rule} Не выдумывай точную статистику: цифры — общеизвестные или явно условные.
Хук должен честно соответствовать содержанию ролика."""


def hook_prompt(lang: Optional[str] = "ru") -> str:
    from .translate import LANGS
    lang = (lang or "ru").lower()
    rule = ("Пиши на русском." if lang not in LANGS else
            f"Пиши \"text\" и \"voiceover\" на языке ролика: {LANGS[lang][1]} — как говорят носители, "
            "живо и коротко, без кальки с русского.")
    return HOOK_PROMPT.replace("{lang_rule}", rule)


def build_hook_messages(script: Script, n: int = 4, lang: Optional[str] = "ru") -> list[dict]:
    body = "\n".join(f"{i + 1}. {s.text} — {s.voiceover or ''}" for i, s in enumerate(script.scenes))
    return [{"role": "system", "content": hook_prompt(lang)},
            {"role": "user", "content": f"Ролик «{script.title}». Сцены:\n{body}\n\n"
                                        f"Напиши {n} разных хука для первой сцены, по одному на каждый приём. "
                                        "Верни только JSON."}]


def parse_hooks(raw: str, lang: Optional[str] = "ru") -> list[dict]:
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
                    **check_hook(text, voice, lang)})
    return sorted(out, key=lambda x: -x["score"])


def suggest_hooks(llm: LLMClient, script: Script, n: int = 4, lang: Optional[str] = "ru") -> list[dict]:
    msgs = build_hook_messages(script, n, lang)
    last: Exception = ValueError("пустой ответ")
    for temp in (0.9, 0.5):
        try:
            try:
                raw = llm.chat(msgs, temperature=temp, schema=HOOK_SCHEMA)
            except TypeError:
                raw = llm.chat(msgs, temperature=temp)
            hooks = parse_hooks(raw, lang)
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
