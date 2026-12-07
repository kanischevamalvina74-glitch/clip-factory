"""Стоковые видеовставки (B-roll) под тему сцены: поиск в Pexels и Pixabay, скачивание и кадры для рендера.

Оба стока бесплатны и разрешают коммерческое использование без указания автора (лицензии Pexels и Pixabay),
но нужен бесплатный ключ API — он хранится в keystore («pexels», «pixabay») и уходит только своему сервису.

Ролики скачиваются один раз в data/broll/ и переиспользуются между проектами. Для рендера сцена с вставкой
заранее раскладывается ffmpeg-ом на JPEG-кадры нужного размера (произвольный доступ по номеру кадра — рендер
многопоточный); для кадров плеера до рендера берётся один кадр по запросу, с небольшим кэшем.
"""
from __future__ import annotations

import hashlib
import io
import re
import subprocess
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Callable, Literal, Optional
from urllib.parse import urlparse

import httpx
from PIL import Image
from pydantic import BaseModel, Field, field_validator

Provider = Literal["pexels", "pixabay"]
PROVIDERS: tuple[Provider, ...] = ("pexels", "pixabay")
PROVIDER_NAMES = {"pexels": "Pexels", "pixabay": "Pixabay"}
KEY_PAGES = {"pexels": "https://www.pexels.com/api/", "pixabay": "https://pixabay.com/api/docs/"}
THUMB_HOSTS = ("images.pexels.com", "cdn.pixabay.com", "i.vimeocdn.com")
VIDEO_HOSTS = ("videos.pexels.com", "player.vimeo.com", "cdn.pixabay.com", "vod-progressive.akamaized.net")
MAX_BYTES = 150_000_000
FILE_RE = re.compile(r"^(pexels|pixabay)-\d{1,12}\.mp4$")


class BrollError(RuntimeError):
    pass


class StockItem(BaseModel):
    provider: Provider
    id: int
    page_url: str = ""
    thumb: str = ""
    duration: float = 0.0
    width: int = 0
    height: int = 0
    author: str = ""
    download_url: str


class BrollClip(BaseModel):
    """Вставка сцены: файл из data/broll, откуда взят и как показывать."""
    scene: int = Field(..., ge=0, le=99)
    file: str
    provider: Provider
    duration: float = Field(..., gt=0, le=3600)
    start_s: float = Field(0.0, ge=0, le=3600)   # с какой секунды ролика брать
    dim: float = Field(0.45, ge=0, le=0.85)      # затемнение, чтобы титры читались
    author: str = Field("", max_length=120)
    page_url: str = Field("", max_length=500)

    @field_validator("file")
    @classmethod
    def _file(cls, v: str) -> str:
        if not FILE_RE.match(v):
            raise ValueError("Файл вставки — только из папки стоков")
        return v


def pick_file(files: list[dict], min_side: int = 1280) -> Optional[dict]:
    """Самый лёгкий mp4, у которого длинная сторона не меньше min_side; иначе самый большой."""
    mp4 = [f for f in files if f.get("link") and "mp4" in (f.get("file_type") or "video/mp4")
           and f.get("width") and f.get("height")]
    if not mp4:
        return None
    big = [f for f in mp4 if max(f["width"], f["height"]) >= min_side]
    if big:
        return min(big, key=lambda f: f["width"] * f["height"])
    return max(mp4, key=lambda f: f["width"] * f["height"])


def parse_pexels(data: dict) -> list[StockItem]:
    out = []
    for v in data.get("videos") or []:
        f = pick_file(v.get("video_files") or [])
        if not f:
            continue
        out.append(StockItem(provider="pexels", id=int(v["id"]), page_url=v.get("url") or "",
                             thumb=v.get("image") or "", duration=float(v.get("duration") or 0),
                             width=int(f["width"]), height=int(f["height"]),
                             author=((v.get("user") or {}).get("name") or "")[:120], download_url=f["link"]))
    return out


def parse_pixabay(data: dict) -> list[StockItem]:
    out = []
    for h in data.get("hits") or []:
        vids = h.get("videos") or {}
        files = [{"link": x.get("url"), "width": x.get("width"), "height": x.get("height"), "file_type": "video/mp4",
                  "thumb": x.get("thumbnail")} for x in vids.values() if isinstance(x, dict)]
        f = pick_file(files)
        if not f:
            continue
        thumb = next((x.get("thumbnail") for x in (vids.get("medium"), vids.get("small"), vids.get("tiny"))
                      if isinstance(x, dict) and x.get("thumbnail")), "") or ""
        out.append(StockItem(provider="pixabay", id=int(h["id"]), page_url=h.get("pageURL") or "", thumb=thumb,
                             duration=float(h.get("duration") or 0), width=int(f["width"]), height=int(f["height"]),
                             author=(h.get("user") or "")[:120], download_url=f["link"]))
    return out


