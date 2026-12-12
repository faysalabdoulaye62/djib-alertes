"""Source de démonstration (aucun accès réseau).

Désactivée par défaut. Sert à tester toute la chaîne avant d'avoir de vraies
sources :  python main.py --dry-run --source demo
"""

from __future__ import annotations

from datetime import date

from ..models import Offer
from . import register
from .base import Source


@register
class DemoSource(Source):
    name = "demo"
    label = "Démo"
    category = "emploi"
    method = "—"

    def fetch(self) -> list[Offer]:
        return [
            self.make_offer(
                title="Analyste Data Marketing",
                url="https://example.org/offres/analyste-data-marketing",
                org="BCIMR",
                published=date(2026, 12, 12),
                deadline=date(2026, 12, 31),
            ),
            self.make_offer(
                title="Enseignant vacataire en statistique",
                url="https://example.org/offres/vacataire-statistique",
                org="Université de Djibouti",
                published=date(2026, 12, 10),
            ),
            self.make_offer(
                title="Chauffeur poids lourd",
                url="https://example.org/offres/chauffeur",
                org="Transporteur X",
            ),
            self.make_offer(
                title="Acquisition d'équipement informatique pour le ministère",
                url="https://example.org/ao/equipement-informatique",
                category="appel_offres",
                org="Ministère de l'Éducation",
                deadline=date(2027, 1, 15),
            ),
        ]
