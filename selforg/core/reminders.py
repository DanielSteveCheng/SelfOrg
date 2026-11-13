"""What to notify about, and when (pure logic; the app sends them).

- Events: `lead` minutes before each timed event today (incl. Google/Outlook ones).
- Tasks: once a day at `task_time` (or the first check after it): what's due today + overdue.
- Weekly review: Sunday from 6 pm, once per week.

Each reminder has a key; keys already sent are skipped, so restarting the app never
repeats a notification. The sent keys live in ~/.selforg/state.json (per computer).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from selforg.core import state
from selforg.core.events import Event
from selforg.core.tasks import Task

STATE_KEY = "notified"


@dataclass
class Reminder:
    key: str
    title: str
    message: str


def parse_time(text: str, default: time = time(8)) -> time:
    try:
        h, m = str(text).strip().split(":")
        return time(int(h), int(m))
    except (ValueError, AttributeError):
        return default


def due_reminders(now: datetime, events_today: list[Event], due_today: list[Task], overdue: list[Task],
                  lead_minutes: int = 10, task_time: time = time(8), sent: set[str] | None = None) -> list[Reminder]:
    sent = sent or set()
    today = now.date()
    out: list[Reminder] = []
    for e in events_today:
        if e.start is None or e.day != today:
            continue
        starts = datetime.combine(today, e.start)
        if timedelta(0) <= starts - now <= timedelta(minutes=lead_minutes):
            key = f"event:{today}:{e.start:%H%M}:{e.title}"
            if key not in sent:
                mins = max(0, round((starts - now).total_seconds() / 60))
                when = "now" if mins == 0 else f"in {mins} min"
                where = f" · {e.location}" if e.location else ""
                out.append(Reminder(key, f"{e.title} {when}", f"{e.time_label()}{where}"))
    if (due_today or overdue) and now.time() >= task_time:
        key = f"tasks:{today}"
        if key not in sent:
            parts = []
            if due_today:
                names = ", ".join(t.text for t in due_today[:3]) + (" …" if len(due_today) > 3 else "")
                parts.append(f"Due today: {names}")
            if overdue:
                parts.append(f"{len(overdue)} overdue")
            n = len(due_today)
            out.append(Reminder(key, f"{n} task{'s' if n != 1 else ''} due today" if n else "Overdue tasks",
                                " · ".join(parts)))
    if now.weekday() == 6 and now.hour >= 18:
        key = f"weekly:{now.isocalendar().year}-W{now.isocalendar().week}"
        if key not in sent:
            out.append(Reminder(key, "Time for your weekly review",
                                "Open SelfOrg → Today → Review to see your week and plan the next one."))
    return out


def load_sent(today: date) -> set[str]:
    """Keys already notified (only the last few days are kept)."""
    keep_after = today - timedelta(days=8)
    sent = set()
    for key in state.load_state().get(STATE_KEY, []):
        parts = key.split(":")
        try:
            day = date.fromisoformat(parts[1]) if parts[0] in ("event", "tasks") else today
        except (IndexError, ValueError):
            continue
        if day >= keep_after:
            sent.add(key)
    return sent


def mark_sent(keys: list[str], today: date) -> None:
    sent = load_sent(today) | set(keys)
    state.save_state(STATE_KEY, sorted(sent))
