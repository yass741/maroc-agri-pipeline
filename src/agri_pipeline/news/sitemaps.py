"""Collecte historique par sitemap : remonte le passé que les flux RSS ne donnent pas.

Un sitemap liste toutes les URL d'un site, sans titre ni résumé. On filtre donc sur le
« slug » de l'URL (ex. /plan-national-irrigation-3-milliards/), avec les mêmes mots-clés
que le RSS. Les articles retenus passent ensuite par le même archivage et le même index :
un article déjà vu par le RSS n'est pas re-téléchargé, et inversement.

Date : on se fie au <lastmod>, qui est la date de dernière modification et non de
publication. Un vieil article mis à jour peut donc passer le filtre ; le LLM lit la vraie date.
"""
from __future__ import annotations

import gzip
import logging
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timezone
from urllib.parse import unquote, urlparse

import requests

from agri_pipeline.news.collect import ArticleRef, _http_get, archive_article, is_relevant
from agri_pipeline.storage import Storage

log = logging.getLogger("agri.news.sitemaps")

# Sitemaps lus dans les robots.txt le 14/12/2026.
SITEMAPS = {
    "medias24": "https://medias24.com/sitemap_index.xml",         # post-sitemapN.xml (Yoast)
    "hespress_fr": "https://fr.hespress.com/sitemap.xml",         # sitemap-posttype-post.AAAAMM.xml
    "agrimaroc": "https://www.agrimaroc.ma/sitemap_index.xml",    # post-sitemapN.xml (Rank Math)
}

# On ne suit que les sous-sitemaps d'articles (pas les pages, catégories, tags, images).
POST_SITEMAP = re.compile(r"post", re.IGNORECASE)
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


@dataclass
class SitemapEntry:
    loc: str
    lastmod: date | None


def _parse_date(text: str | None) -> date | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.strip().replace("Z", "+00:00")).date()
    except ValueError:
        return None


def parse_sitemap(content: bytes) -> tuple[str, list[SitemapEntry]]:
    """Renvoie ("index" | "urlset", entrées). Accepte le XML gzippé."""
    if content[:2] == b"\x1f\x8b":
        content = gzip.decompress(content)
    root = ET.fromstring(content)
    kind = "index" if root.tag.endswith("sitemapindex") else "urlset"
    child = "sitemap" if kind == "index" else "url"
    entries = []
    for node in root.iter(f"{NS}{child}"):
        loc = node.findtext(f"{NS}loc")
        if loc:
            entries.append(SitemapEntry(loc.strip(), _parse_date(node.findtext(f"{NS}lastmod"))))
    return kind, entries


def slug_text(url: str) -> str:
    """'/eco/plan-maroc-vert-bilan.html' -> 'eco plan maroc vert bilan'."""
    path = unquote(urlparse(url).path)
    path = re.sub(r"\.(html?|php)$", "", path)
    return re.sub(r"[-_/]+", " ", path).strip()


def slug_title(url: str) -> str:
    """Titre provisoire tiré du dernier segment de l'URL (le sitemap n'a pas de titre)."""
    segments = [p for p in urlparse(url).path.split("/") if p]
    return slug_text("/" + segments[-1]) if segments else url


def iter_article_urls(s: requests.Session, sitemap_url: str, since: date,
                      until: date | None = None, pause_s: float = 1.0, _depth: int = 0):
    """Parcourt un sitemap (index récursif) et produit les URL modifiées dans [since, until]."""
    try:
        kind, entries = parse_sitemap(_http_get(s, sitemap_url).content)
    except (requests.RequestException, ET.ParseError, OSError) as exc:
        log.warning("Sitemap illisible %s : %s", sitemap_url, exc)
        return
    if kind == "index":
        if _depth > 2:
            return
        for e in entries:
            if not POST_SITEMAP.search(e.loc.rsplit("/", 1)[-1]):
                continue
            # Un sous-sitemap non modifié depuis `since` ne contient que des articles plus vieux.
            if e.lastmod and e.lastmod < since:
                continue
            time.sleep(pause_s)
            yield from iter_article_urls(s, e.loc, since, until, pause_s, _depth + 1)
        return
    for e in entries:
        if e.lastmod is None or e.lastmod < since or (until and e.lastmod > until):
            continue
        yield e


def backfill(storage: Storage, since: date, until: date | None = None, max_articles: int = 200,
             sitemaps: dict[str, str] | None = None, pause_s: float = 2.0,
             session: requests.Session | None = None) -> list[ArticleRef]:
    """Archive les articles pertinents trouvés dans les sitemaps, dans la limite de `max_articles`."""
    s = session or requests.Session()
    today = datetime.now(timezone.utc).date().isoformat()
    new_refs: list[ArticleRef] = []
    for source, url in (sitemaps or SITEMAPS).items():
        seen = kept = 0
        for e in iter_article_urls(s, url, since, until, pause_s=pause_s / 2):
            seen += 1
            if not is_relevant(slug_text(e.loc)):
                continue
            kept += 1
            ref = archive_article(storage, s, source, e.loc, slug_title(e.loc),
                                  e.lastmod.isoformat() if e.lastmod else None, today)
            if ref:
                new_refs.append(ref)
                time.sleep(pause_s)
            if len(new_refs) >= max_articles:
                log.info("Plafond de %d articles atteint, relancer pour continuer", max_articles)
                return new_refs
        log.info("%s : %d URL dans la période, %d pertinentes", source, seen, kept)
    log.info("%d articles archivés par sitemap", len(new_refs))
    return new_refs
