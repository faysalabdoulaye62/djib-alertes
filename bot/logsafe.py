"""Journalisation sûre pour des logs PUBLICS (GitHub Actions, dépôt public).

- Heures affichées en heure de Djibouti (UTC+3).
- Toute valeur secrète présente dans l'environnement (token Telegram, chat_id,
  adresse et mot de passe Gmail...) est remplacée par *** dans chaque ligne de
  log, quelle que soit son origine (message d'erreur d'une bibliothèque, etc.).
  GitHub masque déjà les secrets déclarés : ceci est une seconde barrière, qui
  protège aussi les variantes (mot de passe sans espaces, id du bot seul...).
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime

from .timeutil import DJIBOUTI_TZ

SECRET_ENV = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD",
              "RELIEFWEB_APPNAME")
# Motif générique de token Telegram, au cas où un autre token apparaîtrait.
_TOKEN_RE = re.compile(r"(?<!\d)\d{6,12}:[A-Za-z0-9_-]{30,}")


def secret_values(env: dict | None = None) -> list[str]:
    env = os.environ if env is None else env
    values: set[str] = set()
    for key in SECRET_ENV:
        v = (env.get(key) or "").strip()
        if len(v) < 4:
            continue
        values.update({v, v.replace(" ", "")})
        if key == "TELEGRAM_BOT_TOKEN" and ":" in v:
            values.add(v.split(":", 1)[1])  # partie secrète seule
        if key == "GMAIL_ADDRESS" and "@" in v:
            values.add(v.split("@", 1)[0])  # identifiant seul
    # les plus longues d'abord, pour ne pas laisser de morceaux
    return sorted((v for v in values if len(v) >= 4), key=len, reverse=True)


def redact(text: str, secrets: list[str]) -> str:
    for s in secrets:
        text = text.replace(s, "***")
    return _TOKEN_RE.sub("***", text)


class RedactingFormatter(logging.Formatter):
    def __init__(self, fmt: str, secrets: list[str]):
        super().__init__(fmt, datefmt="%d/%m %H:%M:%S")
        self.secrets = secrets

    def formatTime(self, record, datefmt=None):  # noqa: N802 (API logging)
        return datetime.fromtimestamp(record.created, DJIBOUTI_TZ).strftime(datefmt or self.datefmt)

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record), self.secrets)


def setup_logging(verbose: bool = False, timestamps: bool = False) -> None:
    fmt = "%(levelname)-7s %(name)s: %(message)s" if verbose else "%(message)s"
    if timestamps:
        fmt = "%(asctime)s " + fmt
    handler = logging.StreamHandler()
    handler.setFormatter(RedactingFormatter(fmt, secret_values()))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    if not verbose:
        logging.getLogger("urllib3").setLevel(logging.WARNING)
