"""Michael Page Africa – offres basées à Djibouti (HTML).

La page « Djibouti » complète ses résultats par des offres d'autres pays quand
il y en a peu : on ne garde que celles dont le lieu est Djibouti.
"""

from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..filters import normalize
from ..models import Offer
from . import register
from .base import Source, SourceParseError
from .utils import clean

URL = "https://www.michaelpageafrica.com/fr/jobs/afrique/djibouti"


@register
class MichaelPageSource(Source):
    name = "michaelpage"
    label = "Michael Page Africa"
    category = "emploi"
    method = "HTML"

    def fetch(self) -> list[Offer]:
        return self.parse(self.http.get(URL).content)

    def parse(self, content: bytes | str) -> list[Offer]:
        soup = BeautifulSoup(content, "lxml")
        tiles = soup.select("div.job-tile")
        if not tiles:
            # page de recherche reconnue mais sans résultat -> 0 offre ; sinon structure inconnue
            if soup.select_one(".view-empty, .view-content, div.view"):
                return []
            raise SourceParseError("Michael Page : liste d'offres introuvable (structure modifiée ?)")

        offers = []
        for t in tiles:
            link = t.select_one(".job-title a[href]")
            if link is None:
                continue
            loc = t.select_one(".job-location")
            location = clean(loc.get_text(" ")) if loc else ""
            if "djibouti" not in normalize(location):
                continue
            details = [clean(x.get_text(" ")) for x in t.select(".job-contract-type, .job-salary")]
            summary = t.select_one(".job-summary")
            offers.append(self.make_offer(
                title=clean(link.get_text(" ")),
                url=urljoin(URL, link["href"]),
                org="Michael Page (client confidentiel)",
                summary=" · ".join([location, *details, clean(summary.get_text(" ")) if summary else ""]),
            ))
        return offers
