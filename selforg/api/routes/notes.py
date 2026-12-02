"""The notes vault (core/vault.py): tree, read/write, create/rename/trash, search, tags,
the trash window, export and Organize."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.api.convert import file_version, iso
from selforg.core import export, study
from selforg.core.files import atomic_write
from selforg.core.vault import TEXT_EXTS, is_hidden, wikilinks_to_markdown

router = APIRouter(tags=["notes"])


def _tree(ctx: Context, folder: Path) -> list[dict]:
    entries = []
    try:
        children = sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except OSError:
        return []
    for p in children:
        if is_hidden(p) or p.suffix == ".tmp":
            continue
        if p.is_dir():
            entries.append({"name": p.name, "path": ctx.rel(p), "type": "folder", "children": _tree(ctx, p)})
        else:
            entries.append({"name": p.name, "path": ctx.rel(p),
                            "type": "note" if p.suffix.lower() in TEXT_EXTS else "file"})
    return entries


@router.get("/notes/tree")
def tree(ctx: Context = Depends(get_ctx)) -> list[dict]:
    return _tree(ctx, ctx.root)


# ---- read / write ------------------------------------------------------------------

def _file_json(ctx: Context, path: Path) -> dict:
    return {"path": ctx.rel(path), "name": path.name, "text": path.read_text(encoding="utf-8", errors="replace"),
            "version": file_version(path), "abs": str(path)}


class NoteWrite(BaseModel):
    path: str
    text: str
    version: str | None = None  # from GET; a mismatch means it changed elsewhere
    # On a mismatch: False = refuse (409); True = keep both, like the TUI: the version on disk
    # (from another computer) is kept as "<name> (synced copy <date>).md", then ours is saved.
    keep_both: bool = False


@router.get("/notes/file")
def read_note(path: str, ctx: Context = Depends(get_ctx)) -> dict:
    return _file_json(ctx, ctx.path(path, text=True))


@router.put("/notes/file")
def write_note(body: NoteWrite, ctx: Context = Depends(get_ctx)) -> dict:
    target = ctx.path(body.path, text=True, exists=not body.keep_both)  # keep_both recreates a deleted note
    copy = None
    with ctx.lock:
        if body.version is not None and file_version(target) != body.version:
            if not body.keep_both:
                raise HTTPException(409, f"{body.path} changed somewhere else (another window or computer).")
            if target.exists():
                copy = target.with_name(f"{target.stem} (synced copy {datetime.now():%Y-%m-%d %H%M}){target.suffix}")
                n = 2
                while copy.exists():
                    copy = copy.with_name(f"{target.stem} (synced copy {datetime.now():%Y-%m-%d %H%M} {n}){target.suffix}")
                    n += 1
                target.replace(copy)
        atomic_write(target, body.text, newline="")  # keeps the note's own line endings
    return {"path": body.path, "version": file_version(target), "synced_copy": ctx.rel(copy) if copy else None}


class SaveCopy(BaseModel):
    path: str  # the original note
    text: str
    label: str = "organized"  # -> "<name> (organized).md", "(organized 2)", ...


@router.post("/notes/save-copy")
def save_copy(body: SaveCopy, ctx: Context = Depends(get_ctx)) -> dict:
    """Save text next to a note under a new name, never overwriting anything."""
    src = ctx.path(body.path, text=True)
    label = " ".join(body.label.split())[:40] or "copy"
    with ctx.lock:
        dest, n = src.with_name(f"{src.stem} ({label}){src.suffix}"), 2
        while dest.exists():
            dest = src.with_name(f"{src.stem} ({label} {n}){src.suffix}")
            n += 1
        atomic_write(dest, body.text, newline="")
    return {"path": ctx.rel(dest)}


class RenderBody(BaseModel):
    text: str
    title: str = ""


@router.post("/notes/render")
def render(body: RenderBody) -> dict:
    """The Preview view: a whole HTML page (same look as Export). [[links]] become
    <a href="wiki:Target"> so the UI can open them. Raw HTML in notes is not rendered."""
    return {"html": export.to_html(wikilinks_to_markdown(body.text), body.title)}


# ---- create / rename / trash ---------------------------------------------------------

class NewItem(BaseModel):
    folder: str = ""  # "" = vault root
    name: str
    text: str | None = None  # new notes only: starting text instead of "# <name>"


class Rename(BaseModel):
    path: str
    new_path: str  # relative to the vault root, so "CS201/lec4" moves a note into CS201


class PathBody(BaseModel):
    path: str


def _folder(ctx: Context, rel: str) -> Path:
    if not rel.strip():
        return ctx.root
    path = ctx.path(rel)
    if not path.is_dir():
        raise HTTPException(400, f"{rel} isn't a folder")
    return path


@router.post("/notes/note")
def new_note(body: NewItem, ctx: Context = Depends(get_ctx)) -> dict:
    path = ctx.vault.create_note(_folder(ctx, body.folder), body.name)
    if body.text is not None:
        atomic_write(path, body.text, newline="")
    return _file_json(ctx, path)


@router.post("/notes/folder")
def new_folder(body: NewItem, ctx: Context = Depends(get_ctx)) -> dict:
    path = ctx.vault.create_folder(_folder(ctx, body.folder), body.name)
    return {"path": ctx.rel(path)}


@router.post("/notes/rename")
def rename(body: Rename, ctx: Context = Depends(get_ctx)) -> dict:
    return {"path": ctx.rel(ctx.vault.rename(ctx.path(body.path), body.new_path))}


@router.post("/notes/trash")
def trash(body: PathBody, ctx: Context = Depends(get_ctx)) -> dict:
    """Move a note or folder to <vault>/.trash (restorable from the Trash window)."""
    path = ctx.path(body.path)
    if path == ctx.root:
        raise HTTPException(400, "Can't delete the vault itself")
    return {"ok": True, "id": ctx.vault.trash(path).name}  # the id restores it (Undo)


# ---- search / links / tags ----------------------------------------------------------

@router.get("/notes/search")
def search(q: str, limit: int = 200, ctx: Context = Depends(get_ctx)) -> list[dict]:
    return [{"path": ctx.rel(h.path), "line": h.line, "text": h.text} for h in ctx.vault.search(q, limit)]


@router.get("/notes/link")
def resolve_link(target: str, ctx: Context = Depends(get_ctx)) -> dict:
    """Where a [[wikilink]] points."""
    found = ctx.vault.find_note(target)
    if found is None:
        raise HTTPException(404, f"No note called {target}")
    return {"path": ctx.rel(found)}


@router.get("/notes/tags")
def tags(ctx: Context = Depends(get_ctx)) -> dict:
    """{tag: [{path, line}]}, most-used first."""
    return {tag: [{"path": ctx.rel(p), "line": line} for p, line in uses]
            for tag, uses in ctx.vault.tags().items()}


# ---- trash window --------------------------------------------------------------------

class TrashPick(BaseModel):
    ids: list[str] | None = None  # trash entry names; None = everything (empty only)


def _trash_item(item) -> dict:
    return {"id": item.path.name, "name": item.name, "original": item.original,
            "deleted": iso(item.deleted), "is_dir": item.is_dir, "size": item.size}


def _picked(ctx: Context, ids: list[str] | None):
    items = ctx.vault.trash_items()
    if ids is None:
        return items
    wanted = set(ids)
    return [i for i in items if i.path.name in wanted]


@router.get("/trash")
def list_trash(ctx: Context = Depends(get_ctx)) -> list[dict]:
    return [_trash_item(i) for i in ctx.vault.trash_items()]


@router.post("/trash/restore")
def restore(body: TrashPick, ctx: Context = Depends(get_ctx)) -> list[str]:
    if not body.ids:
        raise HTTPException(400, "Pick what to restore")
    return [ctx.rel(ctx.vault.restore(i)) for i in _picked(ctx, body.ids)]


@router.post("/trash/empty")
def empty_trash(body: TrashPick, ctx: Context = Depends(get_ctx)) -> dict:
    """Send items to the computer's Recycle Bin (still recoverable there)."""
    return {"sent": ctx.vault.empty_trash(_picked(ctx, body.ids))}


