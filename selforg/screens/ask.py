"""The Ask tab: ask questions about your notes; Claude answers with citations."""

from __future__ import annotations

from pathlib import Path

from rich.markdown import Markdown as RichMarkdown
from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Input, Label, ListItem, ListView, Select, Static

from selforg.core import ask as ask_core
from selforg.core import claude
from selforg.core.ask import Answer, Chunk
from selforg.core.vault import Vault, is_hidden
from selforg.screens.toolbar import Toolbar, ToolbarHost

KIND_ICON = {"note": "●", "guide": "◆", "sheet": "▣", "learn": "★", "material": "📄"}
EXAMPLES = ("What did my notes say about load factor?", "Compare skimming and penetration pricing",
            "Quiz me on photosynthesis", "What's on the CS201 cheat sheet about trees?")


class SourceItem(ListItem):
    def __init__(self, number: int, chunk: Chunk, cited: bool):
        label = Text(f"[{number}] ", style="bold yellow" if cited else "dim")
        label.append(f"{KIND_ICON.get(chunk.kind, '•')} ")
        label.append(chunk.path.stem, style="bold" if cited else "")
        if chunk.title and chunk.title != chunk.path.stem:
            label.append(f" › {chunk.title}", style="dim")
        super().__init__(Label(label))
        self.chunk = chunk
        self.tooltip = f"{chunk.rel}\n{chunk.text[:300]}…\n\nEnter / double-click: open it"

    def on_click(self, event) -> None:
        if event.chain == 2:
            self.screen.query_one(AskView).open_source(self.chunk)


