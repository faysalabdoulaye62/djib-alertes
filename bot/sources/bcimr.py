"""BCIMR – offres d'emploi publiées sur bcimr.dj (HTML).

Les offres apparaissent dans la section « Offre d'emploi » (#job-offers) de la
page Actualités (la page /emplois n'en liste aucune). Chaque offre est affichée
deux fois (version bureau et mobile) : on dédoublonne par URL.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..models import Offer
from . import register
from .base import Source, SourceParseError
from .utils import clean, parse_date

URL = "https://www.bcimr.dj/actualites"


@register
class BCIMRSource(Source):
    name = "bcimr"
    label = "BCIMR"
    category = "emploi"
    method = "HTML"

    def fetch(self) -> list[Offer]:
        return self.parse(self.http.get(URL).content)

    def parse(self, content: bytes | str) -> list[Offer]:
        soup = BeautifulSoup(content, "lxml")
        section = soup.find(id="job-offers")
        if section is None:
            raise SourceParseError("BCIMR : section #job-offers introuvable (structure modifiée ?)")

        offers, seen = [], set()
        for a in section.find_all("a", href=re.compile(r"/emplois/.+")):
            title = clean(a.get_text(" "))
            url = urljoin(URL, a["href"])
            if url in seen or not title or title.lower() == "en savoir plus":
                continue
            seen.add(url)
            # la date « Offre publiée le JJ/MM/AAAA » suit le titre dans la même carte
            date_text = a.find_next(string=re.compile(r"publi[ée]+e le", re.I))
            offers.append(self.make_offer(
                title=title,
                url=url,
                org="BCIMR",
                published=parse_date(str(date_text)) if date_text else None,
            ))
        return offers
