"""Safe file writes for the synced vault.

The vault syncs through OneDrive, so a file must never be seen half-written: write a
"<name>.tmp" next to it, then replace the real file in one step. Every writer in the app uses
these two helpers.
"""

from __future__ import annotations

import json
import time
from pathlib import Path


def atomic_write(path: Path, text: str, *, newline: str | None = None) -> None:
    """Write text to path atomically (creating its folder). newline="" keeps the text's own
    line endings exactly (notes); the default writes the platform's."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline=newline)
    _replace(tmp, path)


RETRY_DELAYS = (0.1, 0.25, 0.5, 1.0, 1.5)  # about 3.4 s in all


def _replace(tmp: Path, path: Path) -> None:
    """tmp -> path. On Windows, OneDrive (or an antivirus scan) can hold the file for a moment while
    it syncs it ("Access is denied"); wait and retry instead of failing the save."""
    for delay in (*RETRY_DELAYS, None):
        try:
            tmp.replace(path)
            return
        except PermissionError as err:
            if delay is None:
                try:
                    tmp.unlink()
                except OSError:
                    pass
                raise FileBusyError(path) from err
            time.sleep(delay)


class FileBusyError(PermissionError):
    """Another program kept the file locked through every retry. Nothing was changed."""

    def __init__(self, path: Path):
        super().__init__(f"Couldn't save {path.name}: OneDrive (or another program) is using it right now. "
                         "Nothing was changed. Try again in a moment.")


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    _replace(tmp, path)


def atomic_write_json(path: Path, data, *, indent: int = 2) -> None:
    atomic_write(path, json.dumps(data, indent=indent, ensure_ascii=False))


def read_json(path: Path, default=None):
    """A JSON file's contents, or `default` when it's missing, unreadable or not JSON."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
