"""Fuseau horaire de Djibouti, masquage des secrets dans les logs publics,
sources optionnelles ignorées sans erreur."""

import logging
from datetime import datetime, timezone

from bot import timeutil
from bot.logsafe import RedactingFormatter, redact, secret_values
from bot.sources import build_sources
from bot.sources.base import HttpClient

# Faux token construit à l'exécution : le fichier ne contient aucune chaîne
# ressemblant à un vrai token (évite les alertes des scanners de secrets).
FAKE_SECRET = "AAH_" + "abcdefghijklmnopqrstuvwxyz" + "012345"
FAKE_TOKEN = "1234567890" + ":" + FAKE_SECRET

ENV = {
    "TELEGRAM_BOT_TOKEN": FAKE_TOKEN,
    "TELEGRAM_CHAT_ID": "987654321",
    "GMAIL_ADDRESS": "quelquun@gmail.com",
    "GMAIL_APP_PASSWORD": "abcd efgh ijkl mnop",
}


def test_djibouti_time():
    utc = datetime(2026, 12, 12, 22, 30, tzinfo=timezone.utc)
    assert timeutil.to_djibouti(utc).strftime("%d/%m %H:%M") == "13/12 01:30"  # change de jour
    assert timeutil.fmt("2026-12-12T14:52:55+00:00") == "12/12/2026 17:52"
    assert timeutil.fmt(None) == "—"
    assert timeutil.now().utcoffset().total_seconds() == 3 * 3600


def test_redact_all_secret_forms():
    secrets = secret_values(ENV)
    text = (f"token {FAKE_TOKEN} / {FAKE_SECRET} "
            "chat 987654321 mail quelquun@gmail.com user quelquun "
            "pwd abcd efgh ijkl mnop / abcdefghijklmnop")
    out = redact(text, secrets)
    for v in ["AAH_", "987654321", "quelquun", "abcd efgh", "abcdefghijklmnop", "gmail.com"]:
        assert v not in out, v
    # un token Telegram inconnu est aussi masqué
    assert "***" in redact("https://api.telegram.org/bot5555555" + ":" + "B" * 34 + "/x", [])


def test_formatter_masks_and_uses_djibouti_time():
    f = RedactingFormatter("%(asctime)s %(message)s", secret_values(ENV))
    rec = logging.LogRecord("x", logging.ERROR, "", 0, "envoi à %s refusé", ("987654321",), None)
    rec.created = datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc).timestamp()
    assert f.format(rec) == "12/12 12:00:00 envoi à *** refusé"


def test_empty_secrets_are_ignored():
    assert secret_values({"TELEGRAM_CHAT_ID": "", "GMAIL_ADDRESS": " "}) == []


def test_email_source_skipped_without_credentials(monkeypatch, caplog):
    monkeypatch.delenv("GMAIL_ADDRESS", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)
    http = HttpClient(session=type("S", (), {"headers": {}})())
    cfg = {"sources": {"email_alerts": {"enabled": True}, "demo": {"enabled": True}}}
    with caplog.at_level(logging.INFO):
        sources = build_sources(cfg, http)
    assert [s.name for s in sources] == ["demo"]
    assert "ignorée" in caplog.text


def test_email_source_kept_with_credentials(monkeypatch):
    monkeypatch.setenv("GMAIL_ADDRESS", "a@gmail.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "x" * 16)
    http = HttpClient(session=type("S", (), {"headers": {}})())
    assert [s.name for s in build_sources({"sources": {"email_alerts": {"enabled": True}}}, http)] == ["email_alerts"]
