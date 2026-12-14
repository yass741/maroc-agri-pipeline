"""Étape 2 : extraction. Pour chaque article archivé, on isole le texte (trafilatura),
puis un LLM (Claude) en extrait les projets agricoles et hydrauliques avec leurs montants,
dans un schéma JSON imposé et validé par Pydantic.

Règles :
- le LLM ne fait QUE de l'extraction, à partir du texte fourni, sans rien inventer ;
- chaque projet garde sa provenance (URL, fichier brut, modèle, version du prompt) ;
- ce qui ne passe pas la validation part en quarantaine, pas dans les données propres ;
- un article déjà extrait avec la même version n'est pas renvoyé au LLM (coût maîtrisé).
"""
from __future__ import annotations

import json
import logging
import os
from typing import Literal

import anthropic
import pandas as pd
import trafilatura
from pydantic import BaseModel, Field, ValidationError, field_validator

from agri_pipeline.news.collect import ArticleRef, list_collected
from agri_pipeline.storage import Storage, write_parquet

log = logging.getLogger("agri.news")

EXTRACTOR_VERSION = "v1"  # à incrémenter dès que le prompt ou le schéma change
MODEL = os.getenv("LLM_MODEL", "claude-opus-5-5")
MAX_ARTICLE_CHARS = 60_000

Unite = Literal["DH", "MDH", "MMDH", "EUR", "M_EUR", "USD", "M_USD", "AUTRE"]
TypeProjet = Literal[
    "barrage", "irrigation", "dessalement", "agro_industrie", "filiere_agricole",
    "aide_publique", "financement_bailleur", "investissement_prive", "autre",
]
Statut = Literal["annonce", "approuve", "en_cours", "acheve", "inconnu"]


class ProjetExtrait(BaseModel):
    intitule: str = Field(description="Nom court du projet, tel que dans l'article")
    type_projet: TypeProjet
    porteur: str | None = Field(description="Organisme ou entreprise qui porte ou finance le projet")
    region: str | None = Field(description="Région, province ou ville citée, sinon null")
    bassin_hydraulique: str | None = Field(description="Bassin cité explicitement, sinon null")
    montant_valeur: float | None = Field(description="Montant tel qu'écrit, sans conversion")
    montant_unite: Unite | None
    est_montant_agrege: bool = Field(description="True si le montant couvre plusieurs projets")
    statut: Statut
    date_evenement: str | None = Field(description="Date d'annonce ou d'approbation au format AAAA-MM-JJ si écrite, sinon null")
    citation: str = Field(description="Phrase exacte de l'article qui justifie le montant ou le projet")

    @field_validator("montant_valeur")
    @classmethod
    def montant_positif(cls, v: float | None) -> float | None:
        if v is not None and v <= 0:
            raise ValueError("montant négatif ou nul")
        return v


class ExtractionArticle(BaseModel):
    article_pertinent: bool = Field(description="False si l'article ne parle d'aucun projet ou investissement agricole/hydraulique au Maroc")
    projets: list[ProjetExtrait]


SYSTEM_PROMPT = """Tu extrais des données structurées d'articles de presse marocains.

Objectif : recenser les projets agricoles et hydrauliques au Maroc (barrages, irrigation,
dessalement, filières, agro-industrie, aides publiques, financements de bailleurs,
investissements privés) et les montants engagés.

Règles :
- N'utilise que le texte de l'article. N'invente aucun chiffre, date ou nom.
- Un projet sans montant reste valable : mets montant_valeur et montant_unite à null.
- Recopie le montant tel qu'il est écrit, avec son unité (MDH = millions de dirhams,
  MMDH = milliards de dirhams). Ne convertis pas.
- Si un montant couvre plusieurs projets (« 29 projets pour 42 MMDH »), crée une seule
  ligne avec est_montant_agrege = true.
- citation : recopie mot pour mot la phrase de l'article qui contient l'information.
- Si l'article ne parle d'aucun projet de ce type au Maroc, article_pertinent = false et projets = []."""

MAD_FACTORS = {"DH": 1e-6, "MDH": 1.0, "MMDH": 1000.0}  # vers millions de dirhams


def article_text(html: str) -> str | None:
    return trafilatura.extract(html, include_comments=False, include_tables=True)


def call_llm(client: anthropic.Anthropic, title: str, text: str) -> ExtractionArticle | None:
    response = client.beta.messages.parse(
        model=MODEL,
        max_tokens=16000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": f"Titre : {title}\n\nArticle :\n{text[:MAX_ARTICLE_CHARS]}"}],
        output_format=ExtractionArticle,
        output_config={"effort": "low"},  # extraction simple : peu de réflexion nécessaire
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",  # si le modèle refuse, l'API relance sur un modèle de repli
    )
    if response.stop_reason == "refusal":
        log.warning("Refus du modèle pour « %s »", title)
        return None
    return response.parsed_output


def _rows(ref: ArticleRef, result: ExtractionArticle) -> list[dict]:
    rows = []
    for p in result.projets:
        row = p.model_dump()
        factor = MAD_FACTORS.get(p.montant_unite or "")
        row["montant_mdh"] = p.montant_valeur * factor if (p.montant_valeur and factor) else None
        row.update(
            article_id=ref.article_id, source=ref.source, url=ref.url, titre_article=ref.title,
            date_publication=ref.published, raw_path=ref.raw_path,
            extracteur=f"llm:{MODEL}:{EXTRACTOR_VERSION}",
        )
        rows.append(row)
    return rows


def extract_all(storage: Storage, client: anthropic.Anthropic | None = None) -> int:
    """Extrait les articles pas encore traités avec la version courante. Renvoie le nombre traité."""
    client = client or anthropic.Anthropic()
    done = 0
    for ref in list_collected(storage):
        out_table = f"projets_articles/{EXTRACTOR_VERSION}/article={ref.article_id}"
        if storage.list(f"clean/{out_table}/") or storage.exists(f"quarantine/{out_table}.json"):
            continue
        text = article_text(storage.read_bytes(ref.raw_path).decode("utf-8"))
        if not text:
            log.warning("Texte introuvable : %s", ref.url)
            continue
        try:
            result = call_llm(client, ref.title, text)
        except ValidationError as exc:
            storage.write_bytes(f"quarantine/{out_table}.json", json.dumps(
                {"url": ref.url, "erreur": str(exc)}, ensure_ascii=False).encode("utf-8"))
            continue
        if result is None:
            continue
        rows = _rows(ref, result) if result.article_pertinent else []
        # On écrit même un résultat vide : l'article est marqué comme traité.
        df = pd.DataFrame(rows, columns=list(ProjetExtrait.model_fields) + [
            "montant_mdh", "article_id", "source", "url", "titre_article",
            "date_publication", "raw_path", "extracteur"])
        write_parquet(storage, out_table, ref.fetched_at[:10], df)
        done += 1
        log.info("%s : %d projet(s)", ref.title[:70], len(rows))
    return done
