"""Trash window: see deleted items, restore them, or send them to the Recycle Bin."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Static

from selforg.core.vault import TrashItem, Vault
from selforg.screens.dialogs import ConfirmDialog
from selforg.screens.toolbar import Toolbar, ToolbarHost

RECYCLE_NAME = "the Recycle Bin"  # Windows; on a Mac send2trash uses the Trash


def _human(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size} B"


class TrashScreen(ToolbarHost, ModalScreen[bool]):
    """Dismisses with True if anything changed (so views can refresh)."""

    BINDINGS = [
        Binding("r", "restore", "Restore"),
        Binding("d,delete", "recycle", "To Recycle Bin"),
        Binding("E", "empty", "Empty trash"),
        Binding("escape", "close", "Close"),
    ]
    DEFAULT_CSS = """
    TrashScreen { align: center middle; }
    TrashScreen > Vertical { width: 90%; height: 85%; padding: 1 2; border: thick $accent; background: $surface; }
    TrashScreen #trash-title { text-style: bold; }
    TrashScreen #trash-help { color: $text-muted; height: auto; margin-top: 1; }
    TrashScreen DataTable { height: 1fr; }
    """

    def __init__(self, vault: Vault):
        super().__init__()
        self.vault = vault
        self.items: list[TrashItem] = []
        self.changed = False

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Trash", id="trash-title")
            yield Toolbar(
                ("Restore", "restore", "Put the selected item back where it was (r)"),
                ("Send to Recycle Bin", "recycle", f"Remove the selected item from the vault; it goes to {RECYCLE_NAME} (d)"),
                ("Empty trash", "empty", f"Send everything here to {RECYCLE_NAME} (Shift+E)"),
                None,
                ("Close", "close", "Close (Esc)"),
            )
            table = DataTable(cursor_type="row", zebra_stripes=True)
            table.add_columns("Name", "Type", "Was in", "Deleted", "Size")
            yield table
            yield Static(
                "Deleted notes, folders, study material and Learn skills wait here (in the vault's "
                ".trash folder, so they sync to your other computers) until you restore them or empty "
                f"the trash. Emptying sends them to {RECYCLE_NAME} on this computer, so they can still be "
                "recovered there for a while.", id="trash-help")

    def on_mount(self) -> None:
        self.reload()
        self.query_one(DataTable).focus()

    def reload(self) -> None:
        table = self.query_one(DataTable)
        keep = table.cursor_row or 0
        self.items = self.vault.trash_items()
        table.clear()
        for item in self.items:
            kind = "Folder" if item.is_dir else (item.path.suffix.lstrip(".").upper() or "File")
            where = item.original.rsplit("/", 1)[0] if item.original and "/" in item.original else \
                ("vault" if item.original else Text("unknown → vault", style="dim"))
            when = f"{item.deleted:%b %d, %I:%M %p}" if item.deleted else "?"
            table.add_row(Text(item.name, style="bold"), kind, where, when, _human(item.size))
        if self.items:
            table.move_cursor(row=min(keep, len(self.items) - 1))
        total = sum(i.size for i in self.items)
        self.query_one("#trash-title", Static).update(
            f"Trash · {len(self.items)} item{'s' if len(self.items) != 1 else ''} · {_human(total)}"
            if self.items else "Trash · empty")

    def _selected(self) -> TrashItem | None:
        table = self.query_one(DataTable)
        if not self.items or table.cursor_row is None:
            return None
        return self.items[min(table.cursor_row, len(self.items) - 1)]

    def action_restore(self) -> None:
        item = self._selected()
        if item is None:
            return
        try:
            dest = self.vault.restore(item)
        except OSError as err:
            self.app.notify(f"Couldn't restore: {err}", severity="error")
            return
        self.changed = True
        self.app.notify(f"Restored to {self.vault.rel(dest)}", timeout=4)
        self.reload()

    def action_recycle(self) -> None:
        item = self._selected()
        if item is None:
            return

        def done(yes: bool | None) -> None:
            if yes:
                self._send([item])

        self.app.push_screen(ConfirmDialog(f"Send '{item.name}' to {RECYCLE_NAME}?"), done)

    def action_empty(self) -> None:
        if not self.items:
            self.app.notify("The trash is already empty.")
            return

        def done(yes: bool | None) -> None:
            if yes:
                self._send(None)

        n = len(self.items)
        self.app.push_screen(ConfirmDialog(
            f"Send all {n} item{'s' if n != 1 else ''} to {RECYCLE_NAME}? "
            "They'll be gone from the vault on every computer."), done)

    def _send(self, items: list[TrashItem] | None) -> None:
        try:
            sent = self.vault.empty_trash(items)
        except Exception as err:  # e.g. no Recycle Bin available
            self.app.notify(f"Couldn't send to {RECYCLE_NAME}: {err}", severity="error", timeout=10)
            return
        self.changed = True
        self.app.notify(f"Sent {sent} item{'s' if sent != 1 else ''} to {RECYCLE_NAME}", timeout=4)
        self.reload()

    def action_close(self) -> None:
        self.dismiss(self.changed)
