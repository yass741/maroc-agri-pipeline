import json
from types import SimpleNamespace

import pandas as pd

from agri_pipeline.news import collect, compile as comp, extract
from agri_pipeline.news.extract import ExtractionArticle, ProjetExtrait
from agri_pipeline.storage import LocalStorage, read_parquets

ARTICLE_HTML = """<html><body><article><h1>Irrigation : 1,2 MMDH pour le Gharb</h1>
<p>Le ministère de l'Agriculture a annoncé un programme d'irrigation de 1,2 milliard de dirhams
dans la plaine du Gharb, porté par l'ORMVA du Gharb. Les travaux démarreront en 2027 et
concerneront 30 000 hectares. Ce projet s'inscrit dans la stratégie Génération Green.</p>
<p>Le programme prévoit la modernisation des réseaux et la reconversion au goutte-à-goutte
de plusieurs milliers d'exploitations familiales de la région.</p></article></body></html>"""


def test_keyword_filter():
    assert collect.is_relevant("Barrages : le taux de remplissage atteint 65%")
    assert collect.is_relevant("Le FDA soutient les jeunes agriculteurs")
    assert not collect.is_relevant("Séisme en Chine", "bilan humain")
    assert not collect.is_relevant("Canada : nouvelle loi")  # « ada » seul ne doit pas matcher


class FakeMessages:
    def __init__(self, result):
        self.result, self.calls = result, 0

    def parse(self, **kwargs):
        self.calls += 1
        assert kwargs["output_format"] is ExtractionArticle
        return SimpleNamespace(stop_reason="end_turn", parsed_output=self.result)


def fake_client(result):
    return SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages(result)))


def _seed_article(st):
    ref = collect.ArticleRef("abc123", "medias24", "https://ex.ma/a", "Irrigation : 1,2 MMDH pour le Gharb",
                             "2026-12-10", "2026-12-14T10:00:00+00:00", "raw/articles/2026-12-14/medias24_abc123.html")
    st.write_bytes(ref.raw_path, ARTICLE_HTML.encode())
    st.write_bytes("raw/articles/_index/abc123.json", json.dumps(ref.__dict__).encode())


def test_extract_adds_provenance_and_converts_amount(tmp_path):
    st = LocalStorage(str(tmp_path))
    _seed_article(st)
    projet = ProjetExtrait(
        intitule="Programme d'irrigation du Gharb", type_projet="irrigation", porteur="ORMVA du Gharb",
        region="Gharb", bassin_hydraulique="Sebou", montant_valeur=1.2, montant_unite="MMDH",
        est_montant_agrege=False, statut="annonce", date_evenement=None,
        citation="un programme d'irrigation de 1,2 milliard de dirhams")
    client = fake_client(ExtractionArticle(article_pertinent=True, projets=[projet]))

    assert extract.extract_all(st, client) == 1
    df = read_parquets(st, "clean/projets_articles/")
    assert df.loc[0, "montant_mdh"] == 1200.0
    assert df.loc[0, "url"] == "https://ex.ma/a"
    assert df.loc[0, "extracteur"].startswith("llm:")

    # Relancer ne rappelle pas le LLM : l'article est déjà traité.
    assert extract.extract_all(st, client) == 0
    assert client.beta.messages.calls == 1


def test_negative_amount_rejected():
    import pytest
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        ProjetExtrait(intitule="x", type_projet="autre", porteur=None, region=None, bassin_hydraulique=None,
                      montant_valeur=-5, montant_unite="MDH", est_montant_agrege=False, statut="inconnu",
                      date_evenement=None, citation="x")


def test_compile_merges_same_project_from_two_articles():
    base = dict(type_projet="irrigation", porteur="ORMVA", region="Gharb", bassin_hydraulique=None,
                montant_valeur=1.2, montant_unite="MMDH", montant_mdh=1200.0, est_montant_agrege=False,
                statut="annonce")
    df = pd.DataFrame([
        {**base, "intitule": "Programme d'irrigation du Gharb", "article_id": "a1", "url": "u1", "date_publication": "2026-12-10"},
        {**base, "intitule": "Programme d’irrigation du Gharb", "article_id": "a2", "url": "u2", "date_publication": "2026-12-11", "statut": "approuve"},
        {**base, "intitule": "Usine de dessalement de Dakhla", "montant_mdh": 2500.0, "article_id": "a3", "url": "u3", "date_publication": "2026-12-12"},
    ])
    out = comp.compile_projects(df)
    assert len(out) == 2
    gharb = out[out["intitule"].str.contains("Gharb")].iloc[0]
    assert gharb["nb_articles"] == 2 and gharb["statut"] == "approuve"
