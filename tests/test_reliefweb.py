from datetime import date
from pathlib import Path

import pytest

from bot.models import make_uid
from bot.sources.base import SourceParseError
from bot.sources.reliefweb import ReliefWebSource

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def src():
    return ReliefWebSource(http=None)


def test_html_list_page(src):
    offers = src.parse_html((FIX / "reliefweb_jobs_list.html").read_bytes())
    assert len(offers) == 20
    o = offers[0]
    assert o.title == "ANIMATRICE OU ANIMATEUR DE SENSIBILISATION - RÉGION AUVERGNE-RHÔNE-ALPES"
    assert o.url == ("https://reliefweb.int/job/4242442/"
                     "animatrice-ou-animateur-de-sensibilisation-region-auvergne-rhone-alpes")
    assert o.org == "ACF"
    assert o.published == date(2026, 12, 12)
    assert o.deadline == date(2027, 1, 10)
    assert o.summary == "Pays : France"
    assert o.category == "emploi" and o.source == "reliefweb"
    assert o.uid == make_uid("reliefweb", "https://reliefweb.int/job/4242442")
    assert len({x.uid for x in offers}) == 20
    assert all(x.url.startswith("https://reliefweb.int/job/") for x in offers)


def test_html_djibouti_empty_page(src):
    assert src.parse_html((FIX / "reliefweb_jobs_djibouti_empty.html").read_bytes()) == []


def test_html_unknown_structure_raises(src):
    with pytest.raises(SourceParseError):
        src.parse_html(b"<html><body><h1>Maintenance</h1></body></html>")
    with pytest.raises(SourceParseError):
        src.parse_html(b'<html><body><section id="river-list"></section></body></html>')


# Réponse construite d'après la documentation de l'API v2 (apidoc.reliefweb.int) :
# pas de fixture réelle possible sans appname approuvé.
API_SAMPLE = {
    "totalCount": 1,
    "data": [{
        "id": "4242442",
        "fields": {
            "title": "Data Analyst",
            "url_alias": "https://reliefweb.int/job/4242442/data-analyst",
            "date": {"created": "2026-12-12T03:16:00+00:00", "closing": "2027-01-10T00:00:00+00:00"},
            "source": [{"name": "World Food Programme", "shortname": "WFP"}],
            "country": [{"name": "Djibouti"}],
        },
    }],
}


def test_api_parsing_same_uid_as_html(src):
    [o] = src.parse_api(API_SAMPLE)
    assert o.title == "Data Analyst" and o.org == "WFP"
    assert o.published == date(2026, 12, 12) and o.deadline == date(2027, 1, 10)
    assert o.uid == make_uid("reliefweb", "https://reliefweb.int/job/4242442")


def test_api_error_payload_raises(src):
    with pytest.raises(SourceParseError):
        src.parse_api({"status": 403, "error": {"message": "not approved"}})


def test_mode_selection(monkeypatch):
    monkeypatch.delenv("RELIEFWEB_APPNAME", raising=False)
    assert ReliefWebSource(http=None).appname == ""
    monkeypatch.setenv("RELIEFWEB_APPNAME", "mon-app")
    assert ReliefWebSource(http=None).appname == "mon-app"
