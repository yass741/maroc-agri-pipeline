# dbt (phase 2)
Modèles BigQuery : `staging/` (nettoyage, typage) puis `marts/` (`fct_remplissage_hebdo`, `fct_pluie_mensuelle`, `dim_bassin`, `dim_barrage`).
À initialiser avec `dbt init` une fois les données dans BigQuery.
