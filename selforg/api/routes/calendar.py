"""Calendar events (core/events.py) and subscribed Google / Outlook feeds (core/calendar_sync.py)."""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.api.convert import CANVAS_FEED, TASK_FEED, event_from_json, event_to_json, iso, parse_day
from selforg.core import calendar_sync, canvas
from selforg.core.events import EVENT_COLORS, REPEATS, Event, EventError, make_event

router = APIRouter(prefix="/calendar", tags=["calendar"])

MAX_RANGE_DAYS = 400


class EventForm(BaseModel):
    day: str
    title: str
    start: str = ""
    end: str = ""
    location: str = ""
    repeat: str = ""
    until: str = ""
    color: str = "magenta"

    def build(self) -> Event:
        return make_event(self.day, self.title, self.start or "", self.end or "", self.location,
                          self.repeat or "", self.until or "", self.color)


class EventEdit(BaseModel):
    old: dict  # the event exactly as GET returned it
    new: EventForm


class EventDelete(BaseModel):
    event: dict
    scope: str = "series"  # "series" (or a one-off) | "occurrence" (just that day of a repeat)


def _months(first: date, last: date):
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def events_between(ctx: Context, first: date, last: date) -> list[dict]:
    """Own events (with repeat occurrences), subscribed feeds, task due dates and Canvas items,
    the same set the TUI's calendar shows."""
    root = ctx.root
    store = ctx.calendar
    feeds = {f.id: f for f in calendar_sync.load_feeds(root)}
    out: list[dict] = []

    def with_feed(e: Event) -> dict:
        f = feeds.get(e.feed)  # which subscribed calendar or imported file it's from
        return event_to_json(e, feed_name=f.name, from_file=bool(f.file)) if f else event_to_json(e)

    for y, m in _months(first, last):
        out += [with_feed(e) for e in store.month(y, m) if first <= e.day <= last]
    for due, tasks in ctx.tasks.open_due().items():
        if first <= due <= last:
            for task in tasks:
                if not task.source:  # Canvas tasks show as their Canvas entry below
                    out.append(event_to_json(Event(due, f"⚑ Due: {task.text}", color="red", feed=TASK_FEED),
                                             task=task.text))
    for item in (canvas.load_snapshot(root).items if ctx.config.is_on("canvas") else []):
        if (day := item.due_day) and first <= day <= last:
            dt = item.due_dt
            clock = f" · {dt:%I:%M %p}".replace(" 0", " ") if (dt.hour, dt.minute) != (0, 0) else ""
            title = f"{'✓' if item.done else '◆'} {item.task_text()}{clock}"
            color = "green" if item.done else ("red" if item.status == "missing" else "orange")
            out.append(event_to_json(Event(day, title, color=color, feed=CANVAS_FEED),
                                     canvas_key=item.key, url=item.url, due=item.due, status=item.status,
                                     done=item.done))
    order = {"canvas": 0, "task": 1}
    return sorted(out, key=lambda e: (e["day"], order.get(e["kind"], 2), e["start"] or "", e["title"].lower()))


@router.get("/options")
def options() -> dict:
    return {"colors": EVENT_COLORS, "repeats": REPEATS}


@router.get("/events")
def list_events(start: str, end: str, ctx: Context = Depends(get_ctx)) -> list[dict]:
    first, last = parse_day(start), parse_day(end)
    if last < first or (last - first).days > MAX_RANGE_DAYS:
        raise HTTPException(400, f"Range must be 0–{MAX_RANGE_DAYS} days")
    return events_between(ctx, first, last)


def _own(data: dict) -> Event:
    event = event_from_json(data)
    if event.feed:
        raise HTTPException(400, "That event comes from a subscribed calendar (or a task / Canvas) "
                                 "and is read-only here.")
    return event


@router.post("/events")
def add_event(body: EventForm, ctx: Context = Depends(get_ctx)) -> dict:
    event = body.build()
    with ctx.lock:
        ctx.calendar.add(event)
    return event_to_json(event)


@router.put("/events")
def edit_event(body: EventEdit, ctx: Context = Depends(get_ctx)) -> dict:
    """Edit an event. For a repeating event this edits the whole series (send the series'
    first day, `origin`, as the form's day to keep it in place). Skipped days are kept."""
    old, new = _own(body.old), body.new.build()
    store = ctx.calendar
    if old.repeat:
        old = old.series()
        if new.repeat:
            new = replace(new, skips=tuple(d for d in old.skips if d >= new.day))
    with ctx.lock:
        if old not in (store.recurring() if old.repeat else store.month(old.day.year, old.day.month)):
            raise HTTPException(409, "That event changed somewhere else. Reload and try again.")
        store.replace(old, new)
    return event_to_json(new)


