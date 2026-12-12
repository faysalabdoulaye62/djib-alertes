"""Chargement de config.yaml et du fichier .env."""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from .models import CATEGORIES

DEFAULT_SETTINGS = {
    "max_messages_per_run": 20,
    "failure_alert_threshold": 3,
    "send_attempts": 3,
}


def load_config(path: str | Path) -> dict:
    path = Path(path)
    with path.open(encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
    if not isinstance(config, dict):
        raise ValueError(f"{path} : le fichier doit contenir un dictionnaire YAML")
    categories = config.get("categories") or {}
    for name in categories:
        if name not in CATEGORIES:
            raise ValueError(f"{path} : catégorie inconnue {name!r} (attendu : {', '.join(CATEGORIES)})")
    config["categories"] = categories
    config["sources"] = config.get("sources") or {}
    config["settings"] = {**DEFAULT_SETTINGS, **(config.get("settings") or {})}
    return config


def load_dotenv(path: str | Path) -> None:
    """Mini-lecteur de .env (KEY=VALUE). N'écrase pas les variables déjà
    définies : sur GitHub Actions ce sont les secrets qui priment."""
    path = Path(path)
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and not os.environ.get(key):
            os.environ[key] = value
