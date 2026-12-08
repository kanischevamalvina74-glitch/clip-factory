"""Раскадровка → сценарий ролика (script.Script) и сведения проекта (колонка meta).

Каждая строка — сцена с точной длиной (fixed=True): титр на экране — текст сцены как написан
(ЗАГЛАВНЫЕ остаются), озвучка — голос (без кавычек; «—» — немая сцена), «Визуал» + «Действие» —
описание кадра для «Живых сцен», слова съёмки («зум», «крупно», «таймлапс», «портрет») — движение камеры.
CTA, цель и дисклеймер уходят в meta; дисклеймер — ещё и мелкой подписью на последней сцене,
CTA — текстом последней сцены, если у неё нет своего титра.
"""
from __future__ import annotations

import re
from typing import Optional

from ..script import Scene, Script, shorten
from . import timing
from .model import Storyboard

MIN_SCENE, MAX_SCENE = 1.5, 15.0


def scene_visual(visual: str, action: str, who: str = "") -> str:
    parts = [visual.strip().rstrip(".")]
    if action.strip():
        parts.append((f"{who}: " if who else "Персонаж: ") + action.strip().rstrip("."))
    return ". ".join(p for p in parts if p)[:600]


def to_script(sb: Storyboard) -> Script:
    n = len(sb.rows)
    scenes = []
    for i, r in enumerate(sb.rows):
        last = i == n - 1
        text = r.caption or (sb.cta if last and sb.cta else "") or shorten(r.voiceover, 80) \
            or shorten(r.visual, 80) or "…"
        role = "hook" if i == 0 else ("cta" if last and n > 1 else None)
        scenes.append(Scene(
            template="title", duration_s=max(MIN_SCENE, min(MAX_SCENE, r.window)), text=text[:160],
            voiceover=r.voiceover[:600] or None, mute=not r.voiceover, fixed=True, role=role,
            visual=scene_visual(r.visual, r.action, sb.character) or None, camera=r.camera,
            footnote=(sb.disclaimer[:160] or None) if last else None, animation="fade" if i else "pop"))
    return Script(title=sb.title[:120], scenes=scenes)


def meta_of(sb: Storyboard, skill_id: Optional[str] = None) -> dict:
    return {"source": "storyboard", "cta": sb.cta, "goal": sb.goal, "disclaimer": sb.disclaimer,
            "duration_s": sb.duration_s or sb.total_s, "character_name": sb.character,
            "skill_id": skill_id, "storyboard": sb.model_dump()}


def timing_report(sb: Storyboard, project_speed: Optional[float] = None) -> list[dict]:
    """Оценка по строкам: поместится ли озвучка в окно (до рендера голоса нет — оценка по символам)."""
    out = []
    for r in sb.rows:
        est = timing.estimate(r.voiceover, max(MIN_SCENE, min(MAX_SCENE, r.window)), project_speed)
        out.append({**est, "window": r.window})
    return out


def _stem(name: str) -> str:
    n = re.sub(r"[^\wЁё-]", "", (name or "").lower())
    return n[:-1] if len(n) >= 4 else n[:2] if len(n) == 3 else n


def match_character(name: str, chars: list[dict]) -> Optional[dict]:
    """Сохранённый персонаж по имени из раскадровки: точное совпадение, затем по основе («Аси» → «Ася»)."""
    if not name:
        return None
    low = name.strip().lower()
    for c in chars:
        if str(c.get("name") or "").strip().lower() == low:
            return c
    st = _stem(name)
    if len(st) < 2:
        return None
    for c in chars:
        cn = str(c.get("name") or "").strip().lower()
        if cn and (_stem(cn) == st or (len(st) >= 3 and cn.startswith(st))):
            return c
    return None


def describe_meta(meta: dict) -> list[str]:
    """Строки для «описания.txt» при экспорте: призыв и дисклеймер."""
    out = []
    if meta.get("cta"):
        out.append(f"Призыв: {meta['cta']}")
    if meta.get("disclaimer"):
        out.append(f"Пометка: {meta['disclaimer']}")
    return out
