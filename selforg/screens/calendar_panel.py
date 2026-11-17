from __future__ import annotations

import asyncio
import calendar as pycal
from datetime import date, datetime, time, timedelta

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from dataclasses import replace

from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, ContentSwitcher, Input, Label, ListItem, ListView, Select, Static

from selforg.core.events import EVENT_COLORS, REPEATS, CalendarStore, Event, EventError, make_event
from selforg.core import calendar_sync, canvas, state
from textual import work
from selforg.core.tasks import TaskStore
from selforg.screens.calendar_timegrid import (
    AllDayChip, DayHeader, DayHeaderClicked, EventBlock, EventClicked, SlotClicked, SlotFiller,
    day_column, first_visible_slot, gutter, slot_time, week_days,
)
from selforg.screens.dialogs import ConfirmDialog
from selforg.screens.messages import DayChanged
from selforg.screens.toolbar import Toolbar, ToolbarHost

WEEK_START = pycal.SUNDAY  # change to pycal.MONDAY for Monday-first weeks
VIEWS = ("day", "week", "month")
TASK_FEED = "__task__"  # marks pseudo-events made from task due dates
CANVAS_FEED = "__canvas__"  # marks pseudo-events made from Canvas assignments
SYNC_EVERY = timedelta(minutes=30)  # background refresh of subscribed calendars
SYNC_STALE = timedelta(minutes=15)  # on startup, re-download if older than this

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

    def on_click(self, event) -> None:
        """Click selects the day; double-click opens its hour view."""
        if self.day:
            if event.chain == 1:
                self.post_message(DayChanged(self.day))
            elif event.chain == 2:
                self.post_message(CalendarPanel.OpenDay(self.day))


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


