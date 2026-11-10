from __future__ import annotations

import calendar as pycal
from datetime import date, timedelta

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, ListItem, ListView, Static

from selforg.core.events import CalendarStore, Event, EventError, make_event
from selforg.screens.dialogs import ConfirmDialog
from selforg.screens.messages import DayChanged
from selforg.screens.toolbar import Toolbar, ToolbarHost

WEEK_START = pycal.SUNDAY  # change to pycal.MONDAY for Monday-first weeks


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
        text.append(f"{self.event_item.time_label():<12}", style="cyan")
        text.append(self.event_item.title, style="bold")
        if self.event_item.location:
            text.append(f"  @ {self.event_item.location}", style="dim")
        yield Label(text)

    def on_click(self, event) -> None:
        if event.chain == 2:
            self.post_message(CalendarPanel.EditRequested(self))


class EventDialog(ModalScreen[Event | None]):
    """Add / edit form. Dismisses with the new Event, or None if cancelled."""

    DEFAULT_CSS = """
    EventDialog { align: center middle; }
    EventDialog > Vertical {
        width: 64; max-width: 95%; height: auto; padding: 1 2;
        border: thick $accent; background: $surface;
    }
    EventDialog .row { height: auto; }
    EventDialog .row Input { width: 1fr; }
    EventDialog Label { margin-top: 1; }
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
        with Vertical():
            yield Static(f"[b]{self.heading}[/b]")
            yield Label("Title")
            yield Input(e.title, id="title", placeholder="e.g. CS201 lecture")
            yield Label("Date (YYYY-MM-DD)")
            yield Input(e.day.isoformat(), id="day")
            yield Label("Start / end time (24h, leave start empty for all-day)")
            with Horizontal(classes="row"):
                yield Input(e.start.strftime("%H:%M") if e.start else "", id="start", placeholder="14:00")
                yield Input(e.end.strftime("%H:%M") if e.end else "", id="end", placeholder="15:30")
            yield Label("Location (optional)")
            yield Input(e.location, id="location")
            yield Static("", id="error")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("Save", id="save", variant="primary")

    def _value(self, id_: str) -> str:
        return self.query_one(f"#{id_}", Input).value

    def _save(self) -> None:
        try:
            event = make_event(self._value("day"), self._value("title"), self._value("start"),
                               self._value("end"), self._value("location"))
        except EventError as err:
            self.query_one("#error", Static).update(str(err))
            return
        self.dismiss(event)

    def on_input_submitted(self) -> None:
        self._save()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self._save() if event.button.id == "save" else self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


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
    CalendarPanel DayCell.today { text-style: bold; color: $warning; }
    CalendarPanel DayCell.selected { background: $accent 60%; }
    CalendarPanel #events-title { color: $text-muted; }
    CalendarPanel ListView { height: auto; min-height: 2; max-height: 6; }
    """

    def __init__(self, store: CalendarStore, day: date, **kwargs):
        super().__init__(**kwargs)
        self.store = store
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
        today = date.today()
        dates = month_grid(self.day)
        months = {(d.year, d.month) for d in dates}
        by_day: dict[date, list[Event]] = {}
        for y, m in months:
            for ev in self.store.month(y, m):
                by_day.setdefault(ev.day, []).append(ev)

        for cell, d in zip(self.query(DayCell), dates):
            cell.day = d
            events = by_day.get(d, [])
            text = Text(f"{d.day:>2}")
            if events:
                # Line 1 keeps a marker so small (1-row) cells still show there are events.
                text.append(f" •{len(events)}" if len(events) > 1 else " •", style="cyan")
                text.append(f"\n{events[0].title}", style="cyan")
            cell.update(text)
            cell.set_class(d.month != self.day.month, "other-month")
            cell.set_class(d == today, "today")
            cell.set_class(d == self.day, "selected")
            cell.tooltip = "\n".join(f"{e.time_label()}  {e.title}" for e in events) or None

        self.query_one("#cal-title", Static).update(f"Calendar · {self.day:%B %Y}")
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
                self.post_message(DayChanged(event.day))
                await self.refresh_view()

        self.app.push_screen(EventDialog("Edit event", old), done)

    def action_delete_event(self) -> None:
        event = self._selected_event()
        if event is None:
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
