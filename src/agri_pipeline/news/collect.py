"""Étape 1 : collecte. On lit les flux RSS, on garde les articles qui parlent de nos
sujets, et on archive leur HTML brut. Aucune interprétation ici : c'est l'étape 2 qui lit.

Limite : un flux RSS ne donne que les articles récents (quelques dizaines). Lancé chaque
jour, il construit l'historique au fil de l'eau. Pour remonter dans le passé, voir
`sitemaps.py` (commande `agri news backfill`).
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
import unicodedata
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

import feedparser
import requests

from agri_pipeline.config import settings
from agri_pipeline.storage import Storage

log = logging.getLogger("agri.news")

# Flux vérifiés le 14/12/2026, sauf mention contraire.
FEEDS = {
    "medias24": "https://medias24.com/feed/",
    "hespress_fr": "https://fr.hespress.com/feed",
    "agrimaroc": "https://www.agrimaroc.ma/feed/",  # à vérifier (le sitemap, lui, est à jour)
}

# Mots-clés en minuscules et sans accents. Un article est gardé si son titre ou son
# résumé en contient au moins un. Large exprès : le LLM fera le tri fin.
KEYWORDS = [
    "agricol", "agriculture", "irrigation", "barrage", "secheresse", "cereal", "recolte",
    "dessalement", "generation green", "plan maroc vert", "fda", "fonds de developpement agricole",
    "ada", "agropole", "agro-industri", "elevage", "olivier", "agrumes", "eau d'irrigation",
    "investissement agricole", "filiere", "credit agricole", "tamwil el fellah", "bassin hydraulique",
]


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def is_relevant(title: str, summary: str = "") -> bool:
    hay = f" {_normalize(title)} {_normalize(summary)} "
    return any((f" {k} " in hay) if len(k) <= 3 else (k in hay) for k in KEYWORDS)


def article_id(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


@dataclass
class ArticleRef:
    article_id: str
    source: str
    url: str
    title: str
    published: str | None
    fetched_at: str
    raw_path: str


def _http_get(session: requests.Session, url: str) -> requests.Response:
    resp = session.get(url, headers={"User-Agent": settings.user_agent}, timeout=settings.http_timeout)
    resp.raise_for_status()
    return resp


def archive_article(storage: Storage, s: requests.Session, source: str, url: str, title: str,
                    published: str | None, today: str) -> ArticleRef | None:
    """Télécharge et archive un article, sauf s'il est déjà dans l'index (RSS ou sitemap)."""
    aid = article_id(url)
    index_path = f"raw/articles/_index/{aid}.json"
    if storage.exists(index_path):
        return None  # déjà collecté
    try:
        html = _http_get(s, url).text
    except requests.RequestException as exc:
        log.warning("Article ignoré (%s) : %s", url, exc)
        return None
    raw_path = f"raw/articles/{today}/{source}_{aid}.html"
    storage.write_bytes(raw_path, html.encode("utf-8"))
    ref = ArticleRef(aid, source, url, title, published, datetime.now(timezone.utc).isoformat(), raw_path)
    storage.write_bytes(index_path, json.dumps(asdict(ref), ensure_ascii=False).encode("utf-8"))
    return ref


def collect(storage: Storage, feeds: dict[str, str] | None = None, pause_s: float = 2.0,
            session: requests.Session | None = None) -> list[ArticleRef]:
    """Archive les nouveaux articles pertinents. Un article déjà archivé n'est pas re-téléchargé."""
    s = session or requests.Session()
    today = datetime.now(timezone.utc).date().isoformat()
    new_refs: list[ArticleRef] = []
    for source, feed_url in (feeds or FEEDS).items():
        try:
            feed = feedparser.parse(_http_get(s, feed_url).content)
        except requests.RequestException as exc:
            log.warning("Flux %s indisponible : %s", source, exc)
            continue
        for entry in feed.entries:
            url = entry.get("link")
            if not url or not is_relevant(entry.get("title", ""), entry.get("summary", "")):
                continue
            ref = archive_article(storage, s, source, url, entry.get("title", ""),
                                  entry.get("published"), today)
            if ref:
                new_refs.append(ref)
                time.sleep(pause_s)  # politesse envers les sites
    log.info("%d nouveaux articles archivés", len(new_refs))
    return new_refs


def list_collected(storage: Storage) -> list[ArticleRef]:
    refs = []
    for path in storage.list("raw/articles/_index/"):
        refs.append(ArticleRef(**json.loads(storage.read_bytes(path))))
    return refs
