"""End-to-end UI test: drives the app headlessly with clicks and keys."""
import asyncio
import tempfile
from datetime import date, timedelta
from pathlib import Path

from textual.widgets import Button, Input, TabbedContent, TextArea, Markdown

from selforg.app import SelfOrgApp
from selforg.config import Config
from selforg.screens.notes import NotesView
from datetime import datetime

from selforg.core import radar, state, stocks, weather
from selforg.core.stocks import Quote
from selforg.core.weather import Weather
from selforg.screens.greeting import GreetingHeader, RadarView
from textual.widgets import Label, ListView, Select

from selforg.screens.calendar_panel import CalendarPanel, DayCell, EventDialog, EventRow, RepeatDeleteDialog
from selforg.screens.stocks_panel import StocksPanel
from selforg.screens.task_panel import CheckBox, TaskPanel, TaskRow


def btn(app, action):
    return next(b for b in app.query(Button) if b.name == action and b.region.width)


def check(label, cond):
    assert cond, label


def fake_quote(symbol):
    return Quote(symbol, price=123.0, prev_close=120.0, name=f"{symbol} Inc", closes=[120, 121, 123])


def fake_radar(lat, lon, span_px=256, aspect=1.5):
    from PIL import Image
    return radar.Radar(Image.new("RGB", (64, 40), (30, 30, 30)), Image.new("RGBA", (64, 40)),
                       datetime(2026, 11, 10, 12), lat, lon)


async def main():
    # never hit the network (or the real ~/.selforg) in tests
    stocks.fetch_quote = fake_quote
    weather.get_weather = lambda loc, unit: Weather(place="Testville", temp=50, code=0, high=60, low=40,
                                                     rain_chance=5, lat=35.0, lon=-78.0)
    radar.fetch_radar = fake_radar
    state.STATE_PATH = Path(tempfile.mkdtemp()) / "state.json"
    vault = Path(tempfile.mkdtemp())
    app = SelfOrgApp(Config(vault=vault, name="Daniel"))
    async with app.run_test(size=(140, 44)) as pilot:
        # ---- greeting, weather, radar toggle ----
        await pilot.pause(0.5)
        header = app.query_one(GreetingHeader)
        check("greeting has name", ", Daniel" in str(header.query_one("#greeting").render()))
        check("weather shown", "50°F" in str(header.query_one("#weather").render()))
        radar_view = header.query_one(RadarView)
        check("radar drawn", radar_view.radar is not None and "▀" in str(radar_view.render()))
        check("radar right of weather", radar_view.region.x > header.query_one("#weather").region.x)
        wx_anim = header.query_one("#wx-anim")
        check("weather animation playing", wx_anim.condition == "clear-day" and wx_anim.anim.frame_count > 1
              and wx_anim.region.y > header.query_one("#weather").region.y)
        lines = wx_anim.render().plain.split("\n")
        check("animation fills its box", wx_anim.anim.source is None and len(lines) == wx_anim.size.height
              and all(len(line) == wx_anim.size.width for line in lines))
        check("animation background transparent", wx_anim.styles.background.a == 0)
        await pilot.click(app.query_one(TaskPanel).query_one("ListView")); await pilot.pause()
        await pilot.press("w"); await pilot.pause()
        check("w hides radar", radar_view.has_class("hidden") and state.load_state() == {"show_radar": False})
        await pilot.press("w"); await pilot.pause()
        check("w shows radar again", not radar_view.has_class("hidden"))
        check("greeting above tasks", header.region.bottom <= app.query_one(TaskPanel).region.y)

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
        day_num = cell.render().spans[0] if cell.render().spans else None
        check("event day number colored", day_num is not None and "magenta" in str(day_num.style))

        # adding a task updates that day's dots live
        await pilot.click(btn(app, "focus_input"))
        await pilot.press(*"Quiz"); await pilot.press("enter"); await pilot.pause()
        check("task dot appears", "●" in str(cell.render()))
        await pilot.click(app.query_one(TaskRow).query_one(CheckBox)); await pilot.pause()
        check("done task shows hollow dot", "○" in str(cell.render()) and "●" not in str(cell.render()))
        await pilot.press("escape")
        await pilot.double_click(app.query_one(EventRow)); await pilot.pause()
        check("double-click event opens editor", isinstance(app.screen, EventDialog))
        await pilot.click("#cancel"); await pilot.pause()

        # ---- repeating, colored event ----
        await pilot.pause(0.6)
        await pilot.click(btn(app, "new_event")); await pilot.pause()
        dlg = app.screen
        check("event form fits on screen", dlg.query_one("#save").region.bottom <= 40)
        check("'until' disabled when not repeating", dlg.query_one("#until", Input).disabled)
        dlg.query_one("#title", Input).value = "Mom's birthday"
        dlg.query_one("#repeat", Select).value = "yearly"
        dlg.query_one("#color", Select).value = "red"
        await pilot.pause()
        check("'until' enabled when repeating", not dlg.query_one("#until", Input).disabled)
        await pilot.click("#save"); await pilot.pause(); await pilot.pause()
        rec = (vault / "_calendar" / "recurring.md").read_text(encoding="utf-8")
        check("repeat saved once", f"- {tomorrow} | all-day | Mom's birthday |  | repeat:yearly color:red" in rec)
        check("cell uses event color", "red" in str(cell.render().spans[0].style))  # all-day sorts first
        next_year = app.query_one(CalendarPanel).store.on(tomorrow.replace(year=tomorrow.year + 1))
        check("repeat shows next year", [e.title for e in next_year] == ["Mom's birthday"])
        rows = list(app.query(EventRow))
        check("repeat marked in list", "↻ Every year" in str(rows[0].query_one(Label).render()))
        app.query_one("#events", ListView).index = 0
        await pilot.click(btn(app, "delete_event")); await pilot.pause()
        check("repeat delete asks one/all", isinstance(app.screen, RepeatDeleteDialog))
        await pilot.click("#one"); await pilot.pause(); await pilot.pause()
        check("only this day removed", f"skip:{tomorrow}" in (vault / "_calendar" / "recurring.md").read_text()
              and "Mom" not in str(cell.render()))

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


