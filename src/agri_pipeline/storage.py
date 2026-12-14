"""Écriture dans le data lake : en local (phases 0-1) ou dans Cloud Storage (ensuite).

Organisation des fichiers (le même chemin en local et sur GCS) :
  raw/<source>/<AAAA-MM-JJ>/<fichier>             données brutes telles que reçues
  clean/<table>/date=<AAAA-MM-JJ>/part.parquet    données parsées, une partition par jour
  quarantine/<table>/...                          lignes rejetées par la validation, à revoir

Réécrire le même chemin remplace le fichier : relancer le pipeline ne crée pas de doublon.
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import Protocol

import pandas as pd

from agri_pipeline.config import settings


class Storage(Protocol):
    def write_bytes(self, path: str, data: bytes) -> str: ...
    def read_bytes(self, path: str) -> bytes: ...
    def exists(self, path: str) -> bool: ...
    def list(self, prefix: str) -> list[str]: ...


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root)

    def write_bytes(self, path: str, data: bytes) -> str:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return str(target)

    def read_bytes(self, path: str) -> bytes:
        return (self.root / path).read_bytes()

    def exists(self, path: str) -> bool:
        return (self.root / path).exists()

    def list(self, prefix: str) -> list[str]:
        base = self.root / prefix
        if not base.exists():
            return []
        return sorted(str(p.relative_to(self.root)).replace("\\", "/") for p in base.rglob("*") if p.is_file())


class GCSStorage:
    def __init__(self, bucket: str):
        from google.cloud import storage  # installé avec l'extra [gcp]
        self.bucket = storage.Client().bucket(bucket)

    def write_bytes(self, path: str, data: bytes) -> str:
        self.bucket.blob(path).upload_from_string(data)
        return f"gs://{self.bucket.name}/{path}"

    def read_bytes(self, path: str) -> bytes:
        return self.bucket.blob(path).download_as_bytes()

    def exists(self, path: str) -> bool:
        return self.bucket.blob(path).exists()

    def list(self, prefix: str) -> list[str]:
        return sorted(b.name for b in self.bucket.list_blobs(prefix=prefix))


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


def read_parquets(storage: Storage, prefix: str) -> pd.DataFrame:
    paths = [p for p in storage.list(prefix) if p.endswith(".parquet")]
    frames = [pd.read_parquet(io.BytesIO(storage.read_bytes(p))) for p in paths]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
