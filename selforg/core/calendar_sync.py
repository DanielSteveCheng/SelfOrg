"""Read-only sync of Google Calendar / Outlook calendars into the SelfOrg calendar.

Both services give each calendar a private "secret iCal address" (an .ics link). Anyone with that
link can read the whole calendar, so it's a secret: it's kept in this computer's keychain
(core/keychain.py, `calendar-url:<id>`), never in the vault. The list of calendars syncs with the
vault; on another computer you paste each address once ("address needed on this computer"):

    <vault>/_calendar/feeds.json              [{"id", "name", "url": "", "color", "enabled", "file"}]
    <vault>/_calendar/_imported/<id>.md       expanded events (same line format as your own)
    <vault>/_calendar/files/<id>.ics          an .ics *file* you imported (e.g. a class schedule
                                              downloaded from the school's student system)

An imported file works like a subscription that never changes: read-only, synced to your other
computers with the vault, and replaced by importing a newer file under the same name.

Syncing downloads each calendar, expands repeating events (RRULE / EXDATE /
moved occurrences, any time zone incl. Outlook's Windows names) into individual
days between SYNC_PAST and SYNC_FUTURE, converts times to this computer's time
zone, and rewrites the cache file. If a download fails, the last good copy stays.

Two-way sync (creating events in Google/Outlook from the app) needs OAuth app
registrations and isn't implemented; see the README.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from selforg.core import keychain, net, state
from selforg.core.events import DEFAULT_COLOR, EVENT_COLORS, Event
from selforg.core.files import atomic_write, atomic_write_bytes, atomic_write_json, read_json

FEEDS_FILE = Path("_calendar") / "feeds.json"
IMPORT_DIR = Path("_calendar") / "_imported"
SYNCED_KEY = "calendar_synced"  # state.json: {feed id: when this computer last synced it}
SYNC_PAST = timedelta(days=90)
SYNC_FUTURE = timedelta(days=400)
_HEADERS = {"User-Agent": "SelfOrg calendar sync"}
_SYNCED_RE = re.compile(r"<!-- synced (\S+) · (\d+) events -->")


class SyncError(RuntimeError):
    pass


FILES_DIR = Path("_calendar") / "files"
MAX_ICS_BYTES = 20 * 1024 * 1024


@dataclass
class Feed:
    id: str
    name: str
    url: str  # from this computer's keychain; "" for an imported file or one not set up here yet
    color: str = "blue"
    enabled: bool = True
    file: str = ""  # an imported .ics, relative to the vault (e.g. "_calendar/files/x.ics")


# ---- the list of subscribed calendars ---------------------------------------------

def _secret(feed_id: str) -> str:
    return f"calendar-url:{feed_id}"


def load_feeds(vault_root: Path) -> list[Feed]:
    path = vault_root / FEEDS_FILE
    raw = read_json(path, [])
    feeds, moved = [], False
    for item in raw if isinstance(raw, list) else []:
        try:
            feed = Feed(str(item["id"]), str(item["name"]), "",
                        item.get("color", "blue") if item.get("color") in EVENT_COLORS else "blue",
                        bool(item.get("enabled", True)), str(item.get("file", "")))
        except (KeyError, TypeError):
            continue
        if not feed.file:
            if old := str(item.get("url") or ""):  # saved before the keychain: move it there, out of the vault
                keychain.put(_secret(feed.id), old)
                moved = True
            feed.url = keychain.get(_secret(feed.id))
        feeds.append(feed)
    if moved:
        save_feeds(vault_root, feeds)
    return feeds


def save_feeds(vault_root: Path, feeds: list[Feed]) -> None:
    """Saves the list; the addresses stay in the keychain (set_url), never in the vault."""
    atomic_write_json(vault_root / FEEDS_FILE, [asdict(f) | {"url": ""} for f in feeds])


def set_url(vault_root: Path, feed_id: str, url: str) -> Feed:
    """Give a subscribed calendar its secret address on this computer."""
    feeds = load_feeds(vault_root)
    feed = next((f for f in feeds if f.id == feed_id and not f.file), None)
    if feed is None:
        raise SyncError("No such subscribed calendar.")
    url = normalize_url(url)
    if any(f.url == url for f in feeds if f.id != feed_id):
        raise SyncError("That address belongs to another calendar here.")
    keychain.put(_secret(feed_id), url)
    feed.url = url
    return feed


def normalize_url(url: str) -> str:
    url = url.strip().strip("\"'")
    if url.lower().startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    if not re.match(r"^https?://", url, re.I):
        raise SyncError("That doesn't look like a calendar link. It should start with https:// or webcal://")
    return url


def add_feed(vault_root: Path, name: str, url: str, color: str = "blue") -> Feed:
    name = name.strip() or "Calendar"
    url = normalize_url(url)
    feeds = load_feeds(vault_root)
    if any(f.url and f.url == url for f in feeds):
        raise SyncError("That calendar is already added.")
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "calendar"
    feed = Feed(f"{slug}-{hashlib.sha1(url.encode()).hexdigest()[:6]}", name, url,
                color if color in EVENT_COLORS else "blue")
    keychain.put(_secret(feed.id), url)
    save_feeds(vault_root, feeds + [feed])
    return feed


def import_file(vault_root: Path, name: str, data: bytes, color: str = "blue",
                today: date | None = None) -> tuple[Feed, int]:
    """Add a calendar from an .ics file (or replace the file of the imported calendar with this
    name). Keeps a copy in the vault and shows its events right away. Returns (feed, events)."""
    if len(data) > MAX_ICS_BYTES:
        raise SyncError("That file is too large (over 20 MB)")
    if b"BEGIN:VCALENDAR" not in data[:2000].upper():
        raise SyncError("That isn't a calendar file (.ics).")
    name = name.strip() or "Class schedule"
    feeds = load_feeds(vault_root)
    old = next((f for f in feeds if f.file and f.name.casefold() == name.casefold()), None)
    if old:
        feed = old
    else:
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "calendar"
        feed = Feed(f"{slug}-{hashlib.sha1(data).hexdigest()[:6]}", name, "",
                    color if color in EVENT_COLORS else "blue")
    feed.file = (FILES_DIR / f"{feed.id}.ics").as_posix()
    # Check it parses before keeping it (raises SyncError with the reason).
    parse_events(data, feed, (today or date.today()) - SYNC_PAST, (today or date.today()) + SYNC_FUTURE)
    atomic_write_bytes(vault_root / feed.file, data)
    save_feeds(vault_root, feeds if old else feeds + [feed])
    return feed, sync_feed(vault_root, feed, today)


def remove_feed(vault_root: Path, feed_id: str) -> None:
    feed = next((f for f in load_feeds(vault_root) if f.id == feed_id), None)
    save_feeds(vault_root, [f for f in load_feeds(vault_root) if f.id != feed_id])
    keychain.put(_secret(feed_id), "")  # (the address is only a link; the calendar itself stays in Google / Outlook)
    if feed and feed.file and (vault_root / feed.file).exists():
        from selforg.core.vault import Vault
        Vault(vault_root).trash(vault_root / feed.file)  # restorable from the Trash
    cache = vault_root / IMPORT_DIR / f"{feed_id}.md"
    if cache.exists():
        cache.unlink()  # derived data: the events still live in Google / Outlook


def update_feed(vault_root: Path, feed: Feed) -> None:
    save_feeds(vault_root, [feed if f.id == feed.id else f for f in load_feeds(vault_root)])


def last_synced(vault_root: Path, feed_id: str) -> tuple[datetime | None, int]:
    """(when it last synced successfully, how many events) from the cache header."""
    path = vault_root / IMPORT_DIR / f"{feed_id}.md"
    try:
        with path.open(encoding="utf-8") as f:
            m = _SYNCED_RE.search(f.readline())
    except OSError:
        return None, 0
    if not m:
        return None, 0
    try:
        when, count = datetime.fromisoformat(m.group(1)), int(m.group(2))
    except ValueError:
        return None, 0
    # The header is the last *change* (from any computer); state.json has this computer's last sync.
    mine = state.load_state().get(SYNCED_KEY)
    try:
        mine = datetime.fromisoformat(mine[feed_id]) if isinstance(mine, dict) and feed_id in mine else None
    except (TypeError, ValueError):
        mine = None
    return (max(when, mine) if mine else when), count


# ---- download + parse ---------------------------------------------------------------

def fetch_ics(url: str, timeout: float = 20) -> bytes:
    try:
        data = net.get(normalize_url(url), timeout=timeout, headers=_HEADERS, max_bytes=MAX_ICS_BYTES).body
    except net.HttpError as err:
        if err.status in (401, 403, 404):
            raise SyncError(f"The calendar link was refused (HTTP {err.status}). It may have been reset; "
                            "copy the secret iCal address again.") from None
        if err.status:
            raise SyncError(f"The calendar server returned HTTP {err.status}") from None
        if err.reason:
            raise SyncError(f"Couldn't reach the calendar (offline?): {err.reason}") from None
        raise SyncError("That calendar is too large (over 20 MB)") from None
    if b"BEGIN:VCALENDAR" not in data[:2000].upper():
        raise SyncError("That link didn't return a calendar. Use the *iCal / ICS* address, not the web page link.")
    return data


LOCAL_TZ = None  # None = this computer's time zone (tests pin it)


def _local(dt: datetime) -> datetime:
    """Aware -> this computer's local time (naive). Floating times are kept as-is."""
    return dt.astimezone(LOCAL_TZ).replace(tzinfo=None) if dt.tzinfo else dt


_WEEKDAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def _skip_off_pattern_starts(cal) -> None:
    """Class-schedule exports (PeopleSoft and others) start every class on the first day of term and
    give the real days in the rule, e.g. DTSTART Monday + RRULE BYDAY=TU,TH. The iCalendar standard
    counts DTSTART as a meeting anyway, which puts a phantom Monday class in week one. When a weekly
    rule lists its days and DTSTART isn't one of them, that first date is excluded."""
    for ev in cal.walk("VEVENT"):
        rule, start = ev.get("RRULE"), ev.get("DTSTART")
        if not rule or start is None or ev.get("RDATE"):
            continue
        rules = rule if isinstance(rule, list) else [rule]
        if any(str((r.get("FREQ") or [""])[0]).upper() != "WEEKLY" or not r.get("BYDAY") for r in rules):
            continue
        days = {re.sub(r"^[+-]?\d*", "", str(d)).upper() for r in rules for d in r.get("BYDAY")}
        first = start.dt
        if _WEEKDAYS[first.weekday()] in days:
            continue
        ev.add("EXDATE", first)


def _is_untimed(ev) -> bool:
    """A meeting with a date but no time (DTSTART at midnight and no length), as student systems
    export classes you're enrolled in but that have no set time (lessons "by arrangement")."""
    start, end = ev.get("DTSTART"), ev.get("DTEND")
    if start is None:
        return False
    if not isinstance(start.dt, datetime):  # a plain date: all-day, unless it lasts zero days
        return end is not None and end.dt == start.dt
    if start.dt.time() != time(0):
        return False
    return (end is None and not ev.get("DURATION")) or (end is not None and end.dt == start.dt)


