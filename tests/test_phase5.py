"""Phase 5 : résumé quotidien, commandes Telegram, pause, migration de la base."""

import logging
import sqlite3
from datetime import datetime, timedelta

import pytest

from bot import timeutil
from bot.commands import COMMANDS, CommandProcessor
from bot.filters import build_filters
from bot.models import Offer
from bot.runner import run
from bot.storage import NOTIFIED, PAUSED, REJECTED, Storage
from bot.summary import build_summary, maybe_send_summary

TZ = timeutil.DJIBOUTI_TZ
CHAT = "1111"
SOURCES = [("a", "Source A"), ("b", "Source B")]
CONFIG = {
    "daily_summary": {"enabled": True, "hour": 8},
    "categories": {
        "emploi": {"keywords": ["data", {"keyword": "banque", "title_only": True}], "exclude": ["stage"]},
        "appel_offres": {"match_all": True},
    },
}


def dj(h, m=0, day=13):
    return datetime(2026, 12, day, h, m, tzinfo=TZ)


def offer(n, cat="emploi", src="a"):
    return Offer(title=f"Offre data {n}", url=f"https://x.dj/{src}/{n}", source=src, category=cat)


class FakeTelegram:
    """Simule la Bot API : file d'updates, messages envoyés, appels reçus."""

    def __init__(self, updates=None, fail_send=False):
        self.chat_id = CHAT
        self.updates = list(updates or [])
        self.sent = []
        self.calls = []
        self.fail_send = fail_send

    def call(self, method, payload=None):
        self.calls.append((method, payload))
        if method == "getUpdates":
            return {"ok": True, "result": [u for u in self.updates if u["update_id"] >= payload["offset"]]}
        return {"ok": True, "result": True}

    def send(self, text):
        if self.fail_send:
            return False
        self.sent.append(text)
        return True

    def send_offers(self, offers, labels=None, max_messages=20):
        self.sent.extend(o.title for o in offers)
        return list(offers)


def update(uid, text, chat=CHAT, when=None):
    when = when or dj(9)
    return {"update_id": uid, "message": {"chat": {"id": int(chat)}, "text": text,
                                          "date": int(when.timestamp())}}


@pytest.fixture
def st(tmp_path):
    with Storage(tmp_path / "seen.db") as s:
        yield s


# ---------------------------------------------------------------- résumé ----
def test_summary_not_before_hour(st):
    tg = FakeTelegram()
    assert maybe_send_summary(st, tg, SOURCES, CONFIG, now=dj(7, 59)) is False
    assert tg.sent == []


def test_summary_after_hour_once_per_day(st):
    tg = FakeTelegram()
    assert maybe_send_summary(st, tg, SOURCES, CONFIG, now=dj(8, 0)) is True
    assert maybe_send_summary(st, tg, SOURCES, CONFIG, now=dj(8, 30)) is False  # déjà envoyé
    assert maybe_send_summary(st, tg, SOURCES, CONFIG, now=dj(23, 59)) is False
    assert maybe_send_summary(st, tg, SOURCES, CONFIG, now=dj(8, 5, day=14)) is True  # lendemain
    assert len(tg.sent) == 2


def test_summary_late_run_still_sends(st):
    """GitHub a sauté les passages de 8 h : le résumé part au 1er passage suivant."""
    tg = FakeTelegram()
    assert maybe_send_summary(st, tg, SOURCES, CONFIG, now=dj(13, 47)) is True


def test_summary_failed_send_is_retried(st):
    assert maybe_send_summary(st, FakeTelegram(fail_send=True), SOURCES, CONFIG, now=dj(9)) is False
    assert maybe_send_summary(st, FakeTelegram(), SOURCES, CONFIG, now=dj(9, 30)) is True


def test_summary_disabled(st):
    cfg = {"daily_summary": {"enabled": False, "hour": 8}}
    assert maybe_send_summary(st, FakeTelegram(), SOURCES, cfg, now=dj(9)) is False


def test_summary_empty_day(st):
    st.record_success("a", 3)
    st.record_success("b", 3)
    msg = build_summary(st, SOURCES, timeutil.now())
    assert "Aucune nouvelle offre ces dernières 24 h, 2 sources surveillées ✅" in msg


def test_summary_content(st):
    st.mark_seen_many([offer(i) for i in range(17)], outcome=NOTIFIED, notified=True)
    st.mark_seen_many([offer(100, "appel_offres")], outcome=NOTIFIED, notified=True)
    st.mark_seen_many([offer(200), offer(201)], outcome=REJECTED)
    st.record_success("a", 3)
    st.record_failure("b", "HTTP 403")
    msg = build_summary(st, SOURCES, timeutil.now())
    assert "18 offre(s) notifiée(s)" in msg
    assert "💼 Emploi : 17" in msg and "📑 Appels d'offres : 1" in msg
    assert "2 offre(s) vue(s) mais écartée(s)" in msg
    assert msg.count("• <a href=") == 15 and "… et 3 autres" in msg
    assert "✅ Source A" in msg and "⚠️ Source B — en panne depuis le" in msg


def test_summary_mentions_pause(st):
    st.set_paused(True)
    assert "⏸️" in build_summary(st, SOURCES, timeutil.now())


