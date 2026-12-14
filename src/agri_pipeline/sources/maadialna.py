"""Source barrages : plateforme officielle Maa Dialna (ministère de l'Équipement et de l'Eau).

Pas d'API : on lit la page d'accueil, qui contient le taux national, les 9 bassins
et, dans les fenêtres « المزيد من التفاصيل », le détail barrage par barrage.

Principe clé : on archive TOUJOURS le HTML brut avant de parser. Si le site change
de mise en page, on corrige le parser et on rejoue l'historique, sans rien perdre.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date

import requests
from bs4 import BeautifulSoup

from agri_pipeline.basins import CODE_BY_AR, normalize_ar
from agri_pipeline.config import settings

BASE_URL = "https://maadialna.ma"
HOME_URL = f"{BASE_URL}/ar"

AR_MONTHS = {
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ماي": 5, "يونيو": 6,
    "يوليوز": 7, "غشت": 8, "شتنبر": 9, "أكتوبر": 10, "نونبر": 11, "دجنبر": 12,
}

NUM = r"(\d[\d\s  ]*(?:\.\d+)?)"  # ex. "11 065.83"


@dataclass
class BasinReading:
    reading_date: date
    basin_code: str
    fill_rate_pct: float
    fill_rate_last_year_pct: float
    stock_mm3: float


@dataclass
class DamReading:
    reading_date: date
    basin_code: str
    dam_name_ar: str
    fill_rate_pct: float
    fill_rate_last_year_pct: float
    stock_mm3: float


@dataclass
class NationalReading:
    reading_date: date
    fill_rate_pct: float
    stock_mm3: float


@dataclass
class Snapshot:
    national: NationalReading
    basins: list[BasinReading]
    dams: list[DamReading]

    def as_records(self) -> dict[str, list[dict]]:
        return {
            "national": [asdict(self.national)],
            "basins": [asdict(b) for b in self.basins],
            "dams": [asdict(d) for d in self.dams],
        }


# --------------------------------------------------------------------------- fetch

def fetch_home_html(session: requests.Session | None = None) -> str:
    """Télécharge la page d'accueil (un seul appel par jour, c'est suffisant)."""
    s = session or requests.Session()
    resp = s.get(HOME_URL, headers={"User-Agent": settings.user_agent}, timeout=settings.http_timeout)
    resp.raise_for_status()
    return resp.text


def daily_file_urls(day: date) -> dict[str, str]:
    """Fichiers publiés chaque jour (PDF et PNG). Archive en ligne courte : ~1 mois et demi."""
    base = f"{BASE_URL}/sites/default/files/barrages/{day.isoformat()}/ar"
    return {"etat_global.pdf": f"{base}/etat_global.pdf", "etat_global.png": f"{base}/etat_global.png"}


# --------------------------------------------------------------------------- parse

def _to_float(raw: str) -> float:
    return float(re.sub(r"[\s  ]", "", raw))


def html_to_lines(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return [ln for ln in soup.get_text("\n", strip=True).splitlines() if ln.strip()]


def parse_reading_date(text: str) -> date:
    """Ex. « إلى غاية يوم الإثنين 14 دجنبر 2026 »."""
    m = re.search(r"إلى غاية يوم\s+\S+\s+(\d{1,2})\s+(\S+)\s+(\d{4})", text)
    if not m:
        raise ValueError("Date du relevé introuvable : la page a peut-être changé")
    day, month_ar, year = m.groups()
    return date(int(year), AR_MONTHS[month_ar], int(day))


def parse_national(text: str, reading_date: date) -> NationalReading:
    stock = re.search(rf"تناهز\s*{NUM}\s*مليون متر مكعب", text)
    rate = re.search(r"تصل إلى\s*([\d.]+)\s*%", text)
    if not (stock and rate):
        raise ValueError("Chiffres nationaux introuvables")
    return NationalReading(reading_date, float(rate.group(1)), _to_float(stock.group(1)))


BASIN_DETAIL = re.compile(rf"نفس اليوم \d{{4}}:\s*%([\d.]+)\s*·\s*المخزون\s*{NUM}\s*مليون")


def parse_basins(lines: list[str], reading_date: date) -> list[BasinReading]:
    """Classement des bassins : nom / « %81.93 ‹ » / « نفس اليوم 2025: %48.97 · المخزون 166.46 مليون م³ »."""
    out: dict[str, BasinReading] = {}
    for i, line in enumerate(lines[:-2]):
        code = CODE_BY_AR.get(normalize_ar(line))
        if not code or code in out:
            continue
        rate = re.fullmatch(r"%([\d.]+)\s*‹?", lines[i + 1].strip())
        detail = BASIN_DETAIL.search(lines[i + 2])
        if rate and detail:
            out[code] = BasinReading(
                reading_date, code, float(rate.group(1)),
                float(detail.group(1)), _to_float(detail.group(2)),
            )
    return list(out.values())


def parse_dams(lines: list[str], reading_date: date) -> list[DamReading]:
    """Fenêtres « سدود حوض X » : nom / « ▲%90.24 » / « نفس اليوم من السنة الماضية: %68.85 » / « المخزون: 20.19 مليون م³ ».

    À VÉRIFIER en phase 0 : ces fenêtres sont-elles dans le HTML initial, ou chargées
    au clic ? Si elles n'y sont pas, chercher l'appel réseau (F12 > Réseau > Fetch/XHR).
    """
    dams: list[DamReading] = []
    basin_code = None
    for i, line in enumerate(lines):
        head = re.fullmatch(r"سدود حوض\s+(.+)", line.strip())
        if head:
            basin_code = CODE_BY_AR.get(normalize_ar(head.group(1)))
            continue
        if basin_code is None or i + 3 >= len(lines):
            continue
        rate = re.fullmatch(r"[▲▼]?\s*%([\d.]+)", lines[i + 1].strip())
        last = re.search(r"نفس اليوم من السنة الماضية:\s*%([\d.]+)", lines[i + 2])
        stock = re.search(rf"المخزون:\s*{NUM}\s*مليون", lines[i + 3])
        if rate and last and stock:
            dams.append(DamReading(
                reading_date, basin_code, line.strip(),
                float(rate.group(1)), float(last.group(1)), _to_float(stock.group(1)),
            ))
    return dams


def parse_home(html: str) -> Snapshot:
    lines = html_to_lines(html)
    text = " ".join(lines)
    reading_date = parse_reading_date(text)
    return Snapshot(
        national=parse_national(text, reading_date),
        basins=parse_basins(lines, reading_date),
        dams=parse_dams(lines, reading_date),
    )
