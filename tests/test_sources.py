"""Tests des parsers sur des pages réelles sauvegardées le 12/12/2026."""

import json
from datetime import date
from pathlib import Path

import pytest

from bot.sources import REGISTRY, load_all
from bot.sources.base import SourceParseError
from bot.sources.bcimr import BCIMRSource
from bot.sources.goafricaonline import GoAfricaOnlineSource
from bot.sources.isdb import IsDBSource
from bot.sources.lesopportunites import LesOpportunitesSource, _category
from bot.sources.michaelpage import MichaelPageSource
from bot.sources.utils import parse_date
from bot.sources.worldbank import WorldBankSource

FIX = Path(__file__).parent / "fixtures"
BROKEN = b"<html><body><h1>Maintenance</h1></body></html>"


def fixture(name):
    return (FIX / name).read_bytes()


@pytest.mark.parametrize("raw, expected", [
    ("Posté le 20 août 2026", date(2026, 8, 20)),
    ("Offre publiée le 26/11/2026", date(2026, 11, 26)),
    ("11-Dec-2026", date(2026, 12, 11)),
    ("2027-01-11T00:00:00Z", date(2027, 1, 11)),
    ("30 December 2026", date(2026, 12, 30)),
    ("1er mars 2026", date(2026, 3, 1)),
    ("December 30, 2026", date(2026, 12, 30)),
    ("n'importe quoi", None),
    (None, None),
])
def test_parse_date(raw, expected):
    assert parse_date(raw) == expected


def test_all_sources_registered():
    load_all()
    assert {"reliefweb", "goafricaonline", "michaelpage", "bcimr", "worldbank",
            "lesopportunites", "isdb"} <= set(REGISTRY)


# -- GoAfricaOnline ------------------------------------------------------------
def test_goafricaonline():
    offers = GoAfricaOnlineSource(http=None).parse(fixture("goafricaonline_emploi.html"))
    assert len(offers) == 2
    o = offers[0]
    assert o.title == "Chef de projet — RECRUTEMENT OIIPC CANADA"
    assert o.url == "https://www.goafricaonline.com/dj/emploi/job-21811-recrutement-oiipc-canada"
    assert o.org == "IMICC" and o.published == date(2026, 8, 20)
    assert "renforcement de ses effectifs" in o.summary
    assert o.category == "emploi"


def test_goafricaonline_broken_and_empty():
    with pytest.raises(SourceParseError):
        GoAfricaOnlineSource(http=None).parse(BROKEN)
    assert GoAfricaOnlineSource(http=None).parse(b"<html>pagerInfo:{page:1,total:0}</html>") == []


# -- Michael Page --------------------------------------------------------------
def test_michaelpage_keeps_only_djibouti():
    offers = MichaelPageSource(http=None).parse(fixture("michaelpage_djibouti.html"))
    assert [o.title for o in offers] == ["CHEF DE PROJET INDUSTRIEL (H/F) - DJIBOUTI (F/H)"]
    assert offers[0].url.startswith("https://www.michaelpageafrica.com/fr/job-detail/")
    assert "Permanent" in offers[0].summary


def test_michaelpage_broken():
    with pytest.raises(SourceParseError):
        MichaelPageSource(http=None).parse(BROKEN)


# -- BCIMR ---------------------------------------------------------------------
def test_bcimr_dedup_and_dates():
    offers = BCIMRSource(http=None).parse(fixture("bcimr_actualites.html"))
    assert [(o.title, o.published) for o in offers] == [
        ("Offre d’emploi Spécialiste Senior Trade Finance / Commerce International", date(2026, 11, 26)),
        ("Recrutement Data analyste", date(2026, 11, 1)),
    ]
    assert offers[1].url == "https://www.bcimr.dj/emplois/recrutement-data-analyste"


def test_bcimr_broken():
    with pytest.raises(SourceParseError):
        BCIMRSource(http=None).parse(BROKEN)


# -- Banque mondiale -----------------------------------------------------------
def test_worldbank():
    data = json.loads(fixture("worldbank_djibouti.json"))
    offers = WorldBankSource(http=None).parse(data)
    assert len(offers) == 21  # 50 avis dont 29 « Contract Award » ignorés
    assert not any("Contract Award" in o.title for o in offers)
    o = offers[0]
    assert o.url == "https://projects.worldbank.org/en/projects-operations/procurement-detail/OP00486048"
    assert o.published == date(2026, 12, 10) and o.deadline == date(2027, 1, 6)
    assert o.category == "appel_offres"


def test_worldbank_error_payload():
    with pytest.raises(SourceParseError):
        WorldBankSource(http=None).parse({"error": "x"})


# -- LesOpportunités -----------------------------------------------------------
def test_lesopportunites_feed():
    offers = LesOpportunitesSource(http=None).parse(fixture("lesopportunites_djibouti.xml"))
    assert len(offers) == 9  # 10 éléments dont 1 « autres-opportunites » ignoré
    assert all(o.category == "emploi" for o in offers)
    assert offers[0].published == date(2024, 12, 26)
    assert "utm_" not in offers[0].url and offers[0].url.endswith("-djibouti")


def test_lesopportunites_category_from_url():
    base = "https://www.lesopportunites.com/opportunite/djibouti/"
    assert _category(base + "appel-doffres/informatique/x/") == "appel_offres"
    assert _category(base + "avis-de-recrutement/x/y/") == "emploi"
    assert _category(base + "bourses/x/") is None
    assert _category("https://www.lesopportunites.com/pays/djibouti/") is None


def test_lesopportunites_broken():
    with pytest.raises(SourceParseError):
        LesOpportunitesSource(http=None).parse(b"pas du xml")


# -- BID -----------------------------------------------------------------------
def test_isdb_djibouti_active():
    offers = IsDBSource(http=None).parse(fixture("isdb_djibouti.html"))
    assert len(offers) == 2
    assert offers[0].title == "Travaux de restructuration et d’alignement du quartier Djebel – Voie L-R"
    assert offers[0].deadline == date(2026, 12, 30)
    assert offers[0].url.startswith("https://www.isdb.org/project-procurement/")


def test_isdb_ignores_closed_and_other_countries():
    assert IsDBSource(http=None).parse(fixture("isdb_all.html")) == []


def test_isdb_broken():
    with pytest.raises(SourceParseError):
        IsDBSource(http=None).parse(BROKEN)
