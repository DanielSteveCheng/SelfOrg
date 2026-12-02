"""Read-only Canvas LMS sync: assignments from your professors become tasks.

Uses the Canvas REST API's planner (the same list as the student To Do / Planner):

    GET https://<school>.instructure.com/api/v1/planner/items?start_date=…&end_date=…

with a personal access token (Canvas → Account → Settings → + New Access Token).

Where things live:
    ~/.selforg/canvas.json          {"url", "token"}  per computer, NEVER in the synced vault
    <vault>/_canvas/items.json      the last download plus which items were already added as tasks

Each sync:
  - adds every unfinished item due within LEAD_DAYS (or overdue) to today's task list once,
    as "<course>: <title> due:<date> canvas:<key>". Deleting that task never brings it back.
  - ticks the task when Canvas says it's submitted, graded, excused or marked done.
  - the calendar shows every item (done ones with ✓) from items.json.
Nothing is ever sent back to Canvas.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path

from selforg.core import keychain, local, net
from selforg.core.files import atomic_write_json, read_json
from selforg.core.tasks import Task, TaskStore

SETTINGS_FILE = "canvas.json"  # in ~/.selforg (core/local.py): per computer, never in the vault
SNAPSHOT = Path("_canvas") / "items.json"
LEAD_DAYS = 7  # put an assignment on your list this many days before it's due
PAST = timedelta(days=14)  # also fetch recently due items (to catch missing / late work)
FUTURE = timedelta(days=120)
MAX_PAGES = 30
LOCAL_TZ: tzinfo | None = None  # None = this computer's zone (tests pin it)
# Planner item types that become tasks. Calendar events and announcements only show on the calendar.
TASK_KINDS = {"assignment", "quiz", "discussion_topic", "sub_assignment", "planner_note",
              "wiki_page", "assessment_request"}
_NEXT_RE = re.compile(r'<([^>]+)>;\s*rel="next"')


class CanvasError(RuntimeError):
    pass


# ---- per-computer settings (the token is a password: keep it out of the vault) -----

@dataclass
class Settings:
    url: str = ""
    token: str = ""

    @property
    def ready(self) -> bool:
        return bool(self.url and self.token)


TOKEN_SECRET = "canvas-token"  # in the OS keychain (core/keychain.py); canvas.json keeps only the address


def load_settings(path: Path | None = None) -> Settings:
    path = path or local.path(SETTINGS_FILE)
    raw = read_json(path, {})
    raw = raw if isinstance(raw, dict) else {}
    if raw.get("token"):  # saved before the keychain: move it there, and out of the file
        keychain.put(TOKEN_SECRET, str(raw["token"]))
        atomic_write_json(path, {"url": str(raw.get("url", ""))})
    return Settings(str(raw.get("url", "")), keychain.get(TOKEN_SECRET))


def save_settings(settings: Settings, path: Path | None = None) -> None:
    keychain.put(TOKEN_SECRET, settings.token)
    atomic_write_json(path or local.path(SETTINGS_FILE), {"url": settings.url})


def normalize_url(url: str) -> str:
    """'school.instructure.com', 'https://school.instructure.com/courses/12' -> 'https://school.instructure.com'."""
    url = url.strip().strip("\"'")
    if not url:
        return ""
    if "://" not in url:
        url = "https://" + url
    parts = urllib.parse.urlsplit(url)
    if not parts.netloc or "." not in parts.netloc:
        raise CanvasError("That doesn't look like a Canvas address (e.g. school.instructure.com).")
    return f"https://{parts.netloc.lower()}"


# ---- downloading ------------------------------------------------------------------

def fetch_json(url: str, token: str) -> tuple[object, str | None]:
    """GET one page. Returns (json, next page url or None)."""
    try:
        resp = net.get(url, timeout=20, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": "SelfOrg Canvas sync"})
    except net.HttpError as err:
        if err.status == 401:
            raise CanvasError("Canvas rejected the token. It may have expired: make a new one in "
                              "Canvas → Account → Settings.") from err
        if err.status == 403:
            raise CanvasError("Canvas refused access (403). Your school may block personal tokens.") from err
        if err.status == 404:
            raise CanvasError("Not found (404). Check the Canvas address.") from err
        if err.status:
            raise CanvasError(f"Canvas error {err.status}.") from err
        raise CanvasError(f"Couldn't reach Canvas ({err.reason or err}).") from err
    body, link = resp.text(), resp.headers.get("Link", "")
    try:
        data = json.loads(body.removeprefix("while(1);"))
    except ValueError as err:
        raise CanvasError("Canvas sent something that isn't JSON. Check the address.") from err
    m = _NEXT_RE.search(link)
    return data, (m.group(1) if m else None)


def fetch_all(base: str, path: str, params: dict, token: str, fetch=fetch_json) -> list:
    url = f"{base}{path}?{urllib.parse.urlencode(params, doseq=True)}"
    out: list = []
    for _ in range(MAX_PAGES):
        data, url = fetch(url, token)
        if isinstance(data, dict) and data.get("errors"):
            raise CanvasError(f"Canvas: {data['errors']}")
        if isinstance(data, list):
            out.extend(data)
        if not url:
            break
    return out


def course_codes(base: str, token: str, fetch=fetch_json) -> dict[int, str]:
    """{course id: short code like 'CS 201'} for your courses."""
    try:
        courses = fetch_all(base, "/api/v1/courses", {"per_page": 100}, token, fetch)
    except CanvasError:
        return {}  # nice-to-have only: planner items carry the full course name too
    return {c["id"]: (c.get("course_code") or c.get("name") or "").strip()
            for c in courses if isinstance(c, dict) and "id" in c}


# ---- items ------------------------------------------------------------------------

@dataclass
class Item:
    key: str  # "<type>-<id>", stable across syncs
    kind: str  # assignment | quiz | discussion_topic | planner_note | calendar_event | …
    title: str
    course: str = ""
    due: str = ""  # local ISO datetime ("" = no date)
    url: str = ""
    done: bool = False
    status: str = ""  # missing / late / graded / submitted / excused / ""
    points: float | None = None

    @property
    def due_dt(self) -> datetime | None:
        return datetime.fromisoformat(self.due) if self.due else None

    @property
    def due_day(self) -> date | None:
        return self.due_dt.date() if self.due else None

    @property
    def is_task(self) -> bool:
        return self.kind in TASK_KINDS

    def due_label(self) -> str:
        dt = self.due_dt
        if dt is None:
            return ""
        clock = dt.strftime("%I:%M %p").lstrip("0") if (dt.hour, dt.minute) != (0, 0) else ""
        return f"{dt:%a %b} {dt.day} {clock}".strip()

    def task_text(self) -> str:
        return f"{self.course}: {self.title}" if self.course else self.title


def _local(iso: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(LOCAL_TZ).replace(tzinfo=None)


def parse_items(raw: list, base: str, courses: dict[int, str] | None = None) -> list[Item]:
    courses = courses or {}
    items: dict[str, Item] = {}
    for p in raw:
        if not isinstance(p, dict):
            continue
        kind = str(p.get("plannable_type") or "")
        plannable = p.get("plannable") or {}
        pid = p.get("plannable_id") or plannable.get("id")
        if not kind or pid is None or kind == "announcement":
            continue
        title = str(plannable.get("title") or plannable.get("name") or "").strip() or "(untitled)"
        when = _local(str(p.get("plannable_date") or plannable.get("due_at") or plannable.get("todo_date") or ""))
        course = courses.get(p.get("course_id")) or str(p.get("context_name") or "").strip()
        url = str(p.get("html_url") or "")
        if url.startswith("/"):
            url = base + url
        subs = p.get("submissions") if isinstance(p.get("submissions"), dict) else {}
        override = p.get("planner_override") if isinstance(p.get("planner_override"), dict) else {}
        status = next((s for s in ("excused", "graded", "missing", "late", "submitted") if subs.get(s)), "")
        done = bool(subs.get("submitted") or subs.get("excused") or subs.get("graded")
                    or override.get("marked_complete"))
        points = plannable.get("points_possible")
        key = f"{kind}-{pid}"
        items[key] = Item(key, kind, title, course, when.isoformat(timespec="minutes") if when else "",
                          url, done, status, float(points) if isinstance(points, (int, float)) else None)
    return sorted(items.values(), key=lambda i: (i.due or "9999", i.title.lower()))


# ---- the synced snapshot in the vault ---------------------------------------------

@dataclass
class Snapshot:
    synced: str = ""  # ISO time of the last good sync
    items: list[Item] = field(default_factory=list)
    added: list[str] = field(default_factory=list)  # item keys already put on a task list

    @property
    def synced_at(self) -> datetime | None:
        try:
            return datetime.fromisoformat(self.synced) if self.synced else None
        except ValueError:
            return None


def load_snapshot(vault: Path) -> Snapshot:
    try:
        raw = json.loads((vault / SNAPSHOT).read_text(encoding="utf-8"))
        items = [Item(**{k: v for k, v in i.items() if k in Item.__dataclass_fields__}) for i in raw.get("items", [])]
        return Snapshot(str(raw.get("synced", "")), items, [str(k) for k in raw.get("added", [])])
    except (OSError, ValueError, TypeError, AttributeError):
        return Snapshot()


def save_snapshot(vault: Path, snap: Snapshot) -> None:
    atomic_write_json(vault / SNAPSHOT, {"synced": snap.synced, "items": [asdict(i) for i in snap.items],
                                         "added": snap.added})


# ---- sync -------------------------------------------------------------------------

@dataclass
class SyncResult:
    items: int = 0
    added: list[str] = field(default_factory=list)  # task texts added today
    ticked: list[str] = field(default_factory=list)  # task texts marked done


def apply_items(vault: Path, items: list[Item], today: date, now: datetime | None = None) -> SyncResult:
    """Update today's task list from fresh items and save the snapshot. No network."""
    snap = load_snapshot(vault)
    added = set(snap.added)
    store = TaskStore(vault)
    tasks = store.load(today, today)  # first, so carry-over from yesterday still happens
    by_source = {t.source: t for t in tasks if t.source}
    result = SyncResult(items=len(items))
    changed = False
    for item in items:
        if not item.is_task or item.due_day is None:
            continue
        task = by_source.get(item.key)
        if item.done:
            if task and not task.done:
                task.done = True
                result.ticked.append(task.text)
                changed = True
            added.add(item.key)  # finished before we ever listed it: don't add it later
            continue
        if item.key in added or task:
            added.add(item.key)
            continue
        if item.due_day - timedelta(days=LEAD_DAYS) <= today:
            new = Task(item.task_text(), due=item.due_day, source=item.key,
                       priority="high" if item.status == "missing" else "normal")
            tasks.append(new)
            by_source[item.key] = new
            added.add(item.key)
            result.added.append(new.text)
            changed = True
    if changed:
        store.save(today, tasks)
    keys = {i.key for i in items}
    snap.items = items
    snap.added = sorted(added & keys)  # items that left the window can't come back anyway
    snap.synced = (now or datetime.now()).isoformat(timespec="seconds")
    save_snapshot(vault, snap)
    return result


def sync(vault: Path, settings: Settings, today: date | None = None, fetch=None) -> SyncResult:
    fetch = fetch or fetch_json  # looked up at call time so tests can swap it
    if not settings.ready:
        raise CanvasError("Canvas isn't set up yet: add your Canvas address and token.")
    today = today or date.today()
    base = normalize_url(settings.url)
    params = {"start_date": (today - PAST).isoformat(), "end_date": (today + FUTURE).isoformat(), "per_page": 100}
    raw = fetch_all(base, "/api/v1/planner/items", params, settings.token, fetch)
    items = parse_items(raw, base, course_codes(base, settings.token, fetch))
    return apply_items(vault, items, today)


def find_url(vault: Path, key: str) -> str:
    return next((i.url for i in load_snapshot(vault).items if i.key == key), "")
