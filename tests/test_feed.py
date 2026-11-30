"""The Feed: real articles from search APIs (faked here), merged, labeled by (fake) Claude, cached."""

from datetime import date, datetime

from pathlib import Path

import pytest

import selforg_fakes as testing
from selforg.core import claude, feed, local
from selforg.core.claude import ClaudeResult


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(claude, "ask", testing.fake_claude)
    vault = tmp_path / "vault"
    vault.mkdir()
    feed.save_config(vault, feed.FeedConfig(keywords=["quantum error correction"]))
    return vault


def no_pause(_):
    pass


def test_sources_parse():
    get = testing.fake_feed_get
    (a,) = feed.search_arxiv("quantum error correction", get=get)
    assert a.title == "Surface Codes Below Threshold on a Superconducting Processor"  # newlines tidied
    assert (a.id, a.pdf, a.doi, a.date) == ("doi:10.1234/qec.2026.1", "https://arxiv.org/pdf/2611.01234v2",
                                            "10.1234/qec.2026.1", "2026-11-02")
    s2 = feed.search_semantic_scholar("x", get=get)
    assert s2[0].venue == "Nature" and s2[0].cited_by == 12
    news = feed.search_news("quantum", feed.DEFAULT_SOURCES, get=get)
    assert [(n.title, n.venue) for n in news] == [("Quantum computer corrects its own errors", "Nature")]  # no clickbait
    assert feed.search_news("quantum", [], get=get)[1].venue == "ClickBait Daily"  # an empty list = every publisher
    assert feed.sources._openalex_abstract({"world": [1], "hello": [0]}) == "hello world"


def test_merge_fills_gaps_from_other_sources():
    get = testing.fake_feed_get
    merged = feed.merge(feed.search_arxiv("q", get=get) + feed.search_semantic_scholar("q", get=get))
    assert len(merged) == 2  # the same paper from arXiv and Semantic Scholar is one entry
    qec = merged[0]
    assert qec.source == "arXiv" and qec.cited_by == 12 and qec.abstract.startswith("We demonstrate")


def test_refresh_labels_and_caches(setup, monkeypatch):
    vault = setup
    out = feed.refresh(vault, "haiku", get=testing.fake_feed_get, pause=no_pause, key="")
    assert out["new"] == 2 and out["checked"] == 3  # the oil paper is found but not relevant
    cache = feed.load_cache()
    shown = feed.visible(cache)
    assert [i.title for i in shown] == ["Quantum computer corrects its own errors",
                                        "Surface Codes Below Threshold on a Superconducting Processor"]
    assert shown[0].tags == ["quantum error correction"] and shown[0].summary == ""  # summaries are on request
    assert not feed.is_stale(cache)
    calls = []
    real = testing.fake_claude
    monkeypatch.setattr(claude, "ask", lambda *a, **k: calls.append(1) or real(*a, **k))
    again = feed.refresh(vault, "haiku", get=testing.fake_feed_get, pause=no_pause, key="")
    assert again["new"] == 0 and calls == []  # already-known articles aren't labeled twice


def test_labels_only_use_given_tags(setup, monkeypatch):
    items = [feed.Item(id="a", kind="paper", title="T", url="u", source="arXiv")]
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("", structured={"labels": [
        {"n": 1, "relevant": True, "tags": ["Made Up", "QEC"]}]}))
    feed.label_items(items, ["qec"], "haiku")
    assert items[0].tags == ["qec"] and items[0].relevant


def test_one_source_failing_keeps_the_rest(setup):
    def flaky(url, timeout=20):
        if "semanticscholar" in url:
            raise feed.FeedError("busy right now")
        return testing.fake_feed_get(url)
    out = feed.refresh(setup, "haiku", get=flaky, pause=no_pause, key="")
    assert out["new"] == 2 and any("Semantic Scholar: busy" in p for p in out["problems"])

    def down(url, timeout=20):
        raise feed.FeedError("couldn't connect")
    with pytest.raises(feed.FeedError, match="Couldn't reach any source"):
        feed.refresh(setup, "haiku", get=down, pause=no_pause, key="")


def test_explore_finds_related(setup):
    feed.refresh(setup, "haiku", get=testing.fake_feed_get, pause=no_pause, key="")
    paper = next(i for i in feed.visible(feed.load_cache()) if i.kind == "paper")
    ex = feed.explore(paper.id, "haiku", get=testing.fake_feed_get, pause=no_pause, key="", vault=setup)
    assert ex.topic == "QEC decoders" and ex.queries == ["surface code decoder"]
    cache = feed.load_cache()
    related = [i for i in cache.items if i.explore == ex.id]
    assert [i.title for i in related] == ["Decoding surface codes in real time"]  # recommendations, deduped
    assert related[0].tags == ["QEC decoders"] and related[0].pdf == "https://example.org/dec.pdf"
    with pytest.raises(feed.FeedError, match="No new related"):
        feed.explore(paper.id, "haiku", get=testing.fake_feed_get, pause=no_pause, key="", vault=setup)


