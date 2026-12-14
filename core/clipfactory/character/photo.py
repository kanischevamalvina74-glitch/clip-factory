"""«Создать по фото»: локальный разбор лица → подбор частей и цветов персонажа.

Всё считается на этом компьютере (OpenCV, CPU). Фото не сохраняется и никуда не отправляется:
функция получает байты, работает в памяти и возвращает только найденные признаки.

Детектор — каскады Хаара, которые входят в пакет opencv-python-headless (без скачивания моделей).
Признаки определяются эвристиками и приблизительны: форма лица, тон кожи, цвет волос,
примерная длина волос, очки. Пол, возраст и прочее не определяются.
"""
from __future__ import annotations

from typing import Optional, cast

import numpy as np

from .geom import hexc, mix
from .model import SKIN_TONES, Accessory, Character, Layer, StyleId

FACE_SHAPES = {"oval": "овальное", "round": "круглое", "square": "квадратное", "heart": "сердечком",
               "long": "вытянутое"}
HAIR_LEN = {"none": "нет / очень короткие", "short": "короткие", "medium": "до подбородка", "long": "длинные"}


class PhotoError(ValueError):
    pass


def _cv2():
    try:
        import cv2  # noqa: F401
        return cv2
    except ImportError as e:  # pragma: no cover - зависит от окружения
        raise PhotoError("Не установлен OpenCV: pip install opencv-python-headless") from e


def _lab(cv2, bgr: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)


def _median_color(pixels_bgr: np.ndarray) -> Optional[np.ndarray]:
    if pixels_bgr.size == 0:
        return None
    return np.median(pixels_bgr.reshape(-1, 3), axis=0)


def _to_hex(bgr: np.ndarray) -> str:
    return hexc([bgr[2], bgr[1], bgr[0]])


