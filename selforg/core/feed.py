"""The Feed: research papers and news about the student's keywords.

Every article comes from a real search API (so nothing is made up); Claude only labels them:
which keywords each one is about and whether it's relevant at all. A summary is made on request
(the Summarize button) from the article's full text: the open-access PDF, or the page as the app
shows it.

Sources (all plain GETs, all free):
    arXiv           export.arxiv.org/api/query            no key
    Semantic Scholar api.semanticscholar.org/graph/v1       no key (shared rate limit; busy at times)
    OpenAlex        api.openalex.org/works                  free key (openalex.org/settings/api), optional
    Google News     news.google.com/rss/search              no key; only publishers on the reputable list

Files:
    <vault>/_feed/feed.json      keywords, news on/off, the reputable news sites (synced)
    ~/.selforg/feed.json         the OpenAlex key (this computer only, never in the vault)
    ~/.selforg/feed_items.json   the articles found and Claude's labels (this computer only: it's
                                 rebuilt by searching, and two computers rewriting one synced file
                                 would leave OneDrive conflict copies)
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from typing import Callable

from selforg.core import claude, skills
from selforg.core.files import atomic_write_json

VAULT_FILE = Path("_feed") / "feed.json"
SETTINGS_PATH = Path.home() / ".selforg" / "feed.json"
CACHE_PATH = Path.home() / ".selforg" / "feed_items.json"
PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
EXPLORE_SKILL = "research-explorer"

PER_SOURCE = 6  # results per keyword from each source
SINCE_DAYS = 365  # papers from the last year
NEWS_DAYS = 30
KEEP_DAYS = 120  # forget articles found longer ago than this (unless from an Explore)
MAX_ITEMS = 600
LABEL_BATCH = 25
ABSTRACT_CHARS = 1500
USER_AGENT = "SelfOrg feed (personal study app)"
BUSY_WAIT = 4.0  # seconds before retrying a source that said "too many requests"
SUMMARY_CHARS = 60_000  # of an article's text sent to Claude
MAX_PDF_BYTES = 30 * 1024 * 1024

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
    try:
        raw = json.loads((vault / VAULT_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return FeedConfig()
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


def load_key(path: Path | None = None) -> str:
    try:
        raw = json.loads((path or SETTINGS_PATH).read_text(encoding="utf-8"))
        return str(raw.get("openalex_key") or "") if isinstance(raw, dict) else ""
    except (OSError, ValueError):
        return ""


def save_key(key: str, path: Path | None = None) -> None:
    atomic_write_json(path or SETTINGS_PATH, {"openalex_key": key.strip()})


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
    def from_json(raw: dict) -> "Item":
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


# ---- the network (one GET function, replaced in tests) --------------------------------

# One search at a time, app-wide: a full refresh, a new keyword's search and an Explore wait their
# turn (SEARCH_QUEUE), and requests to each service are spaced out (seconds between requests). Free
# services share their limits between everyone, so bursts get "too many requests".
SEARCH_QUEUE = threading.Lock()
SPACING = {"export.arxiv.org": 3.0, "api.semanticscholar.org": 1.5}  # arXiv asks for 3 s
DEFAULT_SPACING = 0.5
_last_request: dict[str, float] = {}
_spacing_lock = threading.Lock()


def _wait_turn(url: str) -> None:
    host = urllib.parse.urlsplit(url).netloc.lower()
    with _spacing_lock:
        wait = _last_request.get(host, 0.0) + SPACING.get(host, DEFAULT_SPACING) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_request[host] = time.monotonic()


def http_get(url: str, timeout: int = 20) -> bytes:
    _wait_turn(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as err:
        if err.code == 429:
            raise FeedError("busy right now (too many requests); try again later") from err
        if err.code in (401, 403):
            raise FeedError(f"refused the request ({err.code}); check the key") from err
        raise FeedError(f"error {err.code}") from err
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise FeedError(f"couldn't connect ({getattr(err, 'reason', err)})") from err


def _q(text: str) -> str:
    return urllib.parse.quote(text, safe="")


# ---- sources -----------------------------------------------------------------------

_ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def search_arxiv(query: str, n: int = PER_SOURCE, get=None) -> list[Item]:
    get = get or http_get
    words = " AND ".join(f"all:{w}" for w in re.findall(r"[\w-]+", query)) or "all:" + query
    url = (f"https://export.arxiv.org/api/query?search_query={_q(words)}"
           f"&sortBy=relevance&sortOrder=descending&max_results={n}")
    try:
        root = ET.fromstring(get(url))
    except ET.ParseError as err:
        raise FeedError("arXiv sent something unreadable") from err
    out = []
    for e in root.findall("a:entry", _ATOM):
        abs_url = (e.findtext("a:id", "", _ATOM) or "").strip()
        m = re.search(r"arxiv\.org/abs/(.+)$", abs_url)
        if not m:
            continue
        arxiv_id = re.sub(r"v\d+$", "", m.group(1))
        pdf = next((l.get("href", "") for l in e.findall("a:link", _ATOM) if l.get("title") == "pdf"), "")
        doi = (e.findtext("arxiv:doi", "", _ATOM) or "").strip()
        out.append(Item(
            id=make_id(doi=doi.lower(), arxiv=arxiv_id), kind="paper", title=_clean(e.findtext("a:title", "", _ATOM)),
            url=f"https://arxiv.org/abs/{arxiv_id}", source="arXiv", venue="arXiv preprint",
            authors=[_clean(a.findtext("a:name", "", _ATOM)) for a in e.findall("a:author", _ATOM)][:12],
            date=(e.findtext("a:published", "", _ATOM) or "")[:10], abstract=_clean(e.findtext("a:summary", "", _ATOM)),
            pdf=pdf.replace("http://", "https://"), doi=doi.lower(), arxiv=arxiv_id, query=query))
    return out


_S2_FIELDS = "title,abstract,authors,venue,publicationDate,year,url,openAccessPdf,externalIds,citationCount"


def _from_s2(p: dict, query: str) -> Item | None:
    if not isinstance(p, dict) or not p.get("title"):
        return None
    ext = p.get("externalIds") or {}
    doi, arxiv_id = (ext.get("DOI") or "").lower(), ext.get("ArXiv") or ""
    pdf = (p.get("openAccessPdf") or {}).get("url") or ""
    day = p.get("publicationDate") or (f"{p['year']}-01-01" if p.get("year") else "")
    return Item(
        id=make_id(doi=doi, arxiv=arxiv_id, title=p["title"]), kind="paper", title=_clean(p["title"]),
        url=p.get("url") or (f"https://doi.org/{doi}" if doi else ""), source="Semantic Scholar",
        venue=p.get("venue") or "", authors=[a.get("name", "") for a in (p.get("authors") or [])][:12],
        date=day, abstract=_clean(p.get("abstract") or ""), pdf=pdf, doi=doi, arxiv=arxiv_id,
        cited_by=p.get("citationCount"), query=query)


def search_semantic_scholar(query: str, n: int = PER_SOURCE, get=None, since: date | None = None) -> list[Item]:
    get = get or http_get
    since = since or date.today() - timedelta(days=SINCE_DAYS)
    url = (f"https://api.semanticscholar.org/graph/v1/paper/search?query={_q(query)}&limit={n}"
           f"&fields={_S2_FIELDS}&publicationDateOrYear={since.isoformat()}:")
    try:
        data = json.loads(get(url))
    except ValueError as err:
        raise FeedError("Semantic Scholar sent something unreadable") from err
    return [i for p in (data.get("data") or []) if (i := _from_s2(p, query))]


def related_semantic_scholar(item: Item, n: int = 10, get=None) -> list[Item]:
    """Semantic Scholar's own "papers like this one" (needs a DOI or arXiv id)."""
    get = get or http_get
    key = f"DOI:{item.doi}" if item.doi else f"ARXIV:{item.arxiv}" if item.arxiv else ""
    if not key:
        return []
    url = f"https://api.semanticscholar.org/recommendations/v1/papers/forpaper/{_q(key)}?limit={n}&fields={_S2_FIELDS}"
    try:
        data = json.loads(get(url))
    except ValueError:
        return []
    return [i for p in (data.get("recommendedPapers") or []) if (i := _from_s2(p, "related"))]


