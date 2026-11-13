import asyncio

import pytest

from textual.app import App, ComposeResult
from textual.widgets.text_area import Selection

from selforg.screens.note_editor import NoteEditor


@pytest.fixture(autouse=True)
def _temp_state(tmp_path, monkeypatch):
    """Never touch the real ~/.selforg/state.json (the Live toggle saves there)."""
    from selforg.core import state
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")


class EditorApp(App):
    def compose(self) -> ComposeResult:
        yield NoteEditor(id="ed")


def run(steps):
    async def go():
        app = EditorApp()
        async with app.run_test() as pilot:
            ed = app.query_one(NoteEditor)
            ed.focus()
            await pilot.pause()
            await steps(pilot, ed)
    asyncio.run(go())


def test_bold_italic_wrap_and_unwrap():
    async def steps(pilot, ed):
        ed.load_text("make this bold")
        ed.selection = Selection((0, 10), (0, 14))
        await pilot.press("ctrl+b")
        assert ed.text == "make this **bold**" and ed.selected_text == "**bold**"
        await pilot.press("ctrl+b")  # again: removes it
        assert ed.text == "make this bold"
        ed.selection = Selection((0, 0), (0, 4))
        await pilot.press("ctrl+t")
        assert ed.text == "*make* this bold"
        ed.load_text("x")
        ed.move_cursor((0, 1))
        await pilot.press("ctrl+b", *"hi")  # no selection: type between the markers
        assert ed.text == "x**hi**"
    run(steps)


def test_bold_is_highlighted_with_dim_markers():
    async def steps(pilot, ed):
        ed.load_text("a **big** and *small* word")
        await pilot.pause()
        names = {name for _, _, name in ed._highlights[0]}
        assert {"md.bold", "md.italic", "md.marker"} <= names
    run(steps)


def test_lists_continue_and_end():
    async def steps(pilot, ed):
        ed.load_text("")
        await pilot.press("ctrl+l", *"milk", "enter", *"eggs", "enter")
        assert ed.text == "- milk\n- eggs\n- "
        await pilot.press("enter")  # empty bullet ends the list
        assert ed.text == "- milk\n- eggs\n"
        ed.load_text("1. one")
        ed.move_cursor((0, 6))
        await pilot.press("enter", *"two")
        assert ed.text == "1. one\n2. two"
        ed.load_text("- [ ] task")
        ed.move_cursor((0, 10))
        await pilot.press("enter")
        assert ed.text == "- [ ] task\n- [ ] "
    run(steps)


def test_tab_nests_bullets_and_shift_tab_outdents():
    async def steps(pilot, ed):
        ed.load_text("- parent\n- child")
        ed.move_cursor((1, 7))
        await pilot.press("tab")
        assert ed.text == "- parent\n  - child"
        await pilot.press("enter")
        assert ed.text.endswith("  - child\n  - ")
        await pilot.press("enter")  # empty nested bullet steps out one level
        assert ed.text.endswith("  - child\n- ")
        await pilot.press("shift+tab")
        ed.load_text("plain words")
        ed.move_cursor((0, 5))
        await pilot.press("tab")  # mid-line tab inserts spaces like a normal editor
        assert ed.text == "plain     words"
        ed.move_cursor((0, 0))
        await pilot.press("tab")
        assert ed.text.startswith("  plain")
        await pilot.press("shift+tab")
        assert ed.text.startswith("plain")
    run(steps)


def test_toggle_lists_on_selection_and_heading():
    async def steps(pilot, ed):
        ed.load_text("a\nb\nc")
        ed.selection = Selection((0, 0), (2, 1))
        ed.format("numbers")
        assert ed.text == "1. a\n2. b\n3. c"
        ed.selection = Selection((0, 0), (2, 1))
        ed.format("bullets")
        assert ed.text == "- a\n- b\n- c"
        ed.selection = Selection((0, 0), (2, 1))
        ed.format("bullets")  # all bullets already: remove them
        assert ed.text == "a\nb\nc"
        ed.move_cursor((0, 0))
        for expected in ("# a", "## a", "### a", "a"):
            ed.format("heading")
            assert ed.text.split("\n")[0] == expected
    run(steps)


# ---- live preview -------------------------------------------------------------

from selforg.screens.live_preview import conceal  # noqa: E402


def shown(raw):
    result = conceal(raw)
    return None if result is None else result[0].plain


def test_conceal_hides_markers_and_keeps_length():
    cases = {
        "A **hash table** maps *keys*": "A hash table maps keys",
        "# Hash Tables": "Hash Tables",
        "- milk": "• milk",
        "  - nested **bold**": "  • nested bold",
        "- [ ] buy eggs": "☐ buy eggs",
        "- [x] done it": "☑ done it",
        "> a quote": "▌ a quote",
        "see [[lec2 Hash Tables|hashing]] and [docs](https://x.io)": "see hashing and docs",
        "use `dict()` here": "use dict() here",
        "~~old~~ new": "old new",
    }
    for raw, expected in cases.items():
        text = shown(raw)
        assert text.rstrip() == expected, raw
        assert len(text) == len(raw), raw  # same length: cursor/wrap maths stay valid
    assert shown("plain words") is None and shown("") is None
    assert shown("1. numbered") == "1. numbered"  # same text, but the number is styled
    text, _ = conceal("only #exam here")
    assert text.plain == "only #exam here" and any("73daca" in str(sp.style) for sp in text.spans)  # tag chip


