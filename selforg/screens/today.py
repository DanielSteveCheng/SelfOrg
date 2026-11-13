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
from selforg.screens.greeting import GreetingHeader
from selforg.screens.messages import DayChanged, TasksChanged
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
        Binding("w", "toggle_radar", "Radar"),
        Binding("v", "cycle_view", "Day/Week/Month"),
        # Dev mode only (selforg --dev): preview the weather animations.
        Binding("f7", "dev_cycle(-1)", "Prev anim"),
        Binding("f8", "dev_cycle(1)", "Next anim"),
        Binding("f9", "dev_live", "Live anim"),
    ]

    def check_action(self, action: str, parameters) -> bool | None:
        if action.startswith("dev_"):
            return getattr(self.app, "dev_mode", False)  # hidden from the footer otherwise
        return True

    DEFAULT_CSS = """
    TodayView #left { width: 40%; border-right: solid $panel-lighten-2; }
    TodayView TaskPanel { height: 1fr; padding: 0 1; }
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
        tasks = TaskStore(vault)
        cfg = self.config
        with Vertical(id="left"):
            yield GreetingHeader(cfg.name, cfg.weather_location, cfg.temperature_unit,
                                 cfg.weather_refresh_minutes, animations_dir=vault / "_animations",
                                 dev=getattr(self.app, "dev_mode", False))
            yield TaskPanel(tasks, self.day)
        with Vertical(id="right"):
            yield CalendarPanel(CalendarStore(vault), tasks, self.day)
            yield StocksPanel(Watchlist(vault), self.config.stock_refresh_seconds)

    async def set_day(self, day: date) -> None:
        self.day = day
        await self.query_one(TaskPanel).set_day(day)
        await self.query_one(CalendarPanel).set_day(day)

    async def on_day_changed(self, message: DayChanged) -> None:
        message.stop()
        await self.set_day(message.day)

    def on_tasks_changed(self, message: TasksChanged) -> None:
        message.stop()
        calendars = self.query(CalendarPanel)  # may not be mounted yet during startup
        if calendars and calendars.first().is_mounted:
            # Redraw everything: task dots and due dates can change in any view.
            self.call_later(calendars.first().refresh_view)

    async def action_shift_day(self, delta: int) -> None:
        await self.set_day(self.day + timedelta(days=delta))

    async def action_shift_month(self, delta: int) -> None:
        await self.set_day(shift_month(self.day, delta))

    async def action_go_today(self) -> None:
        await self.set_day(date.today())

    def action_new_event(self) -> None:
        self.query_one(CalendarPanel).action_new_event()

    async def action_cycle_view(self) -> None:
        await self.query_one(CalendarPanel).action_cycle_view()

    def action_toggle_radar(self) -> None:
        self.query_one(GreetingHeader).toggle_radar()

    def action_dev_cycle(self, delta: int) -> None:
        self.query_one(GreetingHeader).action_dev_cycle(delta)

    def action_dev_live(self) -> None:
        self.query_one(GreetingHeader).action_dev_live()
