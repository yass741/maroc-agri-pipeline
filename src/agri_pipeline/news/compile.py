"""Étape 3 : compilation. On rassemble les projets extraits de tous les articles et on
regroupe les doublons (un même projet est souvent repris par plusieurs journaux).
Le résultat est une table unique, prête pour BigQuery et Power BI."""
from __future__ import annotations

import re
import unicodedata

import pandas as pd

from agri_pipeline.news.extract import EXTRACTOR_VERSION
from agri_pipeline.storage import Storage, read_parquets, write_parquet


def _key(text: str | None) -> str:
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def compile_projects(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.copy()
    df["cle_projet"] = df["intitule"].map(_key) + "|" + df["montant_mdh"].round(1).astype(str)
    grouped = df.sort_values("date_publication").groupby("cle_projet", as_index=False).agg(
        intitule=("intitule", "first"),
        type_projet=("type_projet", "first"),
        porteur=("porteur", "first"),
        region=("region", "first"),
        bassin_hydraulique=("bassin_hydraulique", "first"),
        montant_valeur=("montant_valeur", "first"),
        montant_unite=("montant_unite", "first"),
        montant_mdh=("montant_mdh", "first"),
        est_montant_agrege=("est_montant_agrege", "first"),
        statut=("statut", "last"),
        premiere_mention=("date_publication", "first"),
        nb_articles=("article_id", "nunique"),
        sources=("url", lambda s: " | ".join(sorted(set(s)))),
    )
    return grouped.sort_values("montant_mdh", ascending=False, na_position="last")


def compile_all(storage: Storage, day: str) -> pd.DataFrame:
    df = read_parquets(storage, f"clean/projets_articles/{EXTRACTOR_VERSION}/")
    out = compile_projects(df)
    if not out.empty:
        write_parquet(storage, "projets_agricoles_compiles", day, out)
        storage.write_bytes(f"exports/projets_agricoles_{day}.csv", out.to_csv(index=False).encode("utf-8-sig"))
    return out
