"""Export form: pick a format (Word / PDF / web page) and a folder."""

from __future__ import annotations

from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Select, Static

from selforg.core import export


class ExportDialog(ModalScreen):
    """Dismisses with {"format", "folder"} or None."""

    DEFAULT_CSS = """
    ExportDialog { align: center middle; }
    ExportDialog > Vertical { width: 76; max-width: 95%; height: auto; padding: 1 2;
                              border: thick $accent; background: $surface; }
    ExportDialog Label { margin-top: 1; color: $text-muted; }
    ExportDialog #error { color: $error; height: auto; }
    ExportDialog .buttons { height: auto; margin-top: 1; align-horizontal: right; }
    ExportDialog .buttons Button { margin-left: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, note: Path):
        super().__init__()
        self.note = note

    def compose(self) -> ComposeResult:
        has_browser = export.find_browser() is not None
        options = [(label, key) for key, label in export.FORMATS.items() if key != "pdf" or has_browser]
        with Vertical():
            yield Static(f"[b]Export[/b]  {self.note.stem}")
            yield Label("Format")
            yield Select(options, value=options[0][1], allow_blank=False, id="format")
            yield Label("Save to folder")
            yield Input(str(export.default_folder()), id="folder")
            if not has_browser:
                yield Static("PDF needs Microsoft Edge or Google Chrome. Export a web page and print it instead.",
                             classes="hint")
            yield Static("", id="error")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("Export", id="go", variant="primary")

    def _submit(self) -> None:
        folder = Path(self.query_one("#folder", Input).value.strip().strip('"')).expanduser()
        if not str(folder).strip():
            self.query_one("#error", Static).update("Choose a folder.")
            return
        self.dismiss({"format": self.query_one("#format", Select).value, "folder": folder})

    def on_input_submitted(self) -> None:
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self._submit() if event.button.id == "go" else self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)
