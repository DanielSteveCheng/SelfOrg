"""Study tab: guides, flashcards (with SRS review) and cheat sheets (core/study.py)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.core import skills, srs, study

router = APIRouter(prefix="/study", tags=["study"])

KINDS = ("guide", "cards", "sheet")


def _item_json(ctx: Context, item: study.StudyItem) -> dict:
    return {"kind": item.kind, "path": ctx.rel(item.path), "abs": str(item.path), "title": item.title,
            "source": item.source, "total": item.total, "due": item.due, "new": item.new,
            "html": ctx.rel(item.html) if item.html else None,
            "html_abs": str(item.html) if item.html else None, "extra": item.extra}


@router.get("/items")
def items(ctx: Context = Depends(get_ctx)) -> list[dict]:
    return [_item_json(ctx, i) for i in study.list_items(ctx.vault)]


@router.get("/formats")
def sheet_formats() -> dict:
    return {"formats": list(skills.build_cheatsheet().FORMATS)}


class Generate(BaseModel):
    kind: str  # guide | cards | sheet
    target: str  # a note or folder, relative to the vault
    instructions: str = ""
    format: str = "letter"  # cheat sheets only
    sides: int = 2


@router.post("/generate")
def generate(body: Generate, ctx: Context = Depends(get_ctx)) -> dict:
    """Start a Claude job. Its result is {kind, path} (the new or regenerated item)."""
    if body.kind not in KINDS:
        raise HTTPException(400, f"kind must be one of {', '.join(KINDS)}")
    target = ctx.path(body.target)
    if body.kind == "sheet" and body.sides not in (1, 2):
        raise HTTPException(400, "sides must be 1 or 2")

    def work(job):
        if body.kind == "guide":
            path = study.make_guide(ctx.vault, target, ctx.model, instructions=body.instructions)
        elif body.kind == "cards":
            path, _, _ = study.make_flashcards(ctx.vault, target, ctx.model, instructions=body.instructions)
        else:
            path, _ = study.make_cheatsheet(ctx.vault, target, ctx.model, body.format, body.sides,
                                            instructions=body.instructions)
        return {"kind": body.kind, "path": ctx.rel(path)}

    label = {"guide": "study guide", "cards": "flashcards", "sheet": "cheat sheet"}[body.kind]
    return ctx.jobs.submit("study", work, f"Making {label} for {target.name}").to_json()


def _deck_path(ctx: Context, rel: str):
    path = ctx.path(rel)
    if path.suffix != ".json":
        raise HTTPException(400, "Not a flashcard deck")
    return path


@router.get("/deck")
def deck(path: str, ctx: Context = Depends(get_ctx)) -> dict:
    """The deck plus today's review queue (ids: due cards first, then new ones) and,
    per card, what each rating would schedule."""
    d = study.load_deck(_deck_path(ctx, path))
    today = date.today()
    return {"deck": d, "queue": [c["id"] for c in study.due_cards(d, today)],
            "previews": {c["id"]: srs.preview(c.get("review"), today) for c in d["cards"]}}


class Review(BaseModel):
    path: str
    card_id: str
    rating: str  # again | hard | good | easy


@router.post("/review")
def review(body: Review, ctx: Context = Depends(get_ctx)) -> dict:
    if body.rating not in srs.RATINGS:
        raise HTTPException(400, f"rating must be one of {', '.join(srs.RATINGS)}")
    path = _deck_path(ctx, body.path)
    with ctx.lock:  # re-read so a review never loses another window's progress
        d = study.load_deck(path)
        card = next((c for c in d["cards"] if c["id"] == body.card_id), None)
        if card is None:
            raise HTTPException(404, "That card isn't in the deck any more")
        card["review"] = srs.schedule(card.get("review"), body.rating, date.today())
        study.save_deck(path, d)
    return {"card_id": body.card_id, "review": card["review"],
            "preview": srs.preview(card["review"], date.today())}


class PathBody(BaseModel):
    path: str


@router.post("/rebuild")
def rebuild(body: PathBody, ctx: Context = Depends(get_ctx)) -> dict:
    """Rebuild a deck's or sheet's HTML page from its JSON / Markdown (after hand edits)."""
    path = ctx.path(body.path)
    html = study.rebuild_deck_html(path) if path.suffix == ".json" else study.rebuild_cheatsheet(path)
    return {"html": ctx.rel(html), "html_abs": str(html)}


@router.post("/delete")
def delete(body: PathBody, ctx: Context = Depends(get_ctx)) -> dict:
    """Move a deck / sheet (and its HTML page) or a guide to the vault's trash."""
    path = ctx.path(body.path)
    for p in (path, path.with_suffix(".html")):
        if p.exists() and (p == path or path.suffix in (".json", ".md") and path.stem.endswith(
                (study.SUFFIX["cards"], study.SUFFIX["sheet"]))):
            ctx.vault.trash(p)
    return {"ok": True}
