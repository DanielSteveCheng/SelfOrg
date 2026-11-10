from __future__ import annotations

from datetime import date

from textual.message import Message


class DayChanged(Message):
    """A panel on the Today tab wants to show a different day.

    TodayView handles it and moves every panel to that day, so the task list
    and calendar always show the same date.
    """

    def __init__(self, day: date):
        super().__init__()
        self.day = day


class TasksChanged(Message):
    """The task list was saved or reloaded, so the calendar's task dots need redrawing."""
