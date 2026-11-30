"""Small per-computer UI state (e.g. whether the radar is shown): ~/.selforg/state.json.

Kept apart from config.toml, so the app never rewrites the settings file you edit by hand.
"""

from __future__ import annotations

from pathlib import Path

from selforg.core import local
from selforg.core.files import atomic_write_json, read_json

FILE = "state.json"


def load_state(path: Path | None = None) -> dict:
    data = read_json(path or local.path(FILE), {})
    return data if isinstance(data, dict) else {}


def save_state(key: str, value, path: Path | None = None) -> None:
    path = path or local.path(FILE)
    state = load_state(path)
    state[key] = value
    atomic_write_json(path, state)
