"""Alertes emploi reçues par e-mail (LinkedIn...) lues dans Gmail par IMAP.

LECTURE SEULE : la boîte est ouverte avec `readonly=True` et les messages
sont lus avec BODY.PEEK[] -> aucun message n'est marqué comme lu, déplacé ou
supprimé. Identifiants dans .env (ou secrets GitHub) :
    GMAIL_ADDRESS=vous@gmail.com
    GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx   (mot de passe d'application)

On ne se connecte jamais à LinkedIn : on lit uniquement les e-mails d'alerte
que LinkedIn vous envoie, et on en extrait les liens d'offres.

config.yaml :
    email_alerts:
      enabled: true
      days: 7                     # fenêtre de recherche
      senders:
        - from: jobalerts-noreply@linkedin.com
          link_pattern: 'linkedin\\.com/(?:comm/)?jobs/view/(\\d+)'
          url_template: 'https://www.linkedin.com/jobs/view/{id}/'
          label: LinkedIn
"""

from __future__ import annotations

import email
import imaplib
import os
import re
from datetime import timedelta
from email.header import decode_header, make_header
from email.message import Message
from email.utils import parsedate_to_datetime
from typing import Callable

from bs4 import BeautifulSoup

from .. import timeutil
from ..models import Offer
from . import register
from .base import Source, SourceParseError
from .utils import clean

IMAP_HOST = "imap.gmail.com"

DEFAULT_SENDERS = [
    {
        "from": "jobalerts-noreply@linkedin.com",
        "link_pattern": r"linkedin\.com/(?:comm/)?jobs/view/(\d+)",
        "url_template": "https://www.linkedin.com/jobs/view/{id}/",
        "label": "LinkedIn",
    },
    {
        "from": "jobs-noreply@linkedin.com",
        "link_pattern": r"linkedin\.com/(?:comm/)?jobs/view/(\d+)",
        "url_template": "https://www.linkedin.com/jobs/view/{id}/",
        "label": "LinkedIn",
    },
]

# Textes de liens qui ne sont pas des titres d'offres.
_GENERIC_LINK_TEXT = re.compile(
    r"^(voir|view|apply|postuler|candidature|see|en savoir|plus|more|\d+\s+(new\s+)?jobs?|"
    r"voir l.offre|view job|easy apply|candidature simplifi)", re.I)


class EmailConfigError(Exception):
    pass


def _decode(value: str | None) -> str:
    return str(make_header(decode_header(value))) if value else ""


def _html_of(msg: Message) -> str:
    """Partie HTML du message (ou texte brut à défaut)."""
    html, text = "", ""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ctype = part.get_content_type()
        if part.get_content_maintype() == "multipart" or part.get("Content-Disposition", "").startswith("attachment"):
            continue
        payload = part.get_payload(decode=True)
        if payload is None:
            continue
        content = payload.decode(part.get_content_charset() or "utf-8", "replace")
        if ctype == "text/html" and not html:
            html = content
        elif ctype == "text/plain" and not text:
            text = content
    return html or text


def _card_text(link) -> list[str]:
    """Lignes de texte du bloc qui contient le lien (titre, entreprise, lieu...)."""
    node = link
    for _ in range(6):
        if node.parent is None:
            break
        node = node.parent
        lines = [clean(x) for x in node.get_text("\n").split("\n") if clean(x)]
        if len(lines) >= 3:
            return lines
    return []


def parse_alert_email(msg: Message, sender: dict, *, make_offer: Callable[..., Offer]) -> list[Offer]:
    pattern = re.compile(sender["link_pattern"])
    template = sender.get("url_template") or "{url}"
    received = None
    try:
        received = parsedate_to_datetime(msg["Date"]).date() if msg["Date"] else None
    except (TypeError, ValueError):
        pass
    soup = BeautifulSoup(_html_of(msg), "lxml")

    jobs: dict[str, dict] = {}
    for a in soup.find_all("a", href=True):
        m = pattern.search(a["href"])
        if not m:
            continue
        job_id = m.group(1) if m.groups() else m.group(0)
        job = jobs.setdefault(job_id, {"title": "", "lines": [], "href": a["href"]})
        text = clean(a.get_text(" "))
        if text and not _GENERIC_LINK_TEXT.match(text) and len(text) > len(job["title"]):
            job["title"] = text
            job["lines"] = _card_text(a)

    offers = []
    for job_id, job in jobs.items():
        if not job["title"]:
            continue
        # Dans les alertes LinkedIn, les lignes qui suivent le titre sont
        # « Entreprise » puis « Lieu » (parfois « Entreprise · Lieu »).
        after = job["lines"][job["lines"].index(job["title"]) + 1:] if job["title"] in job["lines"] else []
        after = [x for x in after if not _GENERIC_LINK_TEXT.match(x)]
        org = after[0].split(" · ")[0] if after else None
        location = " · ".join(after[:2])
        url = template.format(id=job_id, url=job["href"].split("?")[0])
        offers.append(make_offer(
            title=job["title"],
            url=url,
            org=org,
            published=received,
            summary=f"{sender.get('label', 'E-mail')} · {location}" if location else sender.get("label", ""),
        ))
    return offers


@register
class EmailAlertsSource(Source):
    name = "email_alerts"
    label = "Alertes e-mail"
    category = "emploi"
    method = "IMAP"

    imap_factory: Callable[[str], imaplib.IMAP4] = staticmethod(lambda host: imaplib.IMAP4_SSL(host, timeout=30))

    @property
    def senders(self) -> list[dict]:
        return self.options.get("senders") or DEFAULT_SENDERS

    def missing_config(self) -> str | None:
        try:
            self.credentials()
        except EmailConfigError:
            return "GMAIL_ADDRESS / GMAIL_APP_PASSWORD non définis"
        return None

    def credentials(self) -> tuple[str, str]:
        address = os.environ.get("GMAIL_ADDRESS", "").strip()
        password = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
        if not address or not password:
            raise EmailConfigError("GMAIL_ADDRESS et GMAIL_APP_PASSWORD doivent être définis (.env / secrets)")
        return address, password

    def fetch(self) -> list[Offer]:
        address, password = self.credentials()
        since = (timeutil.today() - timedelta(days=int(self.options.get("days", 7)))).strftime("%d-%b-%Y")
        imap = self.imap_factory(self.options.get("host", IMAP_HOST))
        try:
            try:
                imap.login(address, password)
            except imaplib.IMAP4.error as e:
                raise EmailConfigError(f"Connexion Gmail refusée : {e}") from None
            status, _ = imap.select(self.options.get("mailbox", "INBOX"), readonly=True)
            if status != "OK":
                raise SourceParseError("Boîte IMAP introuvable")
            offers: list[Offer] = []
            for sender in self.senders:
                status, data = imap.search(None, "FROM", f'"{sender["from"]}"', "SINCE", since)
                if status != "OK":
                    raise SourceParseError(f"Recherche IMAP échouée pour {sender['from']}")
                for num in (data[0] or b"").split():
                    status, parts = imap.fetch(num, "(BODY.PEEK[])")  # PEEK : ne marque pas comme lu
                    raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
                    if status != "OK" or raw is None:
                        continue
                    msg = email.message_from_bytes(raw)
                    offers.extend(parse_alert_email(msg, sender, make_offer=self.make_offer))
            return offers
        finally:
            try:
                imap.logout()
            except Exception:  # noqa: BLE001
                pass
