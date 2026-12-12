"""ReliefWeb – offres d'emploi à Djibouti.

Deux modes, même uid pour une même offre (calculé sur l'ID ReliefWeb) :

1. API v2 (préférée) si la variable d'environnement RELIEFWEB_APPNAME est
   définie. Depuis fin 2025, l'API exige un `appname` PRÉ-APPROUVÉ par ReliefWeb
   (demande : https://apidoc.reliefweb.int/#appname). Sans lui : HTTP 403.
   Le robots.txt de api.reliefweb.int interdit les robots d'exploration, mais
   l'API avec un appname approuvé est l'accès programmatique officiel : on ne
   l'applique donc pas ici.
2. Sinon, page HTML https://reliefweb.int/jobs?advanced-search=(C77)
   (C77 = Djibouti), autorisée par robots.txt. Seule la 1re page est lue
   (`&page=` est interdit par robots.txt) : jusqu'à 20 offres, largement
   suffisant pour Djibouti. Le flux RSS existe mais robots.txt l'interdit
   (`Disallow: /*/rss.xml`).
"""

from __future__ import annotations

import os
from datetime import date, datetime

from bs4 import BeautifulSoup

from ..models import Offer, make_uid
from . import register
from .base import Source, SourceParseError

API_URL = "https://api.reliefweb.int/v2/jobs"
HTML_URL = "https://reliefweb.int/jobs?advanced-search=%28C{country_id}%29"
JOB_URL = "https://reliefweb.int/job/{id}"


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


@register
class ReliefWebSource(Source):
    name = "reliefweb"
    label = "ReliefWeb"
    category = "emploi"
    method = "API / HTML"

    @property
    def appname(self) -> str:
        return os.environ.get("RELIEFWEB_APPNAME", "").strip() or str(self.options.get("appname") or "")

    def fetch(self) -> list[Offer]:
        if self.appname:
            return self.fetch_api()
        return self.parse_html(self.http.get(self.html_url).content)

    @property
    def html_url(self) -> str:
        return HTML_URL.format(country_id=self.options.get("country_id", 77))

    def _uid(self, job_id: str | int) -> str:
        return make_uid(self.name, JOB_URL.format(id=job_id))

    # -- mode HTML ----------------------------------------------------------
    def parse_html(self, content: bytes | str) -> list[Offer]:
        soup = BeautifulSoup(content, "lxml")
        river = soup.select_one("#river-list, section.rw-river")
        if river is None:
            raise SourceParseError("ReliefWeb : liste d'offres introuvable (structure du site modifiée ?)")
        if river.select_one(".rw-river__empty"):
            return []
        articles = river.select("article.rw-river-article--job")
        if not articles:
            raise SourceParseError("ReliefWeb : aucune offre ni message « No results » (structure modifiée ?)")

        offers = []
        for art in articles:
            link = art.select_one(".rw-river-article__title a[href]")
            if link is None:
                continue
            url = link["href"]
            job_id = art.get("data-id") or url.rstrip("/").split("/job/")[-1].split("/")[0]
            orgs = [li.get_text(" ", strip=True)
                    for li in art.select(".rw-entity-meta__tag-value--source li")]
            countries = [c.get_text(strip=True) for c in art.select(".rw-entity-country-slug__link")]

            def meta_date(cls: str) -> date | None:
                t = art.select_one(f".rw-entity-meta__tag-value--{cls} time[datetime]")
                return _parse_date(t["datetime"]) if t else None

            offers.append(self.make_offer(
                uid=self._uid(job_id),
                title=link.get_text(" ", strip=True),
                url=url,
                org=", ".join(orgs) or None,
                published=meta_date("posted"),
                deadline=meta_date("closing-date"),
                summary=f"Pays : {', '.join(countries)}" if countries else "",
            ))
        return offers

    # -- mode API -----------------------------------------------------------
    def fetch_api(self) -> list[Offer]:
        payload = {
            "filter": {"field": "country.iso3", "value": self.options.get("iso3", "dji")},
            "fields": {"include": ["title", "url", "url_alias", "date.created", "date.closing",
                                   "source.name", "source.shortname", "country.name"]},
            "sort": ["date.created:desc"],
            "limit": int(self.options.get("limit", 50)),
        }
        resp = self.http.post(API_URL, params={"appname": self.appname}, json=payload, check_robots=False)
        return self.parse_api(resp.json())

    def parse_api(self, data: dict) -> list[Offer]:
        if not isinstance(data, dict) or "data" not in data:
            raise SourceParseError(f"ReliefWeb API : réponse inattendue ({str(data)[:200]})")
        offers = []
        for item in data["data"]:
            f = item.get("fields") or {}
            job_id = item.get("id") or f.get("id")
            if not f.get("title") or not job_id:
                continue
            sources = f.get("source") or []
            orgs = [s.get("shortname") or s.get("name") for s in sources if s.get("shortname") or s.get("name")]
            countries = [c.get("name") for c in f.get("country") or [] if c.get("name")]
            dates = f.get("date") or {}
            offers.append(self.make_offer(
                uid=self._uid(job_id),
                title=f["title"],
                url=f.get("url_alias") or f.get("url") or JOB_URL.format(id=job_id),
                org=", ".join(orgs) or None,
                published=_parse_date(dates.get("created")),
                deadline=_parse_date(dates.get("closing")),
                summary=f"Pays : {', '.join(countries)}" if countries else "",
            ))
        return offers
