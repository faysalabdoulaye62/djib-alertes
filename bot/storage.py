"""Persistance SQLite : offres déjà vues + état de santé de chaque source."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .models import Offer

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen (
    uid         TEXT PRIMARY KEY,
    source      TEXT NOT NULL,
    category    TEXT,
    title       TEXT,
    url         TEXT,
    first_seen  TEXT NOT NULL,
    notified    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_seen_source ON seen(source);
CREATE INDEX IF NOT EXISTS idx_seen_first_seen ON seen(first_seen);

CREATE TABLE IF NOT EXISTS send_failures (
    uid         TEXT PRIMARY KEY,
    failures    INTEGER NOT NULL DEFAULT 0,
    last_error  TEXT,
    last_try    TEXT
);

CREATE TABLE IF NOT EXISTS source_status (
    source                TEXT PRIMARY KEY,
    seeded                INTEGER NOT NULL DEFAULT 0,
    consecutive_failures  INTEGER NOT NULL DEFAULT 0,
    alert_sent            INTEGER NOT NULL DEFAULT 0,
    last_error            TEXT,
    last_success          TEXT,
    last_failure          TEXT,
    last_count            INTEGER
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Storage:
    """Accès à data/seen.db.

    readonly=True (utilisé par --dry-run) : la base est copiée en mémoire,
    le programme se comporte exactement comme en vrai mais rien n'est écrit
    sur le disque.
    """

    def __init__(self, path: str | Path, *, readonly: bool = False):
        self.path = Path(path)
        self.readonly = readonly
        if readonly:
            self.conn = sqlite3.connect(":memory:")
            if self.path.exists():
                src = sqlite3.connect(self.path)
                try:
                    src.backup(self.conn)
                finally:
                    src.close()
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # -- offres -------------------------------------------------------------
    def is_seen(self, uid: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM seen WHERE uid = ?", (uid,)).fetchone()
        return row is not None

    def mark_seen(self, offer: Offer, *, notified: bool = False) -> None:
        self.mark_seen_many([offer], notified=notified)

    def mark_seen_many(self, offers: Iterable[Offer], *, notified: bool = False) -> None:
        now = _now()
        with self.conn:
            for o in offers:
                self.conn.execute(
                    "INSERT OR IGNORE INTO seen (uid, source, category, title, url, first_seen, notified)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (o.uid, o.source, o.category, o.title, o.url, now, int(notified)),
                )
                if notified:
                    self.conn.execute("UPDATE seen SET notified = 1 WHERE uid = ?", (o.uid,))
                self.conn.execute("DELETE FROM send_failures WHERE uid = ?", (o.uid,))

    def record_send_failure(self, uid: str, error: str) -> int:
        """Incrémente le nombre d'échecs d'envoi Telegram d'une offre et le renvoie."""
        with self.conn:
            self.conn.execute(
                "INSERT INTO send_failures (uid, failures, last_error, last_try) VALUES (?, 1, ?, ?)"
                " ON CONFLICT(uid) DO UPDATE SET failures = failures + 1,"
                " last_error = excluded.last_error, last_try = excluded.last_try",
                (uid, error[:1000], _now()),
            )
        return self.conn.execute(
            "SELECT failures FROM send_failures WHERE uid = ?", (uid,)
        ).fetchone()[0]

    def count_seen(self, source: str | None = None) -> int:
        if source:
            row = self.conn.execute("SELECT COUNT(*) FROM seen WHERE source = ?", (source,)).fetchone()
        else:
            row = self.conn.execute("SELECT COUNT(*) FROM seen").fetchone()
        return row[0]

    # -- état des sources ---------------------------------------------------
    def _ensure_source(self, source: str) -> None:
        self.conn.execute("INSERT OR IGNORE INTO source_status (source) VALUES (?)", (source,))

    def _status(self, source: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM source_status WHERE source = ?", (source,)
        ).fetchone()

    def is_seeded(self, source: str) -> bool:
        row = self._status(source)
        return bool(row and row["seeded"])

    def mark_seeded(self, source: str) -> None:
        with self.conn:
            self._ensure_source(source)
            self.conn.execute("UPDATE source_status SET seeded = 1 WHERE source = ?", (source,))

    def record_success(self, source: str, count: int) -> bool:
        """Remet le compteur d'échecs à zéro.

        Renvoie True si une alerte « en panne » avait été envoyée
        (la source vient donc de se rétablir).
        """
        row = self._status(source)
        was_alerted = bool(row and row["alert_sent"])
        with self.conn:
            self._ensure_source(source)
            self.conn.execute(
                "UPDATE source_status SET consecutive_failures = 0, alert_sent = 0,"
                " last_success = ?, last_count = ? WHERE source = ?",
                (_now(), count, source),
            )
        return was_alerted

    def record_failure(self, source: str, error: str) -> int:
        """Incrémente le compteur d'échecs consécutifs et le renvoie."""
        with self.conn:
            self._ensure_source(source)
            self.conn.execute(
                "UPDATE source_status SET consecutive_failures = consecutive_failures + 1,"
                " last_error = ?, last_failure = ? WHERE source = ?",
                (error[:1000], _now(), source),
            )
        return self._status(source)["consecutive_failures"]

    def needs_down_alert(self, source: str, threshold: int) -> bool:
        row = self._status(source)
        return bool(row and row["consecutive_failures"] >= threshold and not row["alert_sent"])

    def mark_alert_sent(self, source: str) -> None:
        with self.conn:
            self._ensure_source(source)
            self.conn.execute("UPDATE source_status SET alert_sent = 1 WHERE source = ?", (source,))

    def source_stats(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT s.*, (SELECT COUNT(*) FROM seen WHERE seen.source = s.source) AS seen_count"
            " FROM source_status s ORDER BY s.source"
        ).fetchall()
        return [dict(r) for r in rows]

    # -- divers -------------------------------------------------------------
    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Storage":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
