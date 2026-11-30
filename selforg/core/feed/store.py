"""The Feed's settings (synced), the articles it found (this computer), and saved articles."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta
from html import unescape
from pathlib import Path

from selforg.core import keychain, local
from selforg.core.files import atomic_write_json, read_json

VAULT_FILE = Path("_feed") / "feed.json"
SETTINGS_FILE = "feed.json"  # in ~/.selforg (core/local.py): the OpenAlex key
CACHE_FILE = "feed_items.json"  # in ~/.selforg: the articles found
KEEP_DAYS = 120  # forget articles found longer ago than this (unless from an Explore)
MAX_ITEMS = 600

DEFAULT_SOURCES = [
    "nature.com", "science.org", "sciencedaily.com", "newscientist.com", "scientificamerican.com",
    "quantamagazine.org", "arstechnica.com", "technologyreview.com", "wired.com", "theverge.com",
    "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk", "nytimes.com", "theguardian.com",
    "washingtonpost.com", "npr.org", "statnews.com", "spectrum.ieee.org", "phys.org",
    "nasa.gov", "nih.gov", "cell.com", "thelancet.com", "nejm.org", "pnas.org", "economist.com",
]



class FeedError(RuntimeError):
    pass



# ---- settings ----------------------------------------------------------------------

@dataclass
class FeedConfig:
    """Synced with the vault."""
    keywords: list[str] = field(default_factory=list)
    news: bool = True
    daily: bool = True  # look for new articles once a day in the background
    news_sources: list[str] = field(default_factory=lambda: list(DEFAULT_SOURCES))


def load_config(vault: Path) -> FeedConfig:
    raw = read_json(vault / VAULT_FILE)
    cfg = FeedConfig()
    if isinstance(raw, dict):
        if isinstance(raw.get("keywords"), list):
            cfg.keywords = clean_keywords(raw["keywords"])
        if isinstance(raw.get("news"), bool):
            cfg.news = raw["news"]
        if isinstance(raw.get("daily"), bool):
            cfg.daily = raw["daily"]
        if isinstance(raw.get("news_sources"), list):
            cfg.news_sources = clean_sources(raw["news_sources"])
    return cfg


def save_config(vault: Path, cfg: FeedConfig) -> None:
    cfg.keywords, cfg.news_sources = clean_keywords(cfg.keywords), clean_sources(cfg.news_sources)
    atomic_write_json(vault / VAULT_FILE, asdict(cfg))


def clean_keywords(words) -> list[str]:
    out: list[str] = []
    for w in words:
        w = " ".join(str(w).split())[:80]
        if w and w.lower() not in {x.lower() for x in out}:
            out.append(w)
    return out[:30]


def clean_sources(sites) -> list[str]:
    out: list[str] = []
    for s in sites:
        s = str(s).strip().lower()
        s = re.sub(r"^https?://", "", s).split("/")[0].removeprefix("www.")
        if s and "." in s and s not in out:
            out.append(s)
    return out


KEY_SECRET = "openalex-key"  # in the OS keychain (core/keychain.py)


def load_key(path: Path | None = None) -> str:
    path = path or local.path(SETTINGS_FILE)
    raw = read_json(path)
    if isinstance(raw, dict) and raw.get("openalex_key"):  # saved before the keychain: move it there
        keychain.put(KEY_SECRET, str(raw["openalex_key"]))
        atomic_write_json(path, {})
    return keychain.get(KEY_SECRET)


def save_key(key: str, path: Path | None = None) -> None:
    keychain.put(KEY_SECRET, key.strip())


# ---- articles ----------------------------------------------------------------------

@dataclass
class Item:
    id: str  # "doi:…", "arxiv:…", "news:<hash>" or "title:<hash>"
    kind: str  # "paper" | "news"
    title: str
    url: str  # the landing page
    source: str  # "arXiv", "Semantic Scholar", "OpenAlex", "Google News"
    venue: str = ""  # journal / conference / publisher
    authors: list[str] = field(default_factory=list)
    date: str = ""  # YYYY-MM-DD published
    abstract: str = ""
    pdf: str = ""  # an open-access PDF, if there is one
    doi: str = ""
    arxiv: str = ""
    cited_by: int | None = None
    query: str = ""  # the keyword (or explore query) that found it
    # Claude's labels
    tags: list[str] = field(default_factory=list)
    summary: str = ""  # Claude's summary, made on request (Summarize)
    summary_from: str = ""  # "pdf" | "page" | "abstract"
    relevant: bool | None = None  # None = not labeled yet
    # bookkeeping
    found: str = ""  # YYYY-MM-DD
    read: bool = False
    explore: str = ""  # the Explore it came from ("" = the keyword feed)

    def to_json(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_json(raw: dict) -> Item:
        names = {f.name for f in fields(Item)}
        return Item(**{k: v for k, v in raw.items() if k in names})


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def make_id(doi: str = "", arxiv: str = "", url: str = "", title: str = "", kind: str = "paper") -> str:
    if doi:
        return "doi:" + doi.lower()
    if arxiv:
        return "arxiv:" + re.sub(r"v\d+$", "", arxiv.lower())
    h = hashlib.sha1((url if kind == "news" else _norm_title(title)).encode("utf-8")).hexdigest()[:16]
    return f"{'news' if kind == 'news' else 'title'}:{h}"


def _clean(text: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


# ---- the cache (this computer) ---------------------------------------------------------

@dataclass
class Explore:
    id: str
    topic: str  # Claude's short name for it, shown as a tag
    source_id: str  # the article it started from
    source_title: str
    date: str
    queries: list[str] = field(default_factory=list)


@dataclass
class Cache:
    refreshed: str = ""  # ISO time of the last refresh
    items: list[Item] = field(default_factory=list)
    explores: list[Explore] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # from the last refresh

    def get(self, item_id: str) -> Item | None:
        return next((i for i in self.items if i.id == item_id), None)


def load_cache(path: Path | None = None) -> Cache:
    raw = read_json(path or local.path(CACHE_FILE))
    if not isinstance(raw, dict):
        return Cache()
    items = [Item.from_json(i) for i in raw.get("items") or [] if isinstance(i, dict)]
    explores = []
    for e in raw.get("explores") or []:
        try:
            explores.append(Explore(**{k: e[k] for k in ("id", "topic", "source_id", "source_title", "date")},
                                    queries=list(e.get("queries") or [])))
        except (KeyError, TypeError):
            pass
    return Cache(str(raw.get("refreshed") or ""), items, explores, list(raw.get("problems") or []))


def save_cache(cache: Cache, path: Path | None = None) -> None:
    cutoff = (date.today() - timedelta(days=KEEP_DAYS)).isoformat()
    live_explores = {e.id for e in cache.explores}
    cache.items = [i for i in cache.items if (i.explore in live_explores) or (i.found or "9") >= cutoff][-MAX_ITEMS:]
    atomic_write_json(path or local.path(CACHE_FILE), {
        "refreshed": cache.refreshed, "items": [i.to_json() for i in cache.items],
        "explores": [asdict(e) for e in cache.explores], "problems": cache.problems})


def refreshed_at(cache: Cache) -> datetime | None:
    try:
        return datetime.fromisoformat(cache.refreshed) if cache.refreshed else None
    except ValueError:
        return None


def is_stale(cache: Cache, now: datetime | None = None) -> bool:
    """Not refreshed yet today."""
    when = refreshed_at(cache)
    return when is None or when.date() < (now or datetime.now()).date()


def visible(cache: Cache) -> list[Item]:
    """What the Feed shows: relevant articles, newest first."""
    return sorted((i for i in cache.items if i.relevant), key=lambda i: (i.date or i.found, i.found), reverse=True)




# ---- saved articles (synced) ------------------------------------------------------------
# The ones you keep: a full copy of each in the vault, so they sync and never age out of the cache.

SAVED_FILE = Path("_feed") / "saved.json"


def load_saved(vault: Path) -> list[Item]:
    raw = read_json(vault / SAVED_FILE, [])
    return [Item.from_json(i) for i in raw if isinstance(i, dict)] if isinstance(raw, list) else []


def _write_saved(vault: Path, items: list[Item]) -> None:
    atomic_write_json(vault / SAVED_FILE, [i.to_json() for i in items])


def set_saved(vault: Path, item_id: str, saved: bool, cache_path: Path | None = None) -> list[Item]:
    """Save an article from the feed (newest first), or unsave it. Returns the saved list."""
    items = load_saved(vault)
    items = [i for i in items if i.id != item_id]
    if saved:
        item = load_cache(cache_path).get(item_id) or next((i for i in load_saved(vault) if i.id == item_id), None)
        if item is None:
            raise FeedError("That article isn't in the feed anymore.")
        item.read = True
        items.insert(0, item)
    _write_saved(vault, items)
    return items


def update_saved(vault: Path, item: Item) -> None:
    """Keep a saved copy in step (e.g. after Summarize)."""
    items = load_saved(vault)
    if any(i.id == item.id for i in items):
        _write_saved(vault, [item if i.id == item.id else i for i in items])
