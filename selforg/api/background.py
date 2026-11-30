"""Work the API does on its own while the desktop app runs (the TUI does the same from
SelfOrgApp.check_reminders, CalendarPanel.start_sync and TaskPanel.start_canvas_sync):

- desktop notifications (events soon, tasks due, the Sunday weekly-review nudge), every 30 s
- subscribed calendars and Canvas: on start if stale (15 min), then every 30 min
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta

from selforg.api.context import Context

REMINDER_EVERY = 30  # seconds
SYNC_EVERY = timedelta(minutes=30)
SYNC_STALE = timedelta(minutes=15)


def check_reminders(ctx: Context, now: datetime | None = None) -> list:
    """Send the notifications that are due. Returns the reminders sent."""
    from selforg.core import notify, reminders

    now = now or datetime.now()
    today = now.date()
    try:
        events = ctx.calendar.on(today)
        due = ctx.tasks.open_due()
    except OSError:
        return []
    overdue = [t for d, tasks in due.items() if d < today for t in tasks]
    todo = reminders.due_reminders(
        now, events, due.get(today, []), overdue, ctx.config.remind_minutes_before,
        reminders.parse_time(ctx.config.task_reminder_time), reminders.load_sent(today))
    if todo:
        reminders.mark_sent([r.key for r in todo], today)
        for r in todo:
            notify.send(r.title, r.message)
    return todo


def calendar_stale(ctx: Context, now: datetime) -> bool:
    from selforg.core import calendar_sync
    for feed in calendar_sync.load_feeds(ctx.root):
        if feed.enabled:
            when, _ = calendar_sync.last_synced(ctx.root, feed.id)
            if when is None or now - when > SYNC_STALE:
                return True
    return False


def canvas_stale(ctx: Context, now: datetime) -> bool:
    from selforg.core import canvas
    if not ctx.config.is_on("canvas") or not canvas.load_settings().ready:
        return False
    last = canvas.load_snapshot(ctx.root).synced_at
    return last is None or now - last > SYNC_STALE


def feed_stale(ctx: Context, now: datetime) -> bool:
    """The Feed looks for new articles once a day (if it's on and has keywords)."""
    from selforg.core import feed
    cfg = feed.load_config(ctx.root)
    if not ctx.config.is_on("feed"):  # turned off in Settings
        return False
    return cfg.daily and bool(cfg.keywords) and feed.is_stale(feed.load_cache(), now)


class Background:
    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="selforg-background")

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        from selforg.api.routes.calendar import start_sync
        from selforg.api.routes.feed import start_refresh as start_feed
        from selforg.api.routes.today import start_canvas_sync

        now = datetime.now()
        if calendar_stale(self.ctx, now):
            start_sync(self.ctx)
        if canvas_stale(self.ctx, now):
            start_canvas_sync(self.ctx)
        if feed_stale(self.ctx, now):
            start_feed(self.ctx)
        next_sync = now + SYNC_EVERY
        first = True
        while not self._stop.wait(5 if first else REMINDER_EVERY):
            first = False
            if self.ctx.config.notifications:
                try:
                    check_reminders(self.ctx)
                except Exception:  # never kill the loop
                    pass
            if datetime.now() >= next_sync:
                next_sync = datetime.now() + SYNC_EVERY
                start_sync(self.ctx)
                from selforg.core import canvas
                if self.ctx.config.is_on("canvas") and canvas.load_settings().ready:
                    start_canvas_sync(self.ctx)
                if feed_stale(self.ctx, datetime.now()):
                    start_feed(self.ctx)