def _openalex_abstract(index) -> str:
    if not isinstance(index, dict):
        return ""
    words: dict[int, str] = {}
    for word, spots in index.items():
        for i in spots:
            words[i] = word
    return " ".join(words[i] for i in sorted(words))


def search_openalex(query: str, key: str, n: int = PER_SOURCE, get=None, since: date | None = None) -> list[Item]:
    get = get or http_get
    since = since or date.today() - timedelta(days=SINCE_DAYS)
    url = (f"https://api.openalex.org/works?search={_q(query)}&per_page={n}"
           f"&filter=from_publication_date:{since.isoformat()}&api_key={_q(key)}")
    try:
        data = json.loads(get(url))
    except ValueError as err:
        raise FeedError("OpenAlex sent something unreadable") from err
    out = []
    for w in data.get("results") or []:
        if not w.get("title"):
            continue
        doi = (w.get("doi") or "").lower().removeprefix("https://doi.org/")
        loc = w.get("primary_location") or {}
        best = w.get("best_oa_location") or {}
        out.append(Item(
            id=make_id(doi=doi, title=w["title"]), kind="paper", title=_clean(w["title"]),
            url=loc.get("landing_page_url") or (f"https://doi.org/{doi}" if doi else w.get("id", "")),
            source="OpenAlex", venue=((loc.get("source") or {}).get("display_name") or ""),
            authors=[(a.get("author") or {}).get("display_name", "") for a in (w.get("authorships") or [])][:12],
            date=w.get("publication_date") or "", abstract=_openalex_abstract(w.get("abstract_inverted_index")),
            pdf=best.get("pdf_url") or "", doi=doi, cited_by=w.get("cited_by_count"), query=query))
    return out


