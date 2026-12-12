"""Registre des sources.

Chaque fichier de ce dossier déclare sa source avec le décorateur @register ;
tous les modules sont importés automatiquement. Une source n'est exécutée que
si elle est activée dans config.yaml (section `sources`).
"""

from __future__ import annotations

import importlib
import logging
import pkgutil

from .base import HttpClient, Source

log = logging.getLogger(__name__)

REGISTRY: dict[str, type[Source]] = {}


def register(cls: type[Source]) -> type[Source]:
    if cls.name in REGISTRY and REGISTRY[cls.name] is not cls:
        raise ValueError(f"Source déjà enregistrée : {cls.name}")
    REGISTRY[cls.name] = cls
    return cls


def load_all() -> dict[str, type[Source]]:
    for mod in pkgutil.iter_modules(__path__):
        if mod.name != "base":
            importlib.import_module(f"{__name__}.{mod.name}")
    return REGISTRY


def build_sources(config: dict, http: HttpClient, only: list[str] | None = None) -> list[Source]:
    """Instancie les sources activées (ou celles demandées avec --source,
    même désactivées)."""
    load_all()
    sources_cfg = config.get("sources") or {}
    if only:
        unknown = [n for n in only if n not in REGISTRY]
        if unknown:
            raise SystemExit(
                f"Source(s) inconnue(s) : {', '.join(unknown)}. "
                f"Disponibles : {', '.join(sorted(REGISTRY))}"
            )
        names = list(only)
    else:
        names = [n for n, c in sources_cfg.items() if (c or {}).get("enabled", False)]
        for n in names:
            if n not in REGISTRY:
                raise SystemExit(f"config.yaml active une source inconnue : {n}")
    sources = []
    for n in names:
        src = REGISTRY[n](http, sources_cfg.get(n) or {})
        reason = src.missing_config()
        if reason:
            log.info("○ %s ignorée : %s", src.label, reason)
            continue
        sources.append(src)
    return sources


__all__ = ["REGISTRY", "register", "load_all", "build_sources", "HttpClient", "Source"]
