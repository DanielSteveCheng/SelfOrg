"""This computer's own files: `~/.selforg/` (never in the vault, never synced).

    config.toml        settings (config.py)
    state.json         small UI state (core/state.py)
    canvas.json        Canvas address and token (core/canvas.py)
    feed.json          the OpenAlex key (core/feed.py)
    feed_items.json    articles the Feed found (core/feed.py)

Every module asks for its file here at the moment it reads or writes, so one call moves them all:
`use_home(path)` (the API's SELFORG_HOME, for UI tests) or `monkeypatch.setattr(local, "HOME", …)`
(tests/conftest.py does this for every test).
"""

from __future__ import annotations

from pathlib import Path

from selforg.core.files import atomic_write_json, read_json

HOME = Path.home() / ".selforg"


def use_home(folder: Path | str) -> None:
    global HOME
    HOME = Path(folder)


def path(name: str) -> Path:
    return HOME / name


def load(name: str, default=None):
    """A JSON file here, or `default` if it's missing or unreadable."""
    return read_json(path(name), default)


def save(name: str, data) -> None:
    atomic_write_json(path(name), data)
