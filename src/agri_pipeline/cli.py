"""Point d'entrée : `agri ingest barrages` ou `agri ingest pluie --days 30`.
Le même conteneur tournera plus tard dans Cloud Run Jobs, lancé par Cloud Scheduler."""
from __future__ import annotations

import argparse
import logging
from datetime import date, timedelta

import pandas as pd

from agri_pipeline.news import collect as news_collect
from agri_pipeline.news import compile as news_compile
from agri_pipeline.news import extract as news_extract
from agri_pipeline.sources import maadialna, openmeteo
from agri_pipeline.storage import get_storage, write_parquet, write_raw

log = logging.getLogger("agri")


def ingest_barrages() -> None:
    storage = get_storage()
    html = maadialna.fetch_home_html()
    # 1. On archive le brut d'abord : le parsing peut échouer, l'archive non.
    snap_day = date.today().isoformat()
    write_raw(storage, "maadialna", snap_day, "home.html", html.encode("utf-8"))
    # 2. Puis on parse et on range par date du relevé (pas par date de collecte).
    snap = maadialna.parse_home(html)
    day = snap.national.reading_date.isoformat()
    for table, rows in snap.as_records().items():
        if rows:
            path = write_parquet(storage, f"barrages_{table}", day, pd.DataFrame(rows))
            log.info("%s : %d lignes -> %s", table, len(rows), path)
    if len(snap.basins) != 9:
        log.warning("Contrôle qualité : %d bassins trouvés au lieu de 9", len(snap.basins))
    if not snap.dams:
        log.warning("Aucun barrage parsé : vérifier si le détail est dans le HTML initial")


def ingest_pluie(days: int) -> None:
    storage = get_storage()
    end = date.today() - timedelta(days=5)  # l'archive ERA5 a quelques jours de retard
    start = end - timedelta(days=days)
    df = openmeteo.fetch_all_basins(start, end)
    for obs_date, part in df.groupby("obs_date"):
        write_parquet(storage, "pluie_journaliere", obs_date.isoformat(), part)
    log.info("pluie : %d lignes du %s au %s", len(df), start, end)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="agri")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest", help="Récupère une source et l'écrit dans le data lake")
    ing.add_argument("source", choices=["barrages", "pluie"])
    ing.add_argument("--days", type=int, default=30, help="pluie : nombre de jours à récupérer")
    news = sub.add_parser("news", help="Veille presse : collecte, extraction LLM, compilation")
    news.add_argument("step", choices=["collect", "extract", "compile", "all"])
    args = parser.parse_args()

    if args.cmd == "ingest":
        if args.source == "barrages":
            ingest_barrages()
        else:
            ingest_pluie(args.days)
    else:
        run_news(args.step)


def run_news(step: str) -> None:
    storage = get_storage()
    if step in ("collect", "all"):
        news_collect.collect(storage)
    if step in ("extract", "all"):
        n = news_extract.extract_all(storage)
        log.info("extraction : %d article(s) traité(s)", n)
    if step in ("compile", "all"):
        out = news_compile.compile_all(storage, date.today().isoformat())
        log.info("compilation : %d projet(s) distinct(s)", len(out))


if __name__ == "__main__":
    main()
