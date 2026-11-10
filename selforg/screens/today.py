"""The Today tab: tasks on the left; calendar (top) and stocks (bottom) on the right.

TodayView owns the selected day. Panels post DayChanged when the user picks a
new day, and TodayView moves every panel to it.
"""

from __future__ import annotations

from datetime import date, timedelta

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical

from selforg.config import Config
from selforg.core.events import CalendarStore
from selforg.core.stocks import Watchlist
from selforg.core.tasks import TaskStore
from selforg.screens.calendar_panel import CalendarPanel, shift_month
from selforg.screens.messages import DayChanged
from selforg.screens.stocks_panel import StocksPanel
from selforg.screens.task_panel import CheckBox, TaskPanel, TaskRow  # noqa: F401 (re-export)


class TodayView(Horizontal):
    BINDINGS = [
        Binding("left_square_bracket", "shift_day(-1)", "Prev day"),
        Binding("right_square_bracket", "shift_day(1)", "Next day"),
        Binding("left_curly_bracket", "shift_month(-1)", "Prev month", show=False),
        Binding("right_curly_bracket", "shift_month(1)", "Next month", show=False),
        Binding("t", "go_today", "Today"),
        Binding("c", "new_event", "New event"),
    ]

    DEFAULT_CSS = """
    TodayView TaskPanel { width: 40%; padding: 0 1; border-right: solid $panel-lighten-2; }
    TodayView #right { width: 1fr; }
    TodayView CalendarPanel { height: 2fr; padding: 0 1; }
    TodayView StocksPanel { height: 1fr; min-height: 8; padding: 0 1; }
    """

    def __init__(self, config: Config, **kwargs):
        super().__init__(**kwargs)
        self.config = config
        self.day = date.today()

    def compose(self) -> ComposeResult:
        vault = self.config.vault
        yield TaskPanel(TaskStore(vault), self.day)
        with Vertical(id="right"):
            yield CalendarPanel(CalendarStore(vault), self.day)
            yield StocksPanel(Watchlist(vault), self.config.stock_refresh_seconds)

    async def set_day(self, day: date) -> None:
        self.day = day
        await self.query_one(TaskPanel).set_day(day)
        await self.query_one(CalendarPanel).set_day(day)

    async def on_day_changed(self, message: DayChanged) -> None:
        message.stop()
        await self.set_day(message.day)

    async def action_shift_day(self, delta: int) -> None:
        await self.set_day(self.day + timedelta(days=delta))

    async def action_shift_month(self, delta: int) -> None:
        await self.set_day(shift_month(self.day, delta))

    async def action_go_today(self) -> None:
        await self.set_day(date.today())

    def action_new_event(self) -> None:
        self.query_one(CalendarPanel).action_new_event()
