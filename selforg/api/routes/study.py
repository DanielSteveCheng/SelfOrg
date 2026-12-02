"""Study tab: guides, flashcards (with SRS review) and cheat sheets (core/study.py)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import date
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.core import export, skills, srs, study
from selforg.core.vault import wikilinks_to_markdown

router = APIRouter(prefix="/study", tags=["study"])

KINDS = ("guide", "cards", "sheet")


# Study pages run their own scripts, so they never get the API token. Each item gets its own page
# address, signed with a secret that's separate from the token: it opens that one page and nothing
# else (the signature can't be reused for another file or any other route).
PAGE_ROUTE = "/study/page"


def _page_secret(ctx: Context) -> bytes:
    return ctx.cache.setdefault("study_page_secret", secrets.token_bytes(32))


def page_sig(ctx: Context, rel: str) -> str:
    return hmac.new(_page_secret(ctx), rel.encode("utf-8"), hashlib.sha256).hexdigest()


def page_address(ctx: Context, rel: str) -> str:
    return f"{PAGE_ROUTE}?path={quote(rel)}&sig={page_sig(ctx, rel)}"


def _item_json(ctx: Context, item: study.StudyItem) -> dict:
    return {"kind": item.kind, "path": ctx.rel(item.path), "page": page_address(ctx, ctx.rel(item.path)),
            "abs": str(item.path), "title": item.title,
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


# Added to the preview copy only (?fit=1): shrink a fixed-size page (a cheat sheet is 8.5 in wide)
# to the frame's width, after the page's own layout script has run, and again on every resize.
# Printing uses the page without it, so paper output is unchanged.
FIT_SCRIPT = """<script>/* SelfOrg preview: fit the page to the window's width */
(function () {
  function fit() {
    var b = document.body, d = document.documentElement;
    if (!b) return;
    b.style.zoom = "";
    // Measure, scale, and measure again: margins around the body don't scale, so one pass
    // can come up a few pixels short. This settles in a step or two.
    // clientWidth: the visible width, without the vertical scrollbar.
    for (var i = 0; i < 6 && d.scrollWidth > d.clientWidth; i++) {
      var s = Number(b.style.zoom || 1) * (d.clientWidth - 2) / d.scrollWidth;
      b.style.zoom = String(Math.max(0.1, s));
    }
  }
  window.addEventListener("load", function () { setTimeout(fit, 60); });
  window.addEventListener("resize", fit);
  window.addEventListener("beforeprint", function () { document.body.style.zoom = ""; });
  window.addEventListener("afterprint", fit);
})();
</script>"""


def _stale(html: Path, skill: str) -> bool:
    """Missing, or built from an older template (e.g. before a security fix to it)."""
    try:
        return html.stat().st_mtime < (skills.skill_dir(skill) / "template.html").stat().st_mtime
    except OSError:
        return True


def _with_fit(html: str) -> str:
    i = html.lower().rfind("</body>")
    return html[:i] + FIT_SCRIPT + html[i:] if i >= 0 else html + FIT_SCRIPT


@router.get("/page", response_class=HTMLResponse)
def page(path: str, sig: str = "", fit: bool = False, ctx: Context = Depends(get_ctx)) -> HTMLResponse:
    """A study item as a web page, for the in-app preview (and Print / Save as PDF): a deck's or
    cheat sheet's page (rebuilt if missing or older than its template), or a guide rendered like
    Preview. It's opened by the signed address from GET /study/items (no API token: see
    page_address), because the pages run their own scripts."""
    if not hmac.compare_digest(sig, page_sig(ctx, path)):
        raise HTTPException(403, "That page link isn't valid (reopen it from the Study tab)")
    item = ctx.path(path)
    if item.parent.name != study.STUDY_DIR:
        raise HTTPException(400, "Not a study item")
    stem = item.stem
    if item.suffix == ".json" and stem.endswith(study.SUFFIX["cards"]):
        html = item.with_suffix(".html")
        if _stale(html, "flashcards"):
            study.rebuild_deck_html(item)
    elif item.suffix == ".md" and stem.endswith(study.SUFFIX["sheet"]):
        html = item.with_suffix(".html")
        if _stale(html, "cheatsheet"):
            study.rebuild_cheatsheet(item)
    elif item.suffix == ".md" and stem.endswith(study.SUFFIX["guide"]):
        text = item.read_text(encoding="utf-8", errors="replace")
        body = export.to_html(wikilinks_to_markdown(text), stem)
    else:
        raise HTTPException(400, "Not a study item")
    if item.suffix != ".md" or not stem.endswith(study.SUFFIX["guide"]):
        body = html.read_text(encoding="utf-8")
    return HTMLResponse(_with_fit(body) if fit else body, headers={"Cache-Control": "no-store"})
