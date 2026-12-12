"""Lecture de robots.txt avec jokers (`*`, `$`), selon la RFC 9309.

`urllib.robotparser` de Python ignore les jokers : une règle comme
`Disallow: /*/rss.xml` y est lue littéralement et ne bloque rien.
Ici :
- on choisit le groupe User-agent le plus spécifique qui nous concerne, sinon `*` ;
- la règle dont le motif est le plus long l'emporte ; à égalité, Allow gagne.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit


def _to_regex(pattern: str) -> re.Pattern:
    anchored = pattern.endswith("$")
    if anchored:
        pattern = pattern[:-1]
    body = ".*".join(re.escape(part) for part in pattern.split("*"))
    return re.compile(body + ("$" if anchored else ""))


class RobotsRules:
    def __init__(self, text: str, agent: str):
        agent = agent.lower()
        groups: list[tuple[list[str], list[tuple[bool, str]]]] = []
        agents: list[str] = []
        rules: list[tuple[bool, str]] = []
        last_was_agent = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, value = (x.strip() for x in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                if not last_was_agent and (agents or rules):
                    groups.append((agents, rules))
                    agents, rules = [], []
                agents.append(value.lower())
                last_was_agent = True
            elif key in ("allow", "disallow"):
                last_was_agent = False
                if value:  # « Disallow: » vide = tout autorisé
                    rules.append((key == "allow", value))
            else:
                last_was_agent = False
        if agents or rules:
            groups.append((agents, rules))

        specific = [r for a, r in groups if any(x != "*" and x in agent for x in a)]
        chosen = specific or [r for a, r in groups if "*" in a]
        self.rules = [
            (allow, len(p), _to_regex(p)) for group in chosen for allow, p in group
        ]

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        best: tuple[int, bool] | None = None
        for allow, length, regex in self.rules:
            if regex.match(path):
                if best is None or length > best[0] or (length == best[0] and allow):
                    best = (length, allow)
        return True if best is None else best[1]


class AllowAll:
    def allowed(self, url: str) -> bool:
        return True


class DisallowAll:
    def allowed(self, url: str) -> bool:
        return False
