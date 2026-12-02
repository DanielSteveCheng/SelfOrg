"""Calendar events stored as Markdown in <vault>/_calendar/.

One-off events: one file per month, e.g. _calendar/2026-11.md

    # 2026-11
    - 2026-11-10 | 14:00-15:30 | CS201 lecture | Room 204
    - 2026-11-12 | all-day | Dentist

Repeating events: a single file, _calendar/recurring.md. The date is the first
occurrence; the 4th field holds the rule (and, for any event, an optional
`color:<name>`):

    - 2026-11-10 | 14:00-15:30 | CS201 lecture | Room 204 | repeat:weekly until:2026-12-15
    - 2000-03-14 | all-day | Mom's birthday |  | repeat:yearly skip:2027-03-14

Occurrences are computed when a month is read, so a yearly birthday needs one
line, not one per year. `skip:` lists single days deleted from a series.
Small files keep OneDrive sync conflicts rare and stay readable in Obsidian.

FUTURE (Google / Outlook sync): both services publish a private read-only iCal
(.ics) URL per calendar, which needs no OAuth. Planned first step: a setting with
those URLs, a read-only import into a separate `_calendar/_imported/` cache, and
rendering imported events alongside local ones. Two-way sync needs OAuth (Google
Calendar API / Microsoft Graph) and a `uid` field on Event. The repeat rules map
onto iCal RRULE FREQ=DAILY/WEEKLY/MONTHLY/YEARLY with UNTIL and EXDATE (= skip).
"""

from __future__ import annotations

import calendar as pycal
import json
import re
from dataclasses import dataclass, field, replace
from datetime import date, time
from pathlib import Path

from selforg.core.files import atomic_write

_SEP = " | "
_LINE_RE = re.compile(r"^\s*- (\d{4}-\d{2}-\d{2}) \| (.*)$")
_TIME_RANGE_RE = re.compile(r"^(\d{1,2}:\d{2})(?:-(\d{1,2}:\d{2}))?$")

REPEATS = {
    "": "Does not repeat",
    "daily": "Every day",
    "weekly": "Every week",
    "monthly": "Every month",
    "yearly": "Every year",
}


# Event colors: stored name -> label shown in the form. The UI maps names to terminal colors.
EVENT_COLORS = {
    "magenta": "Magenta",
    "red": "Red",
    "orange": "Orange",
    "yellow": "Yellow",
    "green": "Green",
    "cyan": "Cyan",
    "blue": "Blue",
    "purple": "Purple",
}
DEFAULT_COLOR = "magenta"


class EventError(ValueError):
    pass