class EventDialog(ModalScreen):
    """Add / edit form. Dismisses with the new Event, "delete", or None if cancelled."""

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

    def __init__(self, title: str, event: Event, can_delete: bool = False):
        super().__init__()
        self.heading = title
        self.event_item = event
        self.can_delete = can_delete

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
                if self.can_delete:
                    yield Button("Delete", id="delete", variant="error")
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
        if event.button.id == "save":
            self._save()
        else:
            self.dismiss("delete" if event.button.id == "delete" else None)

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
    """Top-right of the Today tab: month grid, or a day/week time grid."""

    class EditRequested(Message):
        def __init__(self, row: EventRow):
            super().__init__()
            self.row = row

    class OpenDay(Message):
        """A month cell was clicked: show that day's hour view."""

        def __init__(self, day: date):
            super().__init__()
            self.day = day

    BINDINGS = [
        Binding("n", "new_event", "New event"),
        Binding("e,enter", "edit_event", "Edit event"),
        Binding("d,delete", "delete_event", "Delete event"),
    ]

    DEFAULT_CSS = """
    CalendarPanel #cal-title { text-style: bold; padding: 1 0 0 0; text-wrap: nowrap; text-overflow: ellipsis; }
    CalendarPanel Toolbar Button.active { background: $accent; color: $text; text-style: bold; }
    CalendarPanel #views { height: 1fr; }
    CalendarPanel #month-view, CalendarPanel #time-view { height: 1fr; }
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

    CalendarPanel #tg-header, CalendarPanel #tg-allday { height: auto; }
    CalendarPanel #tg-header .spacer, CalendarPanel #tg-allday .spacer { width: 6; color: $text-muted; }
    CalendarPanel .day-header { width: 1fr; text-align: center; color: $text-muted; text-wrap: nowrap; text-overflow: ellipsis; }
    CalendarPanel .day-header:hover { background: $accent 30%; }
    CalendarPanel .day-header.today { color: $warning; text-style: bold; }
    CalendarPanel .day-header.selected { background: $accent 40%; color: $text; }
    CalendarPanel #tg-scroll { height: 1fr; scrollbar-size-vertical: 1; }
    CalendarPanel #tg-body { height: auto; }
    CalendarPanel .gutter { color: $text-muted; }
    CalendarPanel .day-col { width: 1fr; border-left: vkey $panel-lighten-2; }
    CalendarPanel .cluster { width: 100%; }
    CalendarPanel .lane { width: 1fr; height: 100%; }
    CalendarPanel SlotFiller:hover { background: $accent 15%; }
    CalendarPanel EventBlock { padding: 0 1; border-left: outer $background; text-wrap: nowrap; text-overflow: ellipsis; }
    CalendarPanel EventBlock:hover, CalendarPanel AllDayChip:hover { tint: white 15%; }
    CalendarPanel #tg-allday { border-top: solid $panel-lighten-2; max-height: 4; }
    CalendarPanel .allday-col { width: 1fr; height: auto; }
    CalendarPanel AllDayChip { height: 1; padding: 0 1; margin: 0 1 0 0; text-wrap: nowrap; text-overflow: ellipsis; }
    """

    def __init__(self, store: CalendarStore, task_store: TaskStore, day: date, **kwargs):
        super().__init__(**kwargs)
        self.store = store
        self.task_store = task_store
        self.day = day
        self.day_events: list[Event] = []
        self.last_clicked: Event | None = None  # event selected by clicking a block
        mode = state.load_state().get("calendar_view", "month")
        self.mode = mode if mode in VIEWS else "month"
        self._refresh_lock = asyncio.Lock()  # day change + view change can arrive together
        self.syncing: set[str] = set()  # subscribed calendars being downloaded right now
        self.sync_errors: dict[str, str] = {}  # feed id -> last error

    def compose(self) -> ComposeResult:
        yield Static(id="cal-title")
        yield Toolbar(
            ("+ Event", "new_event", "Add an event on the selected day (c anywhere, n here)", "+"),
            ("Edit", "edit_event", "Edit the selected event (e), or click its block / double-click it", "Ed"),
            ("Delete", "delete_event", "Delete the selected event (d)", "Del"),
            None,
            ("<", "shift(-1)", "Previous day / week / month", "<"),
            ("Today", "go_today", "Jump to today (t)", "T"),
            (">", "shift(1)", "Next day / week / month", ">"),
            ("Day", "set_view('day')", "Hour-by-hour view of one day (v cycles views)", "D"),
            ("Week", "set_view('week')", "Hour-by-hour view of the week (v cycles views)", "W"),
            ("Month", "set_view('month')", "Month grid (v cycles views)", "M"),
            ("Calendars", "calendars", "Google & Outlook calendars: add, sync, remove", "⟳"),
            id="cal-toolbar",
        )
        with ContentSwitcher(initial="month-view" if self.mode == "month" else "time-view", id="views"):
            with Vertical(id="month-view"):
                with Grid(id="weekdays"):
                    for i in range(7):
                        yield Static(pycal.day_abbr[(WEEK_START + i) % 7])
                with Grid(id="month"):
                    for _ in range(42):
                        yield DayCell()
                yield Static(id="events-title")
                yield ListView(id="events")
            with Vertical(id="time-view"):
                yield Horizontal(id="tg-header")
                with VerticalScroll(id="tg-scroll"):
                    yield Horizontal(id="tg-body")
                yield Horizontal(id="tg-allday")

    async def on_mount(self) -> None:
        self._mark_view_buttons()
        await self.refresh_view()
        self.start_sync()  # refresh subscribed calendars if they're stale
        self.set_interval(SYNC_EVERY.total_seconds(), lambda: self.start_sync(force=True))

    # ---- subscribed Google / Outlook calendars -----------------------------

    def start_sync(self, force: bool = False, on_done=None) -> None:
        """Download subscribed calendars in the background (stale ones only unless force)."""
        root = self.store.dir.parent
        now = datetime.now()
        feeds = []
        for feed in calendar_sync.load_feeds(root):
            if not feed.enabled or feed.id in self.syncing:
                continue
            when, _ = calendar_sync.last_synced(root, feed.id)
            if force or when is None or now - when > SYNC_STALE:
                feeds.append(feed)
        if not feeds:
            if on_done:
                on_done()
            return
        self.syncing |= {f.id for f in feeds}
        self._sync(root, feeds, on_done)

    @work(thread=True, group="calendar-sync")
    def _sync(self, root, feeds, on_done) -> None:
        results = {}
        for feed in feeds:
            try:
                calendar_sync.sync_feed(root, feed, fetch=calendar_sync.fetch_ics)
                results[feed.id] = None
            except calendar_sync.SyncError as err:
                results[feed.id] = str(err)
            except Exception as err:  # never let a bad feed crash the app
                results[feed.id] = f"{err.__class__.__name__}: {err}"
        self.app.call_from_thread(self._synced, results, on_done)

    async def _synced(self, results: dict, on_done) -> None:
        for feed_id, error in results.items():
            self.syncing.discard(feed_id)
            if error:
                self.sync_errors[feed_id] = error
            else:
                self.sync_errors.pop(feed_id, None)
        failed = [e for e in results.values() if e]
        if failed:
            self.app.notify(f"Calendar sync: {failed[0]}", severity="warning", timeout=8)
        await self.refresh_view()
        if on_done:
            try:
                on_done()
            except Exception:
                pass  # the window that asked may have closed

    def feed_name(self, feed_id: str) -> str:
        for feed in calendar_sync.load_feeds(self.store.dir.parent):
            if feed.id == feed_id:
                return feed.name
        return "a subscribed calendar"

    def action_calendars(self) -> None:
        from selforg.screens.calendar_feeds import FeedsDialog

        async def done(changed: bool | None) -> None:
            if changed:
                await self.refresh_view()

        self.app.push_screen(FeedsDialog(self), done)

    async def set_day(self, day: date) -> None:
        self.day = day
        await self.refresh_view()

    # ---- views ------------------------------------------------------------

    async def action_set_view(self, mode: str) -> None:
        if mode not in VIEWS:
            return
        self.mode = mode
        state.save_state("calendar_view", mode)
        self.query_one("#views", ContentSwitcher).current = "month-view" if mode == "month" else "time-view"
        self._mark_view_buttons()
        await self.refresh_view()
        self.call_after_refresh(self._keep_focus)

    def _keep_focus(self) -> None:
        """Hiding a view can drop keyboard focus onto the tab bar, which would turn off
        the Today tab's keys. If focus left the Today tab, put it back in the calendar."""
        today = next((a for a in self.ancestors if type(a).__name__ == "TodayView"), None)
        focused = self.app.focused
        if today is not None and focused is not None and today in focused.ancestors_with_self:
            return
        (self.query_one("#events") if self.mode == "month" else self.query_one("#tg-scroll")).focus()

    async def action_cycle_view(self) -> None:
        await self.action_set_view(VIEWS[(VIEWS.index(self.mode) + 1) % len(VIEWS)])

    def _mark_view_buttons(self) -> None:
        for button in self.query_one("#cal-toolbar").query(Button):
            button.set_class(button.name == f"set_view('{self.mode}')", "active")

    def visible_days(self) -> list[date]:
        if self.mode == "day":
            return [self.day]
        if self.mode == "week":
            return week_days(self.day, WEEK_START)
        return month_grid(self.day)

    # ---- rendering --------------------------------------------------------

    async def refresh_view(self) -> None:
        """Redraw whichever view is showing."""
        async with self._refresh_lock:
            await self._refresh_view()

    async def _refresh_view(self) -> None:
        if self.mode == "month":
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
        else:
            await self.refresh_time_view()

    def _events_by_day(self, days: list[date]) -> dict[date, list[Event]]:
        by_day: dict[date, list[Event]] = {}
        for y, m in {(d.year, d.month) for d in days}:
            for ev in self.store.month(y, m):
                by_day.setdefault(ev.day, []).append(ev)
        # Tasks with a due date show on that day as red all-day items (read-only here).
        wanted = set(days)
        for due, tasks in self.task_store.open_due().items():
            if due in wanted:
                for task in tasks:
                    if not task.source:  # Canvas tasks are shown by their Canvas entry below
                        by_day.setdefault(due, []).insert(0, Event(due, f"⚑ Due: {task.text}", color="red", feed=TASK_FEED))
        # Canvas assignments (read-only), from the last sync.
        self.canvas_keys = getattr(self, "canvas_keys", {})
        for item in canvas.load_snapshot(self.store.dir.parent).items:
            if (day := item.due_day) in wanted:
                dt = item.due_dt
                clock = f" · {dt:%I:%M %p}".replace(" 0", " ") if (dt.hour, dt.minute) != (0, 0) else ""
                mark = "✓" if item.done else "◆"
                title = f"{mark} {item.task_text()}{clock}"
                color = "green" if item.done else ("red" if item.status == "missing" else "orange")
                self.canvas_keys[(day, title)] = item.key
                by_day.setdefault(day, []).insert(0, Event(day, title, color=color, feed=CANVAS_FEED))
        return by_day

    async def refresh_time_view(self) -> None:
        days = self.visible_days()
        by_day = self._events_by_day(days)
        self.day_events = by_day.get(self.day, [])
        now = datetime.now()
        today = now.date()

        if self.mode == "day":
            title = f"{self.day:%A, %B} {self.day.day}, {self.day.year}"
        else:
            first, last = days[0], days[-1]
            title = f"Week of {first:%b} {first.day} – {last:%b} {last.day}, {last.year}"
        self.query_one("#cal-title", Static).update(Text(f"Calendar · {title}", style="bold"))

        header = self.query_one("#tg-header", Horizontal)
        await header.remove_children()
        if self.mode == "week":
            heads = [Static("", classes="spacer")]
            for d in days:
                h = DayHeader(d, f"{d:%a} {d.day}", d == today)
                h.set_class(d == self.day, "selected")
                heads.append(h)
            await header.mount_all(heads)
        header.display = self.mode == "week"

        body = self.query_one("#tg-body", Horizontal)
        await body.remove_children()
        await body.mount_all([gutter()] + [day_column(d, by_day.get(d, []), now) for d in days])

        allday = self.query_one("#tg-allday", Horizontal)
        await allday.remove_children()
        all_day = {d: [e for e in by_day.get(d, []) if e.start is None] for d in days}
        if any(all_day.values()):
            cols: list = [Static("all\nday", classes="spacer")]
            for d in days:
                label = (lambda e: f"All day · {e.title}") if self.mode == "day" else (lambda e: e.title)
                cols.append(Vertical(*[AllDayChip(e, label(e)) for e in all_day[d]], classes="allday-col"))
            await allday.mount_all(cols)
        allday.display = any(all_day.values())

        target = first_visible_slot([e for d in days for e in by_day.get(d, [])], now, days)
        scroll = self.query_one("#tg-scroll", VerticalScroll)
        self.call_after_refresh(scroll.scroll_to, y=target, animate=False)

    def refresh_cells(self) -> dict[date, list[Event]]:
        """Redraw only the month grid (cheap; no awaits, safe to call any time).

        Each cell: line 1 = day number (in the event color if the day has events)
        followed by one dot per task; line 2 = preview of the first event's title.
        """
        cells = list(self.query(DayCell))
        if not cells or self.mode != "month":  # not composed yet, or another view is showing
            return {}
        today = date.today()
        dates = month_grid(self.day)
        by_day = self._events_by_day(dates)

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
            tip.append("Double-click to open this day")
            cell.tooltip = "\n".join(tip)

        legend = Text.assemble(
            (f"Calendar · {self.day:%B %Y}   ", "bold"),
            (OPEN_DOT, OPEN_STYLE), (" task  ", "dim"),
            (DONE_DOT, DONE_STYLE), (" done  ", "dim"),
            ("12", EVENT_STYLE), (" has events", "dim"),
        )
        self.query_one("#cal-title", Static).update(legend)
        return by_day

    def _selected_event(self) -> Event | None:
        if self.mode != "month":
            return self.last_clicked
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

    async def on_calendar_panel_open_day(self, message: "CalendarPanel.OpenDay") -> None:
        await self.action_set_view("day")

    def on_day_header_clicked(self, message: DayHeaderClicked) -> None:
        if message.chain == 1:
            self.post_message(DayChanged(message.day))
        elif message.chain == 2:
            self.post_message(CalendarPanel.OpenDay(message.day))

    def on_event_clicked(self, message: EventClicked) -> None:
        self.last_clicked = message.event
        self._edit(message.event)

    def on_slot_clicked(self, message: SlotClicked) -> None:
        if self.mode == "week":  # week: click selects the day, double-click opens it
            if message.chain == 1:
                self.post_message(DayChanged(message.day))
            elif message.chain == 2:
                self.post_message(CalendarPanel.OpenDay(message.day))
            return
        if message.chain != 1:
            return
        # Day view: start a new event at the clicked time.
        start = slot_time(message.slot)
        end_minutes = min(23 * 60 + 59, start.hour * 60 + start.minute + 60)
        draft = Event(message.day, "", start, time(end_minutes // 60, end_minutes % 60))
        if message.day != self.day:
            self.post_message(DayChanged(message.day))
        self._new(draft)

    # ---- actions ----------------------------------------------------------

    def _new(self, draft: Event) -> None:
        async def done(event) -> None:
            if isinstance(event, Event):
                self.store.add(event)
                self.post_message(DayChanged(event.day))
                await self.refresh_view()

        self.app.push_screen(EventDialog("New event", draft), done)

    def action_new_event(self) -> None:
        self._new(Event(self.day, ""))

    def _edit(self, old: Event) -> None:
        if old.feed == TASK_FEED:  # a task's due date: go to the task instead
            self.post_message(DayChanged(old.day))
            self.app.notify(f"{old.title.removeprefix('⚑ ')}. It's a task: edit it in the task list "
                            "(press e on it, or change its due:)", timeout=5)
            return
        if old.feed == CANVAS_FEED:
            from selforg.screens.calendar_feeds import EventInfoDialog
            key = getattr(self, "canvas_keys", {}).get((old.day, old.title), "")
            info = old
            note = ("From Canvas. It's read-only here: it updates on the next Canvas sync, and the task is "
                    "ticked when you submit it.")
            self.app.push_screen(EventInfoDialog(info, "Canvas", note=note,
                                                 url=canvas.find_url(self.store.dir.parent, key)))
            return
        if old.feed:  # from Google / Outlook: show details instead of editing
            from selforg.screens.calendar_feeds import EventInfoDialog
            self.app.push_screen(EventInfoDialog(old, self.feed_name(old.feed)))
            return
        async def done(result) -> None:
            if result == "delete":
                self._delete(old)
            elif isinstance(result, Event):
                self.store.replace(old, result)
                if not result.repeat:  # a series' first day may be far away; stay put
                    self.post_message(DayChanged(result.day))
                await self.refresh_view()

        # For a repeat, edit the series itself (shows its first day, rule and end date).
        self.app.push_screen(EventDialog("Edit event", old.series(), can_delete=True), done)

    def action_edit_event(self) -> None:
        if (old := self._selected_event()) is not None:
            self._edit(old)

    def _delete(self, event: Event) -> None:
        if event.feed == TASK_FEED:
            self.app.notify("That's a task's due date. Mark the task done or change its due date in the task list.")
            return
        if event.feed == CANVAS_FEED:
            self.app.notify("That's a Canvas assignment. It's read-only here.", severity="warning")
            return
        if event.feed:
            self.app.notify(f"That event is from {self.feed_name(event.feed)}. Delete it in Google / Outlook.",
                            severity="warning")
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

    def action_delete_event(self) -> None:
        if (event := self._selected_event()) is not None:
            self._delete(event)

    def action_shift(self, delta: int) -> None:
        if self.mode == "day":
            target = self.day + timedelta(days=delta)
        elif self.mode == "week":
            target = self.day + timedelta(days=7 * delta)
        else:
            target = shift_month(self.day, delta)
        self.post_message(DayChanged(target))

    def action_shift_month(self, delta: int) -> None:
        self.post_message(DayChanged(shift_month(self.day, delta)))

    def action_go_today(self) -> None:
        self.post_message(DayChanged(date.today()))
