"""Safe file writes for the synced vault.

The vault syncs through OneDrive, so a file must never be seen half-written: write a
"<name>.tmp" next to it, then replace the real file in one step. Every writer in the app uses
these two helpers.
"""

from __future__ import annotations

import json
from pathlib import Path


def atomic_write(path: Path, text: str, *, newline: str | None = None) -> None:
    """Write text to path atomically (creating its folder). newline="" keeps the text's own
    line endings exactly (notes); the default writes the platform's."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline=newline)
    tmp.replace(path)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def atomic_write_json(path: Path, data, *, indent: int = 2) -> None:
    atomic_write(path, json.dumps(data, indent=indent, ensure_ascii=False))
