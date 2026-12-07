"""Безопасные зоны площадок: где поверх ролика лежит интерфейс TikTok, Reels и Shorts.

Значения — в пикселях кадра 1080×1920, приблизительные: по открытым гайдам для авторов и по
скриншотам приложений на конец 2026 года. Интерфейс приложений меняется, поэтому зоны взяты с
запасом. «Все сразу» — самая строгая граница по каждой стороне.

Что делает рендер, если площадка выбрана: субтитры не опускаются в нижнюю панель и не залезают
под верхнюю, строки субтитров не заходят под кнопки справа, логотип встаёт внутрь безопасной
зоны. Стикеры автор ставит сам — для них проверка выдаёт предупреждение и предлагает сдвинуть.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal, Optional

PlatformName = Literal["tiktok", "reels", "shorts", "all"]
BASE_W, BASE_H = 1080, 1920


@dataclass(frozen=True)
class Zone:
    label: str
    top: int     # строка вкладок, поиск, «Подписки»
    bottom: int  # ник, описание, музыка, поле комментария
    left: int
    right: int   # колонка лайков, комментариев, «поделиться»
    note: str

    def rect(self, w: int, h: int) -> tuple[float, float, float, float]:
        """Безопасный прямоугольник (x0, y0, x1, y1) для кадра w×h."""
        sx, sy = w / BASE_W, h / BASE_H
        return self.left * sx, self.top * sy, w - self.right * sx, h - self.bottom * sy


_RAW = {
    "tiktok": Zone("TikTok", 160, 480, 60, 150, "Сверху вкладки, справа кнопки, снизу ник, описание и музыка."),
    "reels": Zone("Instagram Reels", 220, 420, 60, 130, "Сверху заголовок и камера, справа кнопки, снизу ник и подпись."),
    "shorts": Zone("YouTube Shorts", 150, 380, 60, 140, "Сверху поиск, справа кнопки, снизу название и канал."),
}
PLATFORMS: dict[str, Zone] = {
    **_RAW,
    "all": Zone("Все сразу", max(z.top for z in _RAW.values()), max(z.bottom for z in _RAW.values()),
                max(z.left for z in _RAW.values()), max(z.right for z in _RAW.values()),
                "Самые строгие границы всех трёх площадок — для публикации везде одним файлом."),
}


def zone(platform: Optional[str]) -> Optional[Zone]:
    return PLATFORMS.get(platform or "")


def catalog() -> list[dict]:
    return [{"id": k, **asdict(z)} for k, z in PLATFORMS.items()]


def clamp_caption_y(platform: Optional[str], y: float, w: int, h: int, half_up: float, half_down: float) -> float:
    """Центр строки субтитров так, чтобы строка целиком была внутри безопасной зоны."""
    z = zone(platform)
    if z is None:
        return y
    _, y0, _, y1 = z.rect(w, h)
    return max(y0 + half_up, min(y1 - half_down, y))


def caption_max_width(platform: Optional[str], w: int, h: int, default: float) -> float:
    """Субтитры центрированы — ширина симметрична относительно центра и не заходит под кнопки."""
    z = zone(platform)
    if z is None:
        return default
    x0, _, x1, _ = z.rect(w, h)
    return min(default, 2 * min(w / 2 - x0, x1 - w / 2))


def logo_xy(platform: Optional[str], w: int, h: int, lw: int, lh: int, margin_x: int, margin_y: int) -> tuple[int, int]:
    """Логотип в правом верхнем углу — или в правом верхнем углу безопасной зоны."""
    z = zone(platform)
    if z is None:
        return w - lw - margin_x, margin_y
    x0, y0, x1, _ = z.rect(w, h)
    return int(max(x0, x1 - lw)), int(y0)


def sticker_box(text: str, x: float, y: float) -> tuple[float, float, float, float]:
    """Примерная рамка стикера в долях кадра (как его рисует Composer, без поворота)."""
    bw = (len(text) * 64 * 0.62 + 48) / BASE_W
    bh = 96 / BASE_H
    return x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2


def inside(platform: Optional[str], box: tuple[float, float, float, float]) -> bool:
    z = zone(platform)
    if z is None:
        return True
    x0, y0, x1, y1 = z.rect(BASE_W, BASE_H)
    return (box[0] * BASE_W >= x0 - 1 and box[2] * BASE_W <= x1 + 1 and box[1] * BASE_H >= y0 - 1
            and box[3] * BASE_H <= y1 + 1)


def move_inside(platform: Optional[str], text: str, x: float, y: float) -> tuple[float, float]:
    """Ближайшее положение центра стикера, при котором он целиком в безопасной зоне."""
    z = zone(platform)
    if z is None:
        return x, y
    x0, y0, x1, y1 = (v / d for v, d in zip(z.rect(BASE_W, BASE_H), (BASE_W, BASE_H, BASE_W, BASE_H)))
    b = sticker_box(text, x, y)
    hw, hh = (b[2] - b[0]) / 2, (b[3] - b[1]) / 2
    nx = (x0 + x1) / 2 if 2 * hw > x1 - x0 else max(x0 + hw, min(x1 - hw, x))
    ny = max(y0 + hh, min(y1 - hh, y))
    return round(nx, 4), round(ny, 4)


def check(platform: Optional[str], stickers: list, captions_on: bool, captions_position: str,
          has_logo: bool) -> list[dict]:
    """Что попадает под интерфейс площадки. Каждое замечание — по-русски, со способом исправить."""
    z = zone(platform)
    if z is None:
        return []
    out: list[dict] = []
    for st in stickers:
        if not inside(platform, sticker_box(st.text, st.x, st.y)):
            nx, ny = move_inside(platform, st.text, st.x, st.y)
            out.append({"kind": "sticker", "id": st.id, "level": "warn",
                        "message": f"Стикер «{st.text}» заходит под интерфейс {z.label}.",
                        "fix": {"x": nx, "y": ny}})
    if captions_on and captions_position in ("bottom", "top"):
        out.append({"kind": "captions", "level": "info",
                    "message": f"Субтитры «{'снизу' if captions_position == 'bottom' else 'сверху'}» "
                               f"сдвинуты внутрь безопасной зоны {z.label}."})
    if has_logo:
        out.append({"kind": "logo", "level": "info", "message": f"Логотип стоит внутри безопасной зоны {z.label}."})
    return out
