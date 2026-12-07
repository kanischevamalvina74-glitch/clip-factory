"""Сборка персонажа из частей: дерево фигур → SVG (интерфейс) или RGBA (кадры видео)."""
from __future__ import annotations

from collections import OrderedDict
from threading import Lock
from typing import Optional

from PIL import Image

from .geom import Shape, bbox, ellipse, flatten, layer_boxes, layer_order, rasterize, to_svg
from .model import CANVAS_H, CANVAS_W, Character, Pose
from .parts import style_for

# часть человека → слой рисунка (у остальных типов слой = id части)
HUMAN_LAYER = {"face": "head", "skin": "head", "eyes": "eyes", "brows": "brows", "nose": "nose", "mouth": "mouth",
               "hair": "hair", "hair_fringe": "hair", "hair_back": "hair", "ponytail": "hair", "body": "body",
               "top": "clothes", "bottom": "bottom", "shoes": "shoes", "jacket": "jacket", "scarf": "scarf",
               "backpack": "backpack", "glasses": "accessories", "earrings": "accessories",
               "headphones": "accessories", "hat": "accessories", "beard": "beard", "neck": "neck", "bag": "bag"}


def builder_for(ch: Character):
    st = style_for(ch)
    if ch.kind == "human":
        return st
    from .creatures import Creature
    return Creature(st, ch)


def shapes_for(ch: Character, pose: Optional[Pose] = None) -> list[Shape]:
    pose = pose or Pose()
    shapes = flatten(builder_for(ch).build(pose))
    if ch.volume:
        shapes = ground_shadow(shapes, pose) + shapes
    return shapes


def ground_shadow(shapes: list[Shape], pose: Pose) -> list[Shape]:
    """«Объём»: мягкая тень на земле под персонажем; в прыжке — меньше и бледнее, но на земле."""
    polys = [p for s in shapes for p in s.polys if len(p) > 1]
    if not polys:
        return []
    x0, y0, x1, y1 = bbox(polys)
    ground = y1 + pose.lift
    k = max(0.45, 1.0 - pose.lift / 150.0)
    w = min(x1 - x0, 300.0) * 0.42 * k
    cx = CANVAS_W / 2
    return [Shape([ellipse(cx, ground - 6, w * 1.25, 15 * k, 40)], "#000000", None, 0, 0.08 * k, True, "shadow"),
            Shape([ellipse(cx, ground - 6, w, 11 * k, 40)], "#000000", None, 0, 0.12 * k, True, "shadow")]


def part_layer(ch: Character, pid: str) -> str:
    return HUMAN_LAYER.get(pid, pid) if ch.kind == "human" else pid


def part_boxes(ch: Character, boxes: dict) -> dict:
    out = {}
    for pid in ch.parts:
        lay = part_layer(ch, pid)
        if lay in boxes:
            out[pid] = boxes[lay]
    if ch.kind == "human" and "brows" not in boxes and "eyes" in boxes:
        out["brows"] = boxes["eyes"]
    return out


VIEW_PAD = 120
WIDE_CROP = (-VIEW_PAD, 0, CANVAS_W + VIEW_PAD, CANVAS_H)


def character_svg(ch: Character, pose: Optional[Pose] = None, wide: bool = False) -> dict:
    shapes = shapes_for(ch, pose)
    boxes = layer_boxes(shapes)
    order = layer_order(shapes)
    svg = to_svg(shapes, CANVAS_W, CANVAS_H)
    if wide:
        # хвост, крылья и поднятые руки выходят за холст 512 — показываем запас по бокам
        vw = CANVAS_W + 2 * VIEW_PAD
        svg = svg.replace(f'viewBox="0 0 {CANVAS_W} {CANVAS_H}" width="{CANVAS_W}"',
                          f'viewBox="{-VIEW_PAD} 0 {vw} {CANVAS_H}" width="{vw}"', 1)
    return {"svg": svg, "boxes": boxes, "part_boxes": part_boxes(ch, boxes),
            "order": order, "canvas": {"w": CANVAS_W, "h": CANVAS_H},
            "view": [-VIEW_PAD if wide else 0, 0, CANVAS_W + (2 * VIEW_PAD if wide else 0), CANVAS_H]}


def character_image(ch: Character, pose: Optional[Pose] = None, height: int = 1024, ss: int = 2,
                    crop: tuple[float, float, float, float] = (0, 0, CANVAS_W, CANVAS_H)) -> Image.Image:
    """RGBA-картинка персонажа высотой height (по области crop холста)."""
    x0, y0, x1, y1 = crop
    k = height / (y1 - y0)
    w = max(2, int(round((x1 - x0) * k)))
    return rasterize(shapes_for(ch, pose), w, height, (x0, y0, k), ss=ss)


class SpriteCache:
    """Кэш кадров персонажа по квантованной позе: в покое кадры повторяются."""

    def __init__(self, ch: Character, height: int, crop=(0, 0, CANVAS_W, CANVAS_H), size: int = 256, ss: int = 2):
        self.ch, self.height, self.crop, self.size, self.ss = ch, height, crop, size, ss
        self._d: "OrderedDict[tuple, Image.Image]" = OrderedDict()
        self._lock = Lock()
        self.hits = self.misses = 0

    def get(self, pose: Pose) -> Image.Image:
        key = pose.key()
        with self._lock:
            if key in self._d:
                self._d.move_to_end(key)
                self.hits += 1
                return self._d[key]
        img = character_image(self.ch, pose, self.height, self.ss, self.crop)
        with self._lock:
            self.misses += 1
            self._d[key] = img
            while len(self._d) > self.size:
                self._d.popitem(last=False)
        return img
