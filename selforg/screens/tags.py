"""Tags window: every #tag in the vault, and the notes that use it."""

from __future__ import annotations

from pathlib import Path

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Label, ListItem, ListView, Static

from selforg.core.vault import Vault


class TagItem(ListItem):
    def __init__(self, tag: str, count: int):
        label = Text(f"#{tag}", style="bold #73daca")
        label.append(f"  {count}", style="dim")
        super().__init__(Label(label))
        self.tag = tag


class TaggedNote(ListItem):
    def __init__(self, vault: Vault, path: Path, line: int):
        try:
            context = path.read_text(encoding="utf-8", errors="replace").splitlines()[line].strip()
        except (OSError, IndexError):
            context = ""
        label = Text(path.stem, style="bold")
        label.append(f"  {vault.rel(path.parent) if path.parent != vault.root else ''}", style="dim")
        if context:
            label.append(f"\n  {context[:80]}", style="dim italic")
        super().__init__(Label(label))
        self.path, self.line = path, line

    def on_click(self, event) -> None:
        if event.chain == 2:
            self.screen.dismiss((self.path, self.line))


class TagsDialog(ModalScreen):
    """Dismisses with (note path, line) to open, or None."""

    DEFAULT_CSS = """
    TagsDialog { align: center middle; }
    TagsDialog > Vertical { width: 110; max-width: 95%; height: 80%; padding: 1 2;
                            border: thick $accent; background: $surface; }
    TagsDialog #tags-title { text-style: bold; }
    TagsDialog #tags-body { height: 1fr; margin-top: 1; }
    TagsDialog #tag-list { width: 32; border-right: solid $panel-lighten-2; }
    TagsDialog #tagged { width: 1fr; padding-left: 1; }
    TagsDialog #tags-help { color: $text-muted; height: auto; margin-top: 1; }
    """
    BINDINGS = [Binding("escape", "close", "Close")]

    def __init__(self, vault: Vault, selected: str | None = None):
        super().__init__()
        self.vault = vault
        self.selected = (selected or "").lstrip("#").lower() or None
        self.found: dict[str, list[tuple[Path, int]]] = {}

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Tags", id="tags-title")
            with Horizontal(id="tags-body"):
                yield ListView(id="tag-list")
                yield ListView(id="tagged")
            yield Static("Tag a note by typing #something anywhere in it (e.g. #exam, #confusing, "
                         "#cs201/midterm). Double-click a note (or press Enter) to open it at the tag. Esc closes.",
                         id="tags-help")

    async def on_mount(self) -> None:
        self.found = self.vault.tags()
        tags = self.query_one("#tag-list", ListView)
        await tags.extend(TagItem(tag, len(notes)) for tag, notes in self.found.items())
        self.query_one("#tags-title", Static).update(
            f"Tags · {len(self.found)}" if self.found else "Tags · none yet. Type #something in a note")
        if self.found:
            names = list(self.found)
            tags.index = names.index(self.selected) if self.selected in names else 0
            tags.focus()

    async def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if isinstance(event.item, TagItem):
            notes = self.query_one("#tagged", ListView)
            await notes.clear()
            await notes.extend(TaggedNote(self.vault, path, line) for path, line in self.found[event.item.tag])
            notes.index = 0

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, TagItem):
            self.query_one("#tagged", ListView).focus()
        elif isinstance(event.item, TaggedNote):
            self.dismiss((event.item.path, event.item.line))

    def action_close(self) -> None:
        self.dismiss(None)
