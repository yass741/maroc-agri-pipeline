"""Source pluie : API Open-Meteo (archive ERA5, gratuite, sans clé pour un usage non commercial).
Doc : https://open-meteo.com/en/docs/historical-weather-api
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import requests

from agri_pipeline.basins import BASINS
from agri_pipeline.config import settings

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"


def fetch_daily_precipitation(basin_code: str, start: date, end: date,
                              session: requests.Session | None = None) -> pd.DataFrame:
    """Pluie journalière (mm) au point représentatif du bassin."""
    b = BASINS[basin_code]
    params = {
        "latitude": b["lat"], "longitude": b["lon"],
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "daily": "precipitation_sum", "timezone": "Africa/Casablanca",
    }
    s = session or requests.Session()
    resp = s.get(ARCHIVE_URL, params=params, timeout=settings.http_timeout)
    resp.raise_for_status()
    daily = resp.json()["daily"]
    return pd.DataFrame({
        "obs_date": pd.to_datetime(daily["time"]).date,
        "basin_code": basin_code,
        "precipitation_mm": daily["precipitation_sum"],
    })


def fetch_all_basins(start: date, end: date) -> pd.DataFrame:
    with requests.Session() as s:
        frames = [fetch_daily_precipitation(code, start, end, s) for code in BASINS]
    return pd.concat(frames, ignore_index=True)