class AskView(ToolbarHost, Vertical):
    BINDINGS = [
        Binding("ctrl+n", "new_chat", "New chat"),
        Binding("ctrl+s", "save_answer", "Save answer"),
    ]
    DEFAULT_CSS = """
    AskView { padding: 0 1; }
    AskView #ask-title { text-style: bold; padding: 1 0 0 0; }
    AskView #ask-top { height: auto; }
    AskView #ask-top Toolbar { width: 1fr; }
    AskView #scope { width: 40; }
    AskView #ask-body { height: 1fr; }
    AskView #answers { width: 1fr; border: round $panel-lighten-2; padding: 0 1; }
    AskView #ask-side { width: 44; padding: 0 0 0 1; }
    AskView #sources-title { text-style: bold; color: $text-muted; }
    AskView #sources { height: 1fr; }
    AskView .q { color: $accent; text-style: bold; margin-top: 1; height: auto; }
    AskView .a { height: auto; margin-top: 1; }
    AskView .thinking { color: $text-muted; text-style: italic; margin-top: 1; }
    AskView .hint { color: $text-muted; margin-top: 1; height: auto; }
    """

    def __init__(self, vault: Vault, model: str = "sonnet", **kwargs):
        super().__init__(**kwargs)
        self.vault = vault
        self.model = model
        self.history: list[tuple[str, str]] = []
        self.last: tuple[str, Answer] | None = None
        self.busy = False

    def compose(self) -> ComposeResult:
        yield Static("Ask your notes", id="ask-title")
        with Horizontal(id="ask-top"):
            yield Toolbar(
                ("New chat", "new_chat", "Start over (Ctrl+N)"),
                ("Save answer", "save_answer", "Save the last answer as a note in Ask/, with links to its sources (Ctrl+S)"),
            )
            yield Select([("Everything", "")], value="", allow_blank=False, id="scope")
        with Horizontal(id="ask-body"):
            yield VerticalScroll(id="answers")
            with Vertical(id="ask-side"):
                yield Static("Sources", id="sources-title")
                yield ListView(id="sources")
        yield Input(placeholder="Ask a question about your notes… (Enter)", id="question")

    def on_mount(self) -> None:
        self.refresh_scopes()
        self._intro()

    def on_show(self) -> None:
        self.refresh_scopes()

    def refresh_scopes(self) -> None:
        """Scope choices: everything, or one top-level folder (e.g. a class)."""
        options = [("Everything", "")]
        root = self.vault.root
        if root.is_dir():
            for top in sorted(p for p in root.iterdir() if p.is_dir() and not is_hidden(p)):
                options.append((f"Only {top.name}", top.name))
                for sub in sorted(p for p in top.iterdir() if p.is_dir() and not is_hidden(p) and p.name != "study"):
                    options.append((f"Only {top.name}/{sub.name}", f"{top.name}/{sub.name}"))
        select = self.query_one("#scope", Select)
        current = select.value
        select.set_options(options)
        select.value = current if current in [v for _, v in options] else ""

    def _scope(self) -> Path | None:
        value = self.query_one("#scope", Select).value
        return self.vault.root / value if value else None

    def _intro(self) -> None:
        answers = self.query_one("#answers", VerticalScroll)
        text = Text("Ask anything about your notes, study guides, cheat sheets, Learn paths and the slides "
                    "or PDFs you've added. Claude answers only from them and cites where each fact came "
                    "from [1]. The sources appear on the right: double-click one to open it.\n\nTry:\n",
                    style="dim")
        for ex in EXAMPLES:
            text.append(f"  • {ex}\n", style="dim italic")
        if not claude.available():
            text.append("\n⚠ Claude Code wasn't found. Install it and run `claude` once to log in.", style="red")
        answers.mount(Static(text, classes="hint"))

    # ---- asking ----

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "question":
            return
        question = event.value.strip()
        if not question:
            return
        if self.busy:
            self.app.notify("Still answering the last question…")
            return
        event.input.value = ""
        answers = self.query_one("#answers", VerticalScroll)
        for hint in self.query(".hint"):
            await hint.remove()
        await answers.mount(Static(Text(f"Q: {question}"), classes="q"))
        await answers.mount(Static("Searching your notes and asking Claude…", classes="thinking", id="thinking"))
        answers.scroll_end(animate=False)
        self.busy = True
        self._ask(question, list(self.history), self._scope())

    @work(thread=True, exclusive=True, group="ask")
    def _ask(self, question: str, history, scope) -> None:
        try:
            result, error = ask_core.ask(self.vault, question, history, scope, self.model), None
        except (claude.ClaudeError, OSError) as err:
            result, error = None, str(err)
        self.app.call_from_thread(self._answered, question, result, error)

    async def _answered(self, question: str, result: Answer | None, error: str | None) -> None:
        self.busy = False
        for w in self.query("#thinking"):
            await w.remove()
        answers = self.query_one("#answers", VerticalScroll)
        if error:
            await answers.mount(Static(Text(f"⚠ {error}", style="red"), classes="a"))
            return
        self.history.append((question, result.text))
        self.last = (question, result)
        await answers.mount(Static(RichMarkdown(result.text), classes="a"))
        answers.scroll_end(animate=False)
        await self._show_sources(result)

    async def _show_sources(self, result: Answer) -> None:
        lv = self.query_one("#sources", ListView)
        await lv.clear()
        cited = set(result.cited())
        order = sorted(range(1, len(result.sources) + 1), key=lambda n: (n not in cited, n))
        await lv.extend(SourceItem(n, result.sources[n - 1], n in cited) for n in order)
        title = f"Sources ({len(cited)} cited of {len(result.sources)} found)" if result.sources else \
            "Sources: nothing matched. Try other words, or check the scope"
        self.query_one("#sources-title", Static).update(title)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, SourceItem):
            self.open_source(event.item.chunk)

    def open_source(self, chunk: Chunk) -> None:
        if chunk.kind == "material":
            self.app.open_url(chunk.path.as_uri())
            self.app.notify(f"Opened {chunk.path.name}" + (f" (see {chunk.title})" if chunk.title else ""), timeout=4)
        elif chunk.kind == "learn":
            self.app.navigate_to("learn", chunk.path, chunk.path.parent.name)
        else:
            self.app.navigate_to("note", chunk.path, chunk.path.stem, line=chunk.line)

    # ---- actions ----

    async def action_new_chat(self) -> None:
        self.history, self.last = [], None
        await self.query_one("#answers", VerticalScroll).remove_children()
        await self.query_one("#sources", ListView).clear()
        self.query_one("#sources-title", Static).update("Sources")
        self._intro()
        self.query_one("#question", Input).focus()

    def action_save_answer(self) -> None:
        if self.last is None:
            self.app.notify("Ask something first.", severity="warning")
            return
        path = ask_core.save_answer(self.vault, *self.last)
        self.app.notify(f"Saved as {self.vault.rel(path)}", timeout=5)
        for notes in self.app.query("NotesView"):
            notes.tree.reload()
