"""The Study tab: generated study material + spaced-repetition flashcard review."""

from __future__ import annotations

import itertools
import time
from datetime import date
from pathlib import Path

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label, Select, Static

from selforg.core import claude, srs, study
from selforg.core.study import StudyItem
from selforg.core.vault import Vault
from selforg.screens.dialogs import ConfirmDialog
from selforg.screens.toolbar import Toolbar, ToolbarHost

KINDS = {"guide": "Study guide", "cards": "Flashcards", "sheet": "Cheat sheet"}
KIND_ICONS = {"cards": "▤ Cards", "sheet": "▦ Sheet", "guide": "▧ Guide"}
SHEET_FORMATS = [
    ("Letter page (8.5×11, 3 columns)", "letter"),
    ("Legal page (8.5×14)", "legal"),
    ("A4 page", "a4"),
    ("Half-letter (5.5×8.5)", "half-letter"),
    ("Index card 3×5", "index-3x5"),
    ("Index card 4×6", "index-4x6"),
]


# ---- dialogs ------------------------------------------------------------------

class GenerateDialog(ModalScreen):
    """Pick what to make (and from what). Dismisses with a dict or None."""

    DEFAULT_CSS = """
    GenerateDialog { align: center middle; }
    GenerateDialog > Vertical { width: 76; max-width: 95%; height: auto; max-height: 95%; padding: 1 2;
                                border: thick $accent; background: $surface; }
    GenerateDialog Label { margin-top: 1; color: $text-muted; }
    GenerateDialog #pick { height: 14; border: round $panel-lighten-2; }
    GenerateDialog .row { height: auto; }
    GenerateDialog .row > * { width: 1fr; }
    GenerateDialog #error { color: $error; height: auto; }
    GenerateDialog .buttons { height: auto; margin-top: 1; align-horizontal: right; }
    GenerateDialog .buttons Button { margin-left: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, vault: Vault, target: Path | None = None, kind: str = "cards",
                 fmt: str = "letter", sides: int = 2, instructions: str = "", title: str = ""):
        super().__init__()
        self.vault, self.target, self.kind = vault, target, kind
        self.fmt, self.sides, self.instructions = fmt, int(sides or 2), instructions
        self.title_text = title or "Make study material with Claude"

    def compose(self) -> ComposeResult:
        from selforg.screens.notes import NoteTree

        with Vertical():
            yield Static(f"[b]{self.title_text}[/b]")
            yield Label("What to make")
            yield Select([(label, k) for k, label in KINDS.items()], value=self.kind, allow_blank=False, id="kind")
            if self.target is None:
                yield Label("From which note or folder (a folder uses every note inside it)")
                yield NoteTree(self.vault.root, id="pick")
            else:
                yield Label(f"From: {self.vault.rel(self.target)}")
            yield Label("Cheat sheet format / sides", id="sheet-label")
            with Horizontal(classes="row", id="sheet-row"):
                yield Select(SHEET_FORMATS, value=self.fmt if self.fmt in dict((v, k) for k, v in SHEET_FORMATS)
                             else "letter", allow_blank=False, id="format")
                yield Select([("Both sides", 2), ("One side", 1)], value=2 if self.sides != 1 else 1,
                             allow_blank=False, id="sides")
            yield Label("Notes for Claude (optional): anything to focus on, skip, or do differently")
            yield Input(self.instructions, id="instructions",
                        placeholder="e.g. focus on chapter 3 formulas · skip the history part · max 20 cards")
            yield Static("", id="error")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("Generate", id="go", variant="primary")

    def on_mount(self) -> None:
        self._toggle_sheet_options()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "kind":
            self._toggle_sheet_options()

    def _toggle_sheet_options(self) -> None:
        show = self.query_one("#kind", Select).value == "sheet"
        self.query_one("#sheet-label").display = show
        self.query_one("#sheet-row").display = show

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id != "go":
            self.dismiss(None)
            return
        target = self.target
        if target is None:
            node = self.query_one("#pick").cursor_node
            if node is None or node.data is None:
                self.query_one("#error", Static).update("Pick a note or folder first.")
                return
            target = Path(node.data.path)
        self.dismiss({"kind": self.query_one("#kind", Select).value, "target": target,
                      "instructions": self.query_one("#instructions", Input).value.strip(),
                      "format": self.query_one("#format", Select).value,
                      "sides": self.query_one("#sides", Select).value})

    def on_input_submitted(self) -> None:
        self.query_one("#go", Button).press()

    def action_cancel(self) -> None:
        self.dismiss(None)


# ---- review -------------------------------------------------------------------

class ReviewPanel(ToolbarHost, Vertical):
    """Flashcard review with spaced repetition."""

    can_focus = True
    BINDINGS = [
        Binding("space", "flip", "Show answer"),
        Binding("1", "rate('again')", "Again"),
        Binding("2", "rate('hard')", "Hard"),
        Binding("3", "rate('good')", "Good"),
        Binding("4", "rate('easy')", "Easy"),
        Binding("h", "hint", "Hint"),
        Binding("escape", "end", "End review"),
    ]
    DEFAULT_CSS = """
    ReviewPanel { padding: 0 1; }
    ReviewPanel:focus-within, ReviewPanel:focus { background: $boost; }
    ReviewPanel #rv-title { text-style: bold; padding: 1 0 0 0; }
    ReviewPanel #rv-progress { color: $text-muted; }
    ReviewPanel #rv-card { height: 1fr; border: round $accent; padding: 1 2; margin: 1 0; }
    ReviewPanel #rv-front { text-style: bold; text-align: center; width: 100%; }
    ReviewPanel #rv-hint { color: $text-muted; text-style: italic; text-align: center; width: 100%; margin-top: 1; }
    ReviewPanel #rv-back { text-align: center; width: 100%; margin-top: 1; color: $success; }
    ReviewPanel #rv-rate { height: auto; }
    ReviewPanel #rv-rate Button { width: 1fr; margin-right: 1; }
    ReviewPanel #rv-show { width: 100%; }
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.item: StudyItem | None = None
        self.deck: dict | None = None
        self.queue: list[dict] = []
        self.current: dict | None = None
        self.flipped = False
        self.reviewed = 0
        self.again_ids: set[str] = set()

    def compose(self) -> ComposeResult:
        yield Static("Review", id="rv-title")
        yield Static("Pick a flashcard deck on the left and press Review (or Enter).", id="rv-progress")
        with VerticalScroll(id="rv-card"):
            yield Static("", id="rv-front")
            yield Static("", id="rv-hint")
            yield Static("", id="rv-back")
        yield Button("Show answer (Space)", id="rv-show", variant="primary")
        with Horizontal(id="rv-rate"):
            for i, (rating, variant) in enumerate(zip(srs.RATINGS, ("error", "warning", "success", "primary")), 1):
                yield Button(rating.title(), id=f"rate-{rating}", variant=variant)
        yield Static("Space flip · 1 Again · 2 Hard · 3 Good · 4 Easy · h hint · Esc end", id="rv-keys")

    def on_mount(self) -> None:
        self._show_buttons()

    def start(self, item: StudyItem) -> None:
        self.item = item
        try:
            self.deck = study.load_deck(item.path)
        except study.StudyError as err:
            self.app.notify(str(err), severity="error")
            return
        self.queue = study.due_cards(self.deck, date.today())
        self.reviewed, self.again_ids = 0, set()
        self.query_one("#rv-title", Static).update(f"Review · {self.deck.get('title', item.title)}")
        self._next()
        self.focus()

    def _next(self) -> None:
        self.flipped = False
        if not self.queue:
            self.current = None
            done = f"Done! You reviewed {self.reviewed} card{'s' if self.reviewed != 1 else ''}." if self.reviewed else \
                   "Nothing due in this deck today. 🎉"
            upcoming = sorted(c["review"]["due"] for c in (self.deck or {}).get("cards", []) if c.get("review"))
            nxt = f" Next review: {upcoming[0]}." if upcoming else ""
            self.query_one("#rv-progress", Static).update(done + nxt)
            for wid in ("#rv-front", "#rv-hint", "#rv-back"):
                self.query_one(wid, Static).update("")
            self._show_buttons()
            return
        self.current = self.queue.pop(0)
        new = sum(1 for c in self.queue if not c.get("review"))
        status = "new card" if not self.current.get("review") else "review"
        self.query_one("#rv-progress", Static).update(
            f"{status} · {len(self.queue)} left after this ({new} new) · {self.reviewed} done")
        self.query_one("#rv-front", Static).update(Text(self.current["front"]))
        self.query_one("#rv-hint", Static).update("")
        self.query_one("#rv-back", Static).update("")
        self._show_buttons()

    def _show_buttons(self) -> None:
        active = self.current is not None
        self.query_one("#rv-show").display = active and not self.flipped
        self.query_one("#rv-rate").display = active and self.flipped
        if active and self.flipped:
            labels = srs.preview(self.current.get("review"), date.today())
            for i, rating in enumerate(srs.RATINGS, 1):
                self.query_one(f"#rate-{rating}", Button).label = f"{i} {rating.title()} · {labels[rating]}"

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id or ""
        if bid == "rv-show":
            event.stop()
            self.action_flip()
        elif bid.startswith("rate-"):
            event.stop()
            self.action_rate(bid.removeprefix("rate-"))

    def action_flip(self) -> None:
        if self.current is None or self.flipped:
            return
        self.flipped = True
        self.query_one("#rv-back", Static).update(Text(self.current["back"]))
        self._show_buttons()

    def action_hint(self) -> None:
        if self.current and self.current.get("hint"):
            self.query_one("#rv-hint", Static).update(f"Hint: {self.current['hint']}")

    def action_rate(self, rating: str) -> None:
        if self.current is None or not self.flipped:
            return
        card = self.current
        card["review"] = srs.schedule(card.get("review"), rating, date.today())
        self.reviewed += 1
        if rating == "again" and card["id"] not in self.again_ids:
            self.again_ids.add(card["id"])  # see it once more this session
            self.queue.append(card)
        study.save_deck(self.item.path, self.deck)
        self._next()
        self.post_message(StudyView.Changed())

    def action_end(self) -> None:
        self.queue, self.current = [], None
        self._next()
        self.screen.query_one(StudyView).query_one(DataTable).focus()


