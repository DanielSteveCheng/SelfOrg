from __future__ import annotations

import calendar as pycal
from datetime import date, timedelta

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from dataclasses import replace

from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, ListItem, ListView, Select, Static

from selforg.core.events import EVENT_COLORS, REPEATS, CalendarStore, Event, EventError, make_event
from selforg.core.tasks import TaskStore
from selforg.screens.dialogs import ConfirmDialog
from selforg.screens.messages import DayChanged
from selforg.screens.toolbar import Toolbar, ToolbarHost

WEEK_START = pycal.SUNDAY  # change to pycal.MONDAY for Monday-first weeks

# Day-cell markers (Rich styles). Events and tasks use different markers on purpose.
EVENT_STYLE = "bold magenta"  # used in the legend
# Event color name (stored in the vault) -> terminal color.
COLOR_STYLES = {
    "magenta": "magenta",
    "red": "red",
    "orange": "dark_orange",
    "yellow": "yellow",
    "green": "green",
    "cyan": "cyan",
    "blue": "dodger_blue1",
    "purple": "medium_purple",
}


def event_style(event: Event) -> str:
    return "bold " + COLOR_STYLES.get(event.color, "magenta")
OPEN_DOT, OPEN_STYLE = "●", "yellow"
DONE_DOT, DONE_STYLE = "○", "green"
MAX_DOTS = 5


def task_dots(open_: int, done: int) -> Text:
    """One dot per task (open first, then done), capped at MAX_DOTS then '+N'."""
    shown_open = min(open_, MAX_DOTS)
    shown_done = min(done, MAX_DOTS - shown_open)
    dots = Text(OPEN_DOT * shown_open, style=OPEN_STYLE)
    dots.append(DONE_DOT * shown_done, style=DONE_STYLE)
    if extra := open_ + done - shown_open - shown_done:
        dots.append(f"+{extra}", style="dim")
    return dots


def month_grid(day: date) -> list[date]:
    """42 dates (6 weeks) covering the month of `day`."""
    weeks = pycal.Calendar(WEEK_START).monthdatescalendar(day.year, day.month)
    dates = [d for week in weeks for d in week]
    while len(dates) < 42:
        dates.append(dates[-1] + timedelta(days=1))
    return dates


def shift_month(day: date, delta: int) -> date:
    m = day.month - 1 + delta
    year, month = day.year + m // 12, m % 12 + 1
    return date(year, month, min(day.day, pycal.monthrange(year, month)[1]))


