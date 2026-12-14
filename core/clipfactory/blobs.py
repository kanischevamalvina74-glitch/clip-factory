"""Хранилище готовых роликов в S3 (веб-версия): MP4 после рендера уходит в бакет, и его видят все серверы.

Включается переменной CLIPFACTORY_S3_BUCKET и пакетом boto3 (`pip install boto3`). Подходит любое
S3-совместимое хранилище (AWS, Yandex Object Storage, Selectel, MinIO, Cloudflare R2):
  CLIPFACTORY_S3_BUCKET    — бакет (обязательно)
  CLIPFACTORY_S3_ENDPOINT  — адрес не-AWS хранилища, например https://storage.yandexcloud.net
  CLIPFACTORY_S3_REGION    — регион (по умолчанию из окружения boto3)
  CLIPFACTORY_S3_PREFIX    — папка внутри бакета (по умолчанию clipfactory/)
  ключи — как обычно для boto3: AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY или профиль.

В базе ролик хранится ссылкой `s3://бакет/ключ` вместо пути к файлу. Скачивание отдаётся временной
ссылкой (presigned URL), а для архива серии и обложки файл подтягивается в локальный кэш.
Без CLIPFACTORY_S3_BUCKET всё как раньше: ролики лежат в папке данных.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Optional, TypeGuard

log = logging.getLogger(__name__)

SCHEME = "s3://"
URL_TTL_S = 3600  # сколько живёт ссылка на скачивание


def is_ref(path: Optional[str]) -> TypeGuard[str]:
    return bool(path) and str(path).startswith(SCHEME)


def split_ref(ref: str) -> tuple[str, str]:
    bucket, _, key = ref[len(SCHEME):].partition("/")
    return bucket, key


class Blobs:
    """S3-бакет для готовых роликов. enabled=False — хранилище не настроено, ролики остаются на диске."""

    def __init__(self, bucket: Optional[str] = None, prefix: str = "clipfactory/", client: Any = None,
                 endpoint: Optional[str] = None, region: Optional[str] = None):
        self.bucket = bucket or None
        self.prefix = (prefix.strip("/") + "/") if prefix.strip("/") else ""
        self._client = client
        self._endpoint = endpoint or None
        self._region = region or None

    @classmethod
    def from_env(cls) -> "Blobs":
        return cls(bucket=os.environ.get("CLIPFACTORY_S3_BUCKET"),
                   prefix=os.environ.get("CLIPFACTORY_S3_PREFIX", "clipfactory/"),
                   endpoint=os.environ.get("CLIPFACTORY_S3_ENDPOINT"),
                   region=os.environ.get("CLIPFACTORY_S3_REGION"))

    @property
    def enabled(self) -> bool:
        return bool(self.bucket)

    @property
    def client(self) -> Any:
        if self._client is None:
            try:
                import boto3
            except ImportError as e:  # pragma: no cover - зависит от окружения
                raise RuntimeError("Для хранения роликов в S3 установите boto3: pip install boto3") from e
            self._client = boto3.client("s3", endpoint_url=self._endpoint, region_name=self._region)
        return self._client

    def put(self, local: Path, name: str) -> str:
        """Загружает файл и возвращает ссылку s3://бакет/ключ для базы."""
        key = self.prefix + name
        self.client.upload_file(str(local), self.bucket, key, ExtraArgs={"ContentType": "video/mp4"})
        return f"{SCHEME}{self.bucket}/{key}"

    def fetch(self, ref: str, dest: Path) -> Path:
        """Копия объекта в локальном файле (кэш): архив серии и обложка работают с файлом на диске."""
        bucket, key = split_ref(ref)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.is_file():
            tmp = dest.with_suffix(dest.suffix + ".part")
            self.client.download_file(bucket, key, str(tmp))
            tmp.replace(dest)
        return dest

    def url(self, ref: str, filename: str) -> str:
        bucket, key = split_ref(ref)
        return self.client.generate_presigned_url(
            "get_object", ExpiresIn=URL_TTL_S,
            Params={"Bucket": bucket, "Key": key,
                    "ResponseContentDisposition": f'attachment; filename="{filename}"'})

    def delete(self, ref: str) -> None:
        bucket, key = split_ref(ref)
        try:
            self.client.delete_object(Bucket=bucket, Key=key)
        except Exception as e:  # noqa: BLE001 — удаление ролика важнее уборки в бакете
            log.warning("s3 delete %s: %s", ref, e)
