"""Настройки «Моушн» конкретного ролика (хранятся в ProjectEdit.motion)."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

DEFAULT_DISCLAIMER = "Ася — цифровой персонаж"

CaptionsKind = Literal["off", "kinetic", "highlight"]
TransitionKind = Literal["off", "swipe", "flash"]


def _clean(v: Optional[str], limit: int) -> Optional[str]:
    if v is None:
        return None
    v = " ".join(str(v).split())[:limit]
    return v or None


class ProjectMotion(BaseModel):
    """Что рисует «Моушн» в этом ролике. enabled=False — ролик собирается как раньше."""
    enabled: bool = False
    captions: CaptionsKind = "kinetic"       # анимированные субтитры по словам (заменяют обычные)
    hook_title: bool = True                  # заголовок-хук в первой сцене
    hook_text: Optional[str] = Field(None, max_length=120)   # None — текст первой сцены
    end_card: bool = True                    # концовка: призыв + строка-дисклеймер
    cta_text: Optional[str] = Field(None, max_length=80)     # None — текст последней сцены
    cta_sub: Optional[str] = Field(None, max_length=120)
    disclaimer: str = Field(DEFAULT_DISCLAIMER, max_length=120)
    transitions: TransitionKind = "swipe"    # акцентная шторка/вспышка на склейках

    @field_validator("hook_text", "cta_sub")
    @classmethod
    def _txt(cls, v):
        return _clean(v, 120)

    @field_validator("cta_text")
    @classmethod
    def _cta(cls, v):
        return _clean(v, 80)

    @field_validator("disclaimer")
    @classmethod
    def _disc(cls, v):
        return _clean(v, 120) or ""
