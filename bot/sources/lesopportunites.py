"""LesOpportunités.com – opportunités à Djibouti (flux RSS par pays).

https://www.lesopportunites.com/pays/djibouti/feed/
La catégorie se lit dans l'URL : /opportunite/djibouti/<type>/... ;
les autres types (bourses, événements, « autres opportunités »...) sont ignorés.
"""

from __future__ import annotations

from datetime import datetime

import feedparser
from bs4 import BeautifulSoup

from ..models import Offer, normalize_url
from . import register
from .base import Source, SourceParseError
from .utils import clean

FEED_URL = "https://www.lesopportunites.com/pays/djibouti/feed/"
TYPE_TO_CATEGORY = {
    "avis-de-recrutement": "emploi",
    "concours": "emploi",
    "appel-doffres": "appel_offres",
    "appels-doffres": "appel_offres",
}


def _category(url: str) -> str | None:
    parts = url.split("/opportunite/", 1)
    if len(parts) < 2:
        return None
    segments = parts[1].split("/")
    return TYPE_TO_CATEGORY.get(segments[1]) if len(segments) > 1 else None


@register
class LesOpportunitesSource(Source):
    name = "lesopportunites"
    label = "LesOpportunités"
    category = "appel_offres"
    method = "RSS"

    def fetch(self) -> list[Offer]:
        return self.parse(self.http.get(FEED_URL).content)

    def parse(self, content: bytes) -> list[Offer]:
        feed = feedparser.parse(content)
        if not feed.get("feed", {}).get("title") and not feed.entries:
            raise SourceParseError(f"LesOpportunités : flux RSS illisible ({feed.get('bozo_exception')})")
        offers = []
        for e in feed.entries:
            url = e.get("link", "")
            category = _category(url)
            if not category or not e.get("title"):
                continue
            pub = e.get("published_parsed")
            summary = BeautifulSoup(e.get("summary", ""), "lxml").get_text(" ") if e.get("summary") else ""
            offers.append(self.make_offer(
                title=clean(e["title"]),
                url=normalize_url(url),  # retire les ?utm_... du flux RSS
                category=category,
                published=datetime(*pub[:6]).date() if pub else None,
                summary=clean(summary)[:500],
            ))
        return offers
