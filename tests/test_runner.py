"""Tests de bout en bout de la chaîne : sources factices, Telegram simulé, vraie base SQLite."""

import pytest

from bot.filters import build_filters
from bot.models import Offer
from bot.runner import run
from bot.sources.base import Source
from bot.storage import Storage

CONFIG = {
    "categories": {
        "emploi": {"enabled": True, "keywords": ["data", "informatique"], "exclude": ["stage"]},
        "appel_offres": {"enabled": True, "keywords": ["logiciel"]},
    }
}


class FakeSource(Source):
    name = "fake"
    label = "Fausse source"
    category = "emploi"

    def __init__(self, offers=None, error=None, name=None):
        super().__init__(http=None)
        self.offers = offers or []
        self.error = error
        if name:
            self.name = name
            self.label = name.upper()

    def fetch(self):
        if self.error:
            raise self.error
        return list(self.offers)


class FakeNotifier:
    def __init__(self, fail=False):
        self.messages = []
        self.offers = []
        self.fail = fail

    def send(self, text):
        if self.fail:
            return False
        self.messages.append(text)
        return True

    def send_offers(self, offers, labels=None, max_messages=20):
        if self.fail:
            return []
        self.offers.extend(offers)
        return list(offers)


def mk(title, n, source="fake", category="emploi"):
    return Offer(title=title, url=f"https://x.dj/{source}/{n}", source=source, category=category)


@pytest.fixture
def storage(tmp_path):
    with Storage(tmp_path / "seen.db") as st:
        yield st


def go(sources, storage, notifier, **kw):
    return run(sources, storage, notifier, build_filters(CONFIG), **kw)


def test_first_run_auto_seeds_without_notifying(storage):
    src = FakeSource([mk("Data analyst", 1), mk("Chauffeur", 2)])
    n = FakeNotifier()
    report = go([src], storage, n)
    assert n.offers == [] and n.messages == []
    assert report.results[0].seeded
    assert storage.is_seeded("fake") and storage.count_seen() == 2


def test_only_new_matching_offers_notified_and_no_duplicates(storage):
    n = FakeNotifier()
    go([FakeSource([mk("Data analyst", 1)])], storage, n)  # seed auto
    offers = [mk("Data analyst", 1), mk("Ingénieur informatique", 2), mk("Chauffeur", 3),
              mk("Stage data", 4), mk("Ingénieur informatique", 2)]
    go([FakeSource(offers)], storage, n)
    assert [o.title for o in n.offers] == ["Ingénieur informatique"]
    # 2e lancement : plus rien
    go([FakeSource(offers)], storage, n)
    assert len(n.offers) == 1
    # les offres non retenues sont quand même mémorisées
    assert storage.is_seen(mk("Chauffeur", 3).uid)


def test_explicit_seed_mode(storage):
    n = FakeNotifier()
    go([FakeSource([mk("Data", 1)])], storage, n)
    go([FakeSource([mk("Data", 1), mk("Data 2", 2)])], storage, n, seed=True)
    assert n.offers == []
    assert storage.is_seen(mk("Data 2", 2).uid)


def test_new_source_is_seeded_while_old_one_notifies(storage):
    n = FakeNotifier()
    go([FakeSource([mk("Data", 1, "a")], name="a")], storage, n)
    a =FakeSource([mk("Data", 1, "a"), mk("Data bis", 2, "a")], name="a")
    b = FakeSource([mk("Data b", 1, "b")], name="b")  # nouvelle source
    go([a, b], storage, n)
    assert [o.title for o in n.offers] == ["Data bis"]
    assert storage.is_seeded("b")


def test_empty_source_is_seeded_so_first_real_offer_is_notified(storage):
    go([FakeSource([])], storage, FakeNotifier())
    assert storage.is_seeded("fake")
    n = FakeNotifier()
    go([FakeSource([mk("Data", 1)])], storage, n)
    assert [o.title for o in n.offers] == ["Data"]


def test_failing_source_does_not_block_others_and_alerts_once(storage):
    n = FakeNotifier()
    ok = FakeSource([mk("Data", 1, "ok")], name="ok")
    go([ok], storage, n)  # seed
    for i in range(5):
        ok = FakeSource([mk("Data", 1, "ok"), mk(f"Data new {i}", 10 + i, "ok")], name="ok")
        bad = FakeSource(error=RuntimeError("HTTP 500"), name="bad")
        report = go([bad, ok], storage, n)
        assert report.results[1].ok
    assert len(n.offers) == 5  # la bonne source a continué à notifier
    alerts = [m for m in n.messages if "en panne" in m]
    assert len(alerts) == 1 and "BAD" in alerts[0]
    # rétablissement
    go([FakeSource([mk("x", 1, "bad")], name="bad")], storage, n)
    assert any("rétablie" in m for m in n.messages)