class DayCell(Static):
    """One clickable day in the month grid."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.day: date | None = None

    def on_click(self) -> None:
        if self.day:
            self.post_message(DayChanged(self.day))


class EventRow(ListItem):
    def __init__(self, event: Event):
        super().__init__()
        self.event_item = event

    def compose(self) -> ComposeResult:
        text = Text()
        text.append("■ ", style=event_style(self.event_item))
        text.append(f"{self.event_item.time_label():<12}", style="cyan")
        text.append(self.event_item.title, style="bold")
        if self.event_item.location:
            text.append(f"  @ {self.event_item.location}", style="dim")
        if self.event_item.repeat:
            text.append(f"  ↻ {self.event_item.repeat_label()}", style="dim italic")
        yield Label(text)

    def on_click(self, event) -> None:
        if event.chain == 2:
            self.post_message(CalendarPanel.EditRequested(self))


class EventDialog(ModalScreen[Event | None]):
    """Add / edit form. Dismisses with the new Event, or None if cancelled."""

    DEFAULT_CSS = """
    EventDialog { align: center middle; }
    EventDialog > VerticalScroll {
        width: 68; max-width: 95%; height: auto; max-height: 95%; padding: 1 2;
        border: thick $accent; background: $surface;
    }
    EventDialog .row { height: auto; }
    EventDialog .row > * { width: 1fr; }
    EventDialog Label { margin-top: 1; color: $text-muted; }
    EventDialog #series-note { color: $warning; margin-top: 1; }
    EventDialog #error { color: $error; height: auto; margin-top: 1; }
    EventDialog .buttons { height: auto; margin-top: 1; align-horizontal: right; }
    EventDialog .buttons Button { margin-left: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, title: str, event: Event):
        super().__init__()
        self.heading = title
        self.event_item = event

    def compose(self) -> ComposeResult:
        e = self.event_item
        with VerticalScroll():
            yield Static(f"[b]{self.heading}[/b]")
            if e.repeat:
                yield Static("This event repeats. Changes apply to every repeat.", id="series-note")
            yield Label("Title")
            yield Input(e.title, id="title", placeholder="e.g. CS201 lecture")
            yield Label("Date (YYYY-MM-DD); for repeats, the first day")
            yield Input(e.day.isoformat(), id="day")
            yield Label("Start / end time (24h, leave start empty for all-day)")
            with Horizontal(classes="row"):
                yield Input(e.start.strftime("%H:%M") if e.start else "", id="start", placeholder="14:00")
                yield Input(e.end.strftime("%H:%M") if e.end else "", id="end", placeholder="15:30")
            yield Label("Repeat / until (optional end date)")
            with Horizontal(classes="row"):
                yield Select([(label, value) for value, label in REPEATS.items()],
                             value=e.repeat, allow_blank=False, id="repeat")
                yield Input(e.until.isoformat() if e.until else "", id="until",
                            placeholder="forever", disabled=not e.repeat)
            yield Label("Location (optional) / color")
            with Horizontal(classes="row"):
                yield Input(e.location, id="location")
                yield Select(
                    [(Text(f"■ {label}", style=COLOR_STYLES[name]), name) for name, label in EVENT_COLORS.items()],
                    value=e.color, allow_blank=False, id="color",
                )
            yield Static("", id="error")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("Save", id="save", variant="primary")

    def _value(self, id_: str) -> str:
        return self.query_one(f"#{id_}", Input).value

    def _save(self) -> None:
        repeat = self.query_one("#repeat", Select).value
        try:
            event = make_event(self._value("day"), self._value("title"), self._value("start"),
                               self._value("end"), self._value("location"),
                               repeat, self._value("until") if repeat else "",
                               self.query_one("#color", Select).value)
        except EventError as err:
            self.query_one("#error", Static).update(str(err))
            return
        if event.repeat and self.event_item.repeat:
            event = replace(event, skips=self.event_item.skips)  # keep deleted single days
        self.dismiss(event)

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id != "repeat":
            return
        until = self.query_one("#until", Input)
        until.disabled = not event.value
        if not event.value:
            until.value = ""

    def on_input_submitted(self) -> None:
        self._save()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self._save() if event.button.id == "save" else self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class RepeatDeleteDialog(ModalScreen[str | None]):
    """Delete one day of a repeating event, or the whole series."""

    DEFAULT_CSS = """
    RepeatDeleteDialog { align: center middle; }
    RepeatDeleteDialog > Vertical {
        width: 70; max-width: 95%; height: auto; padding: 1 2;
        border: thick $accent; background: $surface;
    }
    RepeatDeleteDialog .buttons { height: auto; margin-top: 1; align-horizontal: right; }
    RepeatDeleteDialog .buttons Button { margin-left: 1; }
    """
    BINDINGS = [
        Binding("o", "choose('one')", "Only this day"),
        Binding("a", "choose('all')", "All repeats"),
        Binding("escape", "choose(None)", "Cancel"),
    ]

    def __init__(self, event: Event):
        super().__init__()
        self.event_item = event

    def compose(self) -> ComposeResult:
        e = self.event_item
        with Vertical():
            yield Static(f"Delete '{e.title}'? It repeats ({e.repeat_label().lower()}).")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button(f"Only {e.day:%b %d} (o)", id="one", variant="warning")
                yield Button("All repeats (a)", id="all", variant="error")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.dismiss(None if event.button.id == "cancel" else event.button.id)

    def action_choose(self, choice: str | None) -> None:
        self.dismiss(choice)