def _region(img: np.ndarray, x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    h, w = img.shape[:2]
    a, b = int(max(0, min(w, x0))), int(max(0, min(w, x1)))
    c, d = int(max(0, min(h, y0))), int(max(0, min(h, y1)))
    return img[c:d, a:b]


def detect_face(cv2, gray: np.ndarray) -> Optional[tuple[int, int, int, int]]:
    h, w = gray.shape[:2]
    m = max(24, min(h, w) // 10)
    for name, neigh in (("haarcascade_frontalface_default.xml", 5), ("haarcascade_frontalface_alt2.xml", 3)):
        casc = cv2.CascadeClassifier(cv2.data.haarcascades + name)
        faces = casc.detectMultiScale(gray, scaleFactor=1.08, minNeighbors=neigh, minSize=(m, m))
        if len(faces):
            fx, fy, fw, fh = (int(v) for v in max(faces, key=lambda f: f[2] * f[3]))
            return fx, fy, fw, fh
    return None


def _skin_mask(lab: np.ndarray, skin_lab: np.ndarray) -> np.ndarray:
    dab = np.sqrt(((lab[..., 1:] - skin_lab[1:]) ** 2).sum(axis=-1))
    dl = np.abs(lab[..., 0] - skin_lab[0])
    return (dab < 14) & (dl < 60)


def _row_width(mask_row: np.ndarray, center: int) -> int:
    """Ширина лица в строке по маске кожи; если одна щека в тени — по удвоенной освещённой половине."""
    n = len(mask_row)
    if not n:
        return 0
    center = max(0, min(n - 1, center))

    def run(step: int) -> int:
        i, gap, last = center, 0, center
        while 0 <= i < n and gap < 12:
            if mask_row[i]:
                gap, last = 0, i
            else:
                gap += 1
            i += step
        return abs(last - center)

    if not mask_row[max(0, center - 3): center + 4].any():
        return 0
    a, b = run(-1), run(1)
    return int(a + b) if min(a, b) > 0.6 * max(a, b) else int(2 * max(a, b) * 0.92)


def analyze(data: bytes) -> dict:
    """Признаки лица на фото. Если лицо не найдено — detected=False и понятное сообщение."""
    cv2 = _cv2()
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR) if arr.size else None
    if img is None:
        raise PhotoError("Не удалось открыть изображение: нужен JPG, PNG или WEBP")
    h0, w0 = img.shape[:2]
    k = 900 / max(h0, w0)
    if k < 1:
        img = cv2.resize(img, (int(w0 * k), int(h0 * k)), interpolation=cv2.INTER_AREA)
    H, W = img.shape[:2]
    gray = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    face = detect_face(cv2, gray)
    if face is None:
        return {"detected": False,
                "message": "Лицо не найдено. Попробуйте фото анфас при хорошем свете, без сильного наклона головы, "
                           "или соберите персонажа вручную."}
    x, y, fw, fh = face
    lab = _lab(cv2, img)

    # --- тон кожи: щёки и переносица, без бликов и теней ---
    samples = [_region(img, x + 0.2 * fw, y + 0.5 * fh, x + 0.36 * fw, y + 0.68 * fh),
               _region(img, x + 0.64 * fw, y + 0.5 * fh, x + 0.8 * fw, y + 0.68 * fh),
               _region(img, x + 0.42 * fw, y + 0.36 * fh, x + 0.58 * fw, y + 0.48 * fh)]
    px = np.concatenate([s.reshape(-1, 3) for s in samples if s.size])
    lum = px.mean(axis=1)
    px = px[(lum > np.percentile(lum, 15)) & (lum < np.percentile(lum, 92))]
    skin_bgr = _median_color(px)
    assert skin_bgr is not None  # без пикселей кожи дальше всё равно не посчитать (раньше падало на .reshape)
    skin_lab = _lab(cv2, skin_bgr.reshape(1, 1, 3).astype(np.uint8))[0, 0]

    # --- форма лица по маске кожи ---
    roi_y0, roi_y1 = int(max(0, y - 0.3 * fh)), int(min(H, y + 1.3 * fh))
    mask = _skin_mask(lab, skin_lab)
    mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)).astype(bool)
    cx = x + fw // 2
    lo, hi = max(0, int(x - 0.15 * fw)), min(W, int(x + 1.15 * fw))  # фон рядом с лицом бывает «цвета кожи»
    raw = {yy: _row_width(mask[yy, lo:hi], cx - lo) for yy in range(roi_y0, roi_y1)}
    widths = {yy: float(np.median([raw.get(yy + d, 0) for d in range(-3, 4)])) for yy in raw}
    top = next((yy for yy in range(int(y + 0.3 * fh), roi_y0, -1) if widths.get(yy, 0) < 0.35 * fw),
               int(y + 0.05 * fh))
    chin = next((yy for yy in range(int(y + 0.8 * fh), roi_y1) if widths.get(yy, 0) < 0.3 * fw),
                int(y + 1.05 * fh))
    face_h = max(1, chin - top)

    def w_at(frac: float) -> float:
        rows = [widths.get(int(top + face_h * f), 0) for f in (frac - 0.03, frac, frac + 0.03)]
        return float(np.median(rows))

    cheek = max(w_at(0.5), w_at(0.58), 1.0)
    jaw = w_at(0.84)
    forehead = w_at(0.2)
    ratio = face_h / cheek
    jr, fr = jaw / cheek, forehead / max(jaw, 1.0)
    # от линии волос до подбородка; пороги подобраны вручную, результат приблизительный
    if ratio > 1.45:
        shape = "long"
    elif jr > 0.9 and ratio < 1.25:
        shape = "square" if ratio > 1.1 else "round"
    elif jr < 0.68 and fr > 1.35:
        shape = "heart"
    elif ratio < 1.05:
        shape = "round"
    else:
        shape = "oval"

    # --- волосы: над лбом и у висков, без кожи и фона ---
    bg = np.concatenate([_region(lab, 0, 0, W * 0.08, H * 0.08).reshape(-1, 3),
                         _region(lab, W * 0.92, 0, W, H * 0.08).reshape(-1, 3)])
    bg_lab = np.median(bg, axis=0) if bg.size else np.array([255, 128, 128], np.float32)
    hair_rois = [(x + 0.18 * fw, top - 0.22 * fh, x + 0.82 * fw, top - 0.02 * fh),
                 (x - 0.08 * fw, y + 0.0 * fh, x + 0.1 * fw, y + 0.35 * fh),
                 (x + 0.9 * fw, y + 0.0 * fh, x + 1.08 * fw, y + 0.35 * fh)]
    hp_bgr, hp_lab = [], []
    total = 0
    for r in hair_rois:
        b, l_ = _region(img, *r).reshape(-1, 3), _region(lab, *r).reshape(-1, 3)
        total += len(b)
        if not len(b):
            continue
        not_skin = ~_skin_mask(l_.reshape(-1, 1, 3), skin_lab).reshape(-1)
        not_bg = np.sqrt(((l_ - bg_lab) ** 2).sum(axis=1)) > 14
        keep = not_skin & not_bg
        hp_bgr.append(b[keep])
        hp_lab.append(l_[keep])
    hb = np.concatenate(hp_bgr) if hp_bgr else np.zeros((0, 3))
    hl = np.concatenate(hp_lab) if hp_lab else np.zeros((0, 3))
    hair_frac = len(hb) / max(1, total)
    if hair_frac < 0.18 or len(hb) < 30:
        hair_len, hair_hex = "none", None
    else:
        hair_bgr = _median_color(hb)
        assert hair_bgr is not None  # hb не пуст: выше проверено len(hb) >= 30
        hair_l = np.median(hl, axis=0)
        hair_hex = _to_hex(hair_bgr)

        def frac_near(rect) -> float:
            reg = _region(lab, *rect).reshape(-1, 3)
            if not len(reg):
                return 0.0
            return float((np.sqrt(((reg - hair_l) ** 2).sum(axis=1)) < 20).mean())

        side_w = 0.34 * fw
        jaw_lvl = max(frac_near((x - side_w, y + 0.55 * fh, x - 0.02 * fw, y + 0.95 * fh)),
                      frac_near((x + fw + 0.02 * fw, y + 0.55 * fh, x + fw + side_w, y + 0.95 * fh)))
        below = max(frac_near((x - side_w, y + 1.1 * fh, x + 0.05 * fw, y + 1.7 * fh)),
                    frac_near((x + 0.95 * fw, y + 1.1 * fh, x + fw + side_w, y + 1.7 * fh)))
        hair_len = "long" if below > 0.35 else "medium" if jaw_lvl > 0.3 else "short"

    # --- очки: плотность контуров на переносице и над/под глазами ---
    edges = cv2.Canny(cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (3, 3), 0), 50, 140)
    bridge = _region(edges, x + 0.43 * fw, y + 0.3 * fh, x + 0.57 * fw, y + 0.44 * fh)
    rims = _region(edges, x + 0.12 * fw, y + 0.46 * fh, x + 0.88 * fw, y + 0.52 * fh)
    bridge_d = float((bridge > 0).mean()) if bridge.size else 0.0
    rims_d = float((rims > 0).mean()) if rims.size else 0.0
    eyes_glasses = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_eye_tree_eyeglasses.xml")
    eyes_plain = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_eye.xml")
    up = gray[y: y + fh // 2 + fh // 8, x: x + fw]
    n_g = len(eyes_glasses.detectMultiScale(up, 1.1, 6)) if up.size else 0
    n_p = len(eyes_plain.detectMultiScale(up, 1.1, 6)) if up.size else 0
    glasses = (bridge_d > 0.13 and rims_d > 0.15) or bridge_d > 0.17 or (n_g >= 2 and n_p == 0 and bridge_d > 0.1)

    skin_hex = _to_hex(skin_bgr)
    return {
        "detected": True,
        "face_box": [round(x / W, 4), round(y / H, 4), round(fw / W, 4), round(fh / H, 4)],
        "features": {
            "face_shape": shape, "face_shape_label": FACE_SHAPES[shape],
            "skin": skin_hex, "hair_color": hair_hex, "hair_length": hair_len,
            "hair_length_label": HAIR_LEN[hair_len], "glasses": bool(glasses),
        },
        "metrics": {"ratio": round(ratio, 3), "jaw": round(jr, 3), "forehead": round(fr, 3),
                    "hair_frac": round(hair_frac, 3), "bridge": round(bridge_d, 3), "rims": round(rims_d, 3)},
        "message": "Готово. Признаки определены приблизительно — поправьте детали в инспекторе.",
    }


def nearest_skin(hex_color: str) -> str:
    from .geom import rgb
    r = rgb(hex_color)
    return min(SKIN_TONES, key=lambda t: sum((a - b) ** 2 for a, b in zip(rgb(t), r)))


def character_from_features(features: dict, style: str = "flat", base: Optional[Character] = None,
                            name: Optional[str] = None) -> Character:
    """Подбирает части и цвета под найденные признаки; остальное берёт из base."""
    ch = (base.model_copy(deep=True) if base else Character())
    # cast оправдан: принадлежность StyleId проверена тут же
    ch.style = cast(StyleId, style) if style in ("anime", "flat", "sketch", "comic") else "flat"
    if name:
        ch.name = name
    skin = features.get("skin")
    if skin:
        # фото даёт тон с оттенком освещения: смешиваем с ближайшим тоном палитры
        ch.head = Layer(**{**ch.head.model_dump(), "color": mix(skin, nearest_skin(skin), 0.45)})
    shape = features.get("face_shape")
    if shape in FACE_SHAPES:
        ch.head.variant = shape
    hl = features.get("hair_length")
    hair_map = {"none": "buzz", "short": "short", "medium": "bob", "long": "long"}
    if hl in hair_map:
        ch.hair.variant = hair_map[hl]
    if features.get("hair_color"):
        ch.hair.color = mix(features["hair_color"], "#1a1416", 0.12)
    elif hl == "none":
        ch.hair.color = mix(ch.head.color, "#3a2a22", 0.6)
    accs = [a for a in ch.accessories if not a.id.startswith("glasses")]
    if features.get("glasses"):
        accs.insert(0, Accessory(id="glasses_round", color="#2a2b2f"))
    ch.accessories = accs
    return ch
