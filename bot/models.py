"""Modèle de données : une offre (emploi ou appel d'offres)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CATEGORIES = ("emploi", "appel_offres")

# Paramètres de suivi marketing qui ne changent pas la page : on les retire
# pour que deux liens vers la même offre donnent le même identifiant.
_TRACKING_PREFIXES = ("utm_", "mc_")
_TRACKING_PARAMS = {"fbclid", "gclid", "msclkid", "_ga"}


def normalize_url(url: str) -> str:
    """Normalise une URL pour la déduplication.

    - schéma forcé en https, hôte en minuscules sans « www. » ni port par défaut
    - fragment (#...) supprimé
    - paramètres de suivi (utm_*, fbclid...) supprimés, paramètres restants triés
    - slash final supprimé
    """
    parts = urlsplit(url.strip())
    scheme = (parts.scheme or "https").lower()
    if scheme == "http":
        scheme = "https"
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if parts.port and parts.port not in (80, 443):
        host = f"{host}:{parts.port}"
    path = parts.path.rstrip("/") or "/"
    query = urlencode(
        sorted(
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if k.lower() not in _TRACKING_PARAMS
            and not k.lower().startswith(_TRACKING_PREFIXES)
        )
    )
    return urlunsplit((scheme, host, path, query, ""))


def make_uid(
    source: str,
    url: str | None = None,
    title: str | None = None,
    published: date | None = None,
) -> str:
    """Identifiant unique d'une offre.

    hash(source + URL normalisée), ou hash(source + titre + date) quand l'URL
    n'est pas fiable (URL de liste, lien qui change à chaque visite...).
    """
    if url:
        key = f"{source}|{normalize_url(url)}"
    else:
        day = published.isoformat() if published else ""
        key = f"{source}|{' '.join((title or '').split()).casefold()}|{day}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


@dataclass(kw_only=True)
class Offer:
    """Une offre extraite d'une source.

    `source` est la clé technique de la source (ex. « reliefweb »), le nom
    affiché est porté par la classe Source (attribut `label`).
    Mettre `url_is_stable=False` quand l'URL ne permet pas d'identifier
    l'offre : l'uid sera alors calculé à partir du titre et de la date.
    """

    uid: str = ""
    title: str
    url: str
    source: str
    category: str
    published: date | None = None
    org: str | None = None
    deadline: date | None = None
    summary: str = ""
    url_is_stable: bool = True

    def __post_init__(self) -> None:
        self.title = " ".join((self.title or "").split())
        self.summary = " ".join((self.summary or "").split())
        if self.org:
            self.org = " ".join(self.org.split()) or None
        if self.category not in CATEGORIES:
            raise ValueError(
                f"Catégorie inconnue {self.category!r} (attendu : {', '.join(CATEGORIES)})"
            )
        if not self.title:
            raise ValueError("Une offre doit avoir un titre")
        if not self.uid:
            self.uid = make_uid(
                self.source,
                self.url if self.url_is_stable else None,
                self.title,
                self.published,
            )
