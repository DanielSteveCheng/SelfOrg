"""Canvas window: connect (address + token), sync, and browse what Canvas says is coming up."""

from __future__ import annotations

import webbrowser
from datetime import date

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label, Static

from selforg.core import canvas
from selforg.screens.dialogs import ConfirmDialog

STATUS_STYLES = {"missing": "bold red", "late": "dark_orange", "graded": "green", "submitted": "green",
                 "excused": "dim"}


class CanvasDialog(ModalScreen):
    """`panel` is the TaskPanel, which runs the sync worker (so it continues if this closes)."""

    DEFAULT_CSS = """
    CanvasDialog { align: center middle; }
    CanvasDialog > Vertical { width: 100; max-width: 96%; height: 90%; padding: 1 2;
                              border: thick $accent; background: $surface; }
    CanvasDialog #cv-title { text-style: bold; }
    CanvasDialog Label { margin-top: 1; color: $text-muted; }
    CanvasDialog #cv-help { color: $text-muted; height: auto; }
    CanvasDialog #cv-status { height: auto; margin-top: 1; }
    CanvasDialog DataTable { height: 1fr; margin-top: 1; }
    CanvasDialog .buttons { height: auto; margin-top: 1; }
    CanvasDialog .buttons Button { margin-right: 1; }
    """
    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("ctrl+s", "save", "Save & sync"),
        Binding("ctrl+r", "sync", "Sync now"),
        Binding("ctrl+o", "open_item", "Open in Canvas"),
    ]

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.vault = panel.store.dir.parent
        self.items: list[canvas.Item] = []

    def compose(self) -> ComposeResult:
        settings = canvas.load_settings()
        with Vertical():
            yield Static("Canvas · assignments from your professors", id="cv-title")
            yield Static(
                "Unfinished assignments due in the next 7 days are added to today's task list once, and "
                "ticked when Canvas says they're submitted. Read-only: nothing is sent to Canvas. "
                "Get a token in Canvas → Account → Settings → [b]+ New Access Token[/b]. It's stored only "
                "on this computer (~/.selforg/canvas.json), not in your synced vault.", id="cv-help")
            yield Label("Canvas address (e.g. school.instructure.com)")
            yield Input(settings.url.removeprefix("https://"), placeholder="school.instructure.com", id="cv-url")
            yield Label("Access token")
            yield Input(settings.token, placeholder="paste your token", password=True, id="cv-token")
            with Horizontal(classes="buttons"):
                yield Button("Save & sync (ctrl+s)", id="save", variant="primary")
                yield Button("Sync now (ctrl+r)", id="sync")
                yield Button("Open in Canvas (ctrl+o)", id="open")
                yield Button("Disconnect", id="disconnect", variant="error")
                yield Button("Close", id="close")
            yield Static(id="cv-status")
            yield DataTable(id="cv-items", cursor_type="row", zebra_stripes=True)

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns("Due", "Course", "Item", "Status")
        self.refresh_items()
        self.query_one("#cv-url" if not canvas.load_settings().ready else DataTable).focus()

    # ---- display ----------------------------------------------------------

    def refresh_items(self) -> None:
        snap = canvas.load_snapshot(self.vault)
        today = date.today()
        self.items = [i for i in snap.items if i.due_day is None or i.due_day >= today or not i.done]
        table = self.query_one(DataTable)
        table.clear()
        for item in self.items:
            due = Text(item.due_label() or "no date")
            if item.due_day and item.due_day < today and not item.done:
                due.stylize("bold red")
            status = item.status or ("done" if item.done else "")
            table.add_row(due, item.course, Text(item.title, style="dim strike" if item.done else ""),
                          Text(status, style=STATUS_STYLES.get(status, "")))
        status = Text()
        if self.panel.canvas_syncing:
            status.append("Syncing…", style="yellow")
        elif self.panel.canvas_error:
            status.append(self.panel.canvas_error, style="bold red")
        elif when := snap.synced_at:
            status.append(f"Last synced {when:%b %d %I:%M %p}".replace(" 0", " ") + f" · {len(snap.items)} items",
                          style="green")
        else:
            status.append("Not synced yet.", style="dim")
        self.query_one("#cv-status", Static).update(status)

    # ---- actions ----------------------------------------------------------

    def _settings_from_form(self) -> canvas.Settings | None:
        try:
            url = canvas.normalize_url(self.query_one("#cv-url", Input).value)
        except canvas.CanvasError as err:
            self.app.notify(str(err), severity="error")
            return None
        token = self.query_one("#cv-token", Input).value.strip()
        if not url or not token:
            self.app.notify("Enter both the Canvas address and the token.", severity="warning")
            return None
        return canvas.Settings(url, token)

    def action_save(self) -> None:
        if settings := self._settings_from_form():
            canvas.save_settings(settings)
            self.action_sync()

    def action_sync(self) -> None:
        if not canvas.load_settings().ready:
            self.action_save() if self.query_one("#cv-token", Input).value.strip() else \
                self.app.notify("Add your Canvas address and token first.", severity="warning")
            return
        self.panel.start_canvas_sync(force=True, on_done=self.refresh_items)
        self.refresh_items()

    def action_open_item(self) -> None:
        row = self.query_one(DataTable).cursor_row
        if self.items and row is not None and 0 <= row < len(self.items) and self.items[row].url:
            webbrowser.open(self.items[row].url)
        else:
            self.app.notify("Pick an item first.")

    def on_data_table_row_selected(self) -> None:  # Enter / double-click a row
        self.action_open_item()

    def action_disconnect(self) -> None:
        def done(yes: bool | None) -> None:
            if yes:
                canvas.save_settings(canvas.Settings())
                self.query_one("#cv-token", Input).value = ""
                self.app.notify("Canvas disconnected on this computer. Your tasks stay.")

        self.app.push_screen(ConfirmDialog("Forget the Canvas token on this computer? "
                                           "Tasks already added stay on your list."), done)

    def action_close(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        {"save": self.action_save, "sync": self.action_sync, "open": self.action_open_item,
         "disconnect": self.action_disconnect, "close": self.action_close}[event.button.id]()
