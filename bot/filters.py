"""Filtre par mots-clés, insensible à la casse et aux accents.

Règles de correspondance :
- « données » = « donnees » = « DONNÉES » ; « système d'information » = « systeme d’information »
- on compare des MOTS ENTIERS : « port » trouve « Port de Djibouti » ou « ports »
  mais pas « rapport », « support » ni « transport » ;
- un pluriel simple en -s / -x est accepté (« développeur » trouve « développeurs ») ;
- joker en fin de mot-clé : « enseign* » trouve enseignant, enseignante,
  enseignement... Le mot doit toujours COMMENCER à une frontière de mot
  (« enseign* » ne trouve pas « renseignement ») ;
- un mot-clé peut être limité au titre :  {keyword: banque, title_only: true}
  (sinon il est cherché dans le titre ET le résumé) ;
- exception : un sigle écrit tout en MAJUSCULES dans la config (2 à 5 lettres,
  ex. « IT », « BI », « CCNA ») est cherché en respectant la casse, sinon « IT »
  trouverait le mot anglais « it » dans tous les textes.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable

from .models import Offer

_LIGATURES = str.maketrans({"œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE"})
_NON_WORD = re.compile(r"[\W_]+", re.UNICODE)


def strip_accents(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.translate(_LIGATURES))
    return "".join(c for c in text if not unicodedata.combining(c))


def _words(text: str) -> str:
    """Remplace ponctuation, apostrophes et tirets par des espaces simples."""
    return " ".join(_NON_WORD.sub(" ", text).split())


def normalize(text: str) -> str:
    """Texte sans accents, en minuscules, ponctuation remplacée par des espaces."""
    return _words(strip_accents(text or "").casefold())


def _is_acronym(keyword: str) -> bool:
    k = keyword.strip()
    return 2 <= len(k) <= 5 and k.isalpha() and k.isupper()


@dataclass(frozen=True)
class _Pattern:
    label: str
    regex: re.Pattern
    case_sensitive: bool
    title_only: bool = False


def _parse_entry(entry) -> tuple[str, bool]:
    """Une entrée de config : "mot" ou {keyword: "mot", title_only: true}."""
    if isinstance(entry, dict):
        kw = entry.get("keyword", entry.get("mot"))
        if kw is None:
            raise ValueError(f"Mot-clé invalide (clé « keyword » manquante) : {entry!r}")
        return str(kw), bool(entry.get("title_only", False))
    return str(entry), False


def _compile(entry) -> _Pattern | None:
    keyword, title_only = _parse_entry(entry)
    p = _compile_keyword(keyword.strip())
    return _Pattern(p.label, p.regex, p.case_sensitive, title_only) if p else None


def _compile_keyword(keyword: str) -> _Pattern | None:
    if keyword.endswith("*"):
        prefix = normalize(keyword.rstrip("*"))
        if not prefix:
            return None
        body = re.escape(prefix).replace(r"\ ", " ")
        return _Pattern(keyword, re.compile(rf"(?<!\w){body}\w*"), False)
    if _is_acronym(keyword):
        body = re.escape(strip_accents(keyword.strip()))
        return _Pattern(keyword, re.compile(rf"(?<!\w){body}(?!\w)"), True)
    norm = normalize(keyword)
    if not norm:
        return None
    body = re.escape(norm).replace(r"\ ", " ")
    return _Pattern(keyword, re.compile(rf"(?<!\w){body}(?:s|x)?(?!\w)"), False)


class KeywordMatcher:
    def __init__(self, keywords: Iterable):
        self.patterns = [p for p in (_compile(k) for k in keywords or []) if p]

    def find(self, title: str, summary: str = "") -> str | None:
        """Renvoie le premier mot-clé trouvé, ou None. Les mots-clés `title_only`
        ne regardent que le titre ; les autres, le titre et le résumé."""
        if not self.patterns or not (title or summary):
            return None
        full = f"{title or ''} \n {summary or ''}"
        variants = {}
        for p in self.patterns:
            text = title if p.title_only else full
            key = (p.title_only, p.case_sensitive)
            if key not in variants:
                variants[key] = (_words(strip_accents(text or "")) if p.case_sensitive
                                 else normalize(text or ""))
            if p.regex.search(variants[key]):
                return p.label
        return None

    def __bool__(self) -> bool:
        return bool(self.patterns)


@dataclass
class CategoryFilter:
    name: str
    enabled: bool = True
    match_all: bool = False
    keywords: KeywordMatcher = field(default_factory=lambda: KeywordMatcher([]))
    exclude: KeywordMatcher = field(default_factory=lambda: KeywordMatcher([]))

    @classmethod
    def from_config(cls, name: str, cfg: dict) -> "CategoryFilter":
        cfg = cfg or {}
        return cls(
            name=name,
            enabled=bool(cfg.get("enabled", True)),
            match_all=bool(cfg.get("match_all", False)),
            keywords=KeywordMatcher(cfg.get("keywords") or []),
            exclude=KeywordMatcher(cfg.get("exclude") or []),
        )

    def check(self, offer: Offer, *, skip_keywords: bool = False) -> tuple[bool, str]:
        """(à notifier ?, raison lisible). skip_keywords : seule la liste
        `exclude` s'applique (source déjà filtrée en amont, ex. alertes LinkedIn)."""
        if not self.enabled:
            return False, "catégorie désactivée"
        excluded = self.exclude.find(offer.title, offer.summary)
        if excluded:
            return False, f"exclu par « {excluded} »"
        if self.match_all or skip_keywords:
            return True, "match_all" if self.match_all else "source sans filtre mots-clés"
        found = self.keywords.find(offer.title, offer.summary)
        if found:
            return True, f"mot-clé « {found} »"
        return False, "aucun mot-clé"


def build_filters(config: dict) -> dict[str, CategoryFilter]:
    return {
        name: CategoryFilter.from_config(name, cfg)
        for name, cfg in (config.get("categories") or {}).items()
    }
