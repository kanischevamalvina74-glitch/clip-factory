"""Разбор раскадровки из обычного текста.

Сначала — правилами (без модели): колонки через «|», табуляцию, два и больше пробелов или каждая ячейка
с новой строки; шапка таблицы распознаётся по словам («Сек», «Визуал», «Действие …», «Текст (озвучка)»,
«Титр на экране»), время — «0–2», «0-2», «0:00–0:02», «2–5 с». Строка таблицы может быть разорвана переносами,
даже посреди слова («Показыв⏎⏎ает»). Если правила не нашли ни одной строки со временем, тот же текст
отдаётся модели для сценариев со строгой JSON-схемой, ответ проверяется pydantic (Storyboard).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Optional

from pydantic import ValidationError

from ..script import extract_json
from .model import MAX_ROWS, Storyboard

DASH = r"[-–—−‒]"
NUM = r"\d{1,3}(?::\d{1,2})?(?:[.,]\d+)?"
UNIT = r"(?:\s*(?:с|сек|секунд[аы]?|s)\.?)?"
TIME_RE = re.compile(rf"^\s*\|?\s*({NUM}){UNIT}\s*{DASH}\s*({NUM}){UNIT}(?=$|[\s|\t:.,;])[\s:.,;]*(.*)$", re.S)
TRAILER_RE = re.compile(r"^\s*(cta|призыв|цель|целевое|хештеги|хэштеги|описание|подпись к посту|дисклеймер)\b",
                        re.I)
TITLE_DUR_RE = re.compile(r"[(\[]?\s*(?:(\d{1,2}):(\d{2})|(\d{1,3})\s*(?:секунд\w*|сек|с|s)\.?(?!\w))\s*[)\]]?",
                          re.I)
QUOTES = "«»\"“”„'‘’"
NO_VOICE = {"", "—", "-", "–", "−", "нет", "без голоса", "без озвучки", "тишина", "(нет)", "музыка", "—.", "n/a"}
DISCLAIMER_RE = re.compile(r"цифров\w*\s+персонаж|виртуальн\w*\s+персонаж|\bии[- ]?персонаж|сгенерирован|"
                           r"создан\w*\s+(?:с\s+помощью\s+)?(?:ии|нейросет)", re.I)

KINDS = ("time", "visual", "action", "voice", "caption")
KIND_NAMES = {"time": "Сек", "visual": "Визуал", "action": "Действие", "voice": "Текст (озвучка)",
              "caption": "Титр на экране"}
_HEAD = [
    ("caption", r"титр|надпис|на экране|caption|плашк|субтитр"),
    ("time", r"^(?:сек|секунд|время|тайм|t\b|time|№|#)"),
    ("action", r"действ|актёр|актер|action|что делает"),
    ("visual", r"визуал|кадр|картинк|видеоряд|изображ|visual|план\b|^сцена"),
    ("voice", r"озвуч|голос|диктор|текст|реплик|voice|речь"),
]
CAMERA_CUES = [
    ("zoom_out", r"отъезд|отдаля|общий план|отзум"),
    ("zoom_in", r"зум|наезд|крупн|приближ|макро|close-?up|zoom"),
    ("pan", r"таймлапс|тайм-лапс|time-?lapse|панорам|проезд|пролёт|пролет"),
    ("static", r"портрет|статич|неподвиж|без движения"),
]
MAX_INPUT = 20_000


class StoryboardParseError(ValueError):
    """Текст не похож на раскадровку. Сообщение — по-русски, для экрана."""


@dataclass
class ParseResult:
    storyboard: Storyboard
    method: str                       # rules | llm
    warnings: list[str] = field(default_factory=list)


# ---------- мелочи ----------
def to_seconds(v: str) -> float:
    v = v.replace(",", ".")
    if ":" in v:
        m, s = v.split(":", 1)
        return int(m) * 60 + float(s)
    return float(v)


def unquote(s: str) -> str:
    s = s.strip()
    while len(s) >= 2 and s[0] in QUOTES and s[-1] in QUOTES:
        s = s[1:-1].strip()
    return s


def join_wrapped(cell: str) -> str:
    """Склеивает ячейку, разорванную переносами строк. Пустая строка между буквой и строчной буквой —
    разрыв посреди слова («Показыв⏎⏎ает» → «Показывает»), «пере-⏎нос» — тоже; остальное — через пробел."""
    parts = re.split(r"(\n[ \t]*(?:\n[ \t]*)+|\n)", cell)
    out = parts[0].strip()
    for i in range(1, len(parts) - 1, 2):
        sep, nxt = parts[i], parts[i + 1].strip()
        if not nxt:
            continue
        if not out:
            out = nxt
            continue
        blank = sep.count("\n") > 1
        if out[-1] == "-" and len(out) > 1 and out[-2].isalpha() and nxt[0].islower():
            out = out[:-1] + nxt
        elif out[-1].isalpha() and nxt[0].isalpha() and nxt[0].islower() and (blank or nxt[0] in "ьъы"):
            out += nxt
        else:
            out += " " + nxt
    return re.sub(r"[ \t]+", " ", out).strip()


def head_kind(cell: str) -> Optional[str]:
    c = cell.strip().lower().strip("|:").strip()
    if not c or len(c) > 40:
        return None
    for kind, rx in _HEAD:
        if re.search(rx, c):
            return kind
    return None


def camera_of(*texts: str) -> str:
    low = " ".join(texts).lower()
    for cam, rx in CAMERA_CUES:
        if re.search(rx, low):
            return cam
    return "auto"


def clean_voice(v: str) -> str:
    v = join_wrapped(v)
    if v.strip().lower().strip(".") in NO_VOICE or v.strip() in NO_VOICE:
        return ""
    parts = [unquote(p) for p in re.split(r"\s+\+\s+", v)]
    v = " ".join(p for p in parts if p)
    return "" if v.strip().lower() in NO_VOICE else v


def split_caption(v: str) -> tuple[str, str]:
    """(титр, дисклеймер): «А» + «Ася — цифровой персонаж» → ("А", "Ася — цифровой персонаж")."""
    v = join_wrapped(v)
    if v.strip() in NO_VOICE:
        return "", ""
    parts = [unquote(p) for p in re.split(r"\s+\+\s+(?=[«\"“„'A-ZА-ЯЁ])", v) if p.strip()]
    caption, disc = [], ""
    for p in parts:
        if DISCLAIMER_RE.search(p) and not disc:
            disc = p
        else:
            caption.append(p)
    text = " ".join(caption)
    if len(parts) == 1:  # одна часть — внешние кавычки не трогаем, кроме обёртки всего титра
        text = unquote(v) if not disc else ""
    return text, disc


def split_title(line: str) -> tuple[str, Optional[float]]:
    dur = None
    m = None
    for m_ in TITLE_DUR_RE.finditer(line):
        m = m_
    if m and (m.group(1) or m.group(3)):
        dur = (int(m.group(1)) * 60 + int(m.group(2))) if m.group(1) else float(m.group(3))
        line = (line[:m.start()] + line[m.end():]).strip()
    title = unquote(line.strip().rstrip(".:—-").strip())
    return title, (dur if dur and 1 <= dur <= 180 else None)


# ---------- ячейки ----------
def _sep(blocks: list[str]) -> str:
    text = "\n".join(blocks)
    if "|" in text:
        return "|"
    if "\t" in text:
        return "\t"
    if re.search(r"\S {2,}\S", text):
        return "  "
    return "\n"


def _cells(block: str, sep: str, expect: int) -> list[str]:
    if sep in ("|", "\t"):
        raw = block.split(sep)
        if raw and not raw[0].strip():
            raw = raw[1:]
        if raw and not raw[-1].strip():
            raw = raw[:-1]
        return [join_wrapped(c) for c in raw]
    if sep == "  ":
        lines = [ln for ln in block.split("\n")]
        first = [c for c in re.split(r"\s{2,}", lines[0].strip()) if c] if lines and lines[0].strip() else []
        cols = [[c] for c in first]
        pending_blank = False
        for ln in lines[1:]:
            if not ln.strip():
                pending_blank = True
                continue
            parts = [c for c in re.split(r"\s{2,}", ln.strip()) if c]
            glue = "\n\n" if pending_blank else "\n"
            pending_blank = False
            if cols and len(parts) == len(cols) and len(parts) > 1:
                for col, part in zip(cols, parts):
                    col.append(glue + part)
            elif cols:
                cols[-1].append(glue + ln.strip())
            else:
                cols = [[p] for p in parts]
        return [join_wrapped("".join(c)) for c in cols]
    # каждая ячейка — с новой строки; разрывы посреди ячейки сливаются, пока ячеек больше, чем колонок
    frags: list[tuple[bool, str]] = []
    blank = False
    for ln in block.split("\n"):
        if not ln.strip():
            blank = True
            continue
        frags.append((blank, ln.strip()))
        blank = False
    cells = [t for _, t in frags]
    blanks = [b for b, _ in frags]
    while expect and len(cells) > expect:
        # сначала — разрывы после пустой строки со строчной буквы, затем любые строчные
        idx = next((i for i in range(1, len(cells)) if blanks[i] and cells[i][:1].islower()), None)
        if idx is None:
            idx = next((i for i in range(1, len(cells)) if cells[i][:1].islower()), None)
        if idx is None:
            idx = len(cells) - 1
        sep_ = "\n\n" if blanks[idx] else "\n"
        cells[idx - 1] = join_wrapped(cells[idx - 1] + sep_ + cells[idx])
        del cells[idx]
        del blanks[idx]
    return [join_wrapped(c) for c in cells]


def _default_kinds(n: int) -> list[str]:
    return {1: ["voice"], 2: ["voice", "caption"], 3: ["visual", "voice", "caption"]}.get(
        n, ["visual", "action", "voice", "caption"])


# ---------- правила ----------
def parse_rules(text: str) -> ParseResult:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")[:MAX_INPUT]
    lines = text.split("\n")
    row_starts = [i for i, ln in enumerate(lines) if TIME_RE.match(ln)]
    if not row_starts:
        raise StoryboardParseError("Не нашёл строк со временем вида «0–2» или «0:00–0:02».")
    warnings: list[str] = []
    first = row_starts[0]
    # шапка и заголовок
    head_lines = [ln for ln in lines[:first] if ln.strip()]
    kinds: list[str] = []
    title_line = ""
    char_from_head = ""
    for ln in head_lines:
        sep = "|" if "|" in ln else ("\t" if "\t" in ln else ("  " if re.search(r"\S {2,}\S", ln) else None))
        cells = [c for c in (re.split(r"\s{2,}", ln.strip()) if sep == "  " else ln.split(sep))] if sep else [ln]
        cells = [c.strip() for c in cells if c.strip()]
        ks = [head_kind(c) for c in cells]
        if sep and sum(k is not None for k in ks) >= 2:
            kinds = [k or "caption" for k in ks]
            for c, k in zip(cells, ks):
                if k == "action":
                    char_from_head = _char_from_header(c)
        elif not sep and ks[0] is not None and len(cells[0]) <= 25:
            kinds.append(ks[0])
            if ks[0] == "action":
                char_from_head = _char_from_header(cells[0])
        elif not title_line:
            title_line = ln.strip()
    title, dur = split_title(title_line) if title_line else ("", None)
    # блоки строк и хвост (CTA, цель)
    blocks: list[tuple[float, float, str]] = []
    trailer: list[str] = []
    ends = row_starts[1:] + [len(lines)]
    for st, en in zip(row_starts, ends):
        m = TIME_RE.match(lines[st])
        assert m is not None
        body = [m.group(3)]
        for j in range(st + 1, en):
            if TRAILER_RE.match(lines[j]):
                trailer = lines[j:en]
                break
            body.append(lines[j])
        blocks.append((to_seconds(m.group(1)), to_seconds(m.group(2)), "\n".join(body).strip("\n")))
    sep = _sep([b for *_, b in blocks])
    data_kinds = [k for k in kinds if k != "time"] if kinds else []
    expect = len(data_kinds) if data_kinds else 0
    if sep == "\n" and not expect:
        expect = 4
    rows: list[dict] = []
    disclaimer = ""
    for start, end, text_ in blocks:
        vals = _cells(text_, sep, expect)
        cols = data_kinds or _default_kinds(len(vals))
        if len(vals) > len(cols):  # лишние ячейки — в последнюю колонку
            vals = vals[:len(cols) - 1] + [" ".join(vals[len(cols) - 1:])]
        row: dict = {"start": start, "end": end}
        raw: dict[str, str] = {}
        for k, c in zip(cols, vals):
            raw[k] = (raw.get(k, "") + " " + c).strip() if k in raw else c
        row["visual"] = join_wrapped(raw.get("visual", ""))
        row["action"] = join_wrapped(raw.get("action", ""))
        row["voiceover"] = clean_voice(raw.get("voice", ""))
        cap, disc = split_caption(raw.get("caption", ""))
        row["caption"] = cap
        if disc:
            disclaimer = disc
        row["camera"] = camera_of(row["visual"], row["action"])
        rows.append(row)
    if len(rows) > MAX_ROWS:
        raise StoryboardParseError(f"В раскадровке {len(rows)} строк, а сцен в ролике может быть до {MAX_ROWS}. "
                                   "Объедините соседние строки.")
    cta, goal = _trailer("\n".join(trailer))
    character = ""
    if disclaimer:
        mm = re.match(r"\s*([A-ZА-ЯЁ][\w-]{1,30})\s*[—–-]", disclaimer)
        if mm:
            character = mm.group(1)
    character = character or char_from_head
    try:
        sb = Storyboard(title=title or "Раскадровка", duration_s=dur, character=character, rows=rows, cta=cta,
                        goal=goal, disclaimer=disclaimer)
    except ValidationError as e:
        raise StoryboardParseError(_why(e)) from None
    return ParseResult(sb, "rules", warnings + check(sb))


def _char_from_header(cell: str) -> str:
    m = re.search(r"действ\w*\s+\(?([A-ZА-ЯЁ][\w-]{1,30})", cell.strip())
    return m.group(1) if m else ""


def _trailer(text: str) -> tuple[str, str]:
    text = re.sub(r"\s+", " ", text).strip()
    cta = goal = ""
    m = re.search(r"(?:cta|призыв(?:\s+к\s+действию)?)\s*[:—–-]\s*(.+?)(?=\s*(?:цель|целевое)\w*\s*[:—–-]|$)", text, re.I)
    if m:
        cta = unquote(m.group(1).strip().rstrip(".").strip())
    m = re.search(r"цель\w*\s*[:—–-]\s*(.+?)(?=\s*(?:cta|призыв|хе?штеги)\b|$)", text, re.I)
    if m:
        goal = m.group(1).strip().rstrip(".").strip()
    return cta, goal


def _why(e: ValidationError) -> str:
    err = e.errors()[0]
    loc = err.get("loc", ())
    where = f"строка {int(loc[1]) + 1}: " if len(loc) > 1 and loc[0] == "rows" and isinstance(loc[1], int) else ""
    msg = str(err.get("msg", "")).removeprefix("Value error, ")
    return f"Раскадровка не прошла проверку: {where}{msg}"[:300]


# ---------- проверки ----------
def _g(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def check(sb: Storyboard) -> list[str]:
    out: list[str] = []
    prev_end = 0.0
    for i, r in enumerate(sb.rows, 1):
        if abs(r.start - prev_end) > 0.05:
            what = "пропуск" if r.start > prev_end else "наложение"
            out.append(f"Строка {i}: {what} между {_g(prev_end)} и {_g(r.start)} с.")
        if r.window < 1.5:
            out.append(f"Строка {i}: окно {_g(r.window)} с короче минимума сцены — будет 1,5 с.")
        if r.window > 15:
            out.append(f"Строка {i}: окно {_g(r.window)} с длиннее 15 с — сцена будет 15 с, лучше разбить строку.")
        if not r.caption and not r.voiceover and not r.visual:
            out.append(f"Строка {i}: пустая — нет ни текста, ни титра, ни визуала.")
        prev_end = r.end
    if sb.duration_s and abs(sb.total_s - sb.duration_s) > 0.5:
        out.append(f"По заголовку ролик на {_g(sb.duration_s)} с, а строки заканчиваются на {_g(sb.total_s)} с.")
    return out


# ---------- запасной путь: модель ----------
STORYBOARD_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "duration_s": {"type": "number"},
        "character": {"type": "string"},
        "rows": {"type": "array", "minItems": 1, "maxItems": MAX_ROWS, "items": {
            "type": "object",
            "properties": {"start": {"type": "number"}, "end": {"type": "number"}, "visual": {"type": "string"},
                           "action": {"type": "string"}, "voiceover": {"type": "string"},
                           "caption": {"type": "string"}},
            "required": ["start", "end", "voiceover", "caption"]}},
        "cta": {"type": "string"},
        "goal": {"type": "string"},
        "disclaimer": {"type": "string"},
    },
    "required": ["title", "rows"],
}

LLM_SYSTEM = """Ты разбираешь раскадровку короткого вертикального ролика в JSON. Ничего не придумывай и не переписывай:
переноси тексты как есть (регистр букв сохраняй), только исправь разрывы слов. Отвечай ТОЛЬКО одним JSON-объектом.
Поля: "title" — название ролика; "duration_s" — общая длина в секундах, если указана; "character" — имя персонажа;
"rows" — строки по порядку: "start" и "end" — секунды начала и конца (числа), "visual" — что в кадре,
"action" — что делает персонаж, "voiceover" — текст озвучки без кавычек (пустая строка, если голоса нет или стоит «—»),
"caption" — титр на экране как написан; "cta" — призыв к действию; "goal" — цель ролика;
"disclaimer" — пометка вида «… — цифровой персонаж», если есть."""


def parse_llm(text: str, llm) -> ParseResult:
    msgs = [{"role": "system", "content": LLM_SYSTEM},
            {"role": "user", "content": "Раскадровка:\n" + text[:MAX_INPUT] + "\n\nВерни только JSON."}]
    why = ""
    for attempt in range(2):
        if attempt:
            msgs = msgs + [{"role": "user", "content": f"Ответ не прошёл проверку: {why}. Верни исправленный JSON."}]
        try:
            raw = llm.chat(msgs, temperature=0.1, schema=STORYBOARD_SCHEMA)
        except TypeError:
            raw = llm.chat(msgs, temperature=0.1)
        try:
            data = extract_json(raw)
            if isinstance(data, list):
                data = {"rows": data}
            data = _from_llm(data)
            sb = Storyboard.model_validate(data)
            return ParseResult(sb, "llm", check(sb))
        except (ValueError, ValidationError, json.JSONDecodeError) as e:
            why = _why(e) if isinstance(e, ValidationError) else str(e)[:200]
    raise StoryboardParseError("Не получилось разобрать раскадровку ни правилами, ни моделью: " + why)


def _from_llm(data: dict) -> dict:
    """Ответ модели → поля Storyboard: чистка кавычек, «—», дисклеймер из титра, камера по словам."""
    rows = []
    disc = str(data.get("disclaimer") or "")
    for r in data.get("rows") or []:
        if not isinstance(r, dict):
            continue
        st, en = r.get("start"), r.get("end")
        if isinstance(st, str):
            st = to_seconds(st)
        if isinstance(en, str):
            en = to_seconds(en)
        cap, d = split_caption(str(r.get("caption") or ""))
        disc = disc or d
        visual, action = str(r.get("visual") or ""), str(r.get("action") or "")
        rows.append({"start": st, "end": en, "visual": visual, "action": action,
                     "voiceover": clean_voice(str(r.get("voiceover") or "")), "caption": cap,
                     "camera": camera_of(visual, action)})
    return {**{k: data.get(k) for k in ("title", "duration_s", "character", "cta", "goal") if data.get(k)},
            "rows": rows, "disclaimer": disc}


def parse_storyboard(text: str, llm=None) -> ParseResult:
    """Правила, а если они не справились — модель (если передана)."""
    if not (text or "").strip():
        raise StoryboardParseError("Вставьте текст раскадровки.")
    try:
        return parse_rules(text)
    except StoryboardParseError as e:
        if llm is None:
            raise
        rules_why = str(e)
    try:
        res = parse_llm(text, llm)
    except StoryboardParseError:
        raise
    except Exception as e:  # noqa: BLE001 — нет связи с моделью и т. п.
        raise StoryboardParseError(f"{rules_why} Модель для разбора недоступна: {str(e)[:160]}") from None
    res.warnings.insert(0, "Раскадровку разобрала модель — проверьте строки перед созданием ролика.")
    return res


# ---------- обратно в текст ----------
def to_text(sb: Storyboard) -> str:
    """Канонический вид раскадровки (как в примере пользователя): заголовок, шапка, строки через « | »."""
    who = f"({sb.character})" if sb.character else "персонажа"
    lines = [f"«{sb.title}»" + (f" ({sb.duration_s:g} сек)" if sb.duration_s else ""),
             f"Сек | Визуал | Действие {who} | Текст (озвучка) | Титр на экране"]
    last = len(sb.rows) - 1
    for i, r in enumerate(sb.rows):
        voice = f"«{r.voiceover}»" if r.voiceover else "—"
        cap = r.caption
        if i == last and sb.disclaimer:
            cap = (f"«{cap}» + " if cap else "") + f"«{sb.disclaimer}»"
        lines.append(f"{r.start:g}–{r.end:g} | {r.visual or '—'} | {r.action or '—'} | {voice} | {cap or '—'}")
    tail = []
    if sb.cta:
        tail.append(f"CTA: «{sb.cta}».")
    if sb.goal:
        tail.append(f"Цель: {sb.goal}.")
    if tail:
        lines.append(" ".join(tail))
    return "\n".join(lines)