def scene_query(text: str, subtext: Optional[str] = None) -> str:
    """Запрос к стоку из текста сцены: без цифр, эмодзи и служебных слов, до 6 слов."""
    stop = {"и", "в", "на", "с", "по", "к", "из", "за", "о", "об", "от", "до", "не", "а", "но", "что", "как", "это",
            "ты", "вы", "мы", "я", "он", "она", "они", "твой", "ваш", "свой", "у", "для", "или", "ли", "же", "бы",
            "так", "все", "всё", "его", "её", "их", "почему", "зачем", "когда", "где", "кто", "есть", "быть"}
    words = re.findall(r"[A-Za-zА-Яа-яЁё-]{3,}", f"{text} {subtext or ''}")
    out: list[str] = []
    for w in words:
        lw = w.lower().strip("-")
        if lw and lw not in stop and lw not in out:
            out.append(lw)
    return " ".join(out[:6])


Http = Callable[[], httpx.Client]


class StockVideo:
    def __init__(self, data_dir: Path, keys, http: Optional[Http] = None,
                 ffmpeg: Optional[Callable[[], str]] = None):
        """keys — хранилище ключей с get/set (keystore.SecretStore)."""
        self.dir = Path(data_dir) / "broll"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.keys = keys
        self.http = http or (lambda: httpx.Client(timeout=30, follow_redirects=True,
                                                  headers={"User-Agent": "ClipFactory/1.0"}))
        if ffmpeg is None:
            from .render import ffmpeg_exe
            ffmpeg = ffmpeg_exe
        self.ffmpeg = ffmpeg
        self._lock = threading.Lock()
        self._frames: OrderedDict[tuple, bytes] = OrderedDict()

    # ---------- поиск ----------
    def search(self, q: str, provider: Provider = "pexels", page: int = 1, per_page: int = 12) -> list[StockItem]:
        key = self.keys.get(provider)
        if not key:
            raise BrollError(f"Добавьте бесплатный ключ {PROVIDER_NAMES[provider]} — без него сток не отвечает")
        q = " ".join((q or "").split())[:100]
        if not q:
            raise BrollError("Пустой запрос")
        try:
            with self.http() as c:
                if provider == "pexels":
                    r = c.get("https://api.pexels.com/videos/search", headers={"Authorization": key},
                              params={"query": q, "orientation": "portrait", "size": "medium", "per_page": per_page,
                                      "page": page, "locale": "ru-RU"})
                else:
                    r = c.get("https://pixabay.com/api/videos/",
                              params={"key": key, "q": q, "lang": "ru", "per_page": max(3, per_page), "page": page,
                                      "safesearch": "true"})
        except httpx.HTTPError as e:
            raise BrollError(f"{PROVIDER_NAMES[provider]} не ответил: {type(e).__name__}") from None
        if r.status_code in (401, 403):
            raise BrollError(f"{PROVIDER_NAMES[provider]} не принял ключ — проверьте его")
        if r.status_code == 429:
            raise BrollError(f"Лимит запросов {PROVIDER_NAMES[provider]} исчерпан, попробуйте через час")
        if r.status_code >= 400:
            raise BrollError(f"{PROVIDER_NAMES[provider]}: ошибка {r.status_code}")
        try:
            data = r.json()
        except ValueError:
            raise BrollError(f"{PROVIDER_NAMES[provider]} вернул не JSON") from None
        return parse_pexels(data) if provider == "pexels" else parse_pixabay(data)

    def status(self) -> dict:
        return {"providers": [{"id": p, "name": PROVIDER_NAMES[p], "key_set": bool(self.keys.get(p)),
                               "key_page": KEY_PAGES[p]} for p in PROVIDERS]}

    # ---------- файлы ----------
    def path(self, file: str) -> Path:
        if not FILE_RE.match(file):
            raise BrollError("Неверное имя файла вставки")
        return self.dir / file

    def download(self, item: StockItem) -> str:
        """Скачивает ролик (если ещё нет) и возвращает имя файла в data/broll."""
        host = urlparse(item.download_url).hostname or ""
        if not item.download_url.startswith("https://") or not any(host == h or host.endswith("." + h)
                                                                    for h in VIDEO_HOSTS):
            raise BrollError("Ссылка на ролик не со стока")
        name = f"{item.provider}-{item.id}.mp4"
        dst = self.dir / name
        if dst.is_file() and dst.stat().st_size > 10_000:
            return name
        tmp = dst.with_suffix(".part")
        n = 0
        try:
            with self.http() as c, c.stream("GET", item.download_url) as r:
                if r.status_code >= 400:
                    raise BrollError(f"Ролик не скачался: {r.status_code}")
                with open(tmp, "wb") as f:
                    for chunk in r.iter_bytes():
                        n += len(chunk)
                        if n > MAX_BYTES:
                            raise BrollError("Ролик больше 150 МБ — выберите другой")
                        f.write(chunk)
        except httpx.HTTPError as e:
            tmp.unlink(missing_ok=True)
            raise BrollError(f"Ролик не скачался: {type(e).__name__}") from None
        except BrollError:
            tmp.unlink(missing_ok=True)
            raise
        if n < 10_000:
            tmp.unlink(missing_ok=True)
            raise BrollError("Сток вернул пустой файл")
        tmp.replace(dst)
        return name

    def thumb(self, url: str) -> bytes:
        """Превью из стока через ядро: окно приложения не ходит в интернет напрямую (CSP)."""
        host = urlparse(url).hostname or ""
        if not url.startswith("https://") or host not in THUMB_HOSTS:
            raise BrollError("Превью не со стока")
        cache = self.dir / "thumbs"
        cache.mkdir(exist_ok=True)
        f = cache / (hashlib.sha1(url.encode()).hexdigest() + ".jpg")
        if f.is_file():
            return f.read_bytes()
        try:
            with self.http() as c:
                r = c.get(url)
        except httpx.HTTPError as e:
            raise BrollError(f"Превью не загрузилось: {type(e).__name__}") from None
        if r.status_code >= 400 or len(r.content) > 3_000_000:
            raise BrollError("Превью не загрузилось")
        try:
            im = Image.open(io.BytesIO(r.content)).convert("RGB")
        except Exception:  # noqa: BLE001
            raise BrollError("Превью — не картинка") from None
        im.thumbnail((360, 360))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82)
        f.write_bytes(buf.getvalue())
        return buf.getvalue()

    # ---------- кадры ----------
    @staticmethod
    def _vf(w: int, h: int) -> str:
        return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"

    def frame(self, clip: BrollClip, t: float, w: int, h: int) -> Image.Image:
        """Один кадр вставки в момент t сцены (с зацикливанием) — для плеера до рендера."""
        at = clip.start_s + t
        if clip.duration > 0.2:
            at = at % clip.duration
        key = (clip.file, round(at, 1), w, h)
        with self._lock:
            data = self._frames.get(key)
            if data is not None:
                self._frames.move_to_end(key)
        if data is None:
            cmd = [self.ffmpeg(), "-v", "error", "-ss", f"{at:.2f}", "-i", str(self.path(clip.file)),
                   "-frames:v", "1", "-vf", self._vf(w, h), "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "3", "-"]
            try:
                p = subprocess.run(cmd, capture_output=True, timeout=30)
            except (OSError, subprocess.TimeoutExpired) as e:
                raise BrollError(f"Кадр вставки не получен: {type(e).__name__}") from None
            if p.returncode != 0 or not p.stdout:
                raise BrollError("Кадр вставки не получен: " + p.stderr.decode(errors="replace")[-200:])
            data = p.stdout
            with self._lock:
                self._frames[key] = data
                while len(self._frames) > 48:
                    self._frames.popitem(last=False)
        return Image.open(io.BytesIO(data)).convert("RGB")

    def prepare(self, clip: BrollClip, dur: float, w: int, h: int, fps: int, dst: Path) -> int:
        """Раскладывает dur секунд вставки (с зацикливанием) на JPEG-кадры dst/00001.jpg… Возвращает их число."""
        dst.mkdir(parents=True, exist_ok=True)
        start = clip.start_s % clip.duration if clip.duration > 0.2 else clip.start_s
        cmd = [self.ffmpeg(), "-v", "error", "-y", "-stream_loop", "-1", "-ss", f"{start:.2f}",
               "-i", str(self.path(clip.file)), "-t", f"{dur + 0.5:.2f}", "-an",
               "-vf", f"{self._vf(w, h)},fps={fps}", "-q:v", "3", str(dst / "%05d.jpg")]
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise BrollError(f"Вставка не подготовлена: {type(e).__name__}") from None
        if p.returncode != 0:
            raise BrollError("Вставка не подготовлена: " + p.stderr.decode(errors="replace")[-200:])
        return len(list(dst.glob("*.jpg")))


def darken(img: Image.Image, dim: float) -> Image.Image:
    """Затемняет кадр вставки и чуть сильнее — низ, где субтитры."""
    w, h = img.size
    out = img.convert("RGBA")
    ov = Image.new("RGBA", (w, h), (0, 0, 0, int(255 * dim)))
    out.alpha_composite(ov)
    grad = Image.new("L", (1, 256))
    for y in range(256):
        grad.putpixel((0, y), int(max(0, (y - 128) / 128) * 255 * min(0.5, dim + 0.1)))
    g = grad.resize((w, h))
    shade = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    shade.putalpha(g)
    out.alpha_composite(shade)
    return out
