"""Écriture dans le data lake : en local (phases 0-1) ou dans Cloud Storage (ensuite).

Organisation des fichiers (le même chemin en local et sur GCS) :
  raw/<source>/<AAAA-MM-JJ>/<fichier>      données brutes telles que reçues
  clean/<table>/date=<AAAA-MM-JJ>/part.parquet   données parsées, une partition par jour

Réécrire le même jour remplace le fichier : relancer le pipeline ne crée pas de doublon.
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import Protocol

import pandas as pd

from agri_pipeline.config import settings


class Storage(Protocol):
    def write_bytes(self, path: str, data: bytes) -> str: ...


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root)

    def write_bytes(self, path: str, data: bytes) -> str:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return str(target)


class GCSStorage:
    def __init__(self, bucket: str):
        from google.cloud import storage  # installé avec l'extra [gcp]
        self.bucket = storage.Client().bucket(bucket)

    def write_bytes(self, path: str, data: bytes) -> str:
        self.bucket.blob(path).upload_from_string(data)
        return f"gs://{self.bucket.name}/{path}"


def get_storage() -> Storage:
    if settings.storage_backend == "gcs":
        return GCSStorage(settings.gcs_bucket)
    return LocalStorage(settings.local_data_dir)


def write_raw(storage: Storage, source: str, day: str, filename: str, data: bytes) -> str:
    return storage.write_bytes(f"raw/{source}/{day}/{filename}", data)


def write_parquet(storage: Storage, table: str, day: str, df: pd.DataFrame) -> str:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    return storage.write_bytes(f"clean/{table}/date={day}/part.parquet", buf.getvalue())