def test_unsent_offers_are_retried_next_run(storage):
    go([FakeSource([mk("Data", 1)])], storage, FakeNotifier())
    offers = [mk("Data", 1), mk("Data 2", 2)]
    go([FakeSource(offers)], storage, FakeNotifier(fail=True))
    assert not storage.is_seen(mk("Data 2", 2).uid)
    n = FakeNotifier()
    go([FakeSource(offers)], storage, n)
    assert [o.title for o in n.offers] == ["Data 2"]


def test_disabled_category_is_not_notified(storage):
    cfg = {"categories": {"emploi": {"enabled": False, "match_all": True}}}
    go([FakeSource([mk("Data", 1)])], storage, FakeNotifier())
    n = FakeNotifier()
    run([FakeSource([mk("Data", 1), mk("Data 2", 2)])], storage, n, build_filters(cfg))
    assert n.offers == []


def test_ignore_seen_treats_everything_as_new(storage):
    go([FakeSource([mk("Data", 1)])], storage, FakeNotifier())
    n = FakeNotifier()
    go([FakeSource([mk("Data", 1), mk("Chauffeur", 2)])], storage, n, ignore_seen=True)
    assert [o.title for o in n.offers] == ["Data"]


class PartialNotifier(FakeNotifier):
    """Échoue toujours pour les offres dont le titre contient « KO »."""

    last_error = "400: Bad Request"

    def send_offers(self, offers, labels=None, max_messages=20):
        ok = [o for o in offers if "KO" not in o.title]
        self.offers.extend(ok)
        return ok


def test_offer_abandoned_after_three_send_failures(storage):
    go([FakeSource([mk("Data", 1)])], storage, FakeNotifier())  # seed
    offers = [mk("Data", 1), mk("Data KO", 2), mk("Data OK", 3)]
    n = PartialNotifier()
    reports = [go([FakeSource(offers)], storage, n) for _ in range(4)]
    assert [o.title for o in n.offers] == ["Data OK"]  # envoyée une seule fois
    ko = mk("Data KO", 2)
    assert [len(r.to_notify) for r in reports] == [2, 1, 1, 0]  # 3 essais puis abandon
    assert reports[2].abandoned == [ko]
    assert storage.is_seen(ko.uid)


def test_send_failure_counter_reset_on_success(storage):
    go([FakeSource([mk("Data", 1)])], storage, FakeNotifier())
    offers = [mk("Data", 1), mk("Data 2", 2)]
    go([FakeSource(offers)], storage, FakeNotifier(fail=True))
    go([FakeSource(offers)], storage, FakeNotifier(fail=True))
    n = FakeNotifier()
    go([FakeSource(offers)], storage, n)
    assert [o.title for o in n.offers] == ["Data 2"]
    assert storage.conn.execute("SELECT COUNT(*) FROM send_failures").fetchone()[0] == 0


def test_skip_keywords_source_option_keeps_exclude(storage):
    src = FakeSource([mk("x", 0)])
    src.options = {"skip_keywords": True}
    go([src], storage, FakeNotifier())  # seed
    src.offers = [mk("Comptable", 1), mk("Stage comptable", 2)]
    n = FakeNotifier()
    go([src], storage, n)
    assert [o.title for o in n.offers] == ["Comptable"]  # « stage » reste exclu


def test_expired_deadline_not_notified(storage):
    from datetime import date
    go([FakeSource([mk("x", 0)])], storage, FakeNotifier())
    old = Offer(title="Data expirée", url="https://x.dj/old", source="fake", category="emploi",
                deadline=date(2026, 10, 14))
    ok = Offer(title="Data valide", url="https://x.dj/ok", source="fake", category="emploi",
               deadline=date(2026, 12, 12))  # le jour même : encore valable
    n = FakeNotifier()
    go([FakeSource([old, ok])], storage, n, today=date(2026, 12, 12))
    assert [o.title for o in n.offers] == ["Data valide"]
    assert storage.is_seen(old.uid)  # mémorisée : jamais renotifiée