# -------------------------------------------------------------- commandes ----
def proc(st, tg, now=None):
    return CommandProcessor(st, tg, CONFIG, SOURCES, now=now or dj(9, 30))


def test_only_authorized_chat_is_answered(st, caplog):
    tg = FakeTelegram([update(1, "/stats", chat="9999"), update(2, "/stats texte secret", chat="9999")])
    with caplog.at_level(logging.DEBUG):
        assert proc(st, tg).process() == 0
    assert tg.sent == []
    assert "secret" not in caplog.text and "9999" not in caplog.text
    assert st.get_meta("last_update_id") == "2"  # consommés quand même


def test_update_id_never_processed_twice(st):
    tg = FakeTelegram([update(10, "/aide"), update(11, "/stats")])
    assert proc(st, tg).process() == 2
    assert proc(st, tg).process() == 0  # même file d'attente : rien de nouveau
    assert len(tg.sent) == 2
    offsets = [p["offset"] for m, p in tg.calls if m == "getUpdates"]
    assert offsets[0] == 1 and offsets[-1] == 12


def test_old_commands_ignored(st):
    tg = FakeTelegram([update(5, "/stats", when=dj(9) - timedelta(hours=25))])
    assert proc(st, tg, now=dj(9)).process() == 0
    assert tg.sent == [] and st.get_meta("last_update_id") == "5"


def test_unknown_command_and_text_get_help(st):
    tg = FakeTelegram([update(1, "/inconnue"), update(2, "bonjour"), update(3, "/aide@Djib_alertes_bot")])
    proc(st, tg).process()
    assert len(tg.sent) == 3 and all("Commandes disponibles" in m for m in tg.sent)


def test_pause_and_resume_commands_affect_runner(st):
    flt = build_filters(CONFIG)

    class Src:
        name, label, method, options = "a", "Source A", "test", {}
        offers = [offer(0)]

        def fetch(self):
            return list(self.offers)

    src = Src()
    tg = FakeTelegram([update(1, "/pause")])
    proc(st, tg).process()
    assert st.paused and "en pause" in tg.sent[-1]

    run([src], st, tg, flt)  # seed
    src.offers = [offer(0), offer(1)]
    run([src], st, tg, flt, paused=st.paused)
    assert "Offre data 1" not in tg.sent  # pas notifiée...
    assert st.is_seen(offer(1).uid)  # ...mais mémorisée
    assert st.count_outcomes().get(PAUSED) == 1

    tg.updates.append(update(2, "/reprendre"))
    proc(st, tg).process()
    assert not st.paused and "réactivées" in tg.sent[-1]
    src.offers = [offer(0), offer(1), offer(2)]
    run([src], st, tg, flt, paused=st.paused)
    assert "Offre data 2" in tg.sent and "Offre data 1" not in tg.sent  # rien de renvoyé


def test_stats_sources_recentes_motscles(st):
    st.mark_seen_many([offer(1)], outcome=NOTIFIED, notified=True)
    st.mark_seen_many([offer(2), offer(3)], outcome=REJECTED)
    st.record_success("a", 3)
    p = proc(st, FakeTelegram(), now=timeutil.now())
    stats = p.cmd_stats()
    assert "3 vue(s) · 1 notifiée(s) · 2 écartée(s)" in stats
    sources = p.cmd_sources()
    assert "✅ Source A" in sources and "Source B" in sources
    assert "Offre data 1" in p.cmd_recentes()
    kw = p.cmd_motscles()
    assert "banque (titre)" in kw and "exclus : stage" in kw and "tout (match_all)" in kw


def test_menu_registered_once(st):
    tg = FakeTelegram()
    proc(st, tg).ensure_menu()
    proc(st, tg).ensure_menu()
    calls = [p for m, p in tg.calls if m == "setMyCommands"]
    assert len(calls) == 1
    assert [c["command"] for c in calls[0]["commands"]] == [c for c, _ in COMMANDS]
    assert all(c.isascii() and c.islower() for c, _ in COMMANDS)  # contrainte Telegram


# -------------------------------------------------------------- migration ----
def test_old_database_is_migrated(tmp_path):
    db = tmp_path / "old.db"
    c = sqlite3.connect(db)
    c.executescript("""
        CREATE TABLE seen (uid TEXT PRIMARY KEY, source TEXT NOT NULL, category TEXT, title TEXT,
                           url TEXT, first_seen TEXT NOT NULL, notified INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE source_status (source TEXT PRIMARY KEY, seeded INTEGER NOT NULL DEFAULT 0,
            consecutive_failures INTEGER NOT NULL DEFAULT 0, alert_sent INTEGER NOT NULL DEFAULT 0,
            last_error TEXT, last_success TEXT, last_failure TEXT, last_count INTEGER);
        INSERT INTO seen VALUES ('u1', 's', 'emploi', 'A', 'https://a', '2026-12-12T10:00:00+00:00', 1);
        INSERT INTO seen VALUES ('u2', 's', 'emploi', 'B', 'https://b', '2026-12-12T10:00:00+00:00', 0);
    """)
    c.commit()
    c.close()
    with Storage(db) as s:
        assert s.count_outcomes() == {"notified": 1, "seed": 1}
        assert s.record_failure("s", "x") == 1
        assert s.source_status("s")["failing_since"]
