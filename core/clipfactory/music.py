"""Встроенная бесплатная библиотека музыки (только CC0), загрузка по требованию.

Все треки — с OpenGameArt.org, лицензия CC0 проверена на странице каждого трека
(2026-12-04). Файлы не хранятся в git: при первом выборе они скачиваются в папку
данных (music/), размер и sha256 сверяются с каталогом. Подробности — MUSIC_LICENSES.md.
Настроение (mood) — ориентировочная пометка по названию и жанру трека, не проверялась на слух.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .assets import AssetFile, Downloader


@dataclass(frozen=True)
class TrackInfo:
    id: str
    title: str
    author: str
    mood: str
    duration_s: float
    url: str
    filename: str
    size: int
    sha256: str
    page: str
    license: str = "CC0 1.0"

    def files(self) -> list[AssetFile]:
        return [AssetFile(self.url, self.filename, self.size, sha256=self.sha256)]


OGA = "https://opengameart.org/sites/default/files/"
CATALOG: list[TrackInfo] = [
    TrackInfo("fight-looped", "Fast Fight / Battle Music (looped)", "XCVG", "энергичная", 24.8,
              OGA + "fight_looped.wav", "fight-looped.wav", 4368690,
              "4e9614d4bc07e91e4d279199fbef4ab1b02ec190e4c47f5d1741e44b25e87ba9",
              "https://opengameart.org/content/fast-fight-battle-music-looped"),
    TrackInfo("snowfall", "Snowfall (Looped ver.)", "Kistol", "спокойная", 49.5,
              OGA + "Snowfall%20%28Looped%20ver.%29_0.ogg", "snowfall.ogg", 877451,
              "803113b1ee1c9b9ee638b1b1ffd9553fa973759595c12c452bd9090bb58e4651",
              "https://opengameart.org/content/snowfall"),
    TrackInfo("insistent", "Insistent (background loop)", "yd", "техно", 128.7,
              OGA + "Insistent.ogg", "insistent.ogg", 1767874,
              "c5e0eccb09379301c56e95c6b6586e842be0ef363938b8d1062518280da99cfb",
              "https://opengameart.org/content/insistent-background-loop"),
    TrackInfo("field-of-dreams", "The Field of Dreams", "pauliuw", "вдохновляющая", 84.6,
              OGA + "the_field_of_dreams.mp3", "field-of-dreams.mp3", 3385581,
              "103a7032a49be7e8399c5cb771f7759eac9ac1a0d2bf227f41fff42ad8d78194",
              "https://opengameart.org/content/the-field-of-dreams"),
    TrackInfo("bossa-nova", "8bit Bossa", "Joth", "весёлая", 59.6,
              OGA + "8bit%20Bossa.mp3", "bossa-nova.mp3", 1196325,
              "0ee835fd279ac5fa15f9346744cbafc2ba800c1c0671b78ca9abe2b4353402f7",
              "https://opengameart.org/content/bossa-nova"),
]


class MusicLibrary:
    def __init__(self, data_dir: Path, catalog: Optional[list[TrackInfo]] = None,
                 downloader: Optional[Downloader] = None):
        self.dir = Path(data_dir) / "music"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.catalog = list(catalog if catalog is not None else CATALOG)
        self.dl = downloader or Downloader(timeout=60)

    def get(self, track_id: str) -> Optional[TrackInfo]:
        return next((t for t in self.catalog if t.id == track_id), None)

    def path(self, track_id: str) -> Optional[Path]:
        t = self.get(track_id)
        if not t:
            return None
        p = self.dir / t.filename
        return p if p.is_file() else None

    def list(self) -> list[dict]:
        return [{"id": t.id, "title": t.title, "author": t.author, "mood": t.mood, "duration_s": t.duration_s,
                 "size_bytes": t.size, "license": t.license, "source_page": t.page,
                 "installed": self.path(t.id) is not None, "download": self.dl.state(t.id).public()}
                for t in self.catalog]

    def _must(self, track_id: str) -> TrackInfo:
        t = self.get(track_id)
        if not t:
            raise KeyError(track_id)
        return t

    def start_download(self, track_id: str) -> dict:
        t = self._must(track_id)
        return self.dl.start(t.id, t.files(), self.dir).public()

    def ensure(self, track_id: str) -> Path:
        """Путь к файлу трека; скачивает синхронно, если его ещё нет."""
        t = self._must(track_id)
        p = self.path(track_id)
        if p:
            return p
        st = self.dl.run(t.id, t.files(), self.dir)
        if st.status != "done":
            raise RuntimeError(f"Не удалось скачать трек «{t.title}»: {st.error}")
        return self.dir / t.filename

    def delete(self, track_id: str) -> None:
        t = self._must(track_id)
        (self.dir / t.filename).unlink(missing_ok=True)