def _day_of(d) -> date:
    return d.date() if isinstance(d, datetime) else d


@dataclass
class Untimed:
    """An enrolled class with no meeting time in the file. The student adds its time by hand."""
    title: str
    description: str
    location: str
    first: str  # YYYY-MM-DD
    until: str  # YYYY-MM-DD, or "" when it doesn't repeat
    days: list[str]  # weekdays from the rule, e.g. ["MO"] ([] = not said)


_untimed_cache: dict[Path, tuple[float, list[Untimed]]] = {}


def untimed_in_file(path: Path) -> list[Untimed]:
    """untimed_classes() of an imported file, re-read only when the file changes."""
    try:
        mtime = path.stat().st_mtime
        cached = _untimed_cache.get(path)
        if cached and cached[0] == mtime:
            return cached[1]
        found = untimed_classes(path.read_bytes())
    except OSError:
        return []
    _untimed_cache[path] = (mtime, found)
    return found


def untimed_classes(ics: bytes) -> list[Untimed]:
    """The classes in a schedule file that have no set time (they're left off the calendar)."""
    import icalendar

    try:
        cal = icalendar.Calendar.from_ical(ics)
    except Exception:  # parse_events reports bad files
        return []
    out: list[Untimed] = []
    for ev in cal.walk("VEVENT"):
        if not _is_untimed(ev) or str(ev.get("STATUS", "")).upper() == "CANCELLED":
            continue
        rule = ev.get("RRULE")
        rule = (rule[0] if isinstance(rule, list) else rule) if rule else None
        until = ""
        if rule and rule.get("UNTIL"):
            u = rule["UNTIL"][0]
            until = (u.date() if isinstance(u, datetime) else u).isoformat()
        days = [re.sub(r"^[+-]?\d*", "", str(d)).upper() for d in (rule.get("BYDAY") or [])] if rule else []
        out.append(Untimed(
            title=" ".join(str(ev.get("SUMMARY", "") or "(no title)").split()),
            description=" ".join(str(ev.get("DESCRIPTION", "") or "").split()).title(),
            location=" ".join(str(ev.get("LOCATION", "") or "").split()),
            first=_day_of(ev["DTSTART"].dt).isoformat(), until=until, days=days))
    return out