def search_news(query: str, sources: list[str], n: int = PER_SOURCE, get=None) -> list[Item]:
    """Google News headlines, kept only when the publisher is on the reputable list."""
    get = get or http_get
    url = f"https://news.google.com/rss/search?q={_q(f'{query} when:{NEWS_DAYS}d')}&hl=en-US&gl=US&ceid=US:en"
    try:
        root = ET.fromstring(get(url))
    except ET.ParseError as err:
        raise FeedError("Google News sent something unreadable") from err
    allowed = set(clean_sources(sources))
    out = []
    for it in root.iter("item"):
        src = it.find("source")
        site = clean_sources([src.get("url", "")])[0] if src is not None and clean_sources([src.get("url", "")]) else ""
        if allowed and not any(site == a or site.endswith("." + a) for a in allowed):
            continue
        publisher = _clean(src.text if src is not None else "")
        title = _clean(it.findtext("title", ""))
        if publisher and title.endswith(f" - {publisher}"):
            title = title[: -len(publisher) - 3]
        link = (it.findtext("link", "") or "").strip()
        try:
            day = parsedate_to_datetime(it.findtext("pubDate", "")).date().isoformat()
        except (TypeError, ValueError):
            day = ""
        if title and link:
            out.append(Item(id=make_id(url=link, kind="news"), kind="news", title=title, url=link,
                            source="Google News", venue=publisher or site, date=day, query=query))
        if len(out) >= n:
            break
    return out


# ---- searching all sources -----------------------------------------------------------

def merge(items: list[Item]) -> list[Item]:
    """One entry per article: the same paper from several sources is merged (filling gaps)."""
    by_key: dict[str, Item] = {}
    alias: dict[str, str] = {}
    for it in items:
        keys = [k for k in (f"doi:{it.doi}" if it.doi else "", f"arxiv:{it.arxiv}" if it.arxiv else "",
                            "t:" + _norm_title(it.title)) if k]
        main = next((alias[k] for k in keys if k in alias), None)
        if main is None:
            by_key[it.id] = it
            main = it.id
        else:
            have = by_key[main]
            for f in ("abstract", "pdf", "doi", "arxiv", "venue", "date", "url"):
                if not getattr(have, f) and getattr(it, f):
                    setattr(have, f, getattr(it, f))
            if have.cited_by is None:
                have.cited_by = it.cited_by
            if not have.authors:
                have.authors = it.authors
        for k in keys:
            alias.setdefault(k, main)
    return list(by_key.values())


def search_all(query: str, *, news: bool, sources: list[str], key: str = "", get=None,
               pause: Callable[[float], None] = time.sleep, n: int = PER_SOURCE) -> tuple[list[Item], list[str]]:
    """Every source for one query. Returns (items, problems): one source failing doesn't stop the rest."""
    found: list[Item] = []
    problems: list[str] = []
    calls: list[tuple[str, Callable[[], list[Item]]]] = [
        ("arXiv", lambda: search_arxiv(query, n, get)),
        ("Semantic Scholar", lambda: search_semantic_scholar(query, n, get)),
    ]
    if key:
        calls.append(("OpenAlex", lambda: search_openalex(query, key, n, get)))
    if news:
        calls.append(("Google News", lambda: search_news(query, sources, n, get)))
    for name, call in calls:  # one after another (http_get spaces requests to each service)
        try:
            found += call()
        except FeedError as err:
            if str(err).startswith("busy"):  # rate-limited: one more try after a short wait
                pause(BUSY_WAIT)
                try:
                    found += call()
                    continue
                except FeedError as again:
                    err = again
            problems.append(f"{name}: {err}")
    return found, problems