@dataclass
class Event:
    day: date
    title: str
    start: time | None = None  # None = all-day
    end: time | None = None
    location: str = ""
    repeat: str = ""  # one of REPEATS
    until: date | None = None  # last day a repeat can occur (inclusive)
    skips: tuple[date, ...] = ()  # single occurrences deleted from a series
    color: str = DEFAULT_COLOR  # one of EVENT_COLORS
    feed: str = ""  # id of the subscribed Google / Outlook calendar it came from ("" = your own, editable)
    # For an occurrence of a repeating event: the series' first day. Not part of equality.
    origin: date | None = field(default=None, compare=False)

    @property
    def sort_key(self):
        return (self.day, self.start or time.min, self.title.lower())

    def series(self) -> Event:
        """The stored repeating event this occurrence came from (or self)."""
        return replace(self, day=self.origin or self.day, origin=None)

    def occurs_on(self, d: date) -> bool:
        if not self.repeat:
            return d == self.day
        if d < self.day or (self.until and d > self.until) or d in self.skips:
            return False
        if self.repeat == "daily":
            return True
        if self.repeat == "weekly":
            return (d - self.day).days % 7 == 0
        if self.repeat == "monthly":  # months without that day (e.g. the 31st) are skipped
            return d.day == self.day.day
        if self.repeat == "yearly":  # Feb 29 events only occur in leap years
            return (d.month, d.day) == (self.day.month, self.day.day)
        return False

    def time_label(self) -> str:
        if self.start is None:
            return "all-day"
        label = self.start.strftime("%H:%M")
        return f"{label}-{self.end.strftime('%H:%M')}" if self.end else label

    def repeat_label(self) -> str:
        if not self.repeat:
            return ""
        label = REPEATS[self.repeat]
        return f"{label} until {self.until:%b %d, %Y}" if self.until else label

    def to_line(self) -> str:
        def clean(s: str) -> str:
            return s.replace("|", "/").strip()
        line = f"- {self.day.isoformat()}{_SEP}{self.time_label()}{_SEP}{clean(self.title)}{_SEP}{clean(self.location)}"
        options = []
        if self.repeat:
            options.append(f"repeat:{self.repeat}")
            if self.until:
                options.append(f"until:{self.until.isoformat()}")
            if self.skips:
                options.append("skip:" + ",".join(d.isoformat() for d in sorted(self.skips)))
        if self.feed:
            options.append(f"feed:{self.feed}")
        if self.color != DEFAULT_COLOR:
            options.append(f"color:{self.color}")
        if options:
            line += _SEP + " ".join(options)
        return line.rstrip()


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
               location: str = "", repeat: str = "", until_text: str = "",
               color: str = DEFAULT_COLOR) -> Event:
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
    if color not in EVENT_COLORS:
        raise EventError(f"Unknown color '{color}'")
    if repeat not in REPEATS:
        raise EventError(f"Unknown repeat '{repeat}'")
    until = None
    if until_text.strip():
        if not repeat:
            raise EventError("'Until' only applies to repeating events")
        try:
            until = date.fromisoformat(until_text.strip())
        except ValueError:
            raise EventError(f"Until must look like 2027-05-01, got '{until_text}'") from None
        if until < day:
            raise EventError("'Until' must be on or after the event date")
    return Event(day, title, start, end, location.strip(), repeat, until, color=color)


def _parse_rule(text: str) -> dict:
    rule: dict = {}
    for tok in text.split():
        key, _, value = tok.partition(":")
        try:
            if key == "repeat" and value in REPEATS:
                rule["repeat"] = value
            elif key == "until":
                rule["until"] = date.fromisoformat(value)
            elif key == "feed" and value:
                rule["feed"] = value
            elif key == "color" and value in EVENT_COLORS:
                rule["color"] = value
            elif key == "skip":
                rule["skips"] = tuple(date.fromisoformat(v) for v in value.split(",") if v)
        except ValueError:
            continue
    return rule


def parse_line(line: str) -> Event | None:
    m = _LINE_RE.match(line)
    if not m:
        return None
    parts = [p.strip() for p in m.group(2).split("|")]
    parts += [""] * (4 - len(parts))
    when, title, location, rule = parts[0], parts[1], parts[2], " ".join(parts[3:])
    start = end = None
    if tm := _TIME_RANGE_RE.match(when):
        try:
            start = parse_time(tm.group(1))
            end = parse_time(tm.group(2)) if tm.group(2) else None
        except EventError:
            return None
    if not title:
        return None
    return Event(date.fromisoformat(m.group(1)), title, start, end, location, **_parse_rule(rule))


def _read(path: Path) -> list[Event]:
    if not path.exists():
        return []
    # errors="replace": one bad byte (a hand-edited or damaged file) mustn't hide the whole calendar
    return [e for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if (e := parse_line(line))]


def _write(path: Path, heading: str, events: list[Event]) -> None:
    body = "".join(e.to_line() + "\n" for e in sorted(events, key=lambda e: e.sort_key))
    atomic_write(path, f"# {heading}\n\n{body}")