def parse_events(ics: bytes, feed: Feed, start: date, end: date) -> list[Event]:
    import icalendar
    import recurring_ical_events

    try:
        cal = icalendar.Calendar.from_ical(ics)
        _skip_off_pattern_starts(cal)
        occurrences = recurring_ical_events.of(cal, skip_bad_series=True).between(start, end)
    except Exception as err:  # malformed feeds
        raise SyncError(f"Couldn't read that calendar: {err}") from None
    events: list[Event] = []
    for occ in occurrences:
        if str(occ.get("STATUS", "")).upper() == "CANCELLED":
            continue
        if _is_untimed(occ):  # a class with no set time: listed by untimed_classes() instead
            continue
        title = " ".join(str(occ.get("SUMMARY", "") or "(no title)").split()) or "(no title)"
        location = " ".join(str(occ.get("LOCATION", "") or "").split())
        s = occ["DTSTART"].dt
        e = occ["DTEND"].dt if occ.get("DTEND") else None
        if e is None and occ.get("DURATION"):
            e = s + occ["DURATION"].dt
        base = dict(title=title, location=location, color=feed.color, feed=feed.id)
        if not isinstance(s, datetime):  # all-day (DTEND is exclusive)
            last = (e - timedelta(days=1)) if isinstance(e, date) and not isinstance(e, datetime) and e > s else s
            day = s
            while day <= last:
                events.append(Event(day, **base))
                day += timedelta(days=1)
            continue
        s = _local(s)
        e = _local(e) if isinstance(e, datetime) else None
        if e is None or e <= s:
            events.append(Event(s.date(), start=s.time().replace(second=0, microsecond=0), **base))
            continue
        # Split events that run past midnight into one piece per day.
        day = s.date()
        while day <= e.date():
            first, last_day = day == s.date(), day == e.date()
            if last_day and e.time() == time(0) and not first:
                break
            if not first and not last_day:
                events.append(Event(day, **base))  # a full day in the middle: all-day
            else:
                seg_start = s.time() if first else time(0)
                seg_end = e.time() if last_day else time(23, 59)
                if seg_end <= seg_start:
                    seg_end = time(23, 59)
                events.append(Event(day, start=seg_start.replace(second=0, microsecond=0),
                                    end=seg_end.replace(second=0, microsecond=0), **base))
            day += timedelta(days=1)
    return sorted(events, key=lambda ev: ev.sort_key)


def sync_feed(vault_root: Path, feed: Feed, today: date | None = None, fetch=None) -> int:
    """Download one calendar (or read its imported file) and rewrite its cache. Returns the
    number of events."""
    today = today or date.today()
    if feed.file:
        try:
            data = (vault_root / feed.file).read_bytes()
        except OSError:
            raise SyncError("The imported calendar file is missing. Import it again.") from None
    elif not feed.url:
        raise SyncError("Paste this calendar's address on this computer (it isn't synced with the vault).")
    else:
        data = (fetch or fetch_ics)(feed.url)  # (looked up now, so tests and the fakes can replace fetch_ics)
    events = parse_events(data, feed, today - SYNC_PAST, today + SYNC_FUTURE)
    out = vault_root / IMPORT_DIR / f"{feed.id}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now().isoformat(timespec="seconds")
    body = (f"# {feed.name} (read-only copy of a subscribed calendar; edits here are overwritten)\n\n"
            + "".join(e.to_line() + "\n" for e in events))
    try:
        old = out.read_text(encoding="utf-8").split("\n", 1)[1]
    except (OSError, IndexError):
        old = None
    # Rewrite only when something changed: every computer syncs the same calendars, and two of them
    # rewriting the same OneDrive file leave conflict copies (e.g. "<id>-LAPTOP.md").
    if old != body:
        atomic_write(out, f"<!-- synced {now} · {len(events)} events -->\n" + body)
    synced = state.load_state().get(SYNCED_KEY)
    synced = synced if isinstance(synced, dict) else {}
    state.save_state(SYNCED_KEY, {**synced, feed.id: now})  # this computer's last sync
    return len(events)


def sync_all(vault_root: Path, fetch=None) -> dict[str, str | None]:
    """Sync every enabled calendar. Returns {feed id: error message or None}."""
    results: dict[str, str | None] = {}
    for feed in load_feeds(vault_root):
        if not feed.enabled:
            continue
        try:
            sync_feed(vault_root, feed, fetch=fetch)
            results[feed.id] = None
        except SyncError as err:
            results[feed.id] = str(err)
    return results


__all__ = ["DEFAULT_COLOR", "Feed", "SyncError", "add_feed", "fetch_ics", "import_file", "last_synced", "load_feeds",
           "parse_events", "remove_feed", "save_feeds", "set_url", "sync_all", "sync_feed", "update_feed"]
