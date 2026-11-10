"""Day / week time-grid views for the calendar (Google Calendar-style blocks).

The grid has one row per SLOT_MINUTES. Each day is a column split into "lanes" so
overlapping events sit side by side. Empty space is filled with SlotFiller widgets
(which draw the hour lines and the red "now" line), so every row is clickable.
"""

from __future__ import annotations

import math
from datetime import date, datetime, time

from rich.text import Text
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Static

from selforg.core.events import Event

SLOT_MINUTES = 30
SLOTS = 24 * 60 // SLOT_MINUTES  # rows in the grid
DEFAULT_MINUTES = 60  # length of an event with no end time
GUTTER = 6  # width of the hour labels column

# Block background colors (hex works for both Textual and Rich).
BLOCK_COLORS = {
    "magenta": "#c678dd", "red": "#e06c75", "orange": "#d19a66", "yellow": "#e5c07b",
    "green": "#98c379", "cyan": "#56b6c2", "blue": "#61afef", "purple": "#a98bd8",
}


def slot_of(t: time) -> int:
    return (t.hour * 60 + t.minute) // SLOT_MINUTES


def slot_time(slot: int) -> time:
    minutes = max(0, min(SLOTS - 1, slot)) * SLOT_MINUTES
    return time(minutes // 60, minutes % 60)


def event_slots(e: Event) -> tuple[int, int]:
    """(first slot, slot after the last) for a timed event; at least one row tall."""
    start = slot_of(e.start)
    if e.end:
        end = math.ceil((e.end.hour * 60 + e.end.minute) / SLOT_MINUTES)
    else:
        end = start + DEFAULT_MINUTES // SLOT_MINUTES
    return start, min(SLOTS, max(end, start + 1))


def assign_lanes(events: list[Event]) -> list[list[tuple[Event, int, int]]]:
    """Greedy interval partitioning: overlapping events go in separate lanes."""
    lanes: list[list[tuple[Event, int, int]]] = []
    for e in sorted(events, key=lambda e: (event_slots(e), e.title.lower())):
        s, t = event_slots(e)
        for lane in lanes:
            if lane[-1][2] <= s:
                lane.append((e, s, t))
                break
        else:
            lanes.append([(e, s, t)])
    return lanes


def week_days(day: date, week_start: int) -> list[date]:
    from datetime import timedelta
    first = day - timedelta(days=(day.weekday() - week_start) % 7)
    return [first + timedelta(days=i) for i in range(7)]


# ---- messages -----------------------------------------------------------------

class SlotClicked(Message):
    """An empty part of the grid was clicked (chain = 2 for a double-click)."""

    def __init__(self, day: date, slot: int, chain: int = 1):
        super().__init__()
        self.day, self.slot, self.chain = day, slot, chain


class EventClicked(Message):
    def __init__(self, event: Event):
        super().__init__()
        self.event = event


class DayHeaderClicked(Message):
    def __init__(self, day: date, chain: int = 1):
        super().__init__()
        self.day, self.chain = day, chain


# ---- widgets ------------------------------------------------------------------

class SlotFiller(Static):
    """Empty rows in a day column. Draws hour lines and the current-time line."""

    def __init__(self, day: date, start: int, rows: int, now_slot: int | None):
        super().__init__()
        self.day, self.start, self.rows, self.now_slot = day, start, rows, now_slot
        self.styles.height = rows

    def render(self) -> Text:
        width = max(1, self.size.width)
        text = Text(no_wrap=True, overflow="crop")
        for r in range(self.rows):
            slot = self.start + r
            if slot == self.now_slot:
                text.append("━" * width, style="bold red")
            elif slot % (60 // SLOT_MINUTES) == 0:
                text.append("┈" * width, style="#3a3f4b")
            if r < self.rows - 1:
                text.append("\n")
        return text

    def on_click(self, event) -> None:
        row = max(0, min(self.rows - 1, event.y))
        self.post_message(SlotClicked(self.day, self.start + row, event.chain))


class EventBlock(Static):
    """A timed event drawn as a colored block spanning its duration."""

    def __init__(self, event: Event, rows: int):
        super().__init__()
        self.event_item = event
        self.rows = rows
        self.styles.height = rows
        self.styles.background = BLOCK_COLORS.get(event.color, BLOCK_COLORS["magenta"])
        self.tooltip = "\n".join(filter(None, [
            event.title, event.time_label(), event.location and f"@ {event.location}",
            event.repeat and f"↻ {event.repeat_label()}", "Click to edit",
        ]))

    def render(self) -> Text:
        e = self.event_item
        text = Text(no_wrap=True, overflow="ellipsis", style="#15171c")
        text.append(e.title, style="bold")
        lines = [e.time_label() + (" ↻" if e.repeat else "")]
        if e.location:
            lines.append(f"@ {e.location}")
        for line in lines[: max(0, self.rows - 1)]:
            text.append("\n" + line)
        return text

    def on_click(self, event) -> None:
        event.stop()
        self.post_message(EventClicked(self.event_item))


class AllDayChip(Static):
    def __init__(self, event: Event, label: str):
        super().__init__(Text(label, no_wrap=True, overflow="ellipsis", style="bold #15171c"))
        self.event_item = event
        self.styles.background = BLOCK_COLORS.get(event.color, BLOCK_COLORS["magenta"])
        self.tooltip = f"{event.title} (all day){' · ↻ ' + event.repeat_label() if event.repeat else ''}\nClick to edit"

    def on_click(self, event) -> None:
        event.stop()
        self.post_message(EventClicked(self.event_item))


class DayHeader(Static):
    def __init__(self, day: date, label: str, today: bool):
        super().__init__(label, classes="day-header today" if today else "day-header")
        self.day = day
        self.tooltip = "Click to select · double-click to open this day"

    def on_click(self, event) -> None:
        self.post_message(DayHeaderClicked(self.day, event.chain))


# ---- builders -----------------------------------------------------------------

def gutter() -> Static:
    per_hour = 60 // SLOT_MINUTES
    lines = [f"{s // per_hour:02d}:00" if s % per_hour == 0 else "" for s in range(SLOTS)]
    g = Static("\n".join(lines), classes="gutter")
    g.styles.width = GUTTER
    g.styles.height = SLOTS
    return g


def overlap_clusters(events: list[Event]) -> list[tuple[int, int, list[Event]]]:
    """Group timed events into runs that overlap each other: (start, end, events)."""
    clusters: list[list] = []
    for e in sorted(events, key=lambda e: event_slots(e)):
        s, t = event_slots(e)
        if clusters and s < clusters[-1][1]:
            clusters[-1][1] = max(clusters[-1][1], t)
            clusters[-1][2].append(e)
        else:
            clusters.append([s, t, [e]])
    return [(s, t, evs) for s, t, evs in clusters]


def day_column(day: date, events: list[Event], now: datetime | None) -> Vertical:
    """One day's column. Events only share the width where they actually overlap
    (like Google Calendar); everywhere else a block spans the full column."""
    now_slot = slot_of(now.time()) if now and now.date() == day else None
    timed = [e for e in events if e.start is not None]
    children, cursor = [], 0
    for c_start, c_end, cluster in overlap_clusters(timed):
        if c_start > cursor:
            children.append(SlotFiller(day, cursor, c_start - cursor, now_slot))
        lane_widgets = []
        for lane in assign_lanes(cluster):
            parts, pos = [], c_start
            for e, s, t in lane:
                if s > pos:
                    parts.append(SlotFiller(day, pos, s - pos, now_slot))
                parts.append(EventBlock(e, t - s))
                pos = t
            if pos < c_end:
                parts.append(SlotFiller(day, pos, c_end - pos, now_slot))
            lane_widgets.append(Vertical(*parts, classes="lane"))
        segment = Horizontal(*lane_widgets, classes="cluster")
        segment.styles.height = c_end - c_start
        children.append(segment)
        cursor = c_end
    if cursor < SLOTS:
        children.append(SlotFiller(day, cursor, SLOTS - cursor, now_slot))
    col = Vertical(*children, classes="day-col")
    col.styles.height = SLOTS
    return col


def first_visible_slot(events: list[Event], now: datetime | None, days: list[date]) -> int:
    """Where to scroll to: just before the earliest event; with no events, the current
    time (if it's daytime and today is shown); otherwise 8:00."""
    starts = [event_slots(e)[0] for e in events if e.start is not None]
    if starts:
        target = min(starts)
    elif now and now.date() in days and 6 <= now.hour < 22:
        target = slot_of(now.time())
    else:
        target = slot_of(time(8))
    return max(0, target - 2)
