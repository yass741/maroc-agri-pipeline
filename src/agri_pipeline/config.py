"""Configuration lue dans les variables d'environnement (fichier .env en local)."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    storage_backend: str = os.getenv("STORAGE_BACKEND", "local")
    local_data_dir: str = os.getenv("LOCAL_DATA_DIR", "data")
    gcs_bucket: str = os.getenv("GCS_BUCKET", "")
    user_agent: str = os.getenv("USER_AGENT", "agri-pipeline/0.1 (projet personnel open data)")
    http_timeout: int = 30


settings = Settings()
