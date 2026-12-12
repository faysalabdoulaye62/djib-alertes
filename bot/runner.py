"""Une exécution complète : sources -> dédoublonnage -> filtre -> Telegram -> base."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

from . import timeutil
from .filters import CategoryFilter
from .models import Offer
from .notifier import TelegramNotifier, format_source_down, format_source_recovered
from .sources.base import Source
from .storage import ABANDONED, NOTIFIED, PAUSED, REJECTED, SEED, Storage

log = logging.getLogger(__name__)


@dataclass
class SourceResult:
    name: str
    label: str
    method: str
    ok: bool = False
    error: str = ""
    extracted: int = 0
    new: int = 0
    matched: int = 0
    seeded: bool = False


@dataclass
class RunReport:
    results: list[SourceResult] = field(default_factory=list)
    to_notify: list[Offer] = field(default_factory=list)
    sent: list[Offer] = field(default_factory=list)
    abandoned: list[Offer] = field(default_factory=list)


def _preview(src: Source, offers: list[Offer], n: int) -> None:
    if not n or not offers:
        return
    log.info("  Aperçu des %d premières offres de %s :", min(n, len(offers)), src.label)
    for o in offers[:n]:
        details = " | ".join(
            x
            for x in (
                o.org,
                o.published and f"publiée {o.published:%d/%m/%Y}",
                o.deadline and f"limite {o.deadline:%d/%m/%Y}",
            )
            if x
        )
        log.info("   - [%s] %s%s\n       %s", o.category, o.title, f"  ({details})" if details else "", o.url)


def run(
    sources: list[Source],
    storage: Storage,
    notifier: TelegramNotifier,
    filters: dict[str, CategoryFilter],
    *,
    seed: bool = False,
    max_messages: int = 20,
    failure_threshold: int = 3,
    send_attempts: int = 3,
    preview: int = 0,
    ignore_seen: bool = False,
    today: date | None = None,
    paused: bool = False,
) -> RunReport:
    """ignore_seen=True : toutes les offres sont traitées comme nouvelles
    (pas de seed). À n'utiliser qu'avec --dry-run, pour tester filtre et format."""
    report = RunReport()
    today = today or timeutil.today()
    labels = {s.name: s.label for s in sources}
    queued: set[str] = set()

    for src in sources:
        res = SourceResult(src.name, src.label, src.method)
        report.results.append(res)

        # 1. Récupération — une source en échec ne bloque jamais les autres.
        try:
            offers = src.fetch()
        except Exception as e:  # noqa: BLE001
            res.error = f"{type(e).__name__}: {e}"
            failures = storage.record_failure(src.name, res.error)
            log.error("✗ %s : %s (échec n°%d)", src.label, res.error, failures)
            if not seed and storage.needs_down_alert(src.name, failure_threshold):
                if notifier.send(format_source_down(src.label, failures, res.error)):
                    storage.mark_alert_sent(src.name)
            continue

        res.ok = True
        res.extracted = len(offers)
        if storage.record_success(src.name, len(offers)) and not seed:
            notifier.send(format_source_recovered(src.label))
        _preview(src, offers, preview)

        # 2. Dédoublonnage (dans la source, entre sources, et avec la base).
        unique: list[Offer] = []
        local: set[str] = set()
        for o in offers:
            if o.uid not in local:
                local.add(o.uid)
                unique.append(o)
        new = [o for o in unique if o.uid not in queued and (ignore_seen or not storage.is_seen(o.uid))]
        res.new = len(new)

        # 3. Premier passage d'une source (ou --seed) : tout marquer comme vu, sans notifier.
        if not ignore_seen and (seed or not storage.is_seeded(src.name)):
            # Seedée même si vide : sinon la 1re vraie offre serait « avalée » par le seed.
            # (Un parser qui ne reconnaît pas la page lève SourceParseError, il ne renvoie pas [].)
            storage.mark_seen_many(unique, outcome=SEED)
            storage.mark_seeded(src.name)
            res.seeded = True
            log.info("○ %s : %d offres extraites, enregistrées comme vues (seed, aucune notification)",
                     src.label, len(unique))
            continue

        # 4. Filtre mots-clés.
        rejected: list[Offer] = []
        for o in new:
            flt = filters.get(o.category)
            skip = bool(src.options.get("skip_keywords", False))
            if o.deadline and o.deadline < today:
                ok, reason = False, f"date limite dépassée ({o.deadline:%d/%m/%Y})"
            else:
                ok, reason = flt.check(o, skip_keywords=skip) if flt else (False, "catégorie absente de la config")
            if ok:
                report.to_notify.append(o)
                queued.add(o.uid)
                res.matched += 1
                log.debug("  ✓ %s — %s", o.title, reason)
            else:
                rejected.append(o)
                log.debug("  · ignorée : %s — %s", o.title, reason)
        storage.mark_seen_many(rejected, outcome=REJECTED)
        log.info("✓ %s : %d extraites, %d nouvelles, %d correspondent aux mots-clés",
                 src.label, res.extracted, res.new, res.matched)

    # 5. Notifications. Une offre n'est marquée « vue » que si son envoi a réussi :
    #    sinon elle est retentée au passage suivant, `send_attempts` fois au maximum.
    if report.to_notify and not seed and paused:
        # /pause : on mémorise sans notifier, pour ne pas tout renvoyer à la reprise.
        storage.mark_seen_many(report.to_notify, outcome=PAUSED)
        log.info("⏸️ Notifications en pause : %d offre(s) mémorisée(s) sans envoi", len(report.to_notify))
    elif report.to_notify and not seed:
        report.sent = notifier.send_offers(report.to_notify, labels, max_messages)
        storage.mark_seen_many(report.sent, notified=True, outcome=NOTIFIED)
        sent_uids = {o.uid for o in report.sent}
        error = getattr(notifier, "last_error", "") or "échec d'envoi"
        for o in report.to_notify:
            if o.uid in sent_uids:
                continue
            failures = storage.record_send_failure(o.uid, error)
            if failures >= send_attempts:
                storage.mark_seen(o, outcome=ABANDONED)
                report.abandoned.append(o)
                log.error("Abandon de l'offre « %s » (%s) après %d échecs d'envoi : %s",
                          o.title, o.url, failures, error)
            else:
                log.warning("Envoi échoué pour « %s » (%d/%d), nouvel essai au prochain passage",
                            o.title, failures, send_attempts)
    return report
