"""File operations for the notes vault (no UI code here).

Notes are plain files under the vault root. Folders starting with '_' or '.'
are app-internal (e.g. _tasks, .trash) and hidden from the notes tree.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

TEXT_EXTS = {".md", ".txt"}
TRASH = ".trash"
_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]")


class VaultError(Exception):
    pass


def is_hidden(path: Path) -> bool:
    return path.name.startswith((".", "_"))


@dataclass
class SearchHit:
    path: Path
    line: int  # 0-based
    text: str


class Vault:
    def __init__(self, root: Path):
        self.root = root.resolve()

    # ---- paths ------------------------------------------------------------

    def rel(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()

    def resolve(self, rel: str) -> Path:
        """Turn a user-typed relative path into an absolute one inside the vault."""
        rel = rel.strip().strip("/\\")
        if not rel:
            raise VaultError("Name can't be empty")
        path = (self.root / rel).resolve()
        if path != self.root and self.root not in path.parents:
            raise VaultError("Path must stay inside the vault")
        if any(is_hidden(Path(part)) for part in path.relative_to(self.root).parts):
            raise VaultError("Names starting with '.' or '_' are reserved")
        return path

    def folder_of(self, path: Path | None) -> Path:
        if path is None:
            return self.root
        return path if path.is_dir() else path.parent

    # ---- create / rename / delete -----------------------------------------

    def create_note(self, folder: Path, name: str) -> Path:
        path = self.resolve(self._join(folder, name))
        if not path.suffix:
            path = path.with_suffix(".md")
        if path.exists():
            raise VaultError(f"{self.rel(path)} already exists")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {path.stem}\n\n", encoding="utf-8")
        return path

    def create_folder(self, parent: Path, name: str) -> Path:
        path = self.resolve(self._join(parent, name))
        if path.exists():
            raise VaultError(f"{self.rel(path)} already exists")
        path.mkdir(parents=True)
        return path

    def rename(self, src: Path, new_rel: str) -> Path:
        """Rename or move. `new_rel` is relative to the vault root, so
        'CS201/lec4' moves a note into CS201."""
        dest = self.resolve(new_rel)
        if src.is_file() and not dest.suffix:
            dest = dest.with_suffix(src.suffix)
        if dest.exists():
            raise VaultError(f"{self.rel(dest)} already exists")
        if src.is_dir() and (dest == src or src in dest.parents):
            raise VaultError("Can't move a folder inside itself")
        dest.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dest)
        return dest

    def trash(self, path: Path) -> Path:
        """Move to <vault>/.trash instead of deleting permanently."""
        trash_dir = self.root / TRASH
        trash_dir.mkdir(exist_ok=True)
        dest = trash_dir / f"{datetime.now():%Y%m%d-%H%M%S}-{path.name}"
        shutil.move(str(path), dest)
        return dest

    def _join(self, folder: Path, name: str) -> str:
        base = "" if folder == self.root else self.rel(folder) + "/"
        return base + name.strip().strip("/\\")

    # ---- reading ----------------------------------------------------------

    def notes(self) -> list[Path]:
        out = []
        for path in self.root.rglob("*"):
            rel_parts = path.relative_to(self.root).parts
            if any(is_hidden(Path(p)) for p in rel_parts):
                continue
            if path.is_file() and path.suffix.lower() in TEXT_EXTS:
                out.append(path)
        return sorted(out)

    def search(self, query: str, limit: int = 200) -> list[SearchHit]:
        """Case-insensitive search over note names and contents."""
        q = query.lower().strip()
        if not q:
            return []
        hits: list[SearchHit] = []
        for path in self.notes():
            if q in path.stem.lower():
                hits.append(SearchHit(path, 0, "(name match)"))
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for i, line in enumerate(lines):
                if q in line.lower():
                    hits.append(SearchHit(path, i, line.strip()))
                    if len(hits) >= limit:
                        return hits
        return hits

    def find_note(self, target: str) -> Path | None:
        """Resolve a [[wikilink]] target: exact relative path first, then by name."""
        target = target.strip().removesuffix(".md").lower()
        by_name = None
        for path in self.notes():
            rel = self.rel(path).removesuffix(path.suffix).lower()
            if rel == target:
                return path
            if by_name is None and path.stem.lower() == target.rsplit("/", 1)[-1]:
                by_name = path
        return by_name


def wikilinks_to_markdown(text: str) -> str:
    """Rewrite [[Note|alias]] as [alias](wiki:Note) so the preview can render
    them as clickable links."""

    def sub(m: re.Match) -> str:
        target, alias = m.group(1).strip(), m.group(2)
        return f"[{(alias or target).strip()}](wiki:{quote(target)})"

    return _WIKILINK_RE.sub(sub, text)
