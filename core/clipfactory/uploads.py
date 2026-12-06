"""Общие приёмы работы с загруженными файлами: потоковая запись и чтение с лимитом.

Вынесено из main.py: те же функции нужны library_api (образец голоса для «Моего
голоса»). Держать их в main.py нельзя — library_api импортируется из main.py,
и обратный импорт дал бы цикл; поэтому общий код живёт отдельным модулем.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException, UploadFile

UPLOAD_CHUNK = 1024 * 1024


async def save_upload(file: UploadFile, dst: Path, limit: int, label: str = "Файл") -> Path:
    """Сохраняет загрузку потоком по 1 МБ, не держа файл целиком в памяти.
    Больше limit байт — 413 и недописанный файл удаляется (раньше файл молча обрезался и портился)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with open(dst, "wb") as f:
            while chunk := await file.read(UPLOAD_CHUNK):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"{label} больше {limit // 1_000_000} МБ")
                f.write(chunk)
    except BaseException:
        dst.unlink(missing_ok=True)
        raise
    return dst


async def read_upload(file: UploadFile, limit: int, label: str = "Файл") -> bytes:
    """Читает небольшую загрузку в память с тем же ограничением, что и save_upload."""
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"{label} больше {limit // 1_000_000} МБ")
    return data
