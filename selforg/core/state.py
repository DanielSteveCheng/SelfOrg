"""Small per-computer UI state (e.g. whether the radar is shown).

Stored in ~/.selforg/state.json, separate from config.toml so the app never
rewrites the settings file you edit by hand.
"""

from __future__ import annotations

import json
from pathlib import Path

STATE_PATH = Path.home() / ".selforg" / "state.json"


def load_state(path: Path | None = None) -> dict:
    path = path or STATE_PATH
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(key: str, value, path: Path | None = None) -> None:
    path = path or STATE_PATH
    state = load_state(path)
    state[key] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")
