from __future__ import annotations

from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.timer import Timer
from textual.widgets import ContentSwitcher, DirectoryTree, Markdown, Static, TextArea

from selforg.core.vault import TEXT_EXTS, Vault, VaultError, is_hidden, wikilinks_to_markdown
from selforg.screens.dialogs import ConfirmDialog, PromptDialog, SearchDialog
from selforg.screens.toolbar import Toolbar, ToolbarHost

AUTOSAVE_SECONDS = 1.0
# Plain-letter actions only make sense outside the editor (where letters type text).
_TREE_ACTIONS = {"new_note", "new_folder", "rename", "trash", "make_guide", "make_cards", "make_sheet"}


class NoteTree(DirectoryTree):
    def filter_paths(self, paths):
        return [p for p in paths if not is_hidden(p)]


class NotesView(ToolbarHost, Vertical):
    BINDINGS = [
        Binding("n", "new_note", "New note"),
        Binding("f", "new_folder", "New folder"),
        Binding("r", "rename", "Rename/move"),
        Binding("x,delete", "trash", "Delete"),
        Binding("ctrl+f,slash", "search", "Search"),
        Binding("g", "make_guide", "Study guide"),
        Binding("c", "make_cards", "Flashcards"),
        Binding("s", "make_sheet", "Cheat sheet"),
        Binding("ctrl+r", "toggle_preview", "Preview"),
        Binding("ctrl+s", "save", "Save"),
        Binding("escape", "focus_tree", "Back to tree", show=False),
    ]

    DEFAULT_CSS = """
    NotesView { padding: 0 1; }
    NotesView #notes-body { height: 1fr; }
    NotesView NoteTree { width: 32; border-right: solid $panel-lighten-2; }
    NotesView #note-pane { width: 1fr; }
    NotesView #note-path { padding: 0 1; background: $panel; color: $text-muted; }
    NotesView #empty { padding: 2 4; color: $text-muted; }
    NotesView TextArea { border: none; }
    NotesView #preview { padding: 0 2; }
    """

    def __init__(self, vault: Vault, **kwargs):
        super().__init__(**kwargs)
        self.vault = vault
        self.current: Path | None = None
        self.loaded_text = ""
        self.loaded_mtime = 0.0
        self.preview_mode = False
        self._save_timer: Timer | None = None

    def compose(self) -> ComposeResult:
        yield Toolbar(
            ("+ Note", "new_note", "New note in the selected folder (n)"),
            ("+ Folder", "new_folder", "New folder in the selected folder (f)"),
            ("Rename/Move", "rename", "Rename or move the selected item (r)"),
            ("Delete", "trash", "Move the selected item to .trash (x)"),
            ("Search", "search", "Search all notes (ctrl+f or /)"),
            ("Guide", "make_guide", "Claude: make a study guide from the selected note or folder (g)"),
            ("Cards", "make_cards", "Claude: make flashcards from the selected note or folder (c)"),
            ("Sheet", "make_sheet", "Claude: make a printable cheat sheet from the selected note or folder (s)"),
            None,
            ("Edit/Preview", "toggle_preview", "Switch between editing and rendered preview (ctrl+r)"),
            ("Save", "save", "Save now (ctrl+s); notes also autosave"),
        )
        with Horizontal(id="notes-body"):
            yield NoteTree(self.vault.root)
            with Vertical(id="note-pane"):
                yield Static("", id="note-path")
                with ContentSwitcher(initial="empty"):
                    yield Static(
                        "Click a note in the tree to open it.\n\n"
                        "Use the buttons above, or these keys in the tree:\n"
                        "n new note · f new folder · r rename/move · x delete · / search\n\n"
                        "In a note: ctrl+r preview · ctrl+s save · esc back to tree.\n"
                        "In preview, click [[wikilinks]] to jump between notes.",
                        id="empty",
                    )
                    yield TextArea(id="editor", language="markdown", soft_wrap=True, theme="vscode_dark")
                    with VerticalScroll(id="preview"):
                        yield Markdown(open_links=False)

    # ---- helpers ----------------------------------------------------------

    @property
    def tree(self) -> NoteTree:
        return self.query_one(NoteTree)

    @property
    def editor(self) -> TextArea:
        return self.query_one(TextArea)

    def selected_path(self) -> Path | None:
        """The item highlighted in the tree, else the open note."""
        node = self.tree.cursor_node
        if node is None or node.data is None or node == self.tree.root:
            return self.current
        path = Path(node.data.path)
        return path if path.exists() else self.current

    def check_action(self, action: str, parameters) -> bool | None:
        if action in _TREE_ACTIONS and self.editor.has_focus:
            return False
        return True

    def _update_title(self) -> None:
        if self.current is None:
            text = ""
        else:
            dirty = " ●" if self.editor.text != self.loaded_text else ""
            mode = "  [preview]" if self.preview_mode else ""
            text = f"{self.vault.rel(self.current)}{dirty}{mode}"
        self.query_one("#note-path", Static).update(text)

    # ---- open / save ------------------------------------------------------

    async def open_note(self, path: Path, line: int | None = None) -> None:
        self.save_now()
        if path.suffix.lower() not in TEXT_EXTS:
            self.app.notify(f"Can't edit {path.suffix} files here yet", severity="warning")
            return
        text = path.read_text(encoding="utf-8", errors="replace")
        self.current = path
        self.loaded_text = text
        self.loaded_mtime = path.stat().st_mtime
        self.editor.load_text(text)
        if line is not None:
            self.editor.move_cursor((line, 0), center=True)
        await self._show_mode()

    def close_note(self) -> None:
        self.current = None
        self.loaded_text = ""
        self.editor.load_text("")
        self.query_one(ContentSwitcher).current = "empty"
        self._update_title()

    def save_now(self) -> None:
        if self._save_timer:
            self._save_timer.stop()
            self._save_timer = None
        path, text = self.current, self.editor.text
        if path is None or text == self.loaded_text:
            return
        if path.exists() and path.stat().st_mtime != self.loaded_mtime:
            # Changed on disk since we opened it (e.g. synced from another computer).
            # Keep their version as a copy, then save ours.
            copy = path.with_name(f"{path.stem} (synced copy {datetime.now():%Y-%m-%d %H%M}){path.suffix}")
            path.replace(copy)
            self.app.notify(f"Note changed on another device; their version saved as {copy.name}",
                            severity="warning", timeout=10)
            self.tree.reload()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
        self.loaded_text = text
        self.loaded_mtime = path.stat().st_mtime
        self._update_title()

    async def _show_mode(self) -> None:
        if self.current is None:
            return
        switcher = self.query_one(ContentSwitcher)
        if self.preview_mode:
            await self.query_one(Markdown).update(wikilinks_to_markdown(self.editor.text))
            switcher.current = "preview"
            self.query_one("#preview").focus()
        else:
            switcher.current = "editor"
            self.editor.focus()
        self._update_title()

    # ---- events -----------------------------------------------------------

    async def on_directory_tree_file_selected(self, event: DirectoryTree.FileSelected) -> None:
        await self.open_note(Path(event.path))

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        if self.current is None:
            return
        self._update_title()
        if self._save_timer:
            self._save_timer.stop()
        self._save_timer = self.set_timer(AUTOSAVE_SECONDS, self.save_now)

    async def on_markdown_link_clicked(self, event: Markdown.LinkClicked) -> None:
        href = event.href
        if href.startswith("wiki:"):
            target = unquote(href[5:])
            if path := self.vault.find_note(target):
                await self.open_note(path)
            else:
                path = self.vault.create_note(self.vault.root, target)
                self.tree.reload()
                self.app.notify(f"Created {self.vault.rel(path)}")
                await self.open_note(path)
        elif href.startswith(("http://", "https://")):
            self.app.open_url(href)
        elif self.current:
            path = (self.current.parent / unquote(href)).resolve()
            if path.is_file():
                await self.open_note(path)

    # ---- actions ----------------------------------------------------------

    def action_save(self) -> None:
        self.save_now()
        if self.current:
            self.app.notify(f"Saved {self.current.name}", timeout=2)

    def action_focus_tree(self) -> None:
        self.tree.focus()

    async def action_toggle_preview(self) -> None:
        if self.current is None:
            return
        self.save_now()
        self.preview_mode = not self.preview_mode
        await self._show_mode()

    def action_new_note(self) -> None:
        folder = self.vault.folder_of(self.selected_path())
        where = self.vault.rel(folder) if folder != self.vault.root else "vault root"

        async def done(name: str | None) -> None:
            if not name:
                return
            try:
                path = self.vault.create_note(folder, name)
            except VaultError as e:
                self.app.notify(str(e), severity="error")
                return
            await self.tree.reload()
            await self.open_note(path)

        self.app.push_screen(
            PromptDialog(f"New note in {where}", hint="Use a/b to create inside subfolders"), done
        )

    def action_new_folder(self) -> None:
        parent = self.vault.folder_of(self.selected_path())
        where = self.vault.rel(parent) if parent != self.vault.root else "vault root"

        async def done(name: str | None) -> None:
            if not name:
                return
            try:
                self.vault.create_folder(parent, name)
            except VaultError as e:
                self.app.notify(str(e), severity="error")
                return
            await self.tree.reload()

        self.app.push_screen(PromptDialog(f"New folder in {where}"), done)

    def action_rename(self) -> None:
        src = self.selected_path()
        if src is None:
            return
        self.save_now()

        async def done(new_rel: str | None) -> None:
            if not new_rel or new_rel == self.vault.rel(src):
                return
            try:
                dest = self.vault.rename(src, new_rel)
            except (VaultError, OSError) as e:
                self.app.notify(str(e), severity="error")
                return
            if self.current and (self.current == src or src in self.current.parents):
                self.current = dest / self.current.relative_to(src) if src.is_dir() or dest.is_dir() else dest
                self.loaded_mtime = self.current.stat().st_mtime
                self._update_title()
            await self.tree.reload()

        self.app.push_screen(
            PromptDialog("Rename / move (path from vault root)", self.vault.rel(src),
                         hint="e.g. Classes/CS201/lecture-4  — changing folders moves it"),
            done,
        )

    def action_trash(self) -> None:
        path = self.selected_path()
        if path is None:
            return

        async def done(yes: bool | None) -> None:
            if not yes:
                return
            if self.current and (self.current == path or path in self.current.parents):
                self.save_now()
                self.close_note()
            self.vault.trash(path)
            await self.tree.reload()
            self.app.notify(f"Moved {path.name} to .trash")

        kind = "folder and everything in it" if path.is_dir() else "note"
        self.app.push_screen(ConfirmDialog(f"Delete {kind} '{self.vault.rel(path)}'?"), done)

    # ---- study material (Claude) ------------------------------------------

    def _study_target(self) -> Path | None:
        target = self.selected_path()
        if target is None:
            self.app.notify("Select a note or folder in the tree first.", severity="warning")
        else:
            self.save_now()
        return target

    def action_make_guide(self) -> None:
        if target := self._study_target():
            self.app.query_one("StudyView").start_generation("guide", target)

    def action_make_cards(self) -> None:
        if target := self._study_target():
            self.app.query_one("StudyView").start_generation("cards", target)

    def action_make_sheet(self) -> None:
        if target := self._study_target():
            self.app.query_one("StudyView").action_new(target, kind="sheet")  # asks for format & sides

    def action_search(self) -> None:
        async def done(result: tuple | None) -> None:
            if result:
                await self.open_note(*result)

        self.save_now()
        self.app.push_screen(SearchDialog(self.vault), done)
