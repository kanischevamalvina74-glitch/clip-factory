"""План слоя «Моушн»: что и когда рисовать поверх ролика, без привязки к движку.

План — обычный JSON: HyperFrames получает его встроенным в HTML (см. hyperframes.py),
Remotion — как input props (см. remotion.py). Координаты — в кадре 1080×1920 (9:16):
готовый слой при наложении масштабируется под размер ролика.
"""
from __future__ import annotations

from typing import Optional, Sequence

from ..config import BrandSettings
from ..edit import ProjectEdit, word_timeline
from ..safezones import zone
from ..script import Script

PLAN_VERSION = 1
W, H = 1080, 1920
MAX_GROUP_WORDS = 3
MAX_GROUP_CHARS = 18
GROUP_GAP_S = 0.4
# ширина заглавной буквы Montserrat Black в долях кегля (с запасом) — чтобы длинное слово не вылезало
CHAR_EM = 0.74
HOOK_SIZE = 104


def fit_size(words: Sequence[str], size: float, width: float, upper: bool = True) -> int:
    """Кегль, при котором самое длинное слово помещается в ширину строки."""
    longest = max((len(w) for w in words), default=1)
    k = CHAR_EM if upper else CHAR_EM * 0.86
    return int(max(36, min(size, width / (max(longest, 1) * k))))


def _case(text: str, case: str) -> str:
    if case == "upper":
        return text.upper()
    if case == "lower":
        return text.lower()
    return text[:1].upper() + text[1:]


def starts_of(durations: Sequence[float]) -> list[float]:
    out, st = [], 0.0
    for d in durations:
        out.append(round(st, 3))
        st += d
    return out


def group_words(words: Sequence[dict], case: str = "upper") -> list[dict]:
    """Слова → короткие группы (до 3 слов) для крупных титров: новая группа на новой сцене и после паузы."""
    groups: list[dict] = []
    cur: list[dict] = []  # слова текущей группы

    def flush() -> None:
        if cur:
            groups.append({"start": cur[0]["start"], "end": cur[-1]["end"], "scene": cur[0]["scene"],
                           "words": [dict(w) for w in cur]})
            cur.clear()

    for w in words:
        item: dict = {"text": _case(str(w["text"]), case), "start": float(w["start"]), "end": float(w["end"]),
                "key": bool(w.get("key")), "scene": int(w.get("scene", 0))}
        if cur:
            chars = sum(len(x["text"]) + 1 for x in cur) + len(item["text"])
            if (len(cur) >= MAX_GROUP_WORDS or chars > MAX_GROUP_CHARS or item["scene"] != cur[-1]["scene"]
                    or item["start"] - cur[-1]["end"] > GROUP_GAP_S):
                flush()
        cur.append(item)
    flush()
    # группа держится до начала следующей (но не дольше 0,6 с после последнего слова)
    for i, g in enumerate(groups):
        nxt = groups[i + 1]["start"] if i + 1 < len(groups) else None
        end = g["end"] + 0.6
        g["end"] = round(min(end, nxt) if nxt is not None else end, 3)
        g["start"] = round(g["start"], 3)
        for w in g["words"]:
            w.pop("scene", None)
            w["start"], w["end"] = round(w["start"], 3), round(w["end"], 3)
    return groups


