import asyncio

from selforg.core import graph
from selforg.core.vault import Vault, find_tags


def test_find_tags_skips_headings_code_and_links():
    text = ("# Title\nstudy #exam and #CS201/midterm\nsee https://x.io/#frag, &#39; and `#code`\n"
            "```\n#incode\n```\n## Heading #todo")
    assert find_tags(text) == [("exam", 1), ("cs201/midterm", 1), ("todo", 6)]


def test_vault_tags_and_graph(tmp_path):
    v = Vault(tmp_path)
    a = v.create_note(v.root, "CS/a")
    a.write_text("# A\nhash tables #exam #exam\n", encoding="utf-8")
    b = v.create_note(v.root, "CS/b")
    b.write_text("# B\n\ntrees #exam #confusing\n", encoding="utf-8")
    tags = v.tags()
    assert list(tags) == ["exam", "confusing"]  # most-used first
    assert tags["exam"] == [(a, 1), (b, 2)]  # one entry per note
    g = graph.build_graph(v)
    assert g.nodes["tag:exam"].kind == "tag" and g.nodes["tag:exam"].label == "#exam"
    assert {n for n, kind in g.neighbors("tag:exam") if kind == "tag"} == {"note:CS/a.md", "note:CS/b.md"}
    assert "tag:exam" not in g.without_kinds({"tag"}).nodes


def test_tags_dialog_opens_note_at_line(tmp_path, monkeypatch):
    import tests.test_ui as ui
    from selforg.app import SelfOrgApp
    from selforg.config import Config
    from selforg.core import radar, state, stocks, weather
    from selforg.screens.notes import NotesView
    from selforg.screens.tags import TaggedNote, TagsDialog

    monkeypatch.setattr(stocks, "fetch_quote", ui.fake_quote)
    monkeypatch.setattr(radar, "fetch_radar", ui.fake_radar)
    monkeypatch.setattr(weather, "get_weather", lambda loc, unit: weather.Weather(error="offline"))
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
    v = Vault(tmp_path / "vault")
    note = v.create_note(v.root, "Bio/cells")
    note.write_text("# Cells\n\nline two\nmitochondria #exam\n", encoding="utf-8")

    async def run():
        app = SelfOrgApp(Config(vault=v.root))
        async with app.run_test(size=(150, 44)) as pilot:
            await pilot.press("2"); await pilot.pause()
            await pilot.click(ui.btn(app, "show_tags")); await pilot.pause(0.3)
            assert isinstance(app.screen, TagsDialog)
            item = app.screen.query_one(TaggedNote)
            assert item.path == note and item.line == 3
            await pilot.double_click(item); await pilot.pause(0.3)
            nv = app.query_one(NotesView)
            assert nv.current == note and nv.editor.cursor_location[0] == 3

    asyncio.run(run())
