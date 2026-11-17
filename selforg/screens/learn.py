"""The Learn tab: learning paths + a tutor chat, exportable as Claude Code skills."""

from __future__ import annotations

from rich.markdown import Markdown as RichMarkdown
from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from pathlib import Path

from textual.widgets import Button, DirectoryTree, Input, Label, ListItem, ListView, Select, Static

from selforg.core import claude, learn
from selforg.core.learn import Topic
from selforg.core.materials import SUPPORTED, MaterialError, parse_paths
from selforg.core.vault import Vault
from selforg.screens.dialogs import ConfirmDialog
from selforg.screens.toolbar import Toolbar, ToolbarHost

LEVELS = [("Total beginner", "total beginner"), ("Know a little", "knows a little"),
          ("Intermediate", "intermediate"), ("Advanced, filling gaps", "advanced, filling gaps")]


def _start_folders() -> list[tuple[str, str]]:
    home = Path.home()
    options = []
    for label, path in (("Downloads", home / "Downloads"), ("Documents", home / "Documents"),
                        ("Desktop", home / "Desktop"), ("OneDrive", home / "OneDrive"), ("Home", home)):
        if path.is_dir():
            options.append((label, str(path)))
    return options or [("Home", str(home))]


class FileTree(DirectoryTree):
    """Folders plus the file types Learn can read."""

    def filter_paths(self, paths):
        return [p for p in paths if not p.name.startswith((".", "$", "~"))
                and (p.is_dir() or p.suffix.lower() in SUPPORTED)]


def check_files(text: str) -> tuple[list[Path], str | None]:
    """Paths from a typed/pasted/dragged box, plus an error message if any are unusable."""
    paths = parse_paths(text)
    for path in paths:
        if not path.is_file():
            return paths, f"Can't find {path}"
        if path.suffix.lower() not in SUPPORTED:
            return paths, f"{path.name}: can't read {path.suffix} files (use {', '.join(sorted(SUPPORTED))})"
    return paths, None


