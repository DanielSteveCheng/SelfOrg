"""File operations for the notes vault (no UI code here).

Notes are plain files under the vault root. Folders starting with '_' or '.'
are app-internal (e.g. _tasks, .trash) and hidden from the notes tree.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

TEXT_EXTS = {".md", ".txt"}
TRASH = ".trash"
_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]")


TRASH_INDEX = "_index.json"
_TRASH_NAME_RE = re.compile(r"^(\d{8}-\d{6})-(?:(\d+)-)?(.+)$")


_TAG_RE = re.compile(r"(?<![\w#&/=])#([A-Za-z][\w/-]*)")
_CODE_SPAN_RE = re.compile(r"`[^`]*`")
_FENCE_LINE_RE = re.compile(r"^\s*(```|~~~)")


def find_tags(text: str) -> list[tuple[str, int]]:
    """[(tag, line number)] for #tags in a note (lower-cased, without '#').
    Ignores headings' '#', code blocks/spans, links like page#section and HTML entities."""
    out, in_code = [], False
    for i, line in enumerate(text.splitlines()):
        if _FENCE_LINE_RE.match(line):
            in_code = not in_code
            continue
        if in_code:
            continue
        for m in _TAG_RE.finditer(_CODE_SPAN_RE.sub(" ", line)):
            out.append((m.group(1).lower().rstrip("/-"), i))
    return out


class VaultError(Exception):
    pass


@dataclass
class TrashItem:
    path: Path  # where it is now, inside .trash
    name: str  # its original name
    original: str | None  # where it was, relative to the vault (None = not recorded)
    deleted: datetime | None
    is_dir: bool
    size: int  # bytes (folders: total)


def _size(path: Path) -> int:
    try:
        if path.is_file():
            return path.stat().st_size
        return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    except OSError:
        return 0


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

    # ---- trash ------------------------------------------------------------
    # Deleting moves items to <vault>/.trash/<YYYYmmdd-HHMMSS>-<name> and records where
    # they came from in .trash/_index.json, so they can be restored to the same place.

    @property
    def trash_dir(self) -> Path:
        return self.root / TRASH

    def _trash_index(self) -> dict[str, dict]:
        try:
            return json.loads((self.trash_dir / TRASH_INDEX).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_trash_index(self, index: dict[str, dict]) -> None:
        self.trash_dir.mkdir(exist_ok=True)
        path = self.trash_dir / TRASH_INDEX
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(index, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    def trash(self, path: Path) -> Path:
        """Move to <vault>/.trash instead of deleting permanently."""
        self.trash_dir.mkdir(exist_ok=True)
        now = datetime.now()
        dest = self.trash_dir / f"{now:%Y%m%d-%H%M%S}-{path.name}"
        n = 2
        while dest.exists():  # two deletes of the same name in the same second
            dest = self.trash_dir / f"{now:%Y%m%d-%H%M%S}-{n}-{path.name}"
            n += 1
        original = self.rel(path)
        shutil.move(str(path), dest)
        index = self._trash_index()
        index[dest.name] = {"original": original, "deleted": now.isoformat(timespec="seconds")}
        self._save_trash_index(index)
        return dest

    def trash_items(self) -> list[TrashItem]:
        """Everything in .trash, newest first."""
        if not self.trash_dir.is_dir():
            return []
        index = self._trash_index()
        items = []
        for path in self.trash_dir.iterdir():
            if path.name in (TRASH_INDEX, TRASH_INDEX + ".tmp"):
                continue
            info = index.get(path.name, {})
            m = _TRASH_NAME_RE.match(path.name)
            name = m.group(3) if m else path.name
            try:
                deleted = datetime.fromisoformat(info["deleted"]) if "deleted" in info else \
                    datetime.strptime(m.group(1), "%Y%m%d-%H%M%S") if m else None
            except ValueError:
                deleted = None
            items.append(TrashItem(path, name, info.get("original"), deleted, path.is_dir(), _size(path)))
        return sorted(items, key=lambda i: i.deleted or datetime.min, reverse=True)

    def restore(self, item: TrashItem) -> Path:
        """Move an item back where it was (or the vault root if unknown). Never overwrites:
        if something is already there, the restored copy gets ' (restored)' in its name."""
        target = self.root / item.original if item.original else self.root / item.name
        if self.root not in target.resolve().parents and target.resolve() != self.root:
            target = self.root / item.name
        if target.exists():
            stem, suffix = (target.name, "") if item.is_dir else (target.stem, target.suffix)
            n = 1
            while target.exists():
                label = " (restored)" if n == 1 else f" (restored {n})"
                target = target.with_name(f"{stem}{label}{suffix}")
                n += 1
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(item.path), target)
        index = self._trash_index()
        if index.pop(item.path.name, None) is not None:
            self._save_trash_index(index)
        return target

    def empty_trash(self, items: list[TrashItem] | None = None) -> int:
        """Send items (default: everything) from .trash to the computer's Recycle Bin /
        Trash, so the OS can still recover them. Returns how many were sent."""
        from send2trash import send2trash

        items = self.trash_items() if items is None else items
        index = self._trash_index()
        sent = 0
        for item in items:
            if item.path.exists():
                send2trash(str(item.path))
                sent += 1
            index.pop(item.path.name, None)
        self._save_trash_index(index)
        return sent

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

    def tags(self) -> dict[str, list[tuple[Path, int]]]:
        """Every #tag in the vault -> [(note, line)], most-used first."""
        found: dict[str, list[tuple[Path, int]]] = {}
        for path in self.notes():
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            seen = set()
            for tag, line in find_tags(text):
                if tag not in seen:  # one entry per note (its first mention)
                    seen.add(tag)
                    found.setdefault(tag, []).append((path, line))
        return dict(sorted(found.items(), key=lambda kv: (-len(kv[1]), kv[0])))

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
