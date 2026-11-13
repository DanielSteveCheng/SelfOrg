"""End-to-end UI test: drives the app headlessly with clicks and keys."""
import asyncio
import json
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
from textual.widgets import DataTable, Label, ListView, Select

from selforg.screens.calendar_panel import CalendarPanel, DayCell, EventDialog, EventRow, RepeatDeleteDialog
from selforg.screens.calendar_timegrid import EventBlock, SlotFiller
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
        await pilot.click(cell); await pilot.pause(); await pilot.pause()
        cal = app.query_one(CalendarPanel)
        check("click day selects it", cal.mode == "month" and cell.has_class("selected")
              and app.query_one(TaskPanel).day == tomorrow)
        check("task list follows calendar", "0/0" in str(app.query_one("#day-title").render()))
        await pilot.pause(0.6)
        await pilot.double_click(cell); await pilot.pause(); await pilot.pause()
        check("double-click day opens day view", cal.mode == "day" and cal.day == tomorrow)
        await pilot.click(btn(app, "set_view('month')")); await pilot.pause()
        check("month button returns", cal.mode == "month" and cell.has_class("selected"))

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

        # ---- week / day time grid ----
        await pilot.click(btn(app, "set_view('week')")); await pilot.pause(); await pilot.pause()
        blocks = list(app.query(EventBlock))
        check("week view: 7 days + event block", cal.mode == "week" and len(app.query(".day-col")) == 7
              and [b.event_item.title for b in blocks] == ["CS201 lecture"] and blocks[0].rows == 2)
        check("view button highlighted", btn(app, "set_view('week')").has_class("active"))
        await pilot.click(blocks[0]); await pilot.pause()
        check("click block opens editor w/ delete", isinstance(app.screen, EventDialog)
              and len(app.screen.query("#delete")) == 1)
        await pilot.click("#cancel"); await pilot.pause(0.6)
        # week: click a column selects that day, double-click opens it
        other = next(d for d in (tomorrow - timedelta(days=1), tomorrow + timedelta(days=1))
                     if d in [f.day for f in app.query(SlotFiller)])
        visible = lambda f: f.day == other and f.start <= 30 < f.start + f.rows  # noqa: E731  (15:00, on screen)
        col_filler = next(f for f in app.query(SlotFiller) if visible(f))
        await pilot.click(col_filler, offset=(1, 30 - col_filler.start)); await pilot.pause(); await pilot.pause()
        check("week click selects day", cal.mode == "week" and cal.day == other)
        await pilot.pause(0.6)
        col_filler = next(f for f in app.query(SlotFiller) if visible(f))
        await pilot.double_click(col_filler, offset=(1, 30 - col_filler.start)); await pilot.pause(); await pilot.pause()
        check("week double-click opens day", cal.mode == "day" and cal.day == other)
        # day view: clicking an empty time slot starts an event at that time
        app.query_one("#tg-scroll").scroll_to(y=16, animate=False); await pilot.pause()  # 8:00 at top
        filler = next(f for f in app.query(SlotFiller) if f.start <= 18 < f.start + f.rows)
        await pilot.pause(0.6)
        await pilot.click(filler, offset=(1, 18 - filler.start)); await pilot.pause()  # the 9:00 row
        check("click empty slot starts event there", isinstance(app.screen, EventDialog)
              and app.screen.query_one("#start", Input).value == "09:00"
              and app.screen.query_one("#end", Input).value == "10:00")
        await pilot.click("#cancel"); await pilot.pause(0.6)
        await pilot.press("v"); await pilot.pause(); await pilot.pause()  # day -> week
        await pilot.press("v"); await pilot.pause(); await pilot.pause()  # week -> month
        check("v cycles views", cal.mode == "month")
        await pilot.click(cell); await pilot.pause(); await pilot.pause()  # back to 'tomorrow'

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
        trashed = [p for p in (vault / ".trash").glob("*") if p.name != "_index.json"] if (vault / ".trash").exists() else []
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


