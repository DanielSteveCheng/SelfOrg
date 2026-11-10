"""Small reusable modal dialogs."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, OptionList
from textual.widgets.option_list import Option

_DIALOG_CSS = """
{name} {{ align: center middle; }}
{name} > Vertical {{
    width: 70; max-width: 90%; height: auto; max-height: 80%;
    padding: 1 2; border: thick $accent; background: $surface;
}}
{name} Label {{ margin-bottom: 1; }}
{name} .hint {{ color: $text-muted; margin: 1 0 0 0; }}
{name} .buttons {{ height: auto; margin-top: 1; align-horizontal: right; }}
{name} .buttons Button {{ margin-left: 1; }}
"""


class PromptDialog(ModalScreen[str | None]):
    """Ask for a line of text. Dismisses with the text, or None on Esc."""

    DEFAULT_CSS = _DIALOG_CSS.format(name="PromptDialog")
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, prompt: str, value: str = "", hint: str = ""):
        super().__init__()
        self.prompt, self.value, self.hint = prompt, value, hint

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(self.prompt)
            yield Input(value=self.value)
            if self.hint:
                yield Label(self.hint, classes="hint")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("OK", id="ok", variant="primary")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip() or None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "ok":
            self.dismiss(self.query_one(Input).value.strip() or None)
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class ConfirmDialog(ModalScreen[bool]):
    DEFAULT_CSS = _DIALOG_CSS.format(name="ConfirmDialog")
    BINDINGS = [
        Binding("y", "answer(True)", "Yes"),
        Binding("n,escape", "answer(False)", "No"),
    ]

    def __init__(self, question: str):
        super().__init__()
        self.question = question

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(self.question)
            with Horizontal(classes="buttons"):
                yield Button("No (n)", id="no")
                yield Button("Yes (y)", id="yes", variant="error")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")

    def action_answer(self, yes: bool) -> None:
        self.dismiss(yes)


class SearchDialog(ModalScreen[tuple | None]):
    """Live search across the vault. Dismisses with (path, line) or None."""

    DEFAULT_CSS = _DIALOG_CSS.format(name="SearchDialog") + """
    SearchDialog > Vertical { width: 100; height: 80%; }
    SearchDialog OptionList { height: 1fr; margin-top: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, vault):
        super().__init__()
        self.vault = vault
        self.hits = []

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label("Search notes  (click a result to open it · esc to close)")
            yield Input(placeholder="type to search…  (↓ to pick a result, enter to open)")
            yield OptionList()

    def on_input_changed(self, event: Input.Changed) -> None:
        self.hits = self.vault.search(event.value)
        results = self.query_one(OptionList)
        results.clear_options()
        results.add_options(
            Option(f"{self.vault.rel(h.path)}:{h.line + 1}  {h.text[:80]}") for h in self.hits
        )
        if self.hits:
            results.highlighted = 0

    def on_input_submitted(self) -> None:
        self._open(self.query_one(OptionList).highlighted)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self._open(event.option_index)

    def on_key(self, event) -> None:
        if event.key == "down" and self.query_one(Input).has_focus and self.hits:
            self.query_one(OptionList).focus()
            event.stop()

    def _open(self, index: int | None) -> None:
        if index is not None and 0 <= index < len(self.hits):
            hit = self.hits[index]
            self.dismiss((hit.path, hit.line))

    def action_cancel(self) -> None:
        self.dismiss(None)
