"""GoAfricaOnline – offres d'emploi à Djibouti (HTML).

https://www.goafricaonline.com/dj/emploi — page 1 (30 offres max), ce qui
couvre largement le volume djiboutien. robots.txt : autorisé.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..models import Offer
from . import register
from .base import Source, SourceParseError
from .utils import clean, parse_date

URL = "https://www.goafricaonline.com/dj/emploi"
_TOTAL = re.compile(r"pagerInfo:\{[^}]*?total:(\d+)")


@register
class GoAfricaOnlineSource(Source):
    name = "goafricaonline"
    label = "GoAfricaOnline"
    category = "emploi"
    method = "HTML"

    def fetch(self) -> list[Offer]:
        return self.parse(self.http.get(URL).content)

    def parse(self, content: bytes | str) -> list[Offer]:
        soup = BeautifulSoup(content, "lxml")
        links = soup.select("a.stretched-link[href*='/emploi/job-']")
        if not links:
            m = _TOTAL.search(content.decode("utf-8", "ignore") if isinstance(content, bytes) else content)
            if m and m.group(1) == "0":
                return []
            raise SourceParseError("GoAfricaOnline : aucune carte d'offre trouvée (structure modifiée ?)")

        offers, seen = [], set()
        for a in links:
            url = urljoin(URL, a["href"])
            if url in seen:
                continue
            seen.add(url)
            card = a.find_parent("div", class_="shadow-leo") or a.parent
            heading = clean(a.get_text(" "))
            job = card.select_one("p[class*='jobtitle']")
            job_title = clean(job.get_text(" ")) if job else ""
            title = f"{job_title} — {heading}" if job_title and job_title.lower() not in heading.lower() else heading
            org = card.select_one("div[class*='text-16']")
            posted = card.find(string=re.compile("Posté le"))
            desc = card.select_one("p[class*='line-clamp']")
            offers.append(self.make_offer(
                title=title,
                url=url,
                org=clean(org.get_text(" ")) if org else None,
                published=parse_date(str(posted)) if posted else None,
                summary=clean(desc.get_text(" ")) if desc else "",
            ))
        return offers
