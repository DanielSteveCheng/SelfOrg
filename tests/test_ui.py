"""End-to-end UI test: drives the app headlessly with clicks and keys."""
import asyncio
import tempfile
from datetime import date, timedelta
from pathlib import Path

from textual.widgets import Button, Input, TabbedContent, TextArea, Markdown

from selforg.app import SelfOrgApp
from selforg.config import Config
from selforg.screens.notes import NotesView
from selforg.core import stocks
from selforg.core.stocks import Quote
from selforg.screens.calendar_panel import CalendarPanel, DayCell, EventDialog, EventRow
from selforg.screens.stocks_panel import StocksPanel
from selforg.screens.task_panel import CheckBox, TaskPanel, TaskRow


def btn(app, action):
    return next(b for b in app.query(Button) if b.name == action and b.region.width)


def check(label, cond):
    assert cond, label


def fake_quote(symbol):
    return Quote(symbol, price=123.0, prev_close=120.0, name=f"{symbol} Inc", closes=[120, 121, 123])


async def main():
    stocks.fetch_quote = fake_quote  # never hit the network in tests
    vault = Path(tempfile.mkdtemp())
    app = SelfOrgApp(Config(vault=vault))
    async with app.run_test(size=(140, 40)) as pilot:
        # ---- Today, mouse only ----
        await pilot.click(btn(app, "focus_input"))
        await pilot.press(*"Essay"); await pilot.press("enter")
        await pilot.press(*"Lab"); await pilot.press("enter")
        await pilot.pause()
        rows = list(app.query(TaskRow))
        await pilot.click(rows[1].query_one(CheckBox)); await pilot.pause()
        tasks_file = vault / "_tasks" / f"{date.today()}.md"
        check("checkbox click marks done", "- [x] Lab" in tasks_file.read_text())
        rows = list(app.query(TaskRow))
        await pilot.double_click(rows[0].query_one("Label")); await pilot.pause()
        check("double-click edits", app.query_one("#new-task", Input).value == "Essay")
        await pilot.press("escape")
        await pilot.click(btn(app, "cycle_priority")); await pilot.pause()
        check("priority button", "Essay !low" in tasks_file.read_text())
        await pilot.click(btn(app, "delete")); await pilot.pause()
        check("delete button", "Essay" not in tasks_file.read_text())
        # ---- calendar: click a day, it drives the task list too ----
        tomorrow = date.today() + timedelta(days=1)
        if tomorrow.month != date.today().month:  # keep the cell on the visible grid
            tomorrow = date.today() - timedelta(days=1)
        cell = next(c for c in app.query(DayCell) if c.day == tomorrow)
        await pilot.click(cell); await pilot.pause()
        check("click day selects it", cell.has_class("selected") and app.query_one(TaskPanel).day == tomorrow)
        check("task list follows calendar", "0/0" in str(app.query_one("#day-title").render()))

        await pilot.click(btn(app, "new_event")); await pilot.pause()
        app.screen.query_one("#title", Input).value = "CS201 lecture"
        app.screen.query_one("#start", Input).value = "25:00"
        await pilot.click("#save"); await pilot.pause()
        check("bad time shows error", "Time must" in str(app.screen.query_one("#error").render()))
        app.screen.query_one("#start", Input).value = "14:00"
        app.screen.query_one("#location", Input).value = "Room 204"
        await pilot.pause(0.6)  # two quick clicks on one button count as a double-click
        await pilot.click("#save"); await pilot.pause(); await pilot.pause()
        cal_file = vault / "_calendar" / f"{tomorrow:%Y-%m}.md"
        check("event saved", f"- {tomorrow} | 14:00 | CS201 lecture | Room 204" in cal_file.read_text())
        check("event shown in day cell", "CS201" in str(cell.render()))
        await pilot.double_click(app.query_one(EventRow)); await pilot.pause()
        check("double-click event opens editor", isinstance(app.screen, EventDialog))
        await pilot.click("#cancel"); await pilot.pause()

        await pilot.press("left_square_bracket"); await pilot.pause()
        check("[ moves both panels", app.query_one(CalendarPanel).day == tomorrow - timedelta(days=1)
              == app.query_one(TaskPanel).day)

        # ---- stocks (network stubbed) ----
        await pilot.pause(0.3)
        check("default watchlist loaded", "AAPL" in app.query_one(StocksPanel).symbols)
        await pilot.click(btn(app, "add_symbol")); await pilot.pause()
        await pilot.press(*"nvda"); await pilot.click("#ok"); await pilot.pause(0.5)
        panel = app.query_one(StocksPanel)
        check("ticker added + priced", panel.quotes.get("NVDA") and panel.quotes["NVDA"].price == 123.0)
        check("watchlist saved", "- NVDA" in (vault / "_watchlist.md").read_text())
        await pilot.click(btn(app, "remove_symbol")); await pilot.pause()
        await pilot.click("#yes"); await pilot.pause()
        check("ticker removed", "NVDA" not in panel.symbols)
        await pilot.click(app.query_one(TaskPanel).query_one("ListView")); await pilot.pause()

        # ---- click Notes tab ----
        await pilot.click("Tab#--content-tab-notes"); await pilot.pause()
        check("tab click switches", app.query_one(TabbedContent).active == "notes")
        check("tab click focuses tree", type(app.focused).__name__ == "NoteTree")

        notes = app.query_one(NotesView)
        await pilot.click(btn(app, "new_folder")); await pilot.pause()
        await pilot.press(*"Chem"); await pilot.click("#ok"); await pilot.pause(); await pilot.pause()
        check("new folder via dialog OK", (vault / "Chem").is_dir())

        await pilot.click(btn(app, "new_note")); await pilot.pause()
        await pilot.press(*"Chem/Thermo"); await pilot.press("enter"); await pilot.pause(); await pilot.pause()
        note = vault / "Chem" / "Thermo.md"
        check("new note created & opened", notes.current == note and app.focused is notes.editor)
        notes.editor.insert("Entropy rises. See [[Kinetics]]\n")
        await pilot.pause(1.3)
        check("autosave", "Entropy rises" in note.read_text(encoding="utf-8"))

        await pilot.click(btn(app, "toggle_preview")); await pilot.pause()
        check("preview shown", notes.query_one("ContentSwitcher").current == "preview")
        await notes.on_markdown_link_clicked(Markdown.LinkClicked(notes.query_one(Markdown), "wiki:Kinetics"))
        await pilot.pause()
        check("wikilink creates+opens", notes.current == vault / "Kinetics.md")
        await pilot.click(btn(app, "toggle_preview")); await pilot.pause()

        await pilot.click(btn(app, "search")); await pilot.pause()
        await pilot.press(*"entropy"); await pilot.pause()
        await pilot.click("SearchDialog OptionList", offset=(4, 1)); await pilot.pause(); await pilot.pause()
        check("search result click opens", notes.current == note)

        # rename via tree selection + button
        notes.tree.focus()
        await notes.tree.reload()
        await pilot.pause()
        # select Kinetics.md in tree via cursor
        for _ in range(10):
            cn = notes.tree.cursor_node
            if cn and cn.data and Path(cn.data.path).name == "Kinetics.md":
                break
            await pilot.press("down")
        await pilot.click(btn(app, "rename")); await pilot.pause()
        inp = app.screen.query_one(Input); inp.value = "Chem/Kinetics"
        await pilot.click("#ok"); await pilot.pause(); await pilot.pause()
        check("rename/move", (vault / "Chem" / "Kinetics.md").exists())

        await pilot.click(btn(app, "trash")); await pilot.pause()
        await pilot.click("#yes"); await pilot.pause(); await pilot.pause()
        trashed = list((vault / ".trash").glob("*")) if (vault / ".trash").exists() else []
        check(f"delete via Yes button ({[t.name for t in trashed]})", len(trashed) == 1)

        # unsaved edit survives quit
        note = vault / "Chem" / "Kinetics.md"
        await notes.open_note(note)
        notes.editor.insert("LAST ")
        await app.action_quit()
    check("quit saves pending edit", note.read_text(encoding="utf-8").startswith("LAST "))


def test_click_flow():
    """Drives the real app with mouse clicks, end to end."""
    asyncio.run(main())
