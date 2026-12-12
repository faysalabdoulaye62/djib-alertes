"""Envoi des notifications Telegram (Bot API appelée directement en HTTP)."""

from __future__ import annotations

import html
import logging
import re
import time
from typing import Callable, Iterable, Sequence

import requests

from .models import Offer

log = logging.getLogger(__name__)

API_URL = "https://api.telegram.org/bot{token}/{method}"
# Limite Telegram : 4096 caractères par message. On garde une marge.
MAX_MESSAGE_LEN = 4000
# Telegram tolère ~1 message/s dans une même discussion.
MIN_INTERVAL = 1.1

CATEGORY_STYLE = {
    "emploi": ("🆕", "EMPLOI"),
    "appel_offres": ("📑", "APPEL D'OFFRES"),
}


class TelegramError(Exception):
    pass


def esc(text: object) -> str:
    return html.escape(str(text), quote=False)


def _fmt_date(d) -> str:
    return d.strftime("%d/%m/%Y")


def format_offer(offer: Offer, source_label: str | None = None) -> str:
    emoji, label = CATEGORY_STYLE.get(offer.category, ("🆕", offer.category.upper()))
    lines = [f"{emoji} <b>[{label}] {esc(offer.title)}</b>"]
    if offer.org:
        lines.append(f"🏢 {esc(offer.org)}")
    lines.append(f"📍 Source : {esc(source_label or offer.source)}")
    dates = []
    if offer.published:
        dates.append(f"📅 Publiée : {_fmt_date(offer.published)}")
    if offer.deadline:
        dates.append(f"⏳ Limite : {_fmt_date(offer.deadline)}")
    if dates:
        lines.append(" · ".join(dates))
    lines.append(f"🔗 {esc(offer.url)}")
    return "\n".join(lines)


def format_recap(offers: Sequence[Offer], labels: dict[str, str] | None = None) -> str:
    labels = labels or {}
    lines = [f"📋 <b>{len(offers)} autres nouvelles offres</b>"]
    for o in offers:
        _, label = CATEGORY_STYLE.get(o.category, ("", o.category.upper()))
        label_src = labels.get(o.source, o.source)
        extra = " — ".join(x for x in (o.org if o.org != label_src else None, label_src) if x)
        href = html.escape(o.url, quote=True)
        line = f'• [{label}] <a href="{href}">{esc(o.title)}</a>'
        if o.deadline:
            line += f" (⏳ {_fmt_date(o.deadline)})"
        lines.append(f"{line}\n   <i>{esc(extra)}</i>")
    return "\n".join(lines)


def format_source_down(label: str, failures: int, error: str) -> str:
    error = error if len(error) <= 300 else error[:300] + "…"
    return (
        f"⚠️ <b>Source {esc(label)} en panne</b> ({failures} échecs consécutifs)\n"
        f"Dernière erreur : <code>{esc(error)}</code>\n"
        "Plus d'alerte pour cette source jusqu'à ce qu'elle refonctionne."
    )


def format_source_recovered(label: str) -> str:
    return f"✅ Source <b>{esc(label)}</b> rétablie."


def split_message(text: str, limit: int = MAX_MESSAGE_LEN) -> list[str]:
    """Découpe un texte trop long sur les sauts de ligne (une ligne n'est
    jamais coupée, sauf si elle dépasse à elle seule la limite)."""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    current = ""
    for line in text.split("\n"):
        while len(line) > limit:  # ligne géante : coupe brutale
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def html_to_console(text: str) -> str:
    text = re.sub(r'<a href="([^"]*)">(.*?)</a>', r"\2 <\1>", text)
    return html.unescape(re.sub(r"</?(b|i|code)>", "", text))


