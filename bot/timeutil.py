"""Heure de Djibouti (UTC+3, pas d'heure d'été) — indépendante du fuseau de la
machine : GitHub Actions tourne en UTC."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

DJIBOUTI_TZ = timezone(timedelta(hours=3), "EAT")


def now() -> datetime:
    return datetime.now(DJIBOUTI_TZ)


def today() -> date:
    return now().date()


def to_djibouti(value: str | datetime | None) -> datetime | None:
    """Convertit un horodatage (ISO ou datetime, UTC par défaut) en heure de Djibouti."""
    if value is None or value == "":
        return None
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(DJIBOUTI_TZ)


def fmt(value: str | datetime | None, pattern: str = "%d/%m/%Y %H:%M") -> str:
    dt = to_djibouti(value)
    return dt.strftime(pattern) if dt else "—"
