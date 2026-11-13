from __future__ import annotations

from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.timer import Timer
from textual.widgets import ContentSwitcher, DirectoryTree, Markdown, Static, TextArea

from selforg.core.vault import TEXT_EXTS, Vault, VaultError, is_hidden, wikilinks_to_markdown
from selforg.screens.note_editor import NoteEditor
from selforg.screens.dialogs import ConfirmDialog, PromptDialog, SearchDialog
from selforg.screens.toolbar import Toolbar, ToolbarHost

AUTOSAVE_SECONDS = 1.0
# Plain-letter actions only make sense outside the editor (where letters type text).
_TREE_ACTIONS = {"new_note", "new_folder", "rename", "trash", "make_guide", "make_cards", "make_sheet", "show_trash"}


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
        Binding("t", "show_trash", "Trash"),
        Binding("number_sign", "show_tags", "Tags"),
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
    NotesView NoteEditor { padding: 1 3; }  /* standard page margins, like the rendered preview */
    NotesView #fmt-bar { margin: 0; padding: 0 1; background: $panel; height: 1; }
    NotesView #preview { padding: 0 2; }
    NotesView #organize-panel { width: 1fr; border-left: solid $accent; display: none; }
    NotesView #organize-panel.open { display: block; }
    NotesView #org-title { padding: 0 1; background: $accent 30%; text-style: bold; }
    NotesView #org-bar { margin: 0; padding: 0 1; background: $panel; height: 1; }
    NotesView #org-status { padding: 1 2; color: $text-muted; height: auto; }
    NotesView #org-scroll { padding: 0 2; }
    """

    def __init__(self, vault: Vault, **kwargs):
        super().__init__(**kwargs)
        self.vault = vault
        self.current: Path | None = None
        self.loaded_text = ""
        self.organize_for: Path | None = None  # note the organize preview belongs to
        self.organize_source = ""  # the note text Claude was given
        self.organize_result = ""  # Claude's version
        self.loaded_mtime = 0.0
        self.preview_mode = False
        self._save_timer: Timer | None = None

    def compose(self) -> ComposeResult:
        yield Toolbar(
            ("+ Note", "new_note", "New note in the selected folder (n)", "+N"),
            ("+ Folder", "new_folder", "New folder in the selected folder (f)", "+F"),
            ("Rename/Move", "rename", "Rename or move the selected item (r)", "Ren"),
            ("Delete", "trash", "Move the selected item to the trash (x)", "Del"),
            ("Trash", "show_trash", "See deleted items: restore them or send them to the Recycle Bin (t)", "Bin"),
            ("Search", "search", "Search all notes (ctrl+f or /)", "Find"),
            ("Tags", "show_tags", "Browse your #tags and the notes that use them (#)", "#"),
            ("Guide", "make_guide", "Claude: make a study guide from the selected note or folder (g)", "Gd"),
            ("Cards", "make_cards", "Claude: make flashcards from the selected note or folder (c)", "Cd"),
            ("Sheet", "make_sheet", "Claude: make a printable cheat sheet from the selected note or folder (s)", "Sh"),
            ("Organize", "organize", "Claude: tidy up the open note (headings, bullets, bold terms). Shows a preview first", "Org"),
            ("Export", "export", "Save the open note as Word, PDF or a web page (to Downloads)", "Exp"),
            ("Syllabus", "import_syllabus", "Import a syllabus: Claude adds its dates, tasks and grading", "Syl"),
            None,
            ("Edit/Preview", "toggle_preview", "Switch between editing and rendered preview (ctrl+r)", "View"),
            ("Save", "save", "Save now (ctrl+s); notes also autosave", "Save"),
        )
        with Horizontal(id="notes-body"):
            yield NoteTree(self.vault.root)
            with Vertical(id="note-pane"):
                yield Static("", id="note-path")
                yield Toolbar(
                    ("↶ Undo", "fmt('undo')", "Undo (Ctrl+Z)"),
                    ("↷ Redo", "fmt('redo')", "Redo (Ctrl+Y)"),
                    ("B", "fmt('bold')", "Bold (Ctrl+B): select text first, or click and type"),
                    ("I", "fmt('italic')", "Italic (Ctrl+T)"),
                    ("• List", "fmt('bullets')", "Bullet list on/off (Ctrl+L). Enter adds the next bullet"),
                    ("1. List", "fmt('numbers')", "Numbered list on/off"),
                    ("→ Indent", "fmt('indent')", "Indent / nest a bullet (Tab)"),
                    ("← Outdent", "fmt('outdent')", "Outdent (Shift+Tab)"),
                    ("Heading", "fmt('heading')", "Make the line a heading: click again for smaller, a 4th time to undo"),
                    None,
                    ("Live", "fmt('live')", "Live preview on/off: hide Markdown symbols on lines you're not editing"),
                    id="fmt-bar",
                )
                with ContentSwitcher(initial="empty"):
                    yield Static(
                        "Click a note in the tree to open it.\n\n"
                        "Use the buttons above, or these keys in the tree:\n"
                        "n new note · f new folder · r rename/move · x delete · / search\n\n"
                        "In a note: ctrl+r preview · ctrl+s save · esc back to tree.\n"
                        "In preview, click [[wikilinks]] to jump between notes.",
                        id="empty",
                    )
                    yield NoteEditor(id="editor")
                    with VerticalScroll(id="preview"):
                        yield Markdown(open_links=False, id="note-md")
            with Vertical(id="organize-panel"):
                yield Static("Organized by Claude", id="org-title")
                yield Toolbar(
                    ("✓ Accept", "organize_accept", "Replace this note with Claude's version (undo with Ctrl+Z)"),
                    ("Save as new", "organize_save_new", "Keep your note; save Claude's version as a new note next to it"),
                    ("↻ Try again", "organize_retry", "Ask Claude for another version"),
                    None,
                    ("✕ Close", "organize_close", "Discard Claude's version"),
                    id="org-bar",
                )
                yield Static("", id="org-status")
                with VerticalScroll(id="org-scroll"):
                    yield Markdown(open_links=False, id="org-md")

    def on_mount(self) -> None:
        self.query_one("#fmt-bar").display = False  # shown once a note is open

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
        if self.organize_for is not None and self.organize_for != path:
            self._close_organize()  # the preview belongs to the note we're leaving
        if path.suffix.lower() not in TEXT_EXTS:
            self.app.open_url(path.as_uri())  # PDFs, slides, images: open in their usual app
            self.app.notify(f"Opened {path.name} in its default app", timeout=3)
            return
        text = path.read_text(encoding="utf-8", errors="replace")
        self.current = path
        self.loaded_text = text
        self.loaded_mtime = path.stat().st_mtime
        self.editor.load_text(text)
        if line is not None:
            self.editor.move_cursor((line, 0), center=True)
        await self._show_mode()

    def action_fmt(self, kind: str) -> None:
        """Formatting toolbar buttons (the editor has the same keys)."""
        if self.current is None or self.preview_mode:
            self.app.notify("Open a note in edit mode to format text.", severity="warning", timeout=3)
            return
        self.query_one(NoteEditor).format(kind)

    def close_note(self) -> None:
        self.current = None
        self.loaded_text = ""
        self.editor.load_text("")
        self.query_one(ContentSwitcher).current = "empty"
        self.query_one("#fmt-bar").display = False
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
        self.query_one("#fmt-bar").display = not self.preview_mode
        if self.preview_mode:
            await self.query_one("#note-md", Markdown).update(wikilinks_to_markdown(self.editor.text))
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
            self.app.query_one("StudyView").action_new(target, kind="guide")  # form: notes for Claude

    def action_make_cards(self) -> None:
        if target := self._study_target():
            self.app.query_one("StudyView").action_new(target, kind="cards")

    def action_make_sheet(self) -> None:
        if target := self._study_target():
            self.app.query_one("StudyView").action_new(target, kind="sheet")  # asks for format & sides

    def action_show_tags(self, selected: str | None = None) -> None:
        from selforg.screens.tags import TagsDialog

        async def done(choice) -> None:
            if choice:
                await self.open_note(*choice)

        self.save_now()
        self.app.push_screen(TagsDialog(self.vault, selected), done)

    def action_import_syllabus(self) -> None:
        self.app.action_import_syllabus()

    def action_export(self) -> None:
        from selforg.screens.export_dialog import ExportDialog

        if self.current is None:
            self.app.notify("Open a note first, then click Export.", severity="warning")
            return
        self.save_now()
        note = self.current

        def done(choice: dict | None) -> None:
            if choice:
                self.app.notify(f"Exporting {note.stem}…", timeout=2)
                self._export(note, choice["format"], choice["folder"])

        self.app.push_screen(ExportDialog(note), done)

    @work(thread=True, group="export")
    def _export(self, note: Path, fmt: str, folder: Path) -> None:
        from selforg.core import export
        try:
            out, error = export.export_note(note, fmt, folder), None
        except (export.ExportError, OSError, ValueError) as err:
            out, error = None, str(err)
        self.app.call_from_thread(self._exported, out, error)

    def _exported(self, out: Path | None, error: str | None) -> None:
        if error:
            self.app.notify(error, title="Export failed", severity="error", timeout=10)
            return
        self.app.notify(f"Saved {out.name} to {out.parent}", title="Exported", timeout=8)
        self.app.open_url(out.as_uri())

    def action_show_trash(self) -> None:
        from selforg.screens.trash import TrashScreen

        def done(changed: bool | None) -> None:
            if changed:
                self.app.refresh_views()

        self.save_now()
        self.app.push_screen(TrashScreen(self.vault), done)

    # ---- organize (Claude tidies the open note) ----------------------------

    def action_organize(self) -> None:
        if self.current is None:
            self.app.notify("Open a note first, then click Organize.", severity="warning")
            return
        self.save_now()
        self.organize_for = self.current
        self.organize_source = self.editor.text
        self.organize_result = ""
        self.query_one("#organize-panel").add_class("open")
        self.query_one("#org-title", Static).update(f"Organized by Claude · {self.current.stem}")
        self.query_one("#org-bar").display = False
        self.query_one("#org-status", Static).update("⏳ Claude is organizing your note… (usually 15–40 seconds)")
        self.call_after_refresh(self.query_one("#org-md", Markdown).update, "")
        self._organize(self.current, self.organize_source)

    @work(thread=True, exclusive=True, group="organize")
    def _organize(self, path: Path, text: str) -> None:
        from selforg.core import claude, study
        try:
            result, error = study.organize_note(text, self._model()), None
        except (claude.ClaudeError, study.StudyError, OSError) as err:
            result, error = None, str(err)
        self.app.call_from_thread(self._organized, path, result, error)

    def _model(self) -> str:
        config = getattr(self.app, "config", None)
        return getattr(config, "claude_model", "sonnet")

    async def _organized(self, path: Path, result: str | None, error: str | None) -> None:
        if self.organize_for != path:
            return  # closed, or moved to another note, meanwhile
        status = self.query_one("#org-status", Static)
        self.query_one("#org-bar").display = True
        if error:
            status.update(f"Couldn't organize: {error}")
            return
        self.organize_result = result
        status.update("Here's Claude's version. Compare it with your note on the left, then "
                      "Accept, Save as new, Try again, or Close.")
        await self.query_one("#org-md", Markdown).update(wikilinks_to_markdown(result))
        self.query_one("#org-scroll").scroll_home(animate=False)

    def action_organize_accept(self) -> None:
        if not self.organize_result or self.organize_for is None:
            return
        if self.current != self.organize_for:
            self.app.notify("Open that note again to accept its organized version.", severity="warning")
            return

        def apply(yes: bool | None = True) -> None:
            if not yes:
                return
            doc = self.editor.document
            end = (len(doc.lines) - 1, len(doc.lines[-1]))
            self.editor.replace(self.organize_result, (0, 0), end)  # a normal edit, so Ctrl+Z undoes it
            self.editor.move_cursor((0, 0))
            self.save_now()
            self._close_organize()
            self.editor.focus()
            self.app.notify("Note replaced with the organized version. Press Ctrl+Z (or ↶ Undo) to go back.",
                            timeout=6)

        if self.editor.text != self.organize_source:
            self.app.push_screen(ConfirmDialog(
                "You've edited this note since asking Claude. Replace it anyway? "
                "(Ctrl+Z can still undo it.)"), apply)
        else:
            apply()

    async def action_organize_save_new(self) -> None:
        if not self.organize_result or self.organize_for is None:
            return
        src = self.organize_for
        dest = src.with_name(f"{src.stem} (organized){src.suffix}")
        n = 2
        while dest.exists():
            dest = src.with_name(f"{src.stem} (organized {n}){src.suffix}")
            n += 1
        dest.write_text(self.organize_result, encoding="utf-8")
        self._close_organize()
        await self.tree.reload()
        await self.open_note(dest)
        self.app.notify(f"Saved as {self.vault.rel(dest)}. Your original note is unchanged.", timeout=6)

    def action_organize_retry(self) -> None:
        if self.organize_for is None:
            return
        if self.current != self.organize_for:
            self._close_organize()
            return
        self.action_organize()

    def action_organize_close(self) -> None:
        self._close_organize()
        if self.current:
            self.editor.focus()

    def _close_organize(self) -> None:
        self.organize_for = None
        self.organize_result = ""
        self.query_one("#organize-panel").remove_class("open")

    def action_search(self) -> None:
        async def done(result: tuple | None) -> None:
            if result:
                await self.open_note(*result)

        self.save_now()
        self.app.push_screen(SearchDialog(self.vault), done)
