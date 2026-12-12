"""Point d'entrée de djib-alertes.

    python main.py                     exécution normale (notifie les nouvelles offres)
    python main.py --dry-run           affiche ce qui serait envoyé, n'envoie rien, n'écrit rien
    python main.py --seed              marque toutes les offres actuelles comme vues, sans notifier
    python main.py --dry-run --all     comme si toutes les offres étaient nouvelles (test du filtre)
    python main.py --source demo       n'exécute que cette source (même désactivée)
    python main.py --test-telegram     envoie un message de test
    python main.py --get-chat-id       affiche les chat_id trouvés via getUpdates
    python main.py --stats             état des sources enregistré en base
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from bot.config import load_config, load_dotenv  # noqa: E402
from bot import timeutil  # noqa: E402
from bot.commands import CommandProcessor  # noqa: E402
from bot.summary import build_summary, maybe_send_summary  # noqa: E402
from bot.filters import build_filters  # noqa: E402
from bot.logsafe import setup_logging  # noqa: E402
from bot.notifier import TelegramError, TelegramNotifier, chat_ids_from_updates  # noqa: E402
from bot.runner import run  # noqa: E402
from bot.sources import build_sources  # noqa: E402
from bot.sources.base import HttpClient  # noqa: E402
from bot.storage import Storage  # noqa: E402

log = logging.getLogger("djib-alertes")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Alertes Telegram emploi & appels d'offres – Djibouti")
    p.add_argument("--dry-run", action="store_true", help="n'envoie rien et n'écrit rien en base")
    p.add_argument("--seed", action="store_true", help="marque les offres actuelles comme vues sans notifier")
    p.add_argument("--all", action="store_true",
                   help="avec --dry-run : traite toutes les offres comme nouvelles (test du filtre et du format)")
    p.add_argument("--source", action="append", metavar="NOM", help="n'exécute que cette source (répétable)")
    p.add_argument("--test-telegram", action="store_true", help="envoie un message de test et quitte")
    p.add_argument("--get-chat-id", action="store_true", help="affiche les chat_id vus par le bot et quitte")
    p.add_argument("--stats", action="store_true", help="affiche l'état des sources et quitte")
    p.add_argument("--summary-now", action="store_true",
                   help="envoie tout de suite le résumé quotidien (test), sans lancer les sources")
    p.add_argument("--preview", type=int, default=None, metavar="N",
                   help="affiche les N premières offres extraites par source (5 par défaut en --dry-run)")
    p.add_argument("--config", default=str(ROOT / "config.yaml"))
    p.add_argument("--db", default=str(ROOT / "data" / "seen.db"))
    p.add_argument("-v", "--verbose", action="store_true", help="logs détaillés (raison de chaque filtrage)")
    return p.parse_args(argv)


def setup_console(verbose: bool) -> None:
    # Emojis et accents lisibles même si la sortie est redirigée sous Windows.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    # Logs masqués (secrets -> ***) et horodatés en heure de Djibouti sur GitHub Actions.
    setup_logging(verbose, timestamps=bool(os.environ.get("GITHUB_ACTIONS")))


def cmd_test_telegram(notifier: TelegramNotifier) -> int:
    if not notifier.configured:
        log.error("TELEGRAM_BOT_TOKEN et TELEGRAM_CHAT_ID doivent être définis (fichier .env).")
        return 2
    try:
        me = notifier.get_me()
    except TelegramError as e:
        log.error("Token invalide ou Telegram injoignable : %s", e)
        return 1
    now = timeutil.now().strftime("%d/%m/%Y %H:%M")
    ok = notifier.send(
        f"✅ <b>Test djib-alertes</b>\nLe bot @{me.get('username', '?')} fonctionne.\n"
        f"🕒 {now} (heure de Djibouti)"
    )
    if ok:
        log.info("Message de test envoyé par @%s. Vérifiez Telegram.", me.get("username"))
        return 0
    log.error("Le bot est valide mais l'envoi a échoué : vérifiez TELEGRAM_CHAT_ID "
              "et que vous avez bien envoyé /start au bot.")
    return 1


def cmd_get_chat_id(notifier: TelegramNotifier) -> int:
    if not notifier.token:
        log.error("TELEGRAM_BOT_TOKEN doit être défini (fichier .env).")
        return 2
    try:
        chats = chat_ids_from_updates(notifier.get_updates())
    except TelegramError as e:
        log.error("Erreur Telegram : %s", e)
        return 1
    if not chats:
        log.info("Aucun message reçu. Envoyez « /start » à votre bot dans Telegram puis relancez.")
        return 1
    # print et non log : commande locale, l'id doit s'afficher en clair (les logs, eux, le masquent)
    for chat_id, desc in chats.items():
        print(f"TELEGRAM_CHAT_ID={chat_id}   ({desc})")
    return 0


def cmd_stats(db: str) -> int:
    if not Path(db).exists():
        log.info("Aucune base pour l'instant (%s).", db)
        return 0
    with Storage(db, readonly=True) as st:
        log.info("%-22s %6s %6s %8s  %s", "source", "vues", "échecs", "seedée", "dernier succès (Djibouti)")
        for s in st.source_stats():
            log.info("%-22s %6d %6d %8s  %s", s["source"], s["seen_count"], s["consecutive_failures"],
                     "oui" if s["seeded"] else "non", timeutil.fmt(s["last_success"]))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    load_dotenv(ROOT / ".env")  # avant les logs : le masquage a besoin des secrets
    setup_console(args.verbose)
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    if args.stats:
        return cmd_stats(args.db)
    if args.get_chat_id:
        return cmd_get_chat_id(TelegramNotifier(token, chat_id))
    if args.test_telegram:
        return cmd_test_telegram(TelegramNotifier(token, chat_id))

    if args.all and not args.dry_run:
        log.error("--all n'est autorisé qu'avec --dry-run (sinon ce serait un envoi massif).")
        return 2

    config = load_config(args.config)
    settings = config["settings"]
    notifier = TelegramNotifier(token, chat_id, dry_run=args.dry_run, out=log.info)
    if not args.dry_run and not args.seed and not notifier.configured:
        log.error("TELEGRAM_BOT_TOKEN et TELEGRAM_CHAT_ID doivent être définis "
                  "(fichier .env en local, secrets GitHub en production). "
                  "Utilisez --dry-run pour tester sans Telegram.")
        return 2

    sources = build_sources(config, HttpClient(), only=args.source)
    if not sources:
        log.warning("Aucune source activée dans %s (section « sources »).", args.config)
        return 0

    mode = " + ".join(m for m, on in (("DRY-RUN", args.dry_run), ("SEED", args.seed)) if on) or "NORMAL"
    log.info("djib-alertes — %s (heure de Djibouti) — mode %s — %d source(s) : %s",
             timeutil.now().strftime("%d/%m/%Y %H:%M"), mode, len(sources),
             ", ".join(s.name for s in sources))

    preview = args.preview if args.preview is not None else (5 if args.dry_run else 0)
    watched = [(s.name, s.label) for s in sources]
    # Commandes Telegram et résumé quotidien : seulement lors d'une exécution normale complète.
    full_run = not (args.dry_run or args.seed or args.source)
    with Storage(args.db, readonly=args.dry_run) as storage:
        if args.summary_now:
            notifier.send(build_summary(storage, watched, timeutil.now()))
            return 0
        if full_run and notifier.configured:
            commands = CommandProcessor(storage, notifier, config, watched)
            commands.ensure_menu()
            commands.process()
        report = run(
            sources,
            storage,
            notifier,
            build_filters(config),
            seed=args.seed,
            max_messages=int(settings["max_messages_per_run"]),
            failure_threshold=int(settings["failure_alert_threshold"]),
            send_attempts=int(settings["send_attempts"]),
            preview=preview,
            ignore_seen=args.all,
            paused=storage.paused,
        )
        if full_run:
            maybe_send_summary(storage, notifier, watched, config)

    failed = [r for r in report.results if not r.ok]
    log.info("Terminé : %d offre(s) à notifier, %d envoyée(s)%s, %d source(s) en échec.",
             len(report.to_notify), len(report.sent),
             " (simulé)" if args.dry_run else "", len(failed))
    # Code retour 0 même si des sources échouent : c'est géré par les alertes,
    # inutile de faire échouer le workflow GitHub.
    return 0


if __name__ == "__main__":
    sys.exit(main())
