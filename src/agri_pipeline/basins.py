"""Référentiel des 9 bassins hydrauliques : codes, noms arabes tels qu'affichés
sur Maa Dialna, et un point représentatif pour la pluie (approximatif, à affiner
plus tard avec une moyenne sur plusieurs points ou le contour du bassin)."""

BASINS = {
    "tensift":        {"name_fr": "Tensift",            "name_ar": "تانسيفت",          "lat": 31.63, "lon": -8.01},
    "bouregreg":      {"name_fr": "Bouregreg-Chaouia",  "name_ar": "أبي رقراق",        "lat": 33.83, "lon": -6.07},
    "sebou":          {"name_fr": "Sebou",              "name_ar": "سبو",              "lat": 34.03, "lon": -5.00},
    "loukkos":        {"name_fr": "Loukkos",            "name_ar": "اللوكوس",          "lat": 35.00, "lon": -5.90},
    "moulouya":       {"name_fr": "Moulouya",           "name_ar": "ملوية",            "lat": 34.23, "lon": -3.35},
    "guir_ziz_ghris": {"name_fr": "Guir-Ziz-Ghris",     "name_ar": "كير- زيز- غريس",   "lat": 31.93, "lon": -4.43},
    "oum_er_rbia":    {"name_fr": "Oum Er-Rbia",        "name_ar": "أم الربيع",        "lat": 32.34, "lon": -6.35},
    "souss_massa":    {"name_fr": "Souss-Massa",        "name_ar": "سوس - ماسة",       "lat": 30.47, "lon": -8.88},
    "draa_oued_noun": {"name_fr": "Draa-Oued Noun",     "name_ar": "درعة - واد نون",   "lat": 30.92, "lon": -6.89},
}


def normalize_ar(text: str) -> str:
    """Compare les noms arabes sans tenir compte des espaces et tirets."""
    return "".join(ch for ch in text if ch not in " - ‏‎")


CODE_BY_AR = {normalize_ar(b["name_ar"]): code for code, b in BASINS.items()}