async def dev_main():
    stocks.fetch_quote = fake_quote
    weather.get_weather = lambda loc, unit: Weather(place="Testville", temp=50, code=63, high=60, low=40,
                                                     rain_chance=80, lat=35.0, lon=-78.0)
    radar.fetch_radar = fake_radar
    state.STATE_PATH = Path(tempfile.mkdtemp()) / "state.json"
    app = SelfOrgApp(Config(vault=Path(tempfile.mkdtemp())), dev_mode=True)
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.pause(0.5)
        header = app.query_one(GreetingHeader)
        anim = header.query_one("#wx-anim")
        label = lambda: str(header.query_one("#dev-label").render())  # noqa: E731
        check("dev title", "dev mode" in app.title)
        check("dev starts live", anim.condition == "rain" and "live: rain" in label())
        await pilot.click(btn(app, "dev_cycle(1)")); await pilot.pause()
        check("dev next", anim.condition == "heavy-rain" and "previewing heavy-rain (9/11" in label())
        await pilot.press("f7", "f7"); await pilot.pause()
        check("dev prev key", anim.condition == "drizzle")
        header._show_weather(weather.get_weather("", ""))  # a weather refresh...
        check("refresh keeps preview", anim.condition == "drizzle")  # ...doesn't override the preview
        await pilot.click(btn(app, "dev_live")); await pilot.pause()
        check("dev live", anim.condition == "rain" and "live: rain" in label())
    # without --dev there is no dev bar and the keys do nothing
    app = SelfOrgApp(Config(vault=Path(tempfile.mkdtemp())))
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.pause(0.5)
        check("no dev bar normally", not app.query("#dev-bar"))
        before = app.query_one("#wx-anim").condition
        await pilot.press("f8"); await pilot.pause()
        check("dev keys inactive normally", app.query_one("#wx-anim").condition == before)


def test_dev_mode_animation_preview():
    asyncio.run(dev_main())
