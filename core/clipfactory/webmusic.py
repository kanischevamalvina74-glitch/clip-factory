"""Музыка «Из интернета»: поиск треков под свободными лицензиями Creative Commons.

Источники (проверено 2026-12-05):
- Openverse (api.openverse.org) — каталог CC-медиа WordPress Foundation; ключ не нужен
  (анонимные запросы ограничены по частоте). Отдаёт готовую строку атрибуции.
- Jamendo API v3 (api.jamendo.com) — нужен бесплатный client_id (поле в «Настройках»).

По умолчанию ищем только лицензии, разрешающие и коммерческое использование, и изменение
(CC0, PDM, BY, BY-SA): синхронизация с видео — это переработка, поэтому ND исключены.
Некоммерческие (NC) можно включить галочкой — только для личных роликов.
Атрибуция трека сохраняется в проекте и попадает в описание при экспорте.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import httpx

OPENVERSE = "https://api.openverse.org/v1/audio/"
JAMENDO = "https://api.jamendo.com/v3.0/tracks/"
UA = "ClipFactory/0.1 (personal video editor; +https://github.com/kanischevamalvina74-glitch/clip-factory)"

LICENSE_NAMES = {"cc0": "CC0", "pdm": "Public Domain", "by": "CC BY", "by-sa": "CC BY-SA", "by-nc": "CC BY-NC",
                 "by-nc-sa": "CC BY-NC-SA", "by-nd": "CC BY-ND", "by-nc-nd": "CC BY-NC-ND", "sampling+": "Sampling+"}
FREE = {"cc0", "pdm", "by", "by-sa"}
NONCOMMERCIAL = {"by-nc", "by-nc-sa"}


class WebMusicError(RuntimeError):
    pass


@dataclass
class WebTrack:
    id: str
    source: str            # openverse:<провайдер> | jamendo
    title: str
    creator: str
    license: str           # код: cc0, by, by-sa…
    license_version: str
    license_url: str
    page: str
    audio_url: str
    duration_s: float
    attribution: str
    genres: list[str]

    @property
    def personal_only(self) -> bool:
        return self.license in NONCOMMERCIAL

    def public(self) -> dict:
        return {"id": self.id, "source": self.source, "title": self.title, "creator": self.creator,
                "license": self.license, "license_name": license_name(self.license, self.license_version),
                "license_url": self.license_url, "page": self.page, "audio_url": self.audio_url,
                "duration_s": round(self.duration_s, 1), "attribution": self.attribution, "genres": self.genres,
                "personal_only": self.personal_only}


def license_name(code: str, version: str = "") -> str:
    base = LICENSE_NAMES.get(code, code.upper())
    return f"{base} {version}".strip() if version and code not in ("cc0", "pdm") else base


def make_attribution(title: str, creator: str, code: str, version: str, url: str, page: str) -> str:
    lic = license_name(code, version)
    who = f" — {creator}" if creator else ""
    tail = f" ({url})" if url else ""
    src = f". Источник: {page}" if page else ""
    return f"Музыка: «{title}»{who}, лицензия {lic}{tail}{src}"


# Openverse и Jamendo ищут по английским тегам: русский запрос даёт 0 результатов (проверено 2026-12-05),
# поэтому частые слова настроения/жанра переводим, остальное оставляем как есть.
RU_TERMS: dict[str, str] = {
    "весел": "happy", "радост": "happy", "позитив": "upbeat", "бодр": "upbeat", "энерг": "energetic",
    "грус": "sad", "печал": "sad", "меланхол": "melancholic", "спокой": "calm", "расслаб": "relaxing",
    "тих": "quiet", "нежн": "soft", "романт": "romantic", "любов": "love", "эпич": "epic", "драм": "dramatic",
    "напряж": "tense", "страш": "dark", "мрачн": "dark", "загадоч": "mysterious", "таинств": "mysterious",
    "мотив": "motivational", "вдохнов": "inspiring", "смешн": "funny", "забав": "funny", "детск": "kids",
    "мечтат": "dreamy", "летн": "summer", "зимн": "winter", "новогод": "christmas", "рождеств": "christmas",
    "танц": "dance", "электрон": "electronic", "рок": "rock", "поп": "pop", "джаз": "jazz", "хип": "hip hop",
    "рэп": "hip hop", "лоу": "lofi", "лофи": "lofi", "фортепиан": "piano", "пианин": "piano", "гитар": "guitar",
    "оркестр": "orchestral", "классич": "classical", "кинемат": "cinematic", "фон": "background",
    "корпорат": "corporate", "техн": "tech", "игров": "game", "космос": "space", "природ": "nature",
    "быстр": "fast", "медлен": "slow", "барабан": "drums", "бит": "beat", "амбиент": "ambient", "эмбиент": "ambient",
}


def translate_query(q: str) -> str:
    """Русские слова запроса → английские теги (по началу слова); латиница остаётся."""
    out: list[str] = []
    for w in re.split(r"\s+", q.strip()):
        lw = w.lower().replace("ё", "е")
        if not re.search(r"[а-я]", lw):
            if w:
                out.append(w)
            continue
        hit = next((en for ru, en in sorted(RU_TERMS.items(), key=lambda kv: -len(kv[0])) if lw.startswith(ru)), None)
        if hit and hit not in out:
            out.append(hit)
    return " ".join(out) or q.strip()


def _client(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=timeout, headers={"User-Agent": UA}, follow_redirects=True)


HttpFactory = Callable[[], httpx.Client]


class WebMusic:
    def __init__(self, data_dir: Path, http: Optional[HttpFactory] = None):
        self.dir = Path(data_dir) / "uploads"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.http = http or (lambda: _client(25))

    # ---------- Openverse ----------
    def search_openverse(self, q: str, page: int = 1, allow_nc: bool = False) -> list[WebTrack]:
        lic = "cc0,pdm,by,by-sa" + (",by-nc,by-nc-sa" if allow_nc else "")
        params: dict[str, str | int] = {"q": q, "page": page, "page_size": 20, "license": lic,
                                        "mature": "false"}
        try:
            with self.http() as c:
                r = c.get(OPENVERSE, params=params)
        except httpx.HTTPError as e:
            raise WebMusicError(f"Openverse недоступен: {type(e).__name__}") from None
        if r.status_code == 429:
            raise WebMusicError("Openverse: слишком много запросов, подождите минуту")
        if r.status_code >= 400:
            raise WebMusicError(f"Openverse ответил {r.status_code}")
        out = []
        for x in (r.json().get("results") or []):
            code = str(x.get("license") or "").lower()
            if code not in FREE and not (allow_nc and code in NONCOMMERCIAL):
                continue
            url = x.get("url") or ""
            if not url.startswith("https://"):
                continue
            title = str(x.get("title") or "Без названия")[:120]
            creator = str(x.get("creator") or "")[:80]
            page_url = str(x.get("foreign_landing_url") or "")
            ver = str(x.get("license_version") or "")
            lurl = str(x.get("license_url") or "")
            out.append(WebTrack(
                id="ov_" + re.sub(r"[^a-f0-9-]", "", str(x.get("id") or ""))[:40],
                source="openverse:" + str(x.get("source") or x.get("provider") or "")[:20],
                title=title, creator=creator, license=code, license_version=ver, license_url=lurl,
                page=page_url, audio_url=url, duration_s=float(x.get("duration") or 0) / 1000.0,
                attribution=make_attribution(title, creator, code, ver, lurl, page_url),
                genres=[str(g) for g in (x.get("genres") or [])][:4]))
        return out

    # ---------- Jamendo ----------
    def search_jamendo(self, q: str, client_id: str, page: int = 1, allow_nc: bool = False) -> list[WebTrack]:
        if not client_id:
            raise WebMusicError("Jamendo: укажите client_id в «Настройках» → «Музыка из интернета»")
        params: dict[str, str | int] = {
            "client_id": client_id, "format": "json", "limit": 20, "offset": (page - 1) * 20,
            "search": q, "include": "licenses musicinfo", "audioformat": "mp32", "order": "popularity_total"}
        try:
            with self.http() as c:
                r = c.get(JAMENDO, params=params)
        except httpx.HTTPError as e:
            raise WebMusicError(f"Jamendo недоступен: {type(e).__name__}") from None
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        head = data.get("headers") or {}
        if r.status_code >= 400 or head.get("status") == "failed":
            msg = str(head.get("error_message") or r.status_code)
            raise WebMusicError("Jamendo: неверный client_id" if "Client Id" in msg else f"Jamendo: {msg[:120]}")
        out = []
        for x in data.get("results") or []:
            lurl = str(x.get("license_ccurl") or "")
            m = re.search(r"/licenses/([a-z-]+)/(\d\.\d)", lurl) or re.search(r"/(zero)/(\d\.\d)", lurl)
            code = ("cc0" if m and m.group(1) == "zero" else m.group(1)) if m else ""
            ver = m.group(2) if m else ""
            if code not in FREE and not (allow_nc and code in NONCOMMERCIAL):
                continue
            url = str(x.get("audio") or "")
            if not url.startswith("https://"):
                continue
            title = str(x.get("name") or "Без названия")[:120]
            creator = str(x.get("artist_name") or "")[:80]
            page_url = str(x.get("shareurl") or "")
            tags = ((x.get("musicinfo") or {}).get("tags") or {}).get("genres") or []
            out.append(WebTrack(id="jm_" + re.sub(r"\D", "", str(x.get("id") or ""))[:20], source="jamendo",
                                title=title, creator=creator, license=code, license_version=ver, license_url=lurl,
                                page=page_url, audio_url=url, duration_s=float(x.get("duration") or 0),
                                attribution=make_attribution(title, creator, code, ver, lurl, page_url),
                                genres=[str(g) for g in tags][:4]))
        return out

    # ---------- загрузка в проект ----------
    def download(self, url: str, dst_stem: str, max_bytes: int = 60_000_000) -> Path:
        if not url.startswith("https://"):
            raise WebMusicError("Ссылка на трек должна быть https")
        tmp = self.dir / f"{dst_stem}.part"
        try:
            with self.http() as c, c.stream("GET", url) as r:
                if r.status_code >= 400:
                    raise WebMusicError(f"Трек не скачался: {r.status_code}")
                ctype = r.headers.get("content-type", "")
                ext = ".ogg" if "ogg" in ctype else ".wav" if "wav" in ctype else ".flac" if "flac" in ctype else ".mp3"
                n = 0
                with open(tmp, "wb") as f:
                    for chunk in r.iter_bytes():
                        n += len(chunk)
                        if n > max_bytes:
                            raise WebMusicError("Трек больше 60 МБ")
                        f.write(chunk)
        except httpx.HTTPError as e:
            tmp.unlink(missing_ok=True)
            raise WebMusicError(f"Трек не скачался: {type(e).__name__}") from None
        except WebMusicError:
            tmp.unlink(missing_ok=True)
            raise
        if n < 1000:
            tmp.unlink(missing_ok=True)
            raise WebMusicError("Источник вернул пустой файл")
        for old in self.dir.glob(f"{dst_stem}.*"):
            if old != tmp:
                old.unlink(missing_ok=True)
        dst = self.dir / f"{dst_stem}{ext}"
        tmp.replace(dst)
        return dst
