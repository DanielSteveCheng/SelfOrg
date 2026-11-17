"""Daily task lists (core/tasks.py)."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.api.convert import file_version, iso, parse_day, task_from_json, task_to_json
from selforg.core.tasks import TaskStore, parse_text

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _version(store: TaskStore, day: date) -> str:
    """PUT sends this back so a change made meanwhile (a Canvas sync, another computer via
    OneDrive) isn't silently overwritten."""
    return file_version(store.path_for(day))


def _listing(store: TaskStore, day: date) -> dict:
    tasks = store.load(day)  # opening today the first time carries over yesterday's open tasks
    return {"day": iso(day), "version": _version(store, day), "tasks": [task_to_json(t) for t in tasks]}


class TaskList(BaseModel):
    tasks: list[dict]
    version: str | None = None  # from GET; omit to overwrite unconditionally


class NewTask(BaseModel):
    text: str  # free text with tokens, e.g. "Essay !high due:tomorrow"


@router.get("/summary")
def summary(start: str, end: str, ctx: Context = Depends(get_ctx)) -> dict:
    """{day: [open, done]} for days that have a list (read-only: never carries over)."""
    first, last = parse_day(start), parse_day(end)
    if (last - first).days > 400:
        raise HTTPException(400, "Range is too long (max 400 days)")
    store, out, d = ctx.tasks, {}, first
    while d <= last:
        counts = store.summary(d)
        if counts != (0, 0):
            out[iso(d)] = list(counts)
        d += timedelta(days=1)
    return out


@router.get("/{day}")
def get_day(day: str, ctx: Context = Depends(get_ctx)) -> dict:
    return _listing(ctx.tasks, parse_day(day))


@router.put("/{day}")
def put_day(day: str, body: TaskList, ctx: Context = Depends(get_ctx)) -> dict:
    """Replace a day's list (the UI edits, ticks and reorders, then sends the whole list)."""
    d, store = parse_day(day), ctx.tasks
    tasks = [task_from_json(t, d) for t in body.tasks]
    with ctx.lock:
        if body.version is not None and body.version != _version(store, d):
            raise HTTPException(409, "This list changed somewhere else. Reload it and try again.")
        store.save(d, tasks)
    return _listing(store, d)


@router.post("/{day}")
def add_task(day: str, body: NewTask, ctx: Context = Depends(get_ctx)) -> dict:
    d, store = parse_day(day), ctx.tasks
    task = parse_text(body.text, ref=d)
    if not task.text:
        raise HTTPException(400, "Task text can't be empty")
    with ctx.lock:
        tasks = store.load(d)
        tasks.append(task)
        store.save(d, tasks)
    return _listing(store, d)
