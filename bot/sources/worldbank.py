"""Banque mondiale – avis de passation de marchés pour Djibouti (API JSON).

API publique, sans clé : https://search.worldbank.org/api/v2/procnotices
Filtre pays : project_ctry_name_exact=Djibouti. Les « Contract Award »
(attributions déjà faites) sont ignorés : ce ne sont pas des opportunités.
"""

from __future__ import annotations

from ..models import Offer
from . import register
from .base import Source, SourceParseError
from .utils import clean, parse_date

API_URL = "https://search.worldbank.org/api/v2/procnotices"
NOTICE_URL = "https://projects.worldbank.org/en/projects-operations/procurement-detail/{id}"
FIELDS = ("id,notice_type,noticedate,notice_status,project_ctry_name,project_name,bid_description,"
          "submission_deadline_date,contact_organization,procurement_method_name")
SKIP_TYPES = {"contract award"}


@register
class WorldBankSource(Source):
    name = "worldbank"
    label = "Banque mondiale"
    category = "appel_offres"
    method = "API"

    def fetch(self) -> list[Offer]:
        params = {
            "format": "json",
            "rows": int(self.options.get("rows", 50)),
            "fl": FIELDS,
            "project_ctry_name_exact": self.options.get("country", "Djibouti"),
            "srt": "submission_date",
            "order": "desc",
        }
        return self.parse(self.http.get_json(API_URL, params=params))

    def parse(self, data: dict) -> list[Offer]:
        if not isinstance(data, dict) or "procnotices" not in data:
            raise SourceParseError(f"Banque mondiale : réponse inattendue ({str(data)[:200]})")
        offers = []
        for n in data["procnotices"]:
            ntype = clean(n.get("notice_type"))
            if ntype.lower() in SKIP_TYPES or not n.get("id"):
                continue
            desc = clean(n.get("bid_description")) or clean(n.get("project_name"))
            if not desc:
                continue
            offers.append(self.make_offer(
                title=f"{desc} ({ntype})" if ntype else desc,
                url=NOTICE_URL.format(id=n["id"]),
                org=clean(n.get("contact_organization")) or None,
                published=parse_date(n.get("noticedate")),
                deadline=parse_date(n.get("submission_deadline_date")),
                summary=" · ".join(x for x in (clean(n.get("project_name")),
                                               clean(n.get("procurement_method_name"))) if x),
            ))
        return offers