# ---- export / organize ----------------------------------------------------------------

class ExportBody(BaseModel):
    path: str
    format: str  # docx | pdf | html
    folder: str | None = None  # absolute folder on this computer; default Downloads


@router.get("/notes/export/formats")
def export_formats(ctx: Context = Depends(get_ctx)) -> dict:
    folder = export.default_folder()
    ctx.grants.add(folder.resolve())  # (the engine's own suggestion: no need to pick it)
    return {"formats": export.FORMATS, "default_folder": str(folder)}


@router.post("/notes/export")
def export_note(body: ExportBody, ctx: Context = Depends(get_ctx)) -> dict:
    note = ctx.path(body.path, text=True)
    dest = export.export_note(note, body.format, ctx.granted(body.folder) if body.folder else None)
    return {"file": str(dest)}


@router.post("/notes/organize")
def organize(body: PathBody, ctx: Context = Depends(get_ctx)) -> dict:
    """Ask Claude for a tidier version of a note. The job's result is {path, text, source};
    nothing is written: the UI shows it and saves it through PUT /notes/file if accepted."""
    note = ctx.path(body.path, text=True)
    source = note.read_text(encoding="utf-8")

    def work(job):
        return {"path": body.path, "source": source, "text": study.organize_note(source, ctx.model)}

    return ctx.jobs.submit("organize", work, f"Organizing {note.name}").to_json()
