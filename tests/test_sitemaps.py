import gzip
import json
from datetime import date

from agri_pipeline.news import collect, sitemaps
from agri_pipeline.storage import LocalStorage

INDEX = b"""<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://ex.ma/post-sitemap1.xml</loc><lastmod>2026-12-10T10:00:00+00:00</lastmod></sitemap>
  <sitemap><loc>https://ex.ma/post-sitemap2.xml.gz</loc><lastmod>2019-03-01T10:00:00+00:00</lastmod></sitemap>
  <sitemap><loc>https://ex.ma/category-sitemap.xml</loc><lastmod>2026-12-10T10:00:00+00:00</lastmod></sitemap>
</sitemapindex>"""

URLSET = b"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://ex.ma/plan-national-irrigation-3-milliards/</loc><lastmod>2026-11-02T08:00:00Z</lastmod></url>
  <url><loc>https://ex.ma/match-du-wydad-ce-soir/</loc><lastmod>2026-11-03T08:00:00Z</lastmod></url>
  <url><loc>https://ex.ma/barrage-al-wahda-taux-de-remplissage/</loc><lastmod>2023-05-01T08:00:00Z</lastmod></url>
  <url><loc>https://ex.ma/deja-vu-par-rss-agriculture/</loc><lastmod>2026-11-05T08:00:00Z</lastmod></url>
</urlset>"""


class FakeResp:
    def __init__(self, content):
        self.content = content
        self.text = content.decode("utf-8")

    def raise_for_status(self):
        pass


class FakeSession:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def get(self, url, **kw):
        self.calls.append(url)
        return FakeResp(self.pages[url])


PAGES = {
    "https://ex.ma/sitemap_index.xml": INDEX,
    "https://ex.ma/post-sitemap1.xml": URLSET,
    "https://ex.ma/post-sitemap2.xml.gz": gzip.compress(URLSET),
    "https://ex.ma/plan-national-irrigation-3-milliards/": b"<html>irrigation</html>",
    "https://ex.ma/deja-vu-par-rss-agriculture/": b"<html>rss</html>",
}


def test_parse_sitemap_index_and_gzip():
    kind, entries = sitemaps.parse_sitemap(INDEX)
    assert kind == "index" and len(entries) == 3
    kind, entries = sitemaps.parse_sitemap(gzip.compress(URLSET))
    assert kind == "urlset" and entries[0].lastmod == date(2026, 11, 2)


def test_slug_text_and_title():
    url = "https://fr.hespress.com/eco/plan-maroc-vert-bilan.html"
    assert sitemaps.slug_text(url) == "eco plan maroc vert bilan"
    assert sitemaps.slug_title(url) == "plan maroc vert bilan"
    assert collect.is_relevant(sitemaps.slug_text(url))


def test_backfill_filters_dates_slugs_and_skips_already_collected(tmp_path):
    storage = LocalStorage(tmp_path)
    # Article déjà archivé par le RSS : il ne doit pas être re-téléchargé.
    aid = collect.article_id("https://ex.ma/deja-vu-par-rss-agriculture/")
    storage.write_bytes(f"raw/articles/_index/{aid}.json", b"{}")

    s = FakeSession(PAGES)
    refs = sitemaps.backfill(storage, since=date(2024, 1, 1),
                             sitemaps={"ex": "https://ex.ma/sitemap_index.xml"},
                             pause_s=0, session=s)

    assert [r.url for r in refs] == ["https://ex.ma/plan-national-irrigation-3-milliards/"]
    assert refs[0].published == "2026-11-02"
    # Sous-sitemap trop ancien et sitemap de catégories : jamais téléchargés.
    assert "https://ex.ma/post-sitemap2.xml.gz" not in s.calls
    assert "https://ex.ma/category-sitemap.xml" not in s.calls
    # Article hors sujet (football) jamais téléchargé ; article de 2023 hors période.
    assert not any("wydad" in c or "al-wahda" in c for c in s.calls)
    idx = json.loads(storage.read_bytes(f"raw/articles/_index/{refs[0].article_id}.json"))
    assert idx["source"] == "ex"


def test_backfill_respects_max(tmp_path):
    pages = dict(PAGES)
    s = FakeSession(pages)
    refs = sitemaps.backfill(LocalStorage(tmp_path), since=date(2024, 1, 1), max_articles=1,
                             sitemaps={"ex": "https://ex.ma/sitemap_index.xml"}, pause_s=0, session=s)
    assert len(refs) == 1
