"""Catalog of Tizen app ids the integration checks for running and visible state."""

from __future__ import annotations

import json
from pathlib import Path

_DATA = Path(__file__).parent / "data" / "apps.json"


def load_catalog() -> dict[str, str]:
    """Return the shipped ``app id -> name`` catalog."""
    return {str(k): str(v) for k, v in json.loads(_DATA.read_text(encoding="utf-8")).items()}


def parse_extra_apps(text: str) -> dict[str, str]:
    """Parse the options text: one ``id`` or ``id=Name`` per line (or comma separated)."""
    apps: dict[str, str] = {}
    for raw in text.replace(",", "\n").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        app_id, _, name = line.partition("=")
        app_id = app_id.strip()
        if app_id:
            apps[app_id] = name.strip() or app_id
    return apps