class CalendarStore:
    def __init__(self, vault: Path):
        self.dir = vault / "_calendar"
        self.recurring_path = self.dir / "recurring.md"
        self.imported_dir = self.dir / "_imported"  # read-only copies of subscribed calendars
        self._imported_cache: dict[Path, tuple[float, list[Event]]] = {}

    def _path(self, year: int, month: int) -> Path:
        return self.dir / f"{year:04d}-{month:02d}.md"

    # ---- reading ----------------------------------------------------------

    def recurring(self) -> list[Event]:
        return [e for e in _read(self.recurring_path) if e.repeat]

    def month(self, year: int, month: int) -> list[Event]:
        """All events in a month: one-offs plus occurrences of repeating events."""
        events = _read(self._path(year, month))
        events += [e for e in self.imported() if e.day.year == year and e.day.month == month]
        series = self.recurring()
        if series:
            for n in range(1, pycal.monthrange(year, month)[1] + 1):
                d = date(year, month, n)
                events += [replace(s, day=d, origin=s.day) for s in series if s.occurs_on(d)]
        return sorted(events, key=lambda e: e.sort_key)

    def imported(self) -> list[Event]:
        """Events from subscribed Google / Outlook calendars (see core/calendar_sync.py)."""
        if not self.imported_dir.is_dir():
            return []
        try:  # only the calendars listed in feeds.json: skips OneDrive conflict copies ("<id>-LAPTOP.md")
            feeds = json.loads((self.dir / "feeds.json").read_text(encoding="utf-8"))
            ids = {f["id"] for f in feeds if isinstance(f, dict) and "id" in f}
        except (OSError, ValueError, TypeError):
            ids = None
        out: list[Event] = []
        for path in sorted(self.imported_dir.glob("*.md")):
            if ids is not None and path.stem not in ids:
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            cached = self._imported_cache.get(path)
            if cached is None or cached[0] != mtime:
                cached = (mtime, _read(path))
                self._imported_cache[path] = cached
            out += cached[1]
        return out

    def on(self, day: date) -> list[Event]:
        return [e for e in self.month(day.year, day.month) if e.day == day]

    # ---- writing ----------------------------------------------------------

    def add(self, event: Event) -> None:
        event = replace(event, origin=None)
        if event.repeat:
            _write(self.recurring_path, "Repeating events", self.recurring() + [event])
        else:
            path = self._path(event.day.year, event.day.month)
            _write(path, f"{event.day:%Y-%m}", _read(path) + [event])

    def remove(self, event: Event) -> None:
        """Remove a one-off event, or a whole repeating series (given any occurrence)."""
        if event.repeat:
            series = self.recurring()
            target = event.series()
            if target in series:
                series.remove(target)
                _write(self.recurring_path, "Repeating events", series)
        else:
            path = self._path(event.day.year, event.day.month)
            events = _read(path)
            if event in events:
                events.remove(event)
                _write(path, f"{event.day:%Y-%m}", events)

    def remove_occurrence(self, event: Event) -> None:
        """Delete just one day of a repeating series."""
        if not event.repeat:
            self.remove(event)
            return
        series = event.series()
        self.replace(series, replace(series, skips=tuple(sorted({*series.skips, event.day}))))

    def _file_of(self, event: Event) -> tuple[Path, str]:
        if event.repeat:
            return self.recurring_path, "Repeating events"
        return self._path(event.day.year, event.day.month), f"{event.day:%Y-%m}"

    def replace(self, old: Event, new: Event) -> None:
        """Edit an event without ever losing it: one write when it stays in the same file (swapped in
        place, keeping its position); otherwise the new copy is written first, then the old one removed
        (and if that fails, the new copy is taken back out, so a failed save changes nothing)."""
        old = old.series() if old.repeat else old
        new = replace(new, origin=None)
        (old_path, heading), (new_path, _) = self._file_of(old), self._file_of(new)
        if old_path == new_path:
            events = self.recurring() if old.repeat else _read(old_path)
            if old in events:
                events[events.index(old)] = new
            else:
                events.append(new)
            _write(old_path, heading, events)
            return
        self.add(new)
        try:
            self.remove(old)
        except OSError:
            self.remove(new)
            raise
