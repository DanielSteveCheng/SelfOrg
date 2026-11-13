from __future__ import annotations

from datetime import date

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Input, Label, ListItem, ListView, Static

from selforg.core.tasks import PRIORITIES, Task, TaskStore, parse_text
from selforg.screens.messages import TasksChanged
from selforg.screens.toolbar import Toolbar, ToolbarHost


def render_task(task: Task, today: date) -> Text:
    line = Text()
    if task.priority == "high":
        line.append("!! ", style="bold red")
    elif task.priority == "low":
        line.append("·  ", style="dim")
    else:
        line.append("   ")
    style = "dim strike" if task.done else ("dim" if task.priority == "low" else "")
    line.append(task.text, style=style)
    if task.due:
        overdue = not task.done and task.due < today
        label = "today" if task.due == today else task.due.strftime("%b %d")
        line.append(f"  due {label}", style="bold red" if overdue else "cyan")
    return line


class CheckBox(Static):
    """The clickable [ ] / [x] at the start of a task row."""

    def on_click(self, event) -> None:
        event.stop()
        row = self.parent.parent
        self.post_message(TaskRow.Toggle(row))


class TaskRow(ListItem):
    class Toggle(Message):
        def __init__(self, row: "TaskRow"):
            super().__init__()
            self.row = row

    class Edit(Message):
        def __init__(self, row: "TaskRow"):
            super().__init__()
            self.row = row

    DEFAULT_CSS = """
    TaskRow Horizontal { height: auto; }
    TaskRow CheckBox { width: 4; }
    TaskRow CheckBox:hover { background: $accent 40%; }
    TaskRow Label { width: 1fr; }
    """

    def __init__(self, task: Task, today: date):
        super().__init__()
        self.task_item = task
        self.today = today

    def compose(self) -> ComposeResult:
        with Horizontal():
            box = CheckBox(Text("[x]", style="green") if self.task_item.done else Text("[ ]"))
            box.tooltip = "Click to mark done / not done"
            yield box
            yield Label(render_task(self.task_item, self.today))

    def on_click(self, event) -> None:
        if event.chain == 2:
            self.post_message(TaskRow.Edit(self))


