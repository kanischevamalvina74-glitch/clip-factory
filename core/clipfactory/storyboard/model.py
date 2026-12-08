"""Раскадровка: строка за строкой — окно сцены, что в кадре, что делает персонаж, что звучит и что написано."""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from ..script import CameraName

MAX_ROWS = 12          # столько же сцен, сколько у обычного сценария (script.MAX_SCENES)
MAX_TOTAL_S = 180.0

_SPACES = re.compile(r"[ \t]+")


def _norm(v: Optional[str], limit: int) -> str:
    if not v:
        return ""
    v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(v))
    return _SPACES.sub(" ", v).strip()[:limit]


class StoryRow(BaseModel):
    start: float = Field(..., ge=0, le=MAX_TOTAL_S)
    end: float = Field(..., ge=0, le=MAX_TOTAL_S)
    visual: str = Field("", max_length=400)      # «Визуал»
    action: str = Field("", max_length=300)      # «Действие Аси»
    voiceover: str = Field("", max_length=600)   # «Текст (озвучка)»; пусто — без голоса
    caption: str = Field("", max_length=160)     # «Титр на экране» — как написано, регистр сохраняется
    camera: CameraName = "auto"

    @field_validator("visual", "action", "voiceover", "caption", mode="before")
    @classmethod
    def _clean(cls, v, info):
        return _norm(v, {"visual": 400, "action": 300, "caption": 160}.get(info.field_name, 600))

    @model_validator(mode="after")
    def _order(self):
        if self.end <= self.start:
            raise ValueError(f"конец сцены ({self.end:g} с) должен быть позже начала ({self.start:g} с)")
        return self

    @property
    def window(self) -> float:
        return round(self.end - self.start, 3)


class Storyboard(BaseModel):
    title: str = Field("Раскадровка", min_length=1, max_length=120)
    duration_s: Optional[float] = Field(None, ge=1, le=MAX_TOTAL_S)   # «(30 сек)» из заголовка
    character: str = Field("", max_length=60)     # имя персонажа из шапки/дисклеймера («Ася»)
    rows: list[StoryRow] = Field(..., min_length=1, max_length=MAX_ROWS)
    cta: str = Field("", max_length=300)
    goal: str = Field("", max_length=200)
    disclaimer: str = Field("", max_length=160)    # «Ася — цифровой персонаж»

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v):
        return _norm(v, 120) or "Раскадровка"

    @field_validator("character", "cta", "goal", "disclaimer", mode="before")
    @classmethod
    def _txt(cls, v, info):
        return _norm(v, {"character": 60, "goal": 200, "disclaimer": 160}.get(info.field_name, 300))

    @property
    def total_s(self) -> float:
        return max(r.end for r in self.rows)
