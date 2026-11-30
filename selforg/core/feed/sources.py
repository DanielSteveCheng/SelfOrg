"""Searching: arXiv, Semantic Scholar, OpenAlex and Google News (all GETs, through core/net.py)."""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import date, timedelta
from email.utils import parsedate_to_datetime

from selforg.core import net
from selforg.core.feed.store import FeedError, Item, _clean, _norm_title, clean_sources, make_id

PER_SOURCE = 6  # results per keyword from each source
SINCE_DAYS = 365  # papers from the last year
NEWS_DAYS = 30
USER_AGENT = "SelfOrg feed (personal study app)"
BUSY_WAIT = 4.0  # seconds before retrying a source that said "too many requests"
MAX_PDF_BYTES = 30 * 1024 * 1024
SUMMARY_CHARS = 60_000  # of an article's text sent to Claude


# ---- the network (one GET function, replaced in tests) --------------------------------


def http_get(url: str, timeout: int = 20, public_only: bool = False) -> bytes:
    try:
        return net.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT}, public_only=public_only).body
    except net.HttpError as err:
        if err.status == 429:
            raise FeedError("busy right now (too many requests); try again later") from err
        if err.status in (401, 403):
            raise FeedError(f"refused the request ({err.status}); check the key") from err
        if err.status:
            raise FeedError(f"error {err.status}") from err
        raise FeedError(str(err)) from err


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
        pdf = next((link.get("href", "") for link in e.findall("a:link", _ATOM) if link.get("title") == "pdf"), "")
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



# ---- an article's full text --------------------------------------------------------------

def pdf_text(url: str, get=None) -> str:
    """The text of an open-access PDF (downloaded with a plain GET, read with pypdf)."""
    import io

    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    # A PDF link comes from outside data, so it may only point at a public web server.
    data = get(url, timeout=40) if get else http_get(url, timeout=40, public_only=True)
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