def build_plan(script: Script, edit: ProjectEdit, brand: BrandSettings, durations: Sequence[float],
               spans: Sequence[tuple[int, float, float]] = (),
               timed: Optional[dict[int, list[tuple[str, float, float]]]] = None,
               fps: int = 30) -> dict:
    """План для движка. durations/spans — раскладка готового рендера (render_video on_layout)."""
    m = edit.motion
    durations = [float(d) for d in durations]
    total = round(sum(durations), 3)
    starts = starts_of(durations)
    z = zone(edit.platform or "tiktok")
    safe = {"top": z.top, "bottom": z.bottom, "left": z.left, "right": z.right} if z else \
        {"top": 0, "bottom": 0, "left": 0, "right": 0}
    caps = edit.captions
    plan: dict = {
        "version": PLAN_VERSION, "width": W, "height": H, "fps": int(fps), "duration": total,
        "font": "Montserrat",
        "brand": {"accent": brand.accent, "text": brand.text, "background": brand.background, "dark": "#111111"},
        "safe": safe, "captions": None, "hook": None, "endcard": None, "transitions": None,
    }

    end_start: Optional[float] = None
    if m.end_card and durations:
        last = len(durations) - 1
        if last == 0:  # одна сцена: концовка — последние 2,5 с, но не раньше середины
            end_start = max(total - 2.5, total / 2)
        elif durations[last] >= 1.2:
            end_start = starts[last]
        else:  # совсем короткая последняя сцена — концовка начинается чуть раньше
            end_start = max(starts[last - 1], total - 1.5)
        end_start = round(max(end_start, total - 6.0), 3)
        s_last = script.scenes[min(last, len(script.scenes) - 1)]
        plan["endcard"] = {"cta": m.cta_text or s_last.text, "sub": m.cta_sub or (s_last.subtext or ""),
                           "disclaimer": m.disclaimer, "start": end_start, "end": total}

    hook_end = 0.0
    if m.hook_title and durations:
        hook_end = round(min(durations[0], 2.8), 3)
        if end_start is not None:
            hook_end = min(hook_end, end_start)
        if hook_end >= 0.8:
            text = m.hook_text or script.scenes[0].text
            size = fit_size(text.split(), HOOK_SIZE, W - 2 * 60 - 2 * 50, upper=False)
            plan["hook"] = {"text": text, "start": 0.0, "end": hook_end, "size": size}

    if m.captions != "off":
        words = word_timeline(script, edit.model_copy(update={"captions": caps.model_copy(update={"enabled": True})}),
                              durations, spans, timed)
        groups = group_words(words, caps.case)
        if end_start is not None:  # на концовке крупный призыв — титры не дублируем
            groups = [g for g in groups if g["start"] < end_start - 0.05]
            for g in groups:
                g["end"] = min(g["end"], end_start)
        size = round(96 * caps.size)
        y = {"top": 0.24, "center": 0.5, "bottom": 0.74}.get(caps.position, 0.66) * H
        y = min(max(y, safe["top"] + size), H - safe["bottom"] - size)
        if plan["hook"] and y < 0.45 * H:  # заголовок сверху — титры ниже
            y = 0.62 * H
        avail = W - safe["left"] - safe["right"] - 60 - 20
        for g in groups:  # длинное слово («переплачиваешь») — мельче, но целиком
            g["size"] = fit_size([w["text"] for w in g["words"]], size, avail, upper=caps.case == "upper")
        plan["captions"] = {"style": m.captions, "y": round(y), "size": size, "color": caps.color,
                            "highlight": caps.highlight, "outline": caps.outline, "groups": groups}

    if m.transitions != "off" and len(durations) > 1:
        items = [{"at": starts[i]} for i in range(1, len(durations))]
        plan["transitions"] = {"kind": m.transitions, "items": items}
    return plan


def sample_plan(brand: Optional[BrandSettings] = None, seconds: float = 3.0) -> dict:
    """Короткий пример на 3 секунды для кнопки «Проверить» и тестов: хук, титры, переход, концовка."""
    from ..edit import ProjectEdit
    from ..script import Scene
    script = Script(title="Пример", scenes=[
        Scene(text="Три секунды моушна", voiceover="Смотри как это работает", duration_s=1.5),
        Scene(text="Подпишись", subtext="Новое каждый день", voiceover="Подпишись", duration_s=1.5),
    ])
    edit = ProjectEdit.model_validate({"motion": {"enabled": True}})
    half = seconds / 2
    return build_plan(script, edit, brand or BrandSettings(), [half, half],
                      spans=[(0, 0.1, half - 0.2), (1, half + 0.1, half - 0.3)])