# ---- Claude's labels -----------------------------------------------------------------

LABEL_SCHEMA = {
    "type": "object",
    "properties": {"labels": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "integer"}, "relevant": {"type": "boolean"},
                       "tags": {"type": "array", "items": {"type": "string"}}},
        "required": ["n", "relevant", "tags"], "additionalProperties": False}}},
    "required": ["labels"], "additionalProperties": False,
}


def _describe(n: int, it: Item) -> str:
    lines = [f"[{n}] {'NEWS' if it.kind == 'news' else 'PAPER'}: {it.title}"]
    if it.venue:
        lines.append(f"Source: {it.venue}{f' ({it.date})' if it.date else ''}")
    if it.abstract:
        lines.append("Abstract: " + it.abstract[:ABSTRACT_CHARS])
    else:
        lines.append("(Only the title is available.)")
    lines.append(f"Found by searching: {it.query}")
    return "\n".join(lines)


def label(items: list[Item], tags: list[str], model: str, ask=None, context: str = "") -> None:
    """Claude marks each item relevant or not and picks which of `tags` it's about. In place; items
    Claude skips stay unlabeled."""
    ask = ask or claude.ask  # looked up at call time so tests can swap it
    system = (PROMPTS_DIR / "feed_label.md").read_text(encoding="utf-8")
    for start in range(0, len(items), LABEL_BATCH):
        batch = items[start:start + LABEL_BATCH]
        stdin = "Tags: " + "; ".join(tags) + "\n"
        if context:
            stdin += f"\nThese were found while exploring work related to this article:\n{context}\n"
        stdin += "\n\n".join(_describe(n, it) for n, it in enumerate(batch, 1))
        result = ask("Label the articles on stdin.", stdin=stdin, system_prompt=system, model=model,
                     json_schema=LABEL_SCHEMA)
        labels = (result.structured or {}).get("labels") if isinstance(result.structured, dict) else None
        allowed = {t.lower(): t for t in tags}
        for lab in labels if isinstance(labels, list) else []:
            if not isinstance(lab, dict) or not isinstance(lab.get("n"), int) or not 1 <= lab["n"] <= len(batch):
                continue
            it = batch[lab["n"] - 1]
            it.tags = [allowed[t.lower()] for t in lab.get("tags") or [] if isinstance(t, str) and t.lower() in allowed]
            it.relevant = bool(lab.get("relevant")) and bool(it.tags)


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
    try:
        raw = json.loads((path or CACHE_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Cache()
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
    atomic_write_json(path or CACHE_PATH, {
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
    plan = ask("Plan searches for work related to the article on stdin.", stdin=about,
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


def visible(cache: Cache) -> list[Item]:
    """What the Feed shows: relevant articles, newest first."""
    return sorted((i for i in cache.items if i.relevant), key=lambda i: (i.date or i.found, i.found), reverse=True)


# ---- summaries (on request) ------------------------------------------------------------

def pdf_text(url: str, get=None) -> str:
    """The text of an open-access PDF (downloaded with a plain GET, read with pypdf)."""
    import io

    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    data = (get or http_get)(url, timeout=40)
    if len(data) > MAX_PDF_BYTES:
        raise FeedError("That PDF is too large to summarize.")
    if not data.startswith(b"%PDF"):
        raise FeedError("The PDF link didn't return a PDF (the publisher may require a login).")
    try:
        reader = PdfReader(io.BytesIO(data))
        parts, total = [], 0
        for page in reader.pages:
            text = page.extract_text() or ""
            parts.append(text)
            total += len(text)
            if total > SUMMARY_CHARS:
                break
    except (PdfReadError, ValueError, KeyError) as err:
        raise FeedError("Couldn't read that PDF.") from err
    return "\n".join(parts)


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
    result = ask("Summarize the article on stdin.", stdin=stdin, model=model,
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


# ---- saved articles (synced) ------------------------------------------------------------
# The ones you keep: a full copy of each in the vault, so they sync and never age out of the cache.

SAVED_FILE = Path("_feed") / "saved.json"


def load_saved(vault: Path) -> list[Item]:
    try:
        raw = json.loads((vault / SAVED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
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