@router.post("/events/delete")
def delete_event(body: EventDelete, ctx: Context = Depends(get_ctx)) -> dict:
    event = _own(body.event)
    store = ctx.calendar
    with ctx.lock:
        if body.scope == "occurrence" and event.repeat:
            store.remove_occurrence(event)
        else:
            store.remove(event)
    return {"ok": True}


# ---- subscribed calendars ----------------------------------------------------------

class FeedNew(BaseModel):
    name: str
    url: str
    color: str = "blue"


class FeedEdit(BaseModel):
    name: str | None = None
    color: str | None = None
    enabled: bool | None = None


def _feed_json(root, feed: calendar_sync.Feed) -> dict:
    synced, count = calendar_sync.last_synced(root, feed.id)
    untimed = []
    if feed.file:  # enrolled classes with no set time (left off the calendar; you add their times)
        untimed = [asdict(u) for u in calendar_sync.untimed_in_file(root / feed.file)]
    # The address itself is a secret (anyone with it can read the calendar): never sent back.
    return {"id": feed.id, "name": feed.name, "needs_url": not feed.file and not feed.url, "color": feed.color,
            "enabled": feed.enabled, "synced": iso(synced), "events": count,
            "file": feed.file,  # "" = a subscription; else an imported .ics kept in the vault
            "untimed": untimed}


@router.get("/feeds")
def list_feeds(ctx: Context = Depends(get_ctx)) -> list[dict]:
    return [_feed_json(ctx.root, f) for f in calendar_sync.load_feeds(ctx.root)]


@router.post("/feeds")
def add_feed(body: FeedNew, ctx: Context = Depends(get_ctx)) -> dict:
    if body.color not in EVENT_COLORS:
        raise EventError(f"Unknown color '{body.color}'")
    feed = calendar_sync.add_feed(ctx.root, body.name, body.url, body.color)
    return _feed_json(ctx.root, feed)


class FeedImport(BaseModel):
    path: str  # an .ics file on this computer (picked or dropped in the app)
    name: str = ""  # default: the file's name; an existing imported calendar's name replaces it
    color: str = "blue"


@router.post("/feeds/import")
def import_feed(body: FeedImport, ctx: Context = Depends(get_ctx)) -> dict:
    """Add a calendar from an .ics file, e.g. a class schedule downloaded from the school's
    student system. It's copied into the vault and shown read-only, like a subscription."""
    file = ctx.granted(body.path)
    if file.suffix.lower() != ".ics" or not file.is_file():
        raise HTTPException(400, "Pick an .ics calendar file")
    if file.stat().st_size > calendar_sync.MAX_ICS_BYTES:
        raise HTTPException(400, "That file is too large (over 20 MB)")
    if body.color not in EVENT_COLORS:
        raise EventError(f"Unknown color '{body.color}'")
    with ctx.lock:
        feed, count = calendar_sync.import_file(ctx.root, body.name or file.stem, file.read_bytes(), body.color)
    return _feed_json(ctx.root, feed) | {"imported": count}


@router.put("/feeds/{feed_id}")
def edit_feed(feed_id: str, body: FeedEdit, ctx: Context = Depends(get_ctx)) -> dict:
    feed = next((f for f in calendar_sync.load_feeds(ctx.root) if f.id == feed_id), None)
    if feed is None:
        raise HTTPException(404, "No such calendar")
    if body.color is not None and body.color not in EVENT_COLORS:
        raise EventError(f"Unknown color '{body.color}'")
    feed = replace(feed, name=body.name.strip() or feed.name if body.name is not None else feed.name,
                   color=body.color or feed.color,
                   enabled=feed.enabled if body.enabled is None else body.enabled)
    calendar_sync.update_feed(ctx.root, feed)
    return _feed_json(ctx.root, feed)


class FeedUrl(BaseModel):
    url: str


@router.put("/feeds/{feed_id}/url")
def set_feed_url(feed_id: str, body: FeedUrl, ctx: Context = Depends(get_ctx)) -> dict:
    """Set a subscribed calendar's secret address on this computer (kept in its keychain)."""
    return _feed_json(ctx.root, calendar_sync.set_url(ctx.root, feed_id, body.url))


@router.delete("/feeds/{feed_id}")
def remove_feed(feed_id: str, ctx: Context = Depends(get_ctx)) -> dict:
    calendar_sync.remove_feed(ctx.root, feed_id)
    return {"ok": True}


def start_sync(ctx: Context):
    """Sync every enabled calendar in the background (shared with the auto-sync loop)."""
    running = [j for j in ctx.jobs.list("calendar-sync") if j.status == "running"]
    if running:
        return running[0]
    return ctx.jobs.submit("calendar-sync", lambda job: calendar_sync.sync_all(ctx.root), "Syncing calendars")


@router.post("/sync")
def sync(ctx: Context = Depends(get_ctx)) -> dict:
    return start_sync(ctx).to_json()
