import asyncio
from pathlib import Path

import pytest

from selforg.core import ask, sample_data
from selforg.core.claude import ClaudeResult
from selforg.core.vault import Vault


@pytest.fixture
def vault(tmp_path):
    sample_data.create(tmp_path)
    return Vault(tmp_path)


def test_chunks_cover_notes_guides_sheets_and_learn(vault):
    chunks = ask.build_chunks(vault)
    kinds = {c.kind for c in chunks}
    assert {"note", "guide", "sheet", "learn"} <= kinds
    assert not any(c.path.name == "chat.md" for c in chunks)  # tutor chats aren't searched
    cs201 = ask.build_chunks(vault, vault.root / "Sample Classes" / "CS201 Data Structures")
    assert cs201 and all("CS201" in c.rel for c in cs201)


def test_search_ranks_the_right_note_first(vault):
    chunks = ask.build_chunks(vault)
    top = ask.search(chunks, "where does photosynthesis happen", k=3)
    assert top[0].path.name in ("photosynthesis.md", "photosynthesis - study guide.md")
    top = ask.search(chunks, "load factor rehash", k=2)
    assert any("Hash Tables" in c.label for c in top)
    assert ask.search(chunks, "the and of") == []  # only stopwords: nothing to search for


def test_materials_are_searched_by_slide(tmp_path):
    from selforg.core import learn
    from tests.test_materials import make_pptx
    v = Vault(tmp_path / "v")
    topic = learn.make_path(v.root, "Hashing", "x", "", "", "haiku", ask=lambda *a, **k: ClaudeResult("# P\n- [ ] x"),
                            files=[make_pptx(tmp_path / "Lecture 3.pptx")])
    chunks = ask.build_chunks(v)
    slide = next(c for c in chunks if c.kind == "material" and "Collisions" in c.text)
    assert slide.title == "Slide 2" and slide.path.parent == topic.materials_dir


def test_ask_sends_numbered_sources_and_history(vault):
    calls = []

    def fake(prompt, *, stdin, system_prompt, model="sonnet", json_schema=None, timeout=0):
        calls.append((stdin, system_prompt))
        return ClaudeResult("Rehash when α > 0.75 [1].")

    result = ask.ask(vault, "when should I rehash?", history=[("what is a load factor?", "n / buckets [2]")],
                     ask_fn=fake)
    stdin, system = calls[0]
    assert stdin.startswith("Sources from the student's notes:\n\n[1] ")
    assert "Student: what is a load factor?" in stdin and stdin.endswith("Question: when should I rehash?")
    assert "Cite every claim" in system
    assert result.cited() == [1] and "Hash" in result.sources[0].label

    saved = ask.save_answer(vault, "when should I rehash?", result)
    text = saved.read_text(encoding="utf-8")
    assert saved.parent.name == "Ask" and "## Sources" in text and "[[" in text
    assert not any(c.rel.startswith("Ask/") for c in ask.build_chunks(vault))  # saved answers aren't re-searched


def test_ask_tab_ui(vault, tmp_path, monkeypatch):
    import tests.test_ui as ui
    from selforg.app import SelfOrgApp
    from selforg.config import Config
    from selforg.core import claude, radar, state, stocks, weather
    from selforg.screens.ask import AskView, SourceItem
    from selforg.screens.notes import NotesView
    from textual.widgets import TabbedContent

    monkeypatch.setattr(stocks, "fetch_quote", ui.fake_quote)
    monkeypatch.setattr(radar, "fetch_radar", ui.fake_radar)
    monkeypatch.setattr(weather, "get_weather", lambda loc, unit: weather.Weather(error="offline"))
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(claude, "ask", lambda prompt, **kw: ClaudeResult(
        "**Photosynthesis** happens in the **chloroplasts** [1]."))

    async def run():
        app = SelfOrgApp(Config(vault=vault.root))
        async with app.run_test(size=(160, 44)) as pilot:
            await pilot.press("6"); await pilot.pause()
            view = app.query_one(AskView)
            assert app.query_one(TabbedContent).active == "ask" and app.focused.id == "question"
            scopes = [v for _, v in view.query_one("#scope")._options]
            assert "" in scopes and "Sample Classes/BIO 110" in scopes
            await pilot.press(*"where does photosynthesis happen", "enter")
            for _ in range(30):
                await pilot.pause(0.1)
                if view.last:
                    break
            items = list(view.query(SourceItem))
            assert view.last and items and "photosynthesis" in items[0].chunk.path.stem
            assert "1 cited" in str(view.query_one("#sources-title").render())
            view.query_one("#sources").index = 0
            view.open_source(items[0].chunk); await pilot.pause(0.3)
            assert app.query_one(TabbedContent).active == "notes"
            assert app.query_one(NotesView).current == items[0].chunk.path
            await pilot.press("6"); await pilot.pause()
            await view.action_new_chat(); await pilot.pause()
            assert view.history == [] and not list(view.query(SourceItem))

    asyncio.run(run())