async def study_main():
    from selforg.core import claude as claude_mod
    from selforg.screens.study import GenerateDialog, ReviewPanel, StudyView

    stocks.fetch_quote = fake_quote
    weather.get_weather = lambda loc, unit: Weather(error="offline")
    radar.fetch_radar = fake_radar
    state.STATE_PATH = Path(tempfile.mkdtemp()) / "state.json"
    calls = []

    systems = []

    def fake_ask(prompt, *, stdin, system_prompt, model="sonnet", json_schema=None, timeout=0):
        calls.append(prompt)
        systems.append(system_prompt)
        if json_schema:
            return claude_mod.ClaudeResult("", {"title": "Hashing", "cards": [
                {"front": "What is a hash table?", "back": "Maps keys to buckets", "hint": "buckets"},
                {"front": "What is a collision?", "back": "Two keys hash to one bucket"}]})
        if "cheat sheet" in prompt:
            return claude_mod.ClaudeResult("---\ntitle: CS201\nformat: index-3x5\nsides: 2\n---\n# Hashing\n**Hash table** – maps keys")
        return claude_mod.ClaudeResult("# Hashing — Study Guide\n## Overview\nKeys and buckets.")

    claude_mod.ask = fake_ask
    vault = Path(tempfile.mkdtemp())
    (vault / "CS201").mkdir()
    (vault / "CS201" / "lec4.md").write_text("# Hashing\nA hash table maps keys to buckets.", encoding="utf-8")
    app = SelfOrgApp(Config(vault=vault))
    async with app.run_test(size=(150, 44)) as pilot:
        await pilot.pause(0.3)
        await pilot.press("2"); await pilot.pause()
        notes = app.query_one(NotesView)
        notes.tree.focus()
        for _ in range(6):  # find lec4.md in the tree (expand CS201 first)
            node = notes.tree.cursor_node
            if node and node.data and Path(node.data.path).name == "CS201" and not node.is_expanded:
                await pilot.press("enter"); await pilot.pause()
            if node and node.data and Path(node.data.path).name == "lec4.md":
                break
            await pilot.press("down"); await pilot.pause()
        check("selected note", notes.selected_path() == vault / "CS201" / "lec4.md")
        await pilot.click(btn(app, "make_cards")); await pilot.pause(0.3)
        check("cards opens form", isinstance(app.screen, GenerateDialog) and app.screen.query_one("#kind").value == "cards")
        app.screen.query_one("#instructions").value = "focus on collisions, max 10 cards"
        await pilot.click("#go"); await pilot.pause(0.3)
        await pilot.press("g"); await pilot.pause(0.3)  # study guide via key: also opens the form
        await pilot.pause(0.6)
        await pilot.click("#go"); await pilot.pause(0.3)
        study_view = app.query_one(StudyView)
        for _ in range(20):
            if not study_view.jobs:
                break
            await pilot.pause(0.2)
        check("jobs finished", not study_view.jobs and len(calls) == 2)
        out = vault / "CS201" / "study"
        check("notes for Claude reach the prompt", any("focus on collisions, max 10 cards" in sp for sp in systems))
        deck_json = json.loads((vault / "CS201" / "study" / "lec4 - flashcards.json").read_text(encoding="utf-8"))
        check("notes for Claude remembered", deck_json.get("instructions") == "focus on collisions, max 10 cards")
        check("deck + guide files", (out / "lec4 - flashcards.json").exists() and (out / "lec4 - flashcards.html").exists()
              and (out / "lec4 - study guide.md").exists())
        # cheat sheet asks for format first
        await pilot.press("s"); await pilot.pause()
        check("sheet dialog", isinstance(app.screen, GenerateDialog) and app.screen.query_one("#sheet-row").display)
        app.screen.query_one("#format").value = "index-3x5"
        await pilot.click("#go"); await pilot.pause(0.5)
        for _ in range(20):
            if not study_view.jobs:
                break
            await pilot.pause(0.2)
        check("cheat sheet made", (out / "lec4 - cheat sheet.html").exists())

        await pilot.press("3"); await pilot.pause()
        check("study list", [i.kind for i in study_view.items] == ["cards", "sheet", "guide"]
              and study_view.items[0].new == 2)
        study_view.query_one(DataTable).move_cursor(row=0)
        await pilot.click(btn(app, "review")); await pilot.pause()
        panel = app.query_one(ReviewPanel)
        check("review shows front", "hash table" in str(panel.query_one("#rv-front").render()).lower()
              and not panel.query_one("#rv-rate").display)
        await pilot.press("space"); await pilot.pause()
        check("flip shows answer + ratings", "buckets" in str(panel.query_one("#rv-back").render())
              and panel.query_one("#rv-rate").display and "1 day" in str(panel.query_one("#rate-good").label))
        await pilot.press("3"); await pilot.pause()  # Good
        await pilot.press("space"); await pilot.pause()
        await pilot.click("#rate-again"); await pilot.pause()  # Again -> comes back this session
        check("again card requeued", panel.current is not None and "collision" in panel.current["front"])
        await pilot.press("space", "4"); await pilot.pause()  # Easy
        deck = json.loads((out / "lec4 - flashcards.json").read_text(encoding="utf-8"))
        intervals = sorted(c["review"]["interval"] for c in deck["cards"])
        check("reviews saved", intervals == [1, 4] and "Done!" in str(panel.query_one("#rv-progress").render()))
        check("list shows caught up", study_view.items[0].due == 0 and study_view.items[0].new == 0)


def test_study_tab():
    from selforg.core import claude as claude_mod
    real_ask = claude_mod.ask
    try:
        asyncio.run(study_main())
    finally:
        claude_mod.ask = real_ask  # don't leak the fake into other tests
