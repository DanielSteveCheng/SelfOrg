"""What the Feed does: refresh (search every keyword), Explore related, and Summarize."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

from selforg.core import claude, skills
from selforg.core.feed.label import ABSTRACT_CHARS, PROMPTS_DIR, _describe, label
from selforg.core.feed.sources import SUMMARY_CHARS, merge, pdf_text, related_semantic_scholar, search_all
from selforg.core.feed.store import (
    Explore, FeedConfig, FeedError, Item, load_cache, load_config, load_key, load_saved, save_cache, update_saved,
)

EXPLORE_SKILL = "research-explorer"


# One search at a time, app-wide: a full refresh, a new keyword's search and an Explore wait their
# turn. Requests to each service are also spaced out (core/net.py SPACING): free services share
# their limits between everyone, so bursts get "too many requests".
SEARCH_QUEUE = threading.Lock()


# ---- refreshing and exploring ------------------------------------------------------------

def refresh(vault: Path, model: str, *, get=None, ask=None, pause: Callable[[float], None] = time.sleep,
            cache_path: Path | None = None, key: str | None = None, keywords: list[str] | None = None) -> dict:
    """Search every keyword (or just `keywords`), label what's new, save. Returns a summary."""
    cfg = load_config(vault)
    words = keywords if keywords is not None else cfg.keywords
    key = load_key() if key is None else key
    cache = load_cache(cache_path)
    found: list[Item] = []
    problems: list[str] = []
    with SEARCH_QUEUE:  # waits for any other search (a new keyword, an Explore) to finish first
        for word in words:
            items, probs = search_all(word, news=cfg.news, sources=cfg.news_sources, key=key, get=get, pause=pause)
            found += items
            problems += [f"“{word}”: {p}" for p in probs]
    if not found and problems:  # offline: not counted as today's refresh, so it tries again later
        raise FeedError("Couldn't reach any source. " + "; ".join(sorted(set(problems))[:3]))
    known = {i.id for i in cache.items}
    new = [i for i in merge(found) if i.id not in known]
    today = date.today().isoformat()
    for it in new:
        it.found = today
    if new and cfg.keywords:
        label(new, cfg.keywords, model, ask=ask)
    cache = load_cache(cache_path)  # re-read: summaries or read marks may have been saved meanwhile
    known = {i.id for i in cache.items}
    cache.items += [i for i in new if i.id not in known]
    if keywords is None:  # a full refresh (adding one keyword searches just that one)
        cache.refreshed = datetime.now().isoformat(timespec="seconds")
        cache.problems = sorted(set(problems))
    save_cache(cache, cache_path)
    shown = [i for i in new if i.relevant]
    return {"new": len(shown), "checked": len(new), "problems": sorted(set(problems))}


EXPLORE_SCHEMA_FILE = "queries.schema.json"


def explore(item_id: str, model: str, *, get=None, ask=None, pause: Callable[[float], None] = time.sleep,
            cache_path: Path | None = None, key: str | None = None, vault: Path | None = None) -> Explore:
    """The research-explorer skill: Claude reads an article and writes searches for related work; the
    APIs run them (plus Semantic Scholar's own recommendations); Claude labels what came back."""
    ask = ask or claude.ask
    cache = load_cache(cache_path)
    source = cache.get(item_id)
    if source is None:
        raise FeedError("That article isn't in the feed anymore. Refresh and try again.")
    key = load_key() if key is None else key
    cfg = load_config(vault) if vault else FeedConfig()
    about = _describe(1, source).replace("[1] ", "", 1)
    plan = ask("Plan searches for work related to the article on stdin.", purpose="feed-explore", stdin=about,
               system_prompt=skills.read(EXPLORE_SKILL, "rules.md"), model=model,
               json_schema=json.loads(skills.read(EXPLORE_SKILL, EXPLORE_SCHEMA_FILE)))
    raw = plan.structured if isinstance(plan.structured, dict) else {}
    topic = " ".join(str(raw.get("topic") or "").split())[:60] or source.title[:60]
    queries = [q for q in (" ".join(str(x).split())[:150] for x in raw.get("queries") or []) if q][:5]
    if not queries:
        raise FeedError("Claude didn't suggest any searches. Try again.")
    found: list[Item] = []
    problems: list[str] = []
    with SEARCH_QUEUE:  # one search at a time (see refresh)
        try:
            found += related_semantic_scholar(source, get=get)
        except FeedError as err:
            problems.append(f"Semantic Scholar recommendations: {err}")
        for q in queries:
            items, probs = search_all(q, news=cfg.news and bool(raw.get("news")), sources=cfg.news_sources,
                                      key=key, get=get, pause=pause, n=5)
            found += items
            problems += probs
    ex = Explore(id="x" + hashlib.sha1(f"{item_id}{datetime.now()}".encode()).hexdigest()[:10], topic=topic,
                 source_id=item_id, source_title=source.title, date=date.today().isoformat(), queries=queries)
    known = {i.id for i in cache.items}
    new = [i for i in merge(found) if i.id not in known and i.id != item_id]
    if not new:
        if problems and not found:
            raise FeedError("Couldn't reach the search sources: " + "; ".join(sorted(set(problems))[:3]))
        raise FeedError("No new related articles turned up. Try again later.")
    today = date.today().isoformat()
    for it in new:
        it.found, it.explore = today, ex.id
    label(new, [topic], model, ask=ask, context=f"{source.title}\n{source.abstract[:ABSTRACT_CHARS]}")
    cache = load_cache(cache_path)  # re-read (see refresh)
    known = {i.id for i in cache.items}
    cache.items += [i for i in new if i.id not in known]
    cache.explores.append(ex)
    save_cache(cache, cache_path)
    return ex


# ---- summaries (on request) ------------------------------------------------------------

def summarize(item_id: str, model: str, text: str = "", *, ask=None, get=None,
              cache_path: Path | None = None, vault: Path | None = None) -> Item:
    """Claude summarizes one article from its full text: `text` (the page as the app shows it),
    else its open-access PDF, else its abstract. Saved with the article."""
    ask = ask or claude.ask
    item = load_cache(cache_path).get(item_id)
    if item is None and vault is not None:  # a saved article that has left the feed
        item = next((i for i in load_saved(vault) if i.id == item_id), None)
    if item is None:
        raise FeedError("That article isn't in the feed anymore.")
    source = "page"
    if len(" ".join(text.split())) < 400:  # nothing useful from the page
        text, source = "", ""
        if item.pdf:
            try:
                text, source = pdf_text(item.pdf, get), "pdf"
            except FeedError:
                pass
        if not text.strip() and item.abstract:
            text, source = item.abstract, "abstract"
        if not text.strip():
            raise FeedError("There's no text to summarize yet: open Full text, let the page load, and try again.")
    stdin = f"Title: {item.title}\nSource: {item.venue or item.source}\n\n{text[:SUMMARY_CHARS]}"
    result = ask("Summarize the article on stdin.", purpose="feed-summary", stdin=stdin, model=model,
                 system_prompt=(PROMPTS_DIR / "feed_summary.md").read_text(encoding="utf-8"))
    summary = claude._strip_fences(result.text).strip()
    if not summary:
        raise FeedError("Claude returned an empty summary. Try again.")
    item.summary, item.summary_from = summary, source
    cache = load_cache(cache_path)
    cached = cache.get(item_id)
    if cached is not None:
        cached.summary, cached.summary_from = summary, source
        save_cache(cache, cache_path)
    if vault is not None:
        update_saved(vault, item)
    return item


