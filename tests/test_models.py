from datetime import date

import pytest

from bot.models import Offer, make_uid, normalize_url


def test_normalize_url():
    a = normalize_url("http://www.Example.org/offres/12/?utm_source=fb&b=2&a=1#top")
    b = normalize_url("https://example.org/offres/12?a=1&b=2")
    assert a == b == "https://example.org/offres/12?a=1&b=2"


def test_uid_stable_and_source_dependent():
    assert make_uid("s1", "https://x.dj/a") == make_uid("s1", "https://x.dj/a/")
    assert make_uid("s1", "https://x.dj/a") != make_uid("s2", "https://x.dj/a")


def test_uid_without_reliable_url_uses_title_and_date():
    o1 = Offer(title="Poste A", url="https://x.dj/liste", source="s", category="emploi",
               published=date(2026, 1, 1), url_is_stable=False)
    o2 = Offer(title="Poste  A ", url="https://x.dj/liste?page=2", source="s", category="emploi",
               published=date(2026, 1, 1), url_is_stable=False)
    o3 = Offer(title="Poste B", url="https://x.dj/liste", source="s", category="emploi",
               published=date(2026, 1, 1), url_is_stable=False)
    assert o1.uid == o2.uid != o3.uid


def test_offer_validation_and_cleanup():
    o = Offer(title="  Analyste\n  data ", url="https://x.dj", source="s", category="emploi", org="  ")
    assert o.title == "Analyste data"
    assert o.org is None
    with pytest.raises(ValueError):
        Offer(title="x", url="u", source="s", category="autre")
    with pytest.raises(ValueError):
        Offer(title="  ", url="u", source="s", category="emploi")
