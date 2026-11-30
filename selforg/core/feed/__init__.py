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

from selforg.core.feed import actions, label, sources, store
from selforg.core.feed.actions import EXPLORE_SKILL, SEARCH_QUEUE, explore, refresh, summarize
from selforg.core.feed.label import LABEL_SCHEMA, label as label_items
from selforg.core.feed.sources import (
    SUMMARY_CHARS, merge, pdf_text, related_semantic_scholar, search_all, search_arxiv, search_news, search_openalex,
    search_semantic_scholar,
)
from selforg.core.feed.store import (
    CACHE_FILE, DEFAULT_SOURCES, SAVED_FILE, SETTINGS_FILE, VAULT_FILE, Cache, Explore, FeedConfig, FeedError, Item,
    clean_keywords, clean_sources, is_stale, load_cache, load_config, load_key, load_saved, make_id, refreshed_at,
    save_cache, save_config, save_key, set_saved, update_saved, visible,
)

__all__ = [
    "EXPLORE_SKILL",
    "SEARCH_QUEUE",
    "SUMMARY_CHARS",
    "explore",
    "refresh",
    "summarize",
    "LABEL_SCHEMA",
    "label_items",
    "merge",
    "pdf_text",
    "related_semantic_scholar",
    "search_all",
    "search_arxiv",
    "search_news",
    "search_openalex",
    "search_semantic_scholar",
    "CACHE_FILE",
    "DEFAULT_SOURCES",
    "SAVED_FILE",
    "SETTINGS_FILE",
    "VAULT_FILE",
    "Cache",
    "Explore",
    "FeedConfig",
    "FeedError",
    "Item",
    "clean_keywords",
    "clean_sources",
    "is_stale",
    "load_cache",
    "load_config",
    "load_key",
    "load_saved",
    "make_id",
    "refreshed_at",
    "save_cache",
    "save_config",
    "save_key",
    "set_saved",
    "update_saved",
    "visible",
    "actions",
    "label",
    "sources",
    "store",
]