def test_conceal_styles_and_click_mapping():
    text, mapping = conceal("x **bold** y")
    assert text.plain.startswith("x bold y")
    bold_span = [s for s in text.spans if "bold" in str(s.style)][0]
    assert text.plain[bold_span.start:bold_span.end] == "bold"
    assert mapping[2] == 4  # visual "b" is raw column 4 (after "x **")
    _, m2 = conceal("- [ ] task")
    assert m2[2] == 6  # "t" of task


def test_editor_shows_raw_only_on_cursor_line():
    async def steps(pilot, ed):
        ed.load_text("# Title\nsome **bold** text\n```\n**not markdown**\n```")
        ed.move_cursor((0, 0))
        await pilot.pause()
        assert ed.get_line(0).plain == "# Title"  # cursor line: raw
        assert ed.get_line(1).plain.rstrip() == "some bold text"  # other lines: live preview
        assert ed.get_line(3).plain == "**not markdown**"  # code blocks stay raw
        ed.move_cursor((1, 0))
        await pilot.pause()
        assert ed.get_line(1).plain == "some **bold** text" and ed.get_line(0).plain.rstrip() == "Title"
        ed.toggle_live_preview()
        assert ed.get_line(0).plain == "# Title"  # off: raw everywhere
        ed.toggle_live_preview()
        ed.blur()
        await pilot.pause()
        assert ed.get_line(1).plain.rstrip() == "some bold text"  # not editing: everything previewed
    run(steps)


def test_select_all_paragraph_and_word_selection():
    async def steps(pilot, ed):
        ed.load_text("first para line 1\nfirst para line 2\n\nsecond para\nmore second")
        ed.move_cursor((1, 5))
        await pilot.press("ctrl+a")
        assert ed.selected_text == ed.text  # Ctrl+A = select all (not "start of line")
        ed.move_cursor((1, 5))
        await pilot.press("ctrl+shift+up")  # line by line, like Shift+Up
        assert ed.selected_text == " para line 1\nfirst"  # same column, one line up
        await pilot.press("ctrl+shift+down", "ctrl+shift+down")
        assert ed.selection == Selection((1, 5), (2, 0))
        ed.move_cursor((3, 0))
        await pilot.press("ctrl+down")
        assert ed.cursor_location == (4, 0) and ed.selected_text == ""
        await pilot.press("ctrl+up", "ctrl+up")
        assert ed.cursor_location == (2, 0)
        ed.move_cursor((0, 0))
        await pilot.press("ctrl+shift+right")  # built-in word selection still works
        assert ed.selected_text.strip() == "first"
        ed.move_cursor((0, 0))
        await pilot.press("ctrl+shift+end")
        assert ed.selected_text == ed.text
    run(steps)


def test_undo_redo_buttons():
    async def steps(pilot, ed):
        ed.load_text("")
        await pilot.press(*"hello")
        ed.format("undo")
        assert ed.text == ""
        ed.format("redo")
        assert ed.text == "hello"
    run(steps)


# ---- full-width preview lines (centered titles, tables, rules) ----------------

from selforg.screens.live_preview import centered_heading, render_table, table_blocks  # noqa: E402


def test_render_table_aligns_columns():
    raws = ["| | Existing Prod | New Prod |", "|---|---|---|",
            "| **Existing Mkt** | Market Penetration | Product Development |",
            "| **New Mkt** | Market Development | Diversification |"]
    out = render_table(raws, 100)
    lines = [t.plain for t, _ in out]
    assert lines[1].startswith("├") and "┼" in lines[1] and lines[1].endswith("┤")
    assert all(line.startswith("│") and line.endswith("│") for i, line in enumerate(lines) if i != 1)
    assert len({len(line) for line in lines}) == 1  # every row the same width: columns line up
    assert "Existing Mkt" in lines[2] and "**" not in lines[2]  # inline formatting rendered
    head_styles = {str(s.style) for s in out[0][0].spans}
    assert any("bold" in st for st in head_styles)  # header row is bold
    assert render_table(raws, 20) is None  # too wide: fall back to the plain preview
    assert table_blocks(["x", "| a |", "| b |", "", "| c |"]) == [[1, 2], [4]]


def test_centered_heading():
    text, mapping = centered_heading("# Hash Tables", 41)
    assert text.plain == " " * 15 + "Hash Tables" and mapping[15] == 2
    assert centered_heading("## Sub", 40) is None  # only top-level titles are centered


def test_editor_draws_wide_lines_except_while_editing():
    async def steps(pilot, ed):
        ed.load_text("# Title\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nbody")
        ed.move_cursor((6, 0))
        await pilot.pause()
        rows = [ed.render_line(y).text for y in range(7)]
        assert rows[0].strip() == "Title" and rows[0].index("Title") > 5  # centered
        assert rows[2].lstrip().startswith("│ a") and rows[3].lstrip().startswith("├")
        ed.move_cursor((3, 0))  # editing inside the table: whole table goes raw
        await pilot.pause()
        assert ed.render_line(2).text.startswith("| a | b |")
    run(steps)
