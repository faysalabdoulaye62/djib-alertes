"""Banque Islamique de Développement – avis de marchés pour Djibouti (HTML).

https://www.isdb.org/project-procurement/tenders?loc=DJ
(le paramètre `locality` du moteur de recherche général ne filtre pas, c'est
`loc` qui compte). Seuls les avis non clos sont gardés. La date affichée
est la date de clôture.
"""

from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..filters import normalize
from ..models import Offer
from . import register
from .base import Source, SourceParseError
from .utils import clean, parse_date

URL = "https://www.isdb.org/project-procurement/tenders?loc={loc}"


@register
class IsDBSource(Source):
    name = "isdb"
    label = "Banque Islamique de Développement"
    category = "appel_offres"
    method = "HTML"

    @property
    def url(self) -> str:
        return URL.format(loc=self.options.get("loc", "DJ"))

    def fetch(self) -> list[Offer]:
        return self.parse(self.http.get(self.url).content)

    def parse(self, content: bytes | str) -> list[Offer]:
        soup = BeautifulSoup(content, "lxml")
        if soup.select_one("form#filters") is None and soup.select_one(".views-row") is None:
            raise SourceParseError("BID : page des avis non reconnue (structure modifiée ?)")
        offers = []
        for art in soup.select(".views-row article.type-tender"):
            link = art.select_one(".field-title a[href]")
            if link is None:
                continue
            status = art.select_one(".vocabulary-tender-status")
            if status and "slug-closed" in (status.get("class") or []):
                continue
            country = art.select_one(".field--name-field-world-country")
            country_txt = clean(country.get_text(" ")) if country else ""
            if country_txt and "djibouti" not in normalize(country_txt):
                continue
            ttype = art.select_one(".vocabulary-tender-type")
            close = art.select_one(".field--name-field-close-date time")
            offers.append(self.make_offer(
                title=clean(link.get_text(" ")),
                url=urljoin(self.url, link["href"]),
                org="Banque Islamique de Développement",
                deadline=parse_date(close.get_text(" ")) if close else None,
                summary=" · ".join(x for x in (clean(ttype.get_text(" ")) if ttype else "", country_txt) if x),
            ))
        return offers