class TelegramNotifier:
    def __init__(
        self,
        token: str | None,
        chat_id: str | None,
        *,
        dry_run: bool = False,
        session: requests.Session | None = None,
        min_interval: float = MIN_INTERVAL,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        out: Callable[[str], None] = print,
    ):
        self.token = token or ""
        self.chat_id = chat_id or ""
        self.dry_run = dry_run
        self.session = session or requests.Session()
        self.min_interval = min_interval
        self.sleep = sleep
        self.clock = clock
        self.out = out
        self._last_send: float | None = None
        self.sent_count = 0
        self.last_error = ""


    @property
    def configured(self) -> bool:
        return bool(self.token and self.chat_id)

    def _redact(self, text: str) -> str:
        return text.replace(self.token, "***") if self.token else text

    def call(self, method: str, payload: dict | None = None, *, max_retries: int = 3) -> dict:
        """Appel brut à la Bot API. Le token n'apparaît jamais dans les erreurs."""
        if not self.token:
            raise TelegramError("TELEGRAM_BOT_TOKEN manquant")
        url = API_URL.format(token=self.token, method=method)
        for attempt in range(max_retries + 1):
            try:
                resp = self.session.post(url, json=payload or {}, timeout=20)
                data = resp.json()
            except (requests.RequestException, ValueError) as e:
                if attempt < max_retries:
                    self.sleep(2)
                    continue
                raise TelegramError(self._redact(f"{type(e).__name__}: {e}")) from None
            if data.get("ok"):
                return data
            retry_after = (data.get("parameters") or {}).get("retry_after")
            if data.get("error_code") == 429 and retry_after and attempt < max_retries:
                log.warning("Telegram anti-flood : pause de %s s", retry_after)
                self.sleep(float(retry_after) + 0.5)
                continue
            raise TelegramError(
                self._redact(f"{data.get('error_code')}: {data.get('description')}")
            )
        raise TelegramError("Nombre maximal de tentatives atteint")  # pragma: no cover

    def _throttle(self) -> None:
        if self._last_send is not None:
            wait = self.min_interval - (self.clock() - self._last_send)
            if wait > 0:
                self.sleep(wait)
        self._last_send = self.clock()

    def send(self, text: str) -> bool:
        """Envoie un message (découpé si besoin). True si tout est parti."""
        for chunk in split_message(text):
            if self.dry_run:
                self.out("─" * 60 + "\n[DRY-RUN] Message Telegram :\n" + html_to_console(chunk))
                self.sent_count += 1
                continue
            self._throttle()
            try:
                self.call(
                    "sendMessage",
                    {
                        "chat_id": self.chat_id,
                        "text": chunk,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": True,
                    },
                )
                self.sent_count += 1
            except TelegramError as e:
                self.last_error = str(e)
                log.error("Échec d'envoi Telegram : %s", e)
                return False
        return True

    def send_offers(
        self,
        offers: Sequence[Offer],
        labels: dict[str, str] | None = None,
        max_messages: int = 20,
    ) -> list[Offer]:
        """Envoie une notification par offre, dans la limite de `max_messages`.

        Au-delà, les (max_messages - 1) premières partent individuellement et
        toutes les autres sont regroupées dans un message récapitulatif.
        Renvoie les offres effectivement envoyées.
        """
        labels = labels or {}
        if len(offers) <= max_messages:
            individual, grouped = list(offers), []
        else:
            individual = list(offers[: max_messages - 1])
            grouped = list(offers[max_messages - 1 :])
        sent: list[Offer] = []
        for o in individual:
            if self.send(format_offer(o, labels.get(o.source))):
                sent.append(o)
        if grouped and self.send(format_recap(grouped, labels)):
            sent.extend(grouped)
        return sent

    def get_updates(self) -> list[dict]:
        return self.call("getUpdates").get("result", [])

    def get_me(self) -> dict:
        return self.call("getMe").get("result", {})


def chat_ids_from_updates(updates: Iterable[dict]) -> dict[str, str]:
    """{chat_id: description} à partir de la réponse de getUpdates."""
    chats: dict[str, str] = {}
    for u in updates:
        for key in ("message", "channel_post", "edited_message", "my_chat_member"):
            chat = (u.get(key) or {}).get("chat")
            if chat:
                name = chat.get("title") or " ".join(
                    x for x in (chat.get("first_name"), chat.get("last_name")) if x
                ) or chat.get("username", "")
                chats[str(chat["id"])] = f"{chat.get('type')} — {name}"
    return chats
