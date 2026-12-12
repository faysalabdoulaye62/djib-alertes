"""Résumé quotidien (heure de Djibouti).

Pas de dépendance à un cron exact : à CHAQUE exécution, si l'heure de
Djibouti est >= `hour` et que le résumé du jour n'a pas encore été envoyé
(date mémorisée dans seen.db, clé meta `summary_last_date`), on l'envoie.
Une exécution sautée ou retardée par GitHub ne fait donc que décaler l'envoi.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from . import timeutil
from .notifier import TelegramNotifier, esc
from .storage import NOTIFIED, PAUSED, REJECTED, Storage

log = logging.getLogger(__name__)

MAX_LISTED = 15
CATEGORY_LABEL = {"emploi": "💼 Emploi", "appel_offres": "📑 Appels d'offres"}


def source_lines(storage: Storage, sources: list[tuple[str, str]]) -> list[str]:
    """Une ligne par source surveillée : ✅ OK / ⚠️ en panne depuis ..."""
    lines = []
    for name, label in sources:
        st = storage.source_status(name) or {}
        if st.get("consecutive_failures"):
            since = timeutil.fmt(st.get("failing_since") or st.get("last_failure"))
            lines.append(f"⚠️ {esc(label)} — en panne depuis le {since} "
                         f"({st['consecutive_failures']} échec(s))")
        elif st.get("last_success"):
            lines.append(f"✅ {esc(label)}")
        else:
            lines.append(f"⏳ {esc(label)} — pas encore exécutée")
    return lines


def build_summary(storage: Storage, sources: list[tuple[str, str]], now: datetime) -> str:
    since = now - timedelta(hours=24)
    notified = storage.notified_since(since)
    counts = storage.count_outcomes(since)
    rejected = counts.get(REJECTED, 0)
    paused_kept = counts.get(PAUSED, 0)
    header = f"📊 <b>Résumé du {now:%d/%m/%Y}</b>"
    pause = "\n⏸️ <b>Notifications en pause</b> (/reprendre pour réactiver)" if storage.paused else ""
    down = [l for l in source_lines(storage, sources) if l.startswith("⚠️")]

    if not notified and not paused_kept:
        msg = f"{header}\nAucune nouvelle offre ces dernières 24 h, {len(sources)} sources surveillées"
        msg += " ✅" if not down else ""
        if rejected:
            msg += f"\n🔎 {rejected} offre(s) vue(s) mais écartée(s) par le filtre"
        if down:
            msg += "\n\n" + "\n".join(down)
        return msg + pause

    lines = [header + pause, ""]
    by_cat: dict[str, int] = {}
    for r in notified:
        by_cat[r["category"]] = by_cat.get(r["category"], 0) + 1
    lines.append(f"🆕 <b>{len(notified)} offre(s) notifiée(s)</b> ces dernières 24 h")
    for cat in ("emploi", "appel_offres"):
        lines.append(f"   {CATEGORY_LABEL[cat]} : {by_cat.get(cat, 0)}")
    if paused_kept:
        lines.append(f"⏸️ {paused_kept} offre(s) correspondante(s) mémorisée(s) pendant la pause")
    lines.append(f"🔎 {rejected} offre(s) vue(s) mais écartée(s) par le filtre")
    if notified:
        lines.append("")
        for r in notified[:MAX_LISTED]:
            href = esc(r["url"]).replace('"', "&quot;")
            lines.append(f'• <a href="{href}">{esc(r["title"])}</a>')
        if len(notified) > MAX_LISTED:
            lines.append(f"… et {len(notified) - MAX_LISTED} autres")
    lines.append("")
    lines.append("<b>Sources</b>")
    lines.extend(source_lines(storage, sources))
    return "\n".join(lines)


def maybe_send_summary(storage: Storage, notifier: TelegramNotifier, sources: list[tuple[str, str]],
                       config: dict, now: datetime | None = None) -> bool:
    """Envoie le résumé si c'est l'heure et qu'il n'est pas déjà parti aujourd'hui."""
    cfg = config.get("daily_summary") or {}
    if not cfg.get("enabled", False):
        return False
    now = timeutil.to_djibouti(now or timeutil.now())
    today = now.date().isoformat()
    if now.hour < int(cfg.get("hour", 8)) or storage.get_meta("summary_last_date") == today:
        return False
    if notifier.send(build_summary(storage, sources, now)):
        storage.set_meta("summary_last_date", today)
        log.info("📊 Résumé quotidien envoyé")
        return True
    log.warning("Résumé quotidien non envoyé, nouvel essai au prochain passage")
    return False


__all__ = ["build_summary", "maybe_send_summary", "source_lines", "NOTIFIED"]