class TaskPanel(ToolbarHost, Vertical):
    """Left side of the Today tab: the to-do list for the selected day."""

    BINDINGS = [
        Binding("space", "toggle", "Done"),
        Binding("a", "focus_input", "Add"),
        Binding("e", "edit", "Edit"),
        Binding("d", "delete", "Delete"),
        Binding("p", "cycle_priority", "Priority"),
        Binding("shift+up", "move(-1)", "Move up"),
        Binding("shift+down", "move(1)", "Move down"),
    ]

    DEFAULT_CSS = """
    TaskPanel #day-title { text-style: bold; padding: 1 0 0 0; }
    TaskPanel ListView { height: 1fr; margin-top: 1; }
    """

    def __init__(self, store: TaskStore, day: date, **kwargs):
        super().__init__(**kwargs)
        self.store = store
        self.day = day
        self.tasks: list[Task] = []
        self.editing: int | None = None

    def compose(self) -> ComposeResult:
        yield Static(id="day-title")
        yield Toolbar(
            ("+ Add", "focus_input", "Add a task (a)", "+"),
            ("Done", "toggle", "Mark selected done / not done (space), or click its [ ]", "✓"),
            ("Edit", "edit", "Edit selected task (e), or double-click it", "Edit"),
            ("Priority", "cycle_priority", "Cycle priority (p)", "!"),
            ("Up", "move(-1)", "Move up (shift+up)", "↑"),
            ("Down", "move(1)", "Move down (shift+down)", "↓"),
            ("Delete", "delete", "Delete selected task (d)", "Del"),
            ("Review", "weekly_review", "Weekly review: Claude sums up your week and plans the next one", "Rev"),
        )
        yield Input(placeholder="Add a task…  (!high / !low, due:tomorrow) then Enter", id="new-task")
        yield ListView(id="tasks")

    async def on_mount(self) -> None:
        await self.reload()
        self.query_one(ListView).focus()

    async def set_day(self, day: date) -> None:
        if day != self.day:
            self.editing = None
            self.day = day
            await self.reload()

    # ---- data -------------------------------------------------------------

    async def reload(self) -> None:
        self.tasks = self.store.load(self.day)
        await self.refresh_list(0)

    def persist(self) -> None:
        self.store.save(self.day, self.tasks)

    async def refresh_list(self, index: int | None = None) -> None:
        lv = self.query_one(ListView)
        keep = lv.index if index is None else index
        today = date.today()
        await lv.clear()
        await lv.extend(TaskRow(t, today) for t in self.tasks)
        if self.tasks:
            lv.index = max(0, min(keep or 0, len(self.tasks) - 1))
        done = sum(t.done for t in self.tasks)
        when = "Today" if self.day == today else self.day.strftime("%A")
        self.query_one("#day-title", Static).update(
            f"Tasks · {when}, {self.day.strftime('%b %d')}   {done}/{len(self.tasks)} done"
        )
        self.post_message(TasksChanged())

    def _selected(self) -> int | None:
        idx = self.query_one(ListView).index
        return idx if idx is not None and 0 <= idx < len(self.tasks) else None

    # ---- mouse ------------------------------------------------------------

    def _row_index(self, row: TaskRow) -> int | None:
        lv = self.query_one(ListView)
        children = list(lv.children)
        return children.index(row) if row in children else None

    async def on_task_row_toggle(self, message: TaskRow.Toggle) -> None:
        if (i := self._row_index(message.row)) is not None:
            self.query_one(ListView).index = i
            await self.action_toggle()

    def on_task_row_edit(self, message: TaskRow.Edit) -> None:
        if (i := self._row_index(message.row)) is not None:
            self.query_one(ListView).index = i
            self.action_edit()

    # ---- input ------------------------------------------------------------

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        raw = event.value.strip()
        event.input.value = ""
        if not raw:
            return
        new = parse_text(raw, self.day)
        if self.editing is not None:
            old = self.tasks[self.editing]
            new.done = old.done
            self.tasks[self.editing] = new
            target, self.editing = self.editing, None
            self.persist()
            await self.refresh_list(target)
            self.query_one(ListView).focus()
        else:
            self.tasks.append(new)
            self.persist()
            await self.refresh_list(len(self.tasks) - 1)

    def on_key(self, event) -> None:
        inp = self.query_one(Input)
        if event.key == "escape" and inp.has_focus:
            self.editing = None
            inp.value = ""
            self.query_one(ListView).focus()
            event.stop()

    # ---- actions ----------------------------------------------------------

    def action_weekly_review(self) -> None:
        self.app.action_weekly_review()

    def action_focus_input(self) -> None:
        self.editing = None
        self.query_one(Input).focus()

    async def action_toggle(self) -> None:
        if (i := self._selected()) is not None:
            self.tasks[i].done = not self.tasks[i].done
            self.persist()
            await self.refresh_list(i)

    def action_edit(self) -> None:
        if (i := self._selected()) is not None:
            self.editing = i
            inp = self.query_one(Input)
            inp.value = self.tasks[i].body()
            inp.focus()

    async def action_delete(self) -> None:
        if (i := self._selected()) is not None:
            del self.tasks[i]
            self.persist()
            await self.refresh_list(i)

    async def action_cycle_priority(self) -> None:
        if (i := self._selected()) is not None:
            t = self.tasks[i]
            t.priority = PRIORITIES[(PRIORITIES.index(t.priority) + 1) % len(PRIORITIES)]
            self.persist()
            await self.refresh_list(i)

    async def action_move(self, delta: int) -> None:
        i = self._selected()
        if i is None or not (0 <= i + delta < len(self.tasks)):
            return
        self.tasks[i], self.tasks[i + delta] = self.tasks[i + delta], self.tasks[i]
        self.persist()
        await self.refresh_list(i + delta)