class FilePickerDialog(ModalScreen):
    """Pick files to add: drag them in, paste paths, or click them in the browser.
    Dismisses with a list of Paths, or None."""

    DEFAULT_CSS = """
    FilePickerDialog { align: center middle; }
    FilePickerDialog > Vertical { width: 100; max-width: 95%; height: 90%; padding: 1 2;
                                  border: thick $accent; background: $surface; }
    FilePickerDialog Label { margin-top: 1; color: $text-muted; }
    FilePickerDialog .row { height: auto; }
    FilePickerDialog #start { width: 30; }
    FilePickerDialog FileTree { height: 1fr; border: round $panel-lighten-2; }
    FilePickerDialog #error { color: $error; height: auto; }
    FilePickerDialog .buttons { height: auto; margin-top: 1; align-horizontal: right; }
    FilePickerDialog .buttons Button { margin-left: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, title: str = "Add your files",
                 kinds: str = "slides (.pptx), PDFs, Word (.docx), text or Markdown",
                 check=None, button: str = "Add files"):
        """check(text) -> (paths, error) validates the picked files (default: Learn materials)."""
        super().__init__()
        self.title_text = title
        self.kinds = kinds
        self.check = check or check_files
        self.button = button

    def compose(self) -> ComposeResult:
        folders = _start_folders()
        with Vertical():
            yield Static(f"[b]{self.title_text}[/b]  {self.kinds}")
            yield Label("Drag files here from File Explorer, paste their paths (separate with ;), or click them below")
            yield Input(placeholder='e.g. "C:\\Users\\you\\Downloads\\Lecture 3.pptx"', id="paths")
            with Horizontal(classes="row"):
                yield Label("Browse from:  ")
                yield Select(folders, value=folders[0][1], allow_blank=False, id="start")
            yield FileTree(folders[0][1], id="browser")
            yield Static("", id="error")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button(self.button, id="add", variant="primary")

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "start":
            self.query_one(FileTree).path = Path(event.value)

    def on_directory_tree_file_selected(self, event: DirectoryTree.FileSelected) -> None:
        box = self.query_one("#paths", Input)
        current = [p for p in parse_paths(box.value)]
        if Path(event.path) not in current:
            box.value = "; ".join(str(p) for p in current + [Path(event.path)])
        self.query_one("#error", Static).update(f"Added {Path(event.path).name}. Pick more, or click {self.button}.")

    def _submit(self) -> None:
        paths, error = self.check(self.query_one("#paths", Input).value)
        if not paths:
            self.query_one("#error", Static).update("Pick at least one file.")
            return
        if error:
            self.query_one("#error", Static).update(error)
            return
        self.dismiss(paths)

    def on_input_submitted(self) -> None:
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self._submit() if event.button.id == "add" else self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class NewTopicDialog(ModalScreen):
    DEFAULT_CSS = """
    NewTopicDialog { align: center middle; }
    NewTopicDialog > Vertical { width: 70; max-width: 95%; height: auto; padding: 1 2;
                                border: thick $accent; background: $surface; }
    NewTopicDialog Label { margin-top: 1; color: $text-muted; }
    NewTopicDialog #error { color: $error; height: auto; }
    NewTopicDialog .row { height: auto; }
    NewTopicDialog #files { width: 1fr; }
    NewTopicDialog .buttons { height: auto; margin-top: 1; align-horizontal: right; }
    NewTopicDialog .buttons Button { margin-left: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("[b]Learn a new skill[/b]  Claude builds you a step-by-step path")
            yield Label("What do you want to learn?")
            yield Input(placeholder="e.g. SQL, guitar chords, Excel pivot tables", id="topic")
            yield Label("Your level")
            yield Select(LEVELS, value=LEVELS[0][1], allow_blank=False, id="level")
            yield Label("Goal (optional)")
            yield Input(placeholder="e.g. query my own data at work / play 3 songs", id="goal")
            yield Label("Time available (optional)")
            yield Input(placeholder="e.g. 30 min a day for 2 weeks", id="time")
            yield Label("Your files (optional): slides, PDFs, docs. The path is built around them")
            with Horizontal(classes="row"):
                yield Input(placeholder="drag files here, or click Browse…", id="files")
                yield Button("Browse…", id="browse")
            yield Static("", id="error")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("Create path", id="go", variant="primary")

    def _submit(self) -> None:
        topic = self.query_one("#topic", Input).value.strip()
        if not topic:
            self.query_one("#error", Static).update("Enter what you want to learn.")
            return
        files, error = check_files(self.query_one("#files", Input).value)
        if error:
            self.query_one("#error", Static).update(error)
            return
        self.dismiss({"topic": topic, "level": self.query_one("#level", Select).value,
                      "goal": self.query_one("#goal", Input).value.strip(),
                      "time": self.query_one("#time", Input).value.strip(), "files": files})

    def on_input_submitted(self) -> None:
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "browse":
            def picked(paths: list[Path] | None) -> None:
                if paths:
                    box = self.query_one("#files", Input)
                    existing = parse_paths(box.value)
                    box.value = "; ".join(str(p) for p in existing + [p for p in paths if p not in existing])
            self.app.push_screen(FilePickerDialog("Files to build the path on"), picked)
            return
        self._submit() if event.button.id == "go" else self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class MaterialItem(ListItem):
    def __init__(self, path: Path):
        icon = {".pdf": "📄", ".pptx": "📊", ".docx": "📝"}.get(path.suffix.lower(), "🗒")
        super().__init__(Label(Text(f"{icon} {path.name}")))
        self.path = path
        self.tooltip = "Enter / double-click: open it"

    def on_click(self, event) -> None:
        if event.chain == 2:
            self.app.open_url(self.path.as_uri())


class TopicItem(ListItem):
    def __init__(self, topic: Topic):
        done, total = topic.progress()
        label = Text(topic.name, style="bold")
        label.append(f"\n{done}/{total} steps done", style="green" if total and done == total else "dim")
        super().__init__(Label(label))
        self.topic = topic


class LearnView(ToolbarHost, Horizontal):
    BINDINGS = [
        Binding("n", "new", "New skill"),
        Binding("o", "open_path", "Open path"),
        Binding("e", "export", "Export skill"),
        Binding("d,delete", "delete", "Delete"),
    ]
    DEFAULT_CSS = """
    LearnView #learn-left { width: 36%; padding: 0 1; border-right: solid $panel-lighten-2; }
    LearnView #learn-title, LearnView #chat-title { text-style: bold; padding: 1 0 0 0; }
    LearnView #learn-status { color: $warning; height: auto; }
    LearnView #learn-help { color: $text-muted; height: auto; margin-top: 1; }
    LearnView #topics { height: 1fr; }
    LearnView #mat-title { text-style: bold; margin-top: 1; }
    LearnView #materials { height: auto; max-height: 8; min-height: 2; }
    LearnView #learn-right { width: 1fr; padding: 0 1; }
    LearnView #chat { height: 1fr; border: round $panel-lighten-2; padding: 0 1; }
    LearnView .msg { margin: 1 0 0 0; height: auto; }
    LearnView .msg.you { color: $accent; text-style: bold; }
    LearnView .msg.thinking { color: $text-muted; text-style: italic; }
    """

    def __init__(self, vault: Vault, model: str = "sonnet", **kwargs):
        super().__init__(**kwargs)
        self.vault = vault
        self.model = model
        self.topic: Topic | None = None
        self.busy = False

    def compose(self) -> ComposeResult:
        with Vertical(id="learn-left"):
            yield Static("Learn", id="learn-title")
            yield Toolbar(
                ("+ New skill", "new", "Claude builds a learning path for a new skill (n)", "+"),
                ("Open path", "open_path", "Open the learning path in Notes to read it and tick steps (o)", "Path"),
                ("Export skill", "export", "Make this tutor a Claude Code skill (e)", "Exp"),
                ("Delete", "delete", "Move this skill's folder to .trash (d)", "Del"),
            )
            yield Static("", id="learn-status")
            yield ListView(id="topics")
            yield Static("Your files", id="mat-title")
            yield Toolbar(
                ("+ Add files", "add_files", "Add slides, PDFs or docs to this skill; the path and tutor use them", "+"),
                ("Remove", "remove_file", "Move the selected file to the trash", "Del"),
                ("Rebuild path", "rebuild_path", "Update the learning path around your files (keeps finished steps)", "Rebuild"),
                id="mat-bar",
            )
            yield ListView(id="materials")
            yield Static("", id="learn-help")
        with Vertical(id="learn-right"):
            yield Static("Tutor", id="chat-title")
            yield VerticalScroll(id="chat")
            yield Input(placeholder="Ask your tutor… e.g. 'start module 1' or 'quiz me' (Enter to send)", id="ask")

    async def on_mount(self) -> None:
        await self.reload()

    async def reload(self, select: str | None = None) -> None:
        lv = self.query_one("#topics", ListView)
        topics = learn.list_topics(self.vault.root)
        await lv.clear()
        await lv.extend(TopicItem(t) for t in topics)
        if topics:
            names = [t.name for t in topics]
            lv.index = names.index(select) if select in names else 0
        help_text = ("Nothing yet. Click + New skill to get a learning path and a tutor." if not topics else
                     "Paths live in Learn/<skill>/path.md. Tick the checkboxes in Notes as you go.")
        if not claude.available():
            help_text = "⚠ Claude Code wasn't found. Install it and run `claude` once to log in.\n" + help_text
        self.query_one("#learn-help", Static).update(help_text)
        if not topics:
            self.topic = None
            await self.show_chat()

    async def select_topic(self, name: str) -> None:
        """Show a skill and its tutor (used by the knowledge web)."""
        await self.reload(select=name)
        self.query_one("#ask", Input).focus()

    async def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if isinstance(event.item, TopicItem):
            self.topic = event.item.topic
            await self.show_chat()
            await self.show_materials()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, MaterialItem):
            self.app.open_url(event.item.path.as_uri())

    async def show_materials(self) -> None:
        lv = self.query_one("#materials", ListView)
        await lv.clear()
        files = learn.list_materials(self.topic) if self.topic else []
        await lv.extend(MaterialItem(f) for f in files)
        if files:
            lv.index = 0
        title = f"Your files ({len(files)})" if files else "Your files: none yet. Add slides or notes to tailor the path"
        self.query_one("#mat-title", Static).update(title)

    # ---- your files ----

    def action_add_files(self) -> None:
        if self.topic is None:
            self.app.notify("Create or pick a skill first.", severity="warning")
            return
        topic = self.topic

        def picked(paths: list[Path] | None) -> None:
            if paths:
                self.query_one("#learn-status", Static).update(f"⏳ Reading {len(paths)} file(s)…")
                self._add_files(topic, paths)

        self.app.push_screen(FilePickerDialog(f"Add files to {topic.name}"), picked)

    @work(thread=True, group="learn-files")
    def _add_files(self, topic: Topic, paths: list[Path]) -> None:
        added, errors = [], []
        for path in paths:
            try:
                added.append(learn.add_material(topic, path).name)
            except (MaterialError, OSError) as err:
                errors.append(str(err))
        self.app.call_from_thread(self._files_added, topic, added, errors)

    async def _files_added(self, topic: Topic, added: list[str], errors: list[str]) -> None:
        self.query_one("#learn-status", Static).update("")
        for err in errors:
            self.app.notify(err, severity="error", timeout=10)
        if added:
            self.app.notify(f"Added {', '.join(added)}. The tutor will use them now; click Rebuild path to "
                            "update the path around them.", title="Files added", timeout=10)
        if self.topic and self.topic.folder == topic.folder:
            await self.show_materials()

    def action_remove_file(self) -> None:
        lv = self.query_one("#materials", ListView)
        item = lv.highlighted_child
        if not isinstance(item, MaterialItem):
            return

        async def done(yes: bool | None) -> None:
            if yes:
                learn.forget_material_cache(item.path)
                self.vault.trash(item.path)
                await self.show_materials()

        self.app.push_screen(ConfirmDialog(f"Remove {item.path.name} from this skill? It goes to the Trash."), done)

    def action_rebuild_path(self) -> None:
        if self.topic is None:
            return
        if not learn.list_materials(self.topic):
            self.app.notify("Add some files first (+ Add files), then rebuild the path.", severity="warning")
            return
        self.query_one("#learn-status", Static).update(f"⏳ Rebuilding the {self.topic.name} path around your files…")
        self._rebuild(self.topic)

    @work(thread=True, group="learn-rebuild")
    def _rebuild(self, topic: Topic) -> None:
        try:
            learn.rebuild_path(topic, self.model)
            error = None
        except (claude.ClaudeError, learn.LearnError, MaterialError, OSError) as err:
            error = str(err)
        self.app.call_from_thread(self._rebuilt, topic, error)

    async def _rebuilt(self, topic: Topic, error: str | None) -> None:
        self.query_one("#learn-status", Static).update("")
        if error:
            self.app.notify(error, title="Couldn't rebuild the path", severity="error", timeout=12)
            return
        await self.reload(select=topic.name)
        self.app.notify("Path updated around your files (your old version is saved as "
                        "'path (before rebuild).md'). Open path to see it.", title="Done", timeout=10)

    async def show_chat(self) -> None:
        chat = self.query_one("#chat", VerticalScroll)
        await chat.remove_children()
        if self.topic is None:
            self.query_one("#chat-title", Static).update("Tutor")
            return
        self.query_one("#chat-title", Static).update(f"Tutor · {self.topic.name}")
        messages = learn.load_chat(self.topic)
        if not messages:
            messages = [("tutor", f"Hi! I'm your **{self.topic.name}** tutor. Say **start** and "
                                  "we'll begin with the first step of your path, or ask me anything.")]
        await chat.mount_all([self._bubble(role, text) for role, text in messages])
        chat.scroll_end(animate=False)

    def _bubble(self, role: str, text: str) -> Static:
        if role == "you":
            return Static(Text(f"You: {text}"), classes="msg you")
        return Static(RichMarkdown(text), classes="msg tutor")

    # ---- chat ----

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        question = event.value.strip()
        if not question:
            return
        if self.topic is None:
            self.app.notify("Create or pick a skill first.", severity="warning")
            return
        if self.busy:
            self.app.notify("The tutor is still answering…")
            return
        event.input.value = ""
        chat = self.query_one("#chat", VerticalScroll)
        await chat.mount(self._bubble("you", question))
        await chat.mount(Static("Tutor is thinking…", classes="msg thinking", id="thinking"))
        chat.scroll_end(animate=False)
        self.busy = True
        self._ask(self.topic, question)

    @work(thread=True, group="tutor")
    def _ask(self, topic: Topic, question: str) -> None:
        try:
            reply, error = learn.ask_tutor(topic, question, self.model), None
        except (claude.ClaudeError, learn.LearnError, OSError) as err:
            reply, error = None, str(err)
        self.app.call_from_thread(self._answered, topic, reply, error)

    async def _answered(self, topic: Topic, reply: str | None, error: str | None) -> None:
        self.busy = False
        for w in self.query("#thinking"):
            await w.remove()
        if error:
            self.app.notify(error, title="Tutor failed", severity="error", timeout=10)
            return
        if self.topic and self.topic.folder == topic.folder:
            chat = self.query_one("#chat", VerticalScroll)
            await chat.mount(self._bubble("tutor", reply))
            chat.scroll_end(animate=False)

    # ---- actions ----

    def action_new(self) -> None:
        def done(choice: dict | None) -> None:
            if choice:
                self.query_one("#learn-status", Static).update(f"⏳ Building a learning path for {choice['topic']}…")
                self.app.notify(f"Claude is building your {choice['topic']} path. This takes about a minute.")
                self._make(choice)

        self.app.push_screen(NewTopicDialog(), done)

    @work(thread=True, group="learn-new")
    def _make(self, choice: dict) -> None:
        try:
            topic, error = learn.make_path(self.vault.root, choice["topic"], choice["level"], choice["goal"],
                                           choice["time"], self.model, files=choice.get("files")), None
        except (claude.ClaudeError, learn.LearnError, MaterialError, OSError) as err:
            topic, error = None, str(err)
        self.app.call_from_thread(self._made, topic, error)

    async def _made(self, topic: Topic | None, error: str | None) -> None:
        self.query_one("#learn-status", Static).update("")
        if error:
            self.app.notify(error, title="Couldn't build the path", severity="error", timeout=12)
            return
        await self.reload(select=topic.name)
        self.app.notify(f"Your {topic.name} path is ready. Say 'start' to your tutor, or Open path to read it.",
                        title="Done", timeout=10)
        for notes in self.app.query("NotesView"):
            notes.tree.reload()

    def action_open_path(self) -> None:
        if self.topic:
            self.app.action_show_tab("notes")
            self.app.call_later(self.app.query_one("NotesView").open_note, self.topic.path_file)

    def action_export(self) -> None:
        if self.topic:
            folder = learn.export_skill(self.topic)
            self.app.notify(f"Claude Code skill '{folder.name}' saved to {folder}. In Claude Code, ask e.g. "
                            f"'let's continue learning {self.topic.name}'.", title="Exported", timeout=12)

    def action_delete(self) -> None:
        topic = self.topic
        if topic is None:
            return

        async def done(yes: bool | None) -> None:
            if yes:
                self.vault.trash(topic.folder)
                await self.reload()
                for notes in self.app.query("NotesView"):
                    notes.tree.reload()

        self.app.push_screen(ConfirmDialog(f"Delete '{topic.name}' (path + chat)? It goes to .trash."), done)
