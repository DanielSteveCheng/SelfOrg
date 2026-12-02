"""The Feed tab: keywords, the articles found for them (core/feed.py), and Explore related."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.core import feed

router = APIRouter(prefix="/feed", tags=["feed"])


def _config_json(cfg: feed.FeedConfig) -> dict:
    return {**asdict(cfg), "has_key": bool(feed.load_key())}  # the key itself never leaves this computer


@router.get("")
def get_feed(ctx: Context = Depends(get_ctx)) -> dict:
    cache = feed.load_cache()
    running = [j.id for j in ctx.jobs.list("feed-refresh") if j.status == "running"]
    return {
        "config": _config_json(feed.load_config(ctx.root)),
        "items": [i.to_json() for i in feed.visible(cache)],
        "saved": [i.to_json() for i in feed.load_saved(ctx.root)],
        "explores": [asdict(e) for e in reversed(cache.explores)],
        "refreshed": cache.refreshed or None,
        "problems": cache.problems,
        "refreshing": running[0] if running else None,
    }


class FeedSettings(BaseModel):
    keywords: list[str] | None = None
    news: bool | None = None
    daily: bool | None = None
    news_sources: list[str] | None = None


@router.put("/config")
def put_config(body: FeedSettings, ctx: Context = Depends(get_ctx)) -> dict:
    """Change the synced settings. A newly added keyword is searched right away (a job)."""
    with ctx.lock:
        cfg = feed.load_config(ctx.root)
        before = {k.lower() for k in cfg.keywords}
        for name in ("keywords", "news", "daily", "news_sources"):
            if (value := getattr(body, name)) is not None:
                setattr(cfg, name, value)
        feed.save_config(ctx.root, cfg)
        cfg = feed.load_config(ctx.root)
    added = [k for k in cfg.keywords if k.lower() not in before]
    out = {"config": _config_json(cfg), "job": None}
    if added:
        out["job"] = start_refresh(ctx, added).to_json()
    return out


class Key(BaseModel):
    openalex_key: str


@router.put("/key")
def put_key(body: Key) -> dict:
    feed.save_key(body.openalex_key)
    return {"has_key": bool(feed.load_key())}


def start_refresh(ctx: Context, keywords: list[str] | None = None):
    """A job that searches (every keyword, or just `keywords`). One full refresh at a time."""
    if keywords is None:
        running = [j for j in ctx.jobs.list("feed-refresh") if j.status == "running"]
        if running:
            return running[0]

    def work(job):
        return feed.refresh(ctx.root, ctx.model, keywords=keywords)

    label = "Searching for new articles" if keywords is None else f"Searching for “{keywords[0]}”"
    return ctx.jobs.submit("feed-refresh" if keywords is None else "feed-keyword", work, label)


@router.post("/refresh")
def refresh(ctx: Context = Depends(get_ctx)) -> dict:
    if not ctx.config.is_on("feed"):
        raise HTTPException(400, "The Feed is turned off in Settings → General.")
    if not feed.load_config(ctx.root).keywords:
        raise HTTPException(400, "Add a keyword first.")
    return start_refresh(ctx).to_json()


class ItemRef(BaseModel):
    id: str


@router.post("/explore")
def explore(body: ItemRef, ctx: Context = Depends(get_ctx)) -> dict:
    """Job: the research-explorer skill. Result: {explore: {...}, count}."""
    if feed.load_cache().get(body.id) is None:
        raise HTTPException(404, "That article isn't in the feed anymore.")

    def work(job):
        ex = feed.explore(body.id, ctx.model, vault=ctx.root)
        count = sum(1 for i in feed.load_cache().items if i.explore == ex.id and i.relevant)
        return {"explore": asdict(ex), "count": count}

    return ctx.jobs.submit("feed-explore", work, "Looking for related research").to_json()


class Summarize(BaseModel):
    id: str
    text: str = ""  # the page as the app shows it ("" = use the open-access PDF, else the abstract)


@router.post("/summarize")
def summarize(body: Summarize, ctx: Context = Depends(get_ctx)) -> dict:
    """Job: Claude summarizes the article from its full text. Result: the article."""
    known = feed.load_cache().get(body.id) or any(i.id == body.id for i in feed.load_saved(ctx.root))
    if not known:
        raise HTTPException(404, "That article isn't in the feed anymore.")
    text = body.text[: feed.SUMMARY_CHARS * 2]

    def work(job):
        return feed.summarize(body.id, ctx.model, text, vault=ctx.root).to_json()

    return ctx.jobs.submit("feed-summary", work, "Summarizing the article").to_json()


class ReadState(BaseModel):
    id: str
    read: bool = True


@router.post("/read")
def mark_read(body: ReadState, ctx: Context = Depends(get_ctx)) -> dict:
    with ctx.lock:
        cache = feed.load_cache()
        item = cache.get(body.id)
        if item is None:
            raise HTTPException(404, "That article isn't in the feed anymore.")
        item.read = body.read
        feed.save_cache(cache)
    return {"ok": True}


@router.delete("/explore/{explore_id}")
def remove_explore(explore_id: str, ctx: Context = Depends(get_ctx)) -> dict:
    """Forget an Explore and the articles it found (they're search results: nothing of yours)."""
    with ctx.lock:
        cache = feed.load_cache()
        cache.explores = [e for e in cache.explores if e.id != explore_id]
        cache.items = [i for i in cache.items if i.explore != explore_id]
        feed.save_cache(cache)
    return {"ok": True}


class SaveState(BaseModel):
    id: str
    saved: bool = True


@router.post("/save")
def save_article(body: SaveState, ctx: Context = Depends(get_ctx)) -> list[dict]:
    """Save an article (a copy goes in <vault>/_feed/saved.json, synced) or unsave it."""
    with ctx.lock:
        items = feed.set_saved(ctx.root, body.id, body.saved)
    return [i.to_json() for i in items]
