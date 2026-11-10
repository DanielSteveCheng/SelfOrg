"""Calendar events stored as one Markdown file per month.

<vault>/_calendar/2026-11.md:

    # 2026-11
    - 2026-11-10 | 14:00-15:30 | CS201 lecture | Room 204
    - 2026-11-12 | all-day | Mom's birthday |

One small file per month keeps OneDrive sync conflicts rare and stays readable
in Obsidian.

FUTURE (Google / Outlook sync): both services publish a private read-only iCal
(.ics) URL per calendar, which needs no OAuth. Planned first step: a setting with
those URLs, a read-only import into a separate `_calendar/_imported/` cache, and
rendering imported events alongside local ones. Two-way sync needs OAuth (Google
Calendar API / Microsoft Graph) and a `uid` field on Event.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path

_SEP = " | "
_LINE_RE = re.compile(r"^\s*- (\d{4}-\d{2}-\d{2}) \| (.*)$")
_TIME_RANGE_RE = re.compile(r"^(\d{1,2}:\d{2})(?:-(\d{1,2}:\d{2}))?$")


class EventError(ValueError):
    pass


@dataclass
class Event:
    day: date
    title: str
    start: time | None = None  # None = all-day
    end: time | None = None
    location: str = ""

    @property
    def sort_key(self):
        return (self.day, self.start or time.min, self.title.lower())

    def time_label(self) -> str:
        if self.start is None:
            return "all-day"
        label = self.start.strftime("%H:%M")
        return f"{label}-{self.end.strftime('%H:%M')}" if self.end else label

    def to_line(self) -> str:
        clean = lambda s: s.replace("|", "/").strip()  # noqa: E731
        return f"- {self.day.isoformat()}{_SEP}{self.time_label()}{_SEP}{clean(self.title)}{_SEP}{clean(self.location)}".rstrip()


def parse_time(text: str) -> time | None:
    text = text.strip()
    if not text:
        return None
    try:
        h, m = text.split(":")
        return time(int(h), int(m))
    except ValueError:
        raise EventError(f"Time must look like 14:30, got '{text}'") from None


def make_event(day_text: str, title: str, start_text: str = "", end_text: str = "",
               location: str = "") -> Event:
    """Build an event from form fields, validating as we go."""
    title = title.strip()
    if not title:
        raise EventError("Title can't be empty")
    try:
        day = date.fromisoformat(day_text.strip())
    except ValueError:
        raise EventError(f"Date must look like 2026-11-20, got '{day_text}'") from None
    start, end = parse_time(start_text), parse_time(end_text)
    if end and not start:
        raise EventError("Set a start time if you set an end time")
    if start and end and end <= start:
        raise EventError("End time must be after start time")
    return Event(day, title, start, end, location.strip())


def parse_line(line: str) -> Event | None:
    m = _LINE_RE.match(line)
    if not m:
        return None
    parts = [p.strip() for p in m.group(2).split("|")]
    parts += [""] * (3 - len(parts))
    when, title, location = parts[0], parts[1], "|".join(parts[2:]).strip()
    start = end = None
    if tm := _TIME_RANGE_RE.match(when):
        try:
            start = parse_time(tm.group(1))
            end = parse_time(tm.group(2)) if tm.group(2) else None
        except EventError:
            return None
    if not title:
        return None
    return Event(date.fromisoformat(m.group(1)), title, start, end, location)


class CalendarStore:
    def __init__(self, vault: Path):
        self.dir = vault / "_calendar"

    def _path(self, year: int, month: int) -> Path:
        return self.dir / f"{year:04d}-{month:02d}.md"

    def month(self, year: int, month: int) -> list[Event]:
        path = self._path(year, month)
        if not path.exists():
            return []
        events = [e for line in path.read_text(encoding="utf-8").splitlines() if (e := parse_line(line))]
        return sorted(events, key=lambda e: e.sort_key)

    def on(self, day: date) -> list[Event]:
        return [e for e in self.month(day.year, day.month) if e.day == day]

    def _save_month(self, year: int, month: int, events: list[Event]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self._path(year, month)
        body = "".join(e.to_line() + "\n" for e in sorted(events, key=lambda e: e.sort_key))
        tmp = path.with_suffix(".tmp")
        tmp.write_text(f"# {year:04d}-{month:02d}\n\n{body}", encoding="utf-8")
        tmp.replace(path)

    def add(self, event: Event) -> None:
        events = self.month(event.day.year, event.day.month)
        self._save_month(event.day.year, event.day.month, events + [event])

    def remove(self, event: Event) -> None:
        events = self.month(event.day.year, event.day.month)
        if event in events:
            events.remove(event)
            self._save_month(event.day.year, event.day.month, events)

    def replace(self, old: Event, new: Event) -> None:
        self.remove(old)
        self.add(new)
