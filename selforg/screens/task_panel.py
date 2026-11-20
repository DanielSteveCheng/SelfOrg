from __future__ import annotations

import webbrowser
from datetime import date, datetime, timedelta

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Input, Label, ListItem, ListView, Static

from selforg.core import canvas
from selforg.core.tasks import PRIORITIES, Task, TaskStore, parse_text
from selforg.screens.messages import TasksChanged
from selforg.screens.toolbar import Toolbar, ToolbarHost

CANVAS_EVERY = timedelta(minutes=30)  # background Canvas sync
CANVAS_STALE = timedelta(minutes=15)  # on startup, sync if the last one is older than this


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
    if task.source:
        line.append("  ◆Canvas", style="dim cyan")
    if task.due:
        overdue = not task.done and task.due < today
        label = "today" if task.due == today else task.due.strftime("%b %d")
        line.append(f"  due {label}", style="bold red" if overdue else "cyan")
    if task.items:  # its checklist (ticked and edited in the desktop app, or in the day's file)
        ticked = sum(i.done for i in task.items)
        line.append(f"  ☑ {ticked}/{len(task.items)}", style="green" if ticked == len(task.items) else "dim")
        for item in task.items:
            line.append("\n      ")
            line.append("[x] " if item.done else "[ ] ", style="green" if item.done else "dim")
            line.append(item.text, style="dim strike" if item.done or task.done else "")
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
        Binding("i", "canvas", "Canvas"),
        Binding("o", "open_canvas", "Open in Canvas", show=False),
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
        self.canvas_syncing = False
        self.canvas_error = ""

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
            ("Canvas", "canvas", "Canvas: assignments from your professors (i). o opens the selected one in Canvas", "Cv"),
        )
        yield Input(placeholder="Add a task…  (!high / !low, due:tomorrow) then Enter", id="new-task")
        yield ListView(id="tasks")

    async def on_mount(self) -> None:
        await self.reload()
        self.query_one(ListView).focus()
        self.start_canvas_sync()
        self.set_interval(CANVAS_EVERY.total_seconds(), lambda: self.start_canvas_sync(force=True))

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

    # ---- Canvas -----------------------------------------------------------

    def start_canvas_sync(self, force: bool = False, on_done=None) -> None:
        """Download Canvas assignments in the background (only if set up, and stale unless force)."""
        settings = canvas.load_settings()
        vault = self.store.dir.parent
        if not settings.ready or self.canvas_syncing:
            if on_done:
                on_done()
            return
        last = canvas.load_snapshot(vault).synced_at
        if not force and last and datetime.now() - last < CANVAS_STALE:
            return
        self.canvas_syncing = True
        self._canvas_sync(vault, settings, on_done)

    @work(thread=True, group="canvas-sync", exclusive=True)
    def _canvas_sync(self, vault, settings, on_done) -> None:
        try:
            result, error = canvas.sync(vault, settings), ""
        except canvas.CanvasError as err:
            result, error = None, str(err)
        except Exception as err:  # never let a sync problem crash the app
            result, error = None, f"{err.__class__.__name__}: {err}"
        self.app.call_from_thread(self._canvas_synced, result, error, on_done)

    async def _canvas_synced(self, result, error: str, on_done) -> None:
        self.canvas_syncing = False
        self.canvas_error = error
        if error:
            self.app.notify(f"Canvas: {error}", severity="warning", timeout=8)
        elif result and (result.added or result.ticked):
            parts = []
            if result.added:
                parts.append(f"added {len(result.added)} task{'s' * (len(result.added) != 1)}")
            if result.ticked:
                parts.append(f"ticked {len(result.ticked)} submitted")
            self.app.notify("Canvas: " + ", ".join(parts), timeout=6)
        if result:
            self.app.refresh_views() if hasattr(self.app, "refresh_views") else await self.reload()
        if on_done:
            try:
                on_done()
            except Exception:
                pass  # the window that asked may have closed

    def action_canvas(self) -> None:
        from selforg.screens.canvas import CanvasDialog
        self.app.push_screen(CanvasDialog(self))

    def action_open_canvas(self) -> None:
        i = self._selected()
        if i is None or not self.tasks[i].source:
            self.app.notify("That task isn't from Canvas.")
            return
        if url := canvas.find_url(self.store.dir.parent, self.tasks[i].source):
            webbrowser.open(url)
        else:
            self.app.notify("No Canvas link for that task (sync again).")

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
