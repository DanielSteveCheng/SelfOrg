"""core dataclasses <-> JSON dicts for the API."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time
from pathlib import Path

from selforg.core.events import DEFAULT_COLOR, Event, EventError
from selforg.core.tasks import PRIORITIES, SubItem, Task, parse_text


def file_version(path: Path) -> str:
    """A file's version for edit-conflict checks: its mtime plus a hash of its contents (two
    quick saves can share an mtime). A string, never a number (too big for JavaScript).
    "" = the file doesn't exist."""
    try:
        return f"{path.stat().st_mtime_ns}-{hashlib.sha1(path.read_bytes()).hexdigest()[:12]}"
    except OSError:
        return ""


def iso(value: date | datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    return value.isoformat()


def hhmm(value: time | None) -> str | None:
    return value.strftime("%H:%M") if value else None


def parse_day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        raise ValueError(f"Date must look like 2026-11-20, got '{text}'") from None


# ---- tasks --------------------------------------------------------------------------

def task_to_json(task: Task) -> dict:
    return {"text": task.text, "done": task.done, "priority": task.priority, "due": iso(task.due),
            "source": task.source, "body": task.body(),
            "items": [{"text": i.text, "done": i.done} for i in task.items]}


def _items_from_json(raw) -> list[SubItem]:
    """A task's checklist from the UI (empty lines are dropped; one line each)."""
    out = []
    for item in raw or []:
        text = " ".join(str(item.get("text", "")).split())
        if text:
            out.append(SubItem(text, bool(item.get("done"))))
    return out


def task_from_json(data: dict, ref: date | None = None) -> Task:
    """A task from the UI. With "raw" (what the user typed when editing, e.g.
    "Essay !high due:tomorrow") the tokens are parsed like a new task; "done" and the
    checklist ("items") are kept."""
    if "raw" in data:
        task = parse_text(str(data["raw"]), ref)
        if not task.text:
            raise ValueError("Task text can't be empty")
        task.done = bool(data.get("done"))
        task.items = _items_from_json(data.get("items"))
        return task
    priority = data.get("priority") or "normal"
    if priority not in PRIORITIES:
        raise ValueError(f"Unknown priority '{priority}'")
    text = " ".join(str(data.get("text", "")).split())
    if not text:
        raise ValueError("Task text can't be empty")
    due = data.get("due")
    return Task(text, bool(data.get("done")), priority, parse_day(due) if due else None,
                str(data.get("source") or ""), _items_from_json(data.get("items")))


# ---- events -------------------------------------------------------------------------

TASK_FEED = "__task__"  # pseudo-events made from task due dates (same markers as the TUI)
CANVAS_FEED = "__canvas__"  # pseudo-events made from Canvas items


def event_kind(event: Event) -> str:
    if event.feed == TASK_FEED:
        return "task"
    if event.feed == CANVAS_FEED:
        return "canvas"
    return "feed" if event.feed else "own"


def event_to_json(event: Event, **extra) -> dict:
    out = {
        "day": iso(event.day), "title": event.title, "start": hhmm(event.start), "end": hhmm(event.end),
        "location": event.location, "repeat": event.repeat, "until": iso(event.until),
        "skips": [iso(d) for d in event.skips], "color": event.color, "feed": event.feed,
        "origin": iso(event.origin), "time_label": event.time_label(), "repeat_label": event.repeat_label(),
        "kind": event_kind(event), "editable": not event.feed,
    }
    out.update(extra)
    return out


def _time(text: str | None) -> time | None:
    if not text:
        return None
    try:
        h, m = str(text).split(":")[:2]
        return time(int(h), int(m))
    except ValueError:
        raise EventError(f"Time must look like 14:30, got '{text}'") from None


def event_from_json(data: dict) -> Event:
    """Rebuild the exact stored event the UI got from us (used to edit / delete it)."""
    origin = data.get("origin")
    return Event(
        day=parse_day(data["day"]), title=str(data["title"]), start=_time(data.get("start")),
        end=_time(data.get("end")), location=str(data.get("location") or ""),
        repeat=str(data.get("repeat") or ""), until=parse_day(data["until"]) if data.get("until") else None,
        skips=tuple(parse_day(d) for d in data.get("skips") or ()), color=data.get("color") or DEFAULT_COLOR,
        feed=str(data.get("feed") or ""), origin=parse_day(origin) if origin else None,
    )
