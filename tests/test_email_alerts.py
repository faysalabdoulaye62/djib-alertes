"""Source email_alerts : faux serveur IMAP + e-mail construit sur le modèle des
alertes LinkedIn (aucune vraie alerte disponible : à remplacer par un .eml réel)."""

import imaplib
from email.message import EmailMessage

import pytest

from bot.sources.email_alerts import DEFAULT_SENDERS, EmailAlertsSource, EmailConfigError

ALERT_HTML = """<html><body>
<table><tr><td>
  <a href="https://www.linkedin.com/comm/jobs/view/4012345678/?trackingId=abc&amp;refId=x">Data Analyst</a>
  <p>Djibouti Telecom</p><p>Djibouti, Djibouti</p>
  <a href="https://www.linkedin.com/comm/jobs/view/4012345678/?trk=btn">Voir l’offre</a>
</td></tr>
<tr><td>
  <a href="https://www.linkedin.com/comm/jobs/view/4099999999/">Ingénieur réseau &amp; sécurité</a>
  <p>CAC International Bank · Djibouti</p><p>Candidature simplifiée</p>
</td></tr>
<tr><td><a href="https://www.linkedin.com/comm/jobs/search?keywords=data">Voir toutes les offres</a></td></tr>
</table></body></html>"""


def make_email(html=ALERT_HTML, sender="LinkedIn <jobalerts-noreply@linkedin.com>"):
    msg = EmailMessage()
    msg["From"] = sender
    msg["Subject"] = "« data » : 2 nouvelles offres"
    msg["Date"] = "Fri, 11 Dec 2026 08:00:00 +0300"
    msg.set_content("version texte")
    msg.add_alternative(html, subtype="html")
    return msg.as_bytes()


class FakeIMAP:
    def __init__(self, messages, fail_login=False):
        self.messages = messages
        self.fail_login = fail_login
        self.calls = []

    def login(self, user, pwd):
        self.calls.append(("login", user, pwd))
        if self.fail_login:
            raise imaplib.IMAP4.error("AUTHENTICATIONFAILED")

    def select(self, box, readonly=False):
        self.calls.append(("select", box, readonly))
        return "OK", [b"2"]

    def search(self, charset, *criteria):
        self.calls.append(("search",) + criteria)
        sender = criteria[1].strip('"')
        nums = [str(i + 1).encode() for i, m in enumerate(self.messages) if sender.encode() in m]
        return "OK", [b" ".join(nums)]

    def fetch(self, num, what):
        self.calls.append(("fetch", num, what))
        return "OK", [(b"1 (BODY[] {123}", self.messages[int(num) - 1]), b")"]

    def store(self, *a):  # ne doit jamais être appelé
        raise AssertionError("STORE interdit : lecture seule")

    def logout(self):
        self.calls.append(("logout",))


@pytest.fixture
def creds(monkeypatch):
    monkeypatch.setenv("GMAIL_ADDRESS", "moi@gmail.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "abcd efgh ijkl mnop")


def source(imap, options=None):
    src = EmailAlertsSource(http=None, options=options or {})
    src.imap_factory = lambda host: imap
    return src


def test_parses_linkedin_alert_read_only(creds):
    imap = FakeIMAP([make_email()])
    offers = source(imap).fetch()
    assert [o.title for o in offers] == ["Data Analyst", "Ingénieur réseau & sécurité"]
    o = offers[0]
    assert o.url == "https://www.linkedin.com/jobs/view/4012345678/"  # sans tracking
    assert o.org == "Djibouti Telecom"
    assert "Djibouti, Djibouti" in o.summary
    assert o.published.isoformat() == "2026-12-11"
    assert offers[1].org == "CAC International Bank"
    # lecture seule
    assert ("select", "INBOX", True) in imap.calls
    assert all(c[2] == "(BODY.PEEK[])" for c in imap.calls if c[0] == "fetch")
    assert ("login", "moi@gmail.com", "abcdefghijklmnop") in imap.calls  # espaces retirés
    assert imap.calls[-1] == ("logout",)


def test_same_job_in_two_emails_has_same_uid(creds):
    offers = source(FakeIMAP([make_email(), make_email()])).fetch()
    assert len({o.uid for o in offers}) == 2


def test_other_senders_ignored(creds):
    imap = FakeIMAP([make_email(sender="Spam <promo@example.com>")])
    assert source(imap).fetch() == []


def test_missing_credentials(monkeypatch):
    monkeypatch.delenv("GMAIL_ADDRESS", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)
    with pytest.raises(EmailConfigError):
        source(FakeIMAP([])).fetch()


def test_login_refused_message_and_logout(creds):
    imap = FakeIMAP([], fail_login=True)
    with pytest.raises(EmailConfigError, match="refusée"):
        source(imap).fetch()
    assert imap.calls[-1] == ("logout",)


def test_custom_sender_from_config(creds):
    html = '<a href="https://emploi.example.dj/offre/77">Statisticien</a><p>INSTAD</p><p>Djibouti</p>'
    sender = {"from": "alertes@example.dj", "link_pattern": r"example\.dj/offre/(\d+)",
              "url_template": "https://emploi.example.dj/offre/{id}", "label": "Example"}
    imap = FakeIMAP([make_email(html, sender="Alertes <alertes@example.dj>")])
    [o] = source(imap, {"senders": [sender]}).fetch()
    assert o.title == "Statisticien" and o.url == "https://emploi.example.dj/offre/77"


def test_default_senders_are_linkedin():
    assert all("linkedin.com" in s["from"] for s in DEFAULT_SENDERS)
