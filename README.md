# maroc-agri-pipeline

Pipeline de données sur l'eau et l'agriculture au Maroc : remplissage des barrages
(source officielle Maa Dialna), pluie par bassin (Open-Meteo), puis indicateur de
« risque récolte » par bassin dans Power BI.

Le site officiel n'a pas d'API et ne garde qu'environ un mois et demi d'archives :
ce pipeline collecte chaque jour et construit l'historique que personne ne conserve.

## Architecture (phase 0-1)

```
maroc-agri-pipeline/
├── src/agri_pipeline/
│   ├── cli.py              # `agri ingest barrages` / `agri ingest pluie`
│   ├── config.py           # paramètres lus dans .env
│   ├── basins.py           # référentiel des 9 bassins (codes, noms, coordonnées)
│   ├── storage.py          # data lake local ou Cloud Storage, même arborescence
│   ├── sources/
│   │   ├── maadialna.py    # barrages : téléchargement + parsing de la page
│   │   └── openmeteo.py    # pluie : API Open-Meteo
│   └── news/               # veille presse sur les projets agricoles
│       ├── collect.py      # 1. flux RSS -> filtre mots-clés -> HTML brut archivé
│       ├── sitemaps.py     # 1 bis. historique : sitemaps -> filtre sur l'URL -> même archive
│       ├── extract.py      # 2. texte (trafilatura) -> Claude -> schéma Pydantic validé
│       └── compile.py      # 3. regroupe les doublons entre journaux -> table + CSV
├── tests/                  # pytest + page d'exemple
├── dbt/                    # phase 2 : modèles BigQuery
├── infra/                  # phase 3 : Terraform
└── Dockerfile              # même image en local et dans Cloud Run Jobs
```

Flux : source → `raw/` (brut, jamais modifié) → `clean/` (Parquet, une partition par jour)
→ BigQuery + dbt (phase 2) → Power BI.

## Démarrage

```bash
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env
pytest
agri ingest barrages
agri ingest pluie --days 365
```

Les fichiers arrivent dans `data/raw/...` et `data/clean/...`.

## Veille presse : projets et montants

```bash
ant auth login            # ou définir ANTHROPIC_API_KEY
agri news collect         # archive les nouveaux articles pertinents
agri news extract         # extrait projets et montants avec le LLM
agri news compile         # table finale + data/exports/projets_agricoles_<date>.csv
agri news all             # les trois à la suite
agri news backfill --since 2024-01-01 --max 200   # historique via les sitemaps (relancer pour continuer)
```

Chaque projet extrait garde la phrase exacte de l'article (`citation`), l'URL, le fichier brut
et la version de l'extracteur. Un article déjà traité n'est jamais renvoyé au LLM. Les montants
en DH, MDH et MMDH sont convertis en millions de dirhams (`montant_mdh`), les devises
étrangères restent telles quelles pour une conversion dans dbt.

Historique : le RSS ne donne que les articles récents, `backfill` remonte le passé par les
sitemaps (Medias24, Hespress FR, AgriMaroc, vérifiés le 14/12/2026). Un sitemap n'a pas de
titre : le filtre porte sur les mots de l'URL, et la date est celle de dernière modification
(`lastmod`), pas de publication. Les doublons avec le RSS sont évités par l'index commun.
Le `--max` limite chaque lancement : le volume (et donc la facture LLM) reste maîtrisé.
Flux RSS d'AgriMaroc encore à vérifier.

## Choix techniques

- **Archiver le brut avant de parser** : si le site change, on corrige le parser et on rejoue l'historique.
- **Une partition par jour** : relancer le même jour remplace le fichier, donc pas de doublon.
- **Un appel par jour au site source**, avec un User-Agent explicite.
- **Contrôles qualité** dès l'ingestion : 9 bassins attendus, barrages non vides.

## Sources

- Barrages : [Maa Dialna](https://maadialna.ma/ar), ministère de l'Équipement et de l'Eau.
- Pluie : [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api) (ERA5).
- Veille : [MoroccoAPI](https://github.com/MoroccoAPI/MoroccoAPI).

## À faire en phase 0

- [ ] Lancer `agri ingest barrages` et remplacer `tests/fixtures/maadialna_home_sample.html` par la vraie page sauvegardée.
- [ ] Vérifier que le détail par barrage est dans le HTML initial (sinon : F12 > Réseau > Fetch/XHR).
- [ ] Lancer `agri news all` une première fois et relire 10 extractions à la main pour juger la qualité.
- [ ] Affiner les coordonnées pluie de chaque bassin (aujourd'hui un seul point par bassin).
