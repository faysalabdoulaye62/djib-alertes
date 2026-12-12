from datetime import date

import requests

from bot.models import Offer
from bot.notifier import (
    TelegramNotifier,
    chat_ids_from_updates,
    format_offer,
    format_recap,
    split_message,
)

TOKEN = "123456:SECRET-TOKEN"


class FakeResp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


class FakeSession:
    """Simule l'API Telegram. `responses` : liste de dicts renvoyés dans l'ordre
    (puis {"ok": True})."""

    def __init__(self, responses=None, exc=None):
        self.calls = []
        self.responses = list(responses or [])
        self.exc = exc

    def post(self, url, json=None, timeout=None):
        self.calls.append((url, json))
        if self.exc:
            raise self.exc
        return FakeResp(self.responses.pop(0) if self.responses else {"ok": True, "result": {}})


def notifier(session, **kw):
    return TelegramNotifier(TOKEN, "42", session=session, sleep=lambda s: None, **kw)


def mk(n, category="emploi", **kw):
    return Offer(title=f"Offre {n}", url=f"https://x.dj/{n}", source="src", category=category, **kw)


def test_format_offer_full():
    o = Offer(title="Analyste Data <Marketing> & co", url="https://x.dj/a?b=1&c=2", source="goafrica",
              category="emploi", org="BCIMR", published=date(2026, 12, 12), deadline=date(2026, 12, 31))
    msg = format_offer(o, "GoAfricaOnline")
    assert msg == (
        "🆕 <b>[EMPLOI] Analyste Data &lt;Marketing&gt; &amp; co</b>\n"
        "🏢 BCIMR\n"
        "📍 Source : GoAfricaOnline\n"
        "📅 Publiée : 12/12/2026 · ⏳ Limite : 31/12/2026\n"
        "🔗 https://x.dj/a?b=1&amp;c=2"
    )


def test_format_tender_minimal():
    msg = format_offer(mk(1, category="appel_offres"))
    assert msg.startswith("📑 <b>[APPEL D'OFFRES] Offre 1</b>")
    assert "🏢" not in msg and "📅" not in msg


def test_split_message():
    text = "\n".join(f"ligne {i:04d} " + "x" * 90 for i in range(200))
    chunks = split_message(text, limit=1000)
    assert all(len(c) <= 1000 for c in chunks)
    assert "\n".join(chunks) == text
    assert split_message("x" * 2500, limit=1000) == ["x" * 1000, "x" * 1000, "x" * 500]


def test_send_uses_html_and_chat_id():
    s = FakeSession()
    assert notifier(s).send("<b>hello</b>")
    url, payload = s.calls[0]
    assert url.endswith("/sendMessage")
    assert payload["parse_mode"] == "HTML"
    assert payload["chat_id"] == "42"


def test_send_offers_under_limit():
    s = FakeSession()
    sent = notifier(s).send_offers([mk(i) for i in range(3)], max_messages=20)
    assert len(sent) == 3 and len(s.calls) == 3


def test_send_offers_over_limit_groups_the_rest():
    s = FakeSession()
    offers = [mk(i) for i in range(25)]
    sent = notifier(s).send_offers(offers, max_messages=20)
    assert len(sent) == 25
    assert len(s.calls) == 20  # 19 individuels + 1 récapitulatif
    recap = s.calls[-1][1]["text"]
    assert recap.startswith("📋 <b>6 autres nouvelles offres</b>")
    assert '<a href="https://x.dj/24">Offre 24</a>' in recap


def test_long_recap_is_split():
    offers = [mk(i) for i in range(200)]
    s = FakeSession()
    notifier(s).send(format_recap(offers))
    assert len(s.calls) > 1
    assert all(len(c[1]["text"]) <= 4000 for c in s.calls)


def test_flood_429_is_retried():
    s = FakeSession([{"ok": False, "error_code": 429, "description": "Too Many Requests",
                      "parameters": {"retry_after": 3}}])
    slept = []
    n = TelegramNotifier(TOKEN, "42", session=s, sleep=slept.append)
    assert n.send("x")
    assert len(s.calls) == 2 and 3.5 in slept


def test_throttle_between_messages():
    s = FakeSession()
    slept = []
    n = TelegramNotifier(TOKEN, "42", session=s, sleep=slept.append, clock=lambda: 100.0)
    n.send("a")
    n.send("b")
    assert slept == [1.1]


def test_failed_send_returns_false_and_hides_token(caplog):
    s = FakeSession(exc=requests.ConnectionError(f"https://api.telegram.org/bot{TOKEN}/sendMessage failed"))
    n = notifier(s)
    assert n.send("x") is False
    assert n.send_offers([mk(1)]) == []
    assert TOKEN not in caplog.text
    assert "***" in caplog.text


def test_api_error_not_ok():
    s = FakeSession([{"ok": False, "error_code": 400, "description": "chat not found"}])
    assert notifier(s).send("x") is False


def test_dry_run_sends_nothing():
    s = FakeSession()
    printed = []
    n = TelegramNotifier(TOKEN, "42", session=s, dry_run=True, out=printed.append)
    assert n.send_offers([mk(1)]) == [mk(1)]
    assert s.calls == []
    assert "Offre 1" in printed[0] and "<b>" not in printed[0]


def test_chat_ids_from_updates():
    updates = [
        {"message": {"chat": {"id": 987, "type": "private", "first_name": "Ali"}}},
        {"my_chat_member": {"chat": {"id": -100123, "type": "channel", "title": "Alertes"}}},
    ]
    assert chat_ids_from_updates(updates) == {"987": "private — Ali", "-100123": "channel — Alertes"}


def test_html_escaped_everywhere():
    o = Offer(title="R&D <Senior>", url='https://x.dj/o?a=1&b=<2>"', source="src",
              category="emploi", org="Lab <R&D> & Co")
    msg = format_offer(o, "Site <A&B>")
    assert "R&amp;D &lt;Senior&gt;" in msg
    assert "Lab &lt;R&amp;D&gt; &amp; Co" in msg
    assert "Site &lt;A&amp;B&gt;" in msg
    assert "a=1&amp;b=&lt;2&gt;" in msg
    assert "<Senior>" not in msg and "R&D" not in msg
    recap = format_recap([o], {"src": "Site <A&B>"})
    assert "R&amp;D &lt;Senior&gt;" in recap and "<Senior>" not in recap
    assert 'href="https://x.dj/o?a=1&amp;b=&lt;2&gt;&quot;"' in recap
    # seules nos propres balises restent
    import re
    assert set(re.findall(r"</?([a-z]+)", msg)) == {"b"}
    assert set(re.findall(r"</?([a-z]+)", recap)) == {"b", "a", "i"}


def test_last_error_kept_on_failure():
    s = FakeSession([{"ok": False, "error_code": 400, "description": "Bad Request: can't parse entities"}])
    n = notifier(s)
    assert n.send("x") is False
    assert "can't parse entities" in n.last_error


def test_recap_does_not_repeat_org_equal_to_source():
    o = Offer(title="T", url="https://x.dj", source="isdb", category="appel_offres",
              org="Banque Islamique de Développement")
    recap = format_recap([o], {"isdb": "Banque Islamique de Développement"})
    assert recap.count("Banque Islamique") == 1
