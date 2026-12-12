"""Petites fonctions partagées par les parsers."""

from __future__ import annotations

import re
from datetime import date, datetime

from ..filters import strip_accents

MONTHS = {
    # français
    "janvier": 1, "janv": 1, "fevrier": 2, "fevr": 2, "fev": 2, "mars": 3, "avril": 4, "avr": 4,
    "mai": 5, "juin": 6, "juillet": 7, "juil": 7, "aout": 8, "septembre": 9, "sept": 9,
    "octobre": 10, "oct": 10, "novembre": 11, "nov": 11, "decembre": 12, "dec": 12,
    # anglais
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4,
    "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8,
    "september": 9, "sep": 9, "october": 10, "november": 11, "december": 12,
}
_TEXT_DATE = re.compile(r"(\d{1,2})(?:er)?\s+([a-z]+)\.?,?\s+(\d{4})")
_TEXT_DATE_US = re.compile(r"([a-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})")


def parse_date(value: str | None) -> date | None:
    """Comprend : ISO (2026-12-12, 2026-12-12T03:16:00+00:00), 12/12/2026,
    11-Dec-2026, « 20 août 2026 », « 1er mars 2026 », « December 30, 2026 »."""
    if not value:
        return None
    v = value.strip()
    m = re.search(r"\d{4}-\d{2}-\d{2}", v)
    if m:
        try:
            return date.fromisoformat(m.group())
        except ValueError:
            pass
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", v)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            pass
    for fmt in ("%d-%b-%Y", "%a, %d %b %Y %H:%M:%S %z"):
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            pass
    low = strip_accents(v).lower()
    m = _TEXT_DATE.search(low)
    if m and m.group(2) in MONTHS:
        try:
            return date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))
        except ValueError:
            pass
    m = _TEXT_DATE_US.search(low)
    if m and m.group(1) in MONTHS:
        try:
            return date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2)))
        except ValueError:
            pass
    return None


def clean(text: str | None) -> str:
    return " ".join((text or "").split())