def test_config_and_key_are_cleaned(setup, tmp_path):
    feed.save_config(setup, feed.FeedConfig(keywords=[" CRISPR ", "crispr", "", "LLMs"],
                                            news_sources=["https://www.Nature.com/news", "bad"]))
    cfg = feed.load_config(setup)
    assert cfg.keywords == ["CRISPR", "LLMs"] and cfg.news_sources == ["nature.com"]
    feed.save_key(" k-123 ")
    assert feed.load_key() == "k-123"
    assert "k-123" not in (setup / "_feed" / "feed.json").read_text(encoding="utf-8")  # never in the vault


def test_old_articles_are_forgotten(setup):
    cache = feed.Cache(items=[feed.Item(id="old", kind="paper", title="Old", url="", source="arXiv", found="2020-01-01"),
                              feed.Item(id="new", kind="paper", title="New", url="", source="arXiv",
                                        found=date.today().isoformat())])
    feed.save_cache(cache)
    assert [i.id for i in feed.load_cache().items] == ["new"]
    assert feed.is_stale(feed.Cache(refreshed="2026-01-01T09:00:00"), datetime(2026, 1, 2, 8))


def test_summarize_from_page_pdf_or_abstract(setup):
    feed.refresh(setup, "haiku", get=testing.fake_feed_get, pause=no_pause, key="")
    paper = next(i for i in feed.visible(feed.load_cache()) if i.kind == "paper")
    page = "The page as the app shows it. " * 40  # what the viewer shows
    got = feed.summarize(paper.id, "haiku", page, get=testing.fake_feed_get)
    assert got.summary_from == "page" and got.summary.startswith("A summary from 2")
    assert feed.load_cache().get(paper.id).summary == got.summary  # saved
    got = feed.summarize(paper.id, "haiku", "", get=testing.fake_feed_get)  # no page text: the open-access PDF
    assert got.summary_from == "pdf"
    news = next(i for i in feed.visible(feed.load_cache()) if i.kind == "news")
    with pytest.raises(feed.FeedError, match="open Full text"):
        feed.summarize(news.id, "haiku", "Accept cookies", get=testing.fake_feed_get)  # headline only, no text


def test_a_busy_source_is_tried_again(setup):
    tries = {"n": 0}

    def busy_once(url, timeout=20):
        if "semanticscholar" in url and tries["n"] == 0:
            tries["n"] += 1
            raise feed.FeedError("busy right now (too many requests); try again later")
        return testing.fake_feed_get(url)

    out = feed.refresh(setup, "haiku", get=busy_once, pause=no_pause, key="")
    assert out["problems"] == [] and tries["n"] == 1


def test_saved_articles_live_in_the_vault(setup):
    feed.refresh(setup, "haiku", get=testing.fake_feed_get, pause=no_pause, key="")
    paper = next(i for i in feed.visible(feed.load_cache()) if i.kind == "paper")
    saved = feed.set_saved(setup, paper.id, True)
    assert [i.id for i in saved] == [paper.id] and (setup / "_feed" / "saved.json").exists()
    local.path(feed.CACHE_FILE).unlink()  # the feed cache is gone (another computer, or aged out)...
    assert feed.load_saved(setup)[0].title == paper.title  # ...the saved copy stays
    got = feed.summarize(paper.id, "haiku", "", get=testing.fake_feed_get, vault=setup)
    assert feed.load_saved(setup)[0].summary == got.summary  # summaries reach the saved copy
    assert feed.set_saved(setup, paper.id, False) == []


def test_a_second_search_waits_its_turn(setup):
    """A refresh, a new keyword's search and an Explore never run at the same time."""
    import threading

    done = threading.Event()
    with feed.SEARCH_QUEUE:  # another search is running
        t = threading.Thread(target=lambda: (feed.refresh(setup, "haiku", get=testing.fake_feed_get, pause=no_pause,
                                                          key=""), done.set()))
        t.start()
        assert not done.wait(0.3)  # still waiting
    t.join(5)
    assert done.is_set()  # ran once the first one finished


# ---- real responses (recorded once in tests/fixtures/feed, so the parsers are tested on what the
# services actually send, not only on hand-written fakes) ----------------------------------------

FIXTURES = Path(__file__).parent / "fixtures" / "feed"


def test_parses_a_real_arxiv_response():
    data = (FIXTURES / "arxiv.xml").read_bytes()
    items = feed.search_arxiv("quantum error correction", get=lambda url, timeout=20: data)
    assert len(items) == 3
    for it in items:
        assert it.title and "\n" not in it.title and it.abstract and it.authors
        assert it.id.startswith(("arxiv:", "doi:")) and it.url.startswith("https://arxiv.org/abs/")
        assert it.pdf.startswith("https://arxiv.org/pdf/") and len(it.date) == 10


def test_parses_a_real_google_news_response():
    data = (FIXTURES / "google_news.xml").read_bytes()
    every = feed.search_news("quantum error correction", [], n=50, get=lambda url, timeout=20: data)
    assert len(every) == 15
    for it in every:
        assert it.title and it.venue and not it.title.endswith(f" - {it.venue}")  # the publisher isn't repeated
        assert it.url.startswith("https://news.google.com/") and len(it.date) == 10
    reputable = feed.search_news("quantum error correction", ["nature.com", "phys.org", "quantamagazine.org"], n=50,
                                 get=lambda url, timeout=20: data)
    assert len(reputable) < len(every)  # only the listed publishers
