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
│   └── sources/
│       ├── maadialna.py    # barrages : téléchargement + parsing de la page
│       └── openmeteo.py    # pluie : API Open-Meteo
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
- [ ] Affiner les coordonnées pluie de chaque bassin (aujourd'hui un seul point par bassin).
