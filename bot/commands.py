"""Commandes Telegram, traitées à chaque exécution via getUpdates.

Sécurité (le bot est public, n'importe qui peut lui écrire) :
- seuls les messages du chat autorisé (TELEGRAM_CHAT_ID) sont traités ;
  les autres sont ignorés silencieusement, sans rien journaliser de leur contenu ;
- le dernier update_id traité est mémorisé dans seen.db (meta `last_update_id`)
  et passé en `offset` à getUpdates : une commande n'est jamais traitée deux fois
  (et Telegram supprime de son côté les messages ainsi confirmés) ;
- les commandes de plus de 24 h sont ignorées (réponse sans objet).
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta

from . import timeutil
from .filters import _parse_entry
from .notifier import TelegramError, TelegramNotifier, esc
from .storage import NOTIFIED, PAUSED, REJECTED, SEED, Storage
from .summary import source_lines

log = logging.getLogger(__name__)

MAX_AGE = timedelta(hours=24)

COMMANDS = [
    ("aide", "Liste des commandes"),
    ("stats", "Offres vues, notifiées, écartées"),
    ("sources", "État de chaque source"),
    ("recentes", "Les 10 dernières offres notifiées"),
    ("motscles", "Mots-clés actifs par catégorie"),
    ("pause", "Suspendre les notifications d'offres"),
    ("reprendre", "Réactiver les notifications"),
]


class CommandProcessor:
    def __init__(self, storage: Storage, notifier: TelegramNotifier, config: dict,
                 sources: list[tuple[str, str]], now: datetime | None = None):
        self.storage = storage
        self.notifier = notifier
        self.config = config
        self.sources = sources
        self.now = timeutil.to_djibouti(now or timeutil.now())

    # -- menu Telegram --------------------------------------------------------
    def ensure_menu(self) -> None:
        """setMyCommands, uniquement quand la liste change (empreinte mémorisée)."""
        digest = hashlib.sha256(json.dumps(COMMANDS).encode()).hexdigest()[:16]
        if self.storage.get_meta("commands_digest") == digest:
            return
        try:
            self.notifier.call("setMyCommands", {
                "commands": [{"command": c, "description": d} for c, d in COMMANDS]})
            self.storage.set_meta("commands_digest", digest)
            log.info("Menu des commandes Telegram mis à jour")
        except TelegramError as e:
            log.warning("setMyCommands a échoué : %s", e)

    # -- boucle principale ----------------------------------------------------
    def process(self) -> int:
        """Lit les nouveaux messages et répond aux commandes. Renvoie le nombre traité."""
        handled = ignored = 0
        last = int(self.storage.get_meta("last_update_id") or 0)
        for _ in range(5):  # 100 messages max par appel
            try:
                updates = self.notifier.call("getUpdates", {
                    "offset": last + 1, "timeout": 0, "allowed_updates": ["message"]})["result"]
            except TelegramError as e:
                log.warning("Lecture des commandes impossible : %s", e)
                break
            if not updates:
                break
            for upd in updates:
                last = max(last, int(upd["update_id"]))
                msg = upd.get("message") or {}
                if str((msg.get("chat") or {}).get("id")) != str(self.notifier.chat_id):
                    ignored += 1  # expéditeur non autorisé : rien d'autre n'est journalisé
                    continue
                sent_at = datetime.fromtimestamp(int(msg.get("date", 0)), timeutil.DJIBOUTI_TZ)
                if self.now - sent_at > MAX_AGE:
                    continue
                self.handle(msg.get("text") or "")
                handled += 1
            # mémorisé après chaque lot : même en cas de plantage, pas de double traitement
            self.storage.set_meta("last_update_id", str(last))
        if ignored:
            log.info("%d message(s) d'expéditeurs non autorisés ignoré(s)", ignored)
        return handled

    def handle(self, text: str) -> None:
        word = text.strip().split()[0] if text.strip() else ""
        command = word[1:].split("@", 1)[0].lower() if word.startswith("/") else ""
        method = getattr(self, f"cmd_{command}", None) if command in dict(COMMANDS) else None
        log.info("Commande Telegram : /%s", command if method else "aide (commande inconnue)")
        self.notifier.send((method or self.cmd_aide)())

    # -- commandes --------------------------------------------------------------
    def cmd_aide(self) -> str:
        lines = ["🤖 <b>Commandes disponibles</b>"]
        lines += [f"/{c} – {esc(d)}" for c, d in COMMANDS]
        lines.append("\n<i>Réponse à la prochaine exécution du bot (30 min max).</i>")
        return "\n".join(lines)

    def cmd_stats(self) -> str:
        start_today = self.now.replace(hour=0, minute=0, second=0, microsecond=0)
        periods = [("Aujourd'hui", start_today), ("7 jours", self.now - timedelta(days=7)), ("Total", None)]
        lines = ["📈 <b>Statistiques</b>"]
        for name, since in periods:
            c = self.storage.count_outcomes(since)
            seen = sum(v for k, v in c.items() if k != SEED)
            lines.append(f"\n<b>{name}</b> : {seen} vue(s) · {c.get(NOTIFIED, 0)} notifiée(s) · "
                         f"{c.get(REJECTED, 0)} écartée(s)"
                         + (f" · {c[PAUSED]} en pause" if c.get(PAUSED) else ""))
        total_seed = self.storage.count_outcomes().get(SEED, 0)
        lines.append(f"\n<i>+ {total_seed} offre(s) déjà en ligne lors de l'ajout des sources (seed).</i>")
        if self.storage.paused:
            lines.append("⏸️ Notifications en pause.")
        return "\n".join(lines)

    def cmd_sources(self) -> str:
        lines = ["🛰️ <b>Sources surveillées</b>"]
        for (name, label), status_line in zip(self.sources, source_lines(self.storage, self.sources)):
            st = self.storage.source_status(name) or {}
            lines.append(f"{status_line}\n   dernier succès : {timeutil.fmt(st.get('last_success'))}"
                         f" · échecs consécutifs : {st.get('consecutive_failures') or 0}")
        return "\n".join(lines)

    def cmd_recentes(self) -> str:
        rows = self.storage.recent_notified(10)
        if not rows:
            return "📭 Aucune offre notifiée pour l'instant."
        lines = ["🕘 <b>10 dernières offres notifiées</b>"]
        for r in rows:
            href = esc(r["url"]).replace('"', "&quot;")
            lines.append(f'• {timeutil.fmt(r["first_seen"], "%d/%m")} '
                         f'<a href="{href}">{esc(r["title"])}</a>')
        return "\n".join(lines)

    def cmd_motscles(self) -> str:
        lines = ["🔑 <b>Mots-clés actifs</b>"]
        for cat, cfg in (self.config.get("categories") or {}).items():
            cfg = cfg or {}
            title = {"emploi": "💼 Emploi", "appel_offres": "📑 Appels d'offres"}.get(cat, cat)
            if not cfg.get("enabled", True):
                lines.append(f"\n<b>{title}</b> : désactivée")
                continue
            if cfg.get("match_all"):
                lines.append(f"\n<b>{title}</b> : tout (match_all)")
            else:
                kws = []
                for entry in cfg.get("keywords") or []:
                    kw, title_only = _parse_entry(entry)
                    kws.append(esc(kw) + (" (titre)" if title_only else ""))
                lines.append(f"\n<b>{title}</b> : " + ", ".join(kws))
            excl = [esc(_parse_entry(e)[0]) for e in cfg.get("exclude") or []]
            if excl:
                lines.append("   exclus : " + ", ".join(excl))
        return "\n".join(lines)

    def cmd_pause(self) -> str:
        self.storage.set_paused(True)
        return ("⏸️ <b>Notifications en pause.</b>\nLes offres continuent d'être mémorisées "
                "(rien ne sera renvoyé à la reprise) et le résumé quotidien continue.\n/reprendre pour réactiver.")

    def cmd_reprendre(self) -> str:
        was = self.storage.paused
        self.storage.set_paused(False)
        return "▶️ <b>Notifications réactivées.</b>" if was else "▶️ Les notifications étaient déjà actives."