class CalendarPanel(ToolbarHost, Vertical):
    """Top-right of the Today tab: month grid plus the selected day's events."""

    class EditRequested(Message):
        def __init__(self, row: EventRow):
            super().__init__()
            self.row = row

    BINDINGS = [
        Binding("n", "new_event", "New event"),
        Binding("e,enter", "edit_event", "Edit event"),
        Binding("d,delete", "delete_event", "Delete event"),
    ]

    DEFAULT_CSS = """
    CalendarPanel #cal-title { text-style: bold; padding: 1 0 0 0; }
    CalendarPanel #weekdays { grid-size: 7; height: 1; color: $text-muted; }
    CalendarPanel #weekdays Static { text-align: center; }
    CalendarPanel #month { grid-size: 7 6; grid-rows: 1fr; height: 1fr; min-height: 6; max-height: 18; }
    CalendarPanel DayCell {
        height: 1fr; padding: 0 1; text-wrap: nowrap; text-overflow: ellipsis;
    }
    CalendarPanel DayCell:hover { background: $accent 30%; }
    CalendarPanel DayCell.other-month { color: $text-disabled; }
    CalendarPanel DayCell.today { text-style: bold; background: $warning 20%; }
    CalendarPanel DayCell.selected { background: $accent 60%; }
    CalendarPanel #events-title { color: $text-muted; }
    CalendarPanel ListView { height: auto; min-height: 2; max-height: 6; }
    """

    def __init__(self, store: CalendarStore, task_store: TaskStore, day: date, **kwargs):
        super().__init__(**kwargs)
        self.store = store
        self.task_store = task_store
        self.day = day
        self.day_events: list[Event] = []

    def compose(self) -> ComposeResult:
        yield Static(id="cal-title")
        yield Toolbar(
            ("+ Event", "new_event", "Add an event on the selected day (c anywhere, n here)"),
            ("Edit", "edit_event", "Edit the selected event (e), or double-click it"),
            ("Delete", "delete_event", "Delete the selected event (d)"),
            None,
            ("<", "shift_month(-1)", "Previous month ({)"),
            ("Today", "go_today", "Jump to today (t)"),
            (">", "shift_month(1)", "Next month (})"),
        )
        with Grid(id="weekdays"):
            for i in range(7):
                yield Static(pycal.day_abbr[(WEEK_START + i) % 7])
        with Grid(id="month"):
            for _ in range(42):
                yield DayCell()
        yield Static(id="events-title")
        yield ListView(id="events")

    async def on_mount(self) -> None:
        await self.refresh_view()

    async def set_day(self, day: date) -> None:
        self.day = day
        await self.refresh_view()

    # ---- rendering --------------------------------------------------------

    async def refresh_view(self) -> None:
        """Redraw the grid and the selected day's event list."""
        by_day = self.refresh_cells()
        today = date.today()
        self.day_events = by_day.get(self.day, [])
        label = "today" if self.day == today else f"{self.day:%a %b %d}"
        self.query_one("#events-title", Static).update(
            f"Events {label}: {len(self.day_events) or 'none, click + Event to add one'}"
        )
        lv = self.query_one(ListView)
        keep = lv.index or 0
        await lv.clear()
        await lv.extend(EventRow(e) for e in self.day_events)
        if self.day_events:
            lv.index = min(keep, len(self.day_events) - 1)

    def refresh_cells(self) -> dict[date, list[Event]]:
        """Redraw only the month grid (cheap; no awaits, safe to call any time).

        Each cell: line 1 = day number (in the event color if the day has events)
        followed by one dot per task; line 2 = preview of the first event's title.
        """
        cells = list(self.query(DayCell))
        if not cells:  # not composed yet
            return {}
        today = date.today()
        dates = month_grid(self.day)
        by_day: dict[date, list[Event]] = {}
        for y, m in {(d.year, d.month) for d in dates}:
            for ev in self.store.month(y, m):
                by_day.setdefault(ev.day, []).append(ev)

        for cell, d in zip(cells, dates):
            cell.day = d
            events = by_day.get(d, [])
            open_, done = self.task_store.summary(d)
            # The day number and title take the first event's color.
            style = event_style(events[0]) if events else ""
            text = Text(f"{d.day:>2}", style=style)
            if open_ or done:
                text.append(" ")
                text.append_text(task_dots(open_, done))
            if events:
                text.append(f"\n{events[0].title}", style=style)
                if len(events) > 1:
                    text.append(f" +{len(events) - 1}", style="dim")
            cell.update(text)
            cell.set_class(d.month != self.day.month, "other-month")
            cell.set_class(d == today, "today")
            cell.set_class(d == self.day, "selected")
            tip = []
            if open_ or done:
                tip.append(f"{open_ + done} task{'s' if open_ + done != 1 else ''} ({done} done)")
            tip += [f"{e.time_label()}  {e.title}" for e in events]
            cell.tooltip = "\n".join(tip) or None

        legend = Text.assemble(
            (f"Calendar · {self.day:%B %Y}   ", "bold"),
            (OPEN_DOT, OPEN_STYLE), (" task  ", "dim"),
            (DONE_DOT, DONE_STYLE), (" done  ", "dim"),
            ("12", EVENT_STYLE), (" has events", "dim"),
        )
        self.query_one("#cal-title", Static).update(legend)
        return by_day

    def _selected_event(self) -> Event | None:
        idx = self.query_one(ListView).index
        if idx is not None and 0 <= idx < len(self.day_events):
            return self.day_events[idx]
        return None

    # ---- mouse ------------------------------------------------------------

    def on_calendar_panel_edit_requested(self, message: "CalendarPanel.EditRequested") -> None:
        lv = self.query_one(ListView)
        children = list(lv.children)
        if message.row in children:
            lv.index = children.index(message.row)
            self.action_edit_event()

    # ---- actions ----------------------------------------------------------

    def action_new_event(self) -> None:
        async def done(event: Event | None) -> None:
            if event:
                self.store.add(event)
                self.post_message(DayChanged(event.day))
                await self.refresh_view()

        self.app.push_screen(EventDialog("New event", Event(self.day, "")), done)

    def action_edit_event(self) -> None:
        old = self._selected_event()
        if old is None:
            return

        async def done(event: Event | None) -> None:
            if event:
                self.store.replace(old, event)
                if not event.repeat:  # a series' first day may be far away; stay put
                    self.post_message(DayChanged(event.day))
                await self.refresh_view()

        # For a repeat, edit the series itself (shows its first day, rule and end date).
        self.app.push_screen(EventDialog("Edit event", old.series()), done)

    def action_delete_event(self) -> None:
        event = self._selected_event()
        if event is None:
            return

        if event.repeat:
            async def done_repeat(choice: str | None) -> None:
                if choice == "one":
                    self.store.remove_occurrence(event)
                elif choice == "all":
                    self.store.remove(event)
                await self.refresh_view()

            self.app.push_screen(RepeatDeleteDialog(event), done_repeat)
            return

        async def done(yes: bool | None) -> None:
            if yes:
                self.store.remove(event)
                await self.refresh_view()

        self.app.push_screen(ConfirmDialog(f"Delete '{event.title}' on {event.day:%b %d}?"), done)

    def action_shift_month(self, delta: int) -> None:
        self.post_message(DayChanged(shift_month(self.day, delta)))

    def action_go_today(self) -> None:
        self.post_message(DayChanged(date.today()))