# ---- the tab ------------------------------------------------------------------

class StudyView(ToolbarHost, Horizontal):
    class Changed(Message):
        """Study material changed (e.g. a review was saved): refresh the list."""

    BINDINGS = [
        Binding("n", "new", "New"),
        Binding("enter", "primary", "Review / open", show=False),
        Binding("o", "open", "Open"),
        Binding("e", "edit_source", "Edit"),
        Binding("b", "rebuild", "Rebuild"),
        Binding("g", "regenerate", "Regenerate"),
        Binding("d,delete", "delete", "Delete"),
    ]
    DEFAULT_CSS = """
    StudyView #study-left { width: 55%; padding: 0 1; border-right: solid $panel-lighten-2; }
    StudyView #study-title { text-style: bold; padding: 1 0 0 0; }
    StudyView #jobs { color: $warning; height: auto; }
    StudyView #study-help { color: $text-muted; height: auto; margin-top: 1; }
    StudyView DataTable { height: 1fr; }
    StudyView ReviewPanel { width: 1fr; }
    """

    def __init__(self, vault: Vault, model: str = "sonnet", **kwargs):
        super().__init__(**kwargs)
        self.vault = vault
        self.model = model
        self.items: list[StudyItem] = []
        self.jobs: dict[int, str] = {}
        self._job_started: dict[int, float] = {}
        self._job_ids = itertools.count(1)

    def compose(self) -> ComposeResult:
        with Vertical(id="study-left"):
            yield Static("Study materials", id="study-title")
            yield Toolbar(
                ("+ New", "new", "Make a study guide, flashcards or a cheat sheet with Claude (n)", "+"),
                ("Review", "review", "Review the selected flashcard deck (Enter)", "Rev"),
                ("Open", "open", "Open in the browser: deck / printable cheat sheet (o)", "Open"),
                ("Edit", "edit_source", "Edit the source text in the Notes tab (e)", "Ed"),
                ("Rebuild", "rebuild", "Rebuild the HTML after editing the source (b)", "Bld"),
                ("Regenerate", "regenerate", "Ask Claude to make it again from the notes (g)", "Gen"),
                ("Delete", "delete", "Move to the vault's .trash (d)", "Del"),
            )
            yield Static("", id="jobs")
            table = DataTable(cursor_type="row", zebra_stripes=True)
            table.add_columns("Type", "Title", "From", "Status")
            yield table
            yield Static("", id="study-help")
        yield ReviewPanel()

    def on_mount(self) -> None:
        self.reload()
        self._update_jobs()
        self.set_interval(1, self._update_jobs)

    # ---- listing ------------------------------------------------------------

    def reload(self) -> None:
        table = self.query_one(DataTable)
        keep = table.cursor_row
        self.items = study.list_items(self.vault)
        table.clear()
        for item in self.items:
            if item.kind == "cards":
                if item.due or item.new:
                    status = Text(f"{item.due} due · {item.new} new", style="bold yellow")
                else:
                    status = Text("all caught up", style="green")
                status.append(f" / {item.total}", style="dim")
            elif item.kind == "sheet":
                status = Text(f"{item.extra.get('format')} · {item.extra.get('sides')} side(s)", style="dim")
            else:
                status = Text("notes", style="dim")
            table.add_row(KIND_ICONS[item.kind], item.title, item.source, status)
        if self.items:
            table.move_cursor(row=min(keep or 0, len(self.items) - 1))
        help_text = ("Nothing yet. Press + New, or select a note in the Notes tab and click "
                     "Guide / Cards / Sheet." if not self.items else
                     "Files live in a study/ folder next to the notes they came from.")
        if not claude.available():
            help_text = "⚠ Claude Code wasn't found, so generating won't work. Install it and run `claude` once to log in.\n" + help_text
        self.query_one("#study-help", Static).update(help_text)

    def on_study_view_changed(self, message: "StudyView.Changed") -> None:
        self.reload()

    def select_path(self, path: Path) -> None:
        """Highlight the item stored at `path` (used by the knowledge web)."""
        for i, item in enumerate(self.items):
            if item.path == path:
                table = self.query_one(DataTable)
                table.move_cursor(row=i)
                table.focus()
                return

    def selected(self) -> StudyItem | None:
        table = self.query_one(DataTable)
        if not self.items or table.cursor_row is None:
            return None
        return self.items[min(table.cursor_row, len(self.items) - 1)]

    # ---- generation (background jobs) -----------------------------------------

    def start_generation(self, kind: str, target: Path, fmt: str = "letter", sides: int = 2,
                         instructions: str = "") -> None:
        job = next(self._job_ids)
        what = KINDS[kind].lower()
        self.jobs[job] = f"{what} from {self.vault.rel(target)}"
        self._job_started[job] = time.monotonic()
        self._update_jobs()
        self.app.notify(f"Claude is making a {what} from {self.vault.rel(target)}… "
                        "You can keep working; this can take a minute.", timeout=6)
        self._run_job(job, kind, target, fmt, sides, instructions)

    @work(thread=True)
    def _run_job(self, job: int, kind: str, target: Path, fmt: str, sides: int, instructions: str = "") -> None:
        try:
            if kind == "guide":
                path = study.make_guide(self.vault, target, self.model, instructions=instructions)
                msg = f"Study guide ready: {self.vault.rel(path)}"
            elif kind == "cards":
                _, _, n = study.make_flashcards(self.vault, target, self.model, instructions=instructions)
                msg = f"Flashcards ready: {n} cards from {self.vault.rel(target)}. Review them in the Study tab."
            else:
                md, _ = study.make_cheatsheet(self.vault, target, self.model, fmt=fmt, sides=int(sides),
                                              instructions=instructions)
                msg = f"Cheat sheet ready: {self.vault.rel(md)}. Select it and press Open to print."
            self.app.call_from_thread(self._job_done, job, msg, None)
        except (claude.ClaudeError, study.StudyError, OSError) as err:
            self.app.call_from_thread(self._job_done, job, None, str(err))

    def _job_done(self, job: int, message: str | None, error: str | None) -> None:
        self.jobs.pop(job, None)
        self._update_jobs()
        if error:
            self.app.notify(error, title="Study material failed", severity="error", timeout=12)
        else:
            self.app.notify(message, title="Done", timeout=10)
        self.reload()
        for notes in self.app.query("NotesView"):
            notes.tree.reload()

    def _update_jobs(self) -> None:
        lines = [f"⏳ Making {desc}… {int(time.monotonic() - self._job_started.get(j, time.monotonic()))}s"
                 for j, desc in self.jobs.items()]
        jobs = self.query_one("#jobs", Static)
        jobs.update("\n".join(lines))
        jobs.display = bool(lines)

    # ---- actions --------------------------------------------------------------

    def action_new(self, target: Path | None = None, kind: str = "cards", fmt: str = "letter",
                   sides: int = 2, instructions: str = "", title: str = "") -> None:
        def done(choice: dict | None) -> None:
            if choice:
                self.start_generation(choice["kind"], choice["target"], choice["format"], choice["sides"],
                                      choice.get("instructions", ""))

        self.app.push_screen(GenerateDialog(self.vault, target, kind, fmt, sides, instructions, title), done)

    def action_primary(self) -> None:
        item = self.selected()
        if item and item.kind == "cards":
            self.action_review()
        else:
            self.action_open()

    def action_review(self) -> None:
        item = self.selected()
        if item is None:
            return
        if item.kind != "cards":
            self.app.notify("Review works on flashcard decks. Use Open for guides and cheat sheets.")
            return
        self.query_one(ReviewPanel).start(item)

    def action_open(self) -> None:
        item = self.selected()
        if item is None:
            return
        if item.kind == "guide":
            self.action_edit_source()
        elif item.html:
            self.app.open_url(item.html.as_uri())
        else:
            self.app.notify("No HTML yet. Press Rebuild first.", severity="warning")

    def action_edit_source(self) -> None:
        item = self.selected()
        if item is None:
            return
        if item.kind == "cards":
            self.app.notify("Decks come from your notes: edit the notes, then Regenerate (your review progress is kept).")
            return
        self.app.action_show_tab("notes")
        notes = self.app.query_one("NotesView")
        self.app.call_later(notes.open_note, item.path)

    def action_rebuild(self) -> None:
        item = self.selected()
        if item is None or item.kind == "guide":
            return
        try:
            html = study.rebuild_cheatsheet(item.path) if item.kind == "sheet" else study.rebuild_deck_html(item.path)
        except (study.StudyError, OSError) as err:
            self.app.notify(str(err), severity="error")
            return
        self.app.notify(f"Rebuilt {html.name}")

    def action_regenerate(self) -> None:
        item = self.selected()
        if item is None:
            return
        target = self.vault.root / item.source if item.source else None
        if target is None or not target.exists():
            self.app.notify("Couldn't find the notes this came from. Use + New instead.", severity="warning")
            return
        fmt, sides = item.extra.get("format", "letter"), int(item.extra.get("sides", 2) or 2)
        # Reopen the form with the same settings and notes, so they can be tweaked first.
        self.action_new(target, item.kind, fmt, sides, item.extra.get("instructions", ""),
                        title=f"Regenerate: {item.title}")

    def action_delete(self) -> None:
        item = self.selected()
        if item is None:
            return

        def done(yes: bool | None) -> None:
            if yes:
                for path in (item.path, item.path.with_suffix(".html")):
                    if path.exists() and (item.kind != "guide" or path == item.path):
                        self.vault.trash(path)
                self.reload()
                for notes in self.app.query("NotesView"):
                    notes.tree.reload()

        self.app.push_screen(ConfirmDialog(f"Delete {KINDS[item.kind].lower()} '{item.title}'?"), done)

