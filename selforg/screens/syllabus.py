"""Syllabus import UI: pick a file → Claude reads it → review checklist → import."""

from __future__ import annotations

from pathlib import Path

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, SelectionList, Static

from selforg.core import claude, syllabus
from selforg.core.materials import MaterialError
from selforg.core.syllabus import Plan

SECTION = {"event": "Calendar", "meeting": "Calendar", "task": "Tasks", "grade": "Grades"}


class SyllabusReviewDialog(ModalScreen):
    """Shows what was found; dismisses with {"chosen", "course", "folder"} or None."""

    DEFAULT_CSS = """
    SyllabusReviewDialog { align: center middle; }
    SyllabusReviewDialog > Vertical { width: 110; max-width: 96%; height: 90%; padding: 1 2;
                                      border: thick $accent; background: $surface; }
    SyllabusReviewDialog Label { color: $text-muted; margin-top: 1; }
    SyllabusReviewDialog .row { height: auto; }
    SyllabusReviewDialog .row Input { width: 1fr; }
    SyllabusReviewDialog SelectionList { height: 1fr; margin-top: 1; }
    SyllabusReviewDialog #skipped { color: $warning; height: auto; max-height: 5; }
    SyllabusReviewDialog .buttons { height: auto; margin-top: 1; align-horizontal: right; }
    SyllabusReviewDialog .buttons Button { margin-left: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, plan: Plan):
        super().__init__()
        self.plan = plan

    def compose(self) -> ComposeResult:
        p = self.plan
        counts = {k: sum(1 for i in p.items if SECTION[i.kind] == k) for k in ("Calendar", "Tasks", "Grades")}
        with Vertical():
            yield Static(f"[b]Import syllabus[/b]  {p.source.name}  ·  found {counts['Calendar']} calendar items, "
                         f"{counts['Tasks']} tasks, {counts['Grades']} grade categories")
            with Horizontal(classes="row"):
                yield Input(p.course, id="course", placeholder="Class name, e.g. CS 201")
                yield Input(f"Classes/{p.course}", id="folder", placeholder="Folder for the summary note")
            yield Label("Untick anything you don't want. Space toggles, click works too.")
            yield SelectionList[str](*[(Text(i.label), i.key, True) for i in p.items], id="items")
            if p.skipped:
                yield Static("Couldn't use: " + "; ".join(p.skipped[:8]) + (" …" if len(p.skipped) > 8 else ""),
                             id="skipped")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("Import", id="import", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id != "import":
            self.dismiss(None)
            return
        self.dismiss({"chosen": set(self.query_one(SelectionList).selected),
                      "course": self.query_one("#course", Input).value.strip() or self.plan.course,
                      "folder": self.query_one("#folder", Input).value.strip()})

    def action_cancel(self) -> None:
        self.dismiss(None)


def start_syllabus_import(app) -> None:
    """Entry point (Grades tab → From syllabus, Notes tab → Syllabus, or the command palette)."""
    from selforg.screens.learn import FilePickerDialog

    def picked(paths: list[Path] | None) -> None:
        if not paths:
            return
        app.notify(f"Claude is reading {paths[0].name}… (about a minute)", title="Syllabus", timeout=8)
        _read(app, paths[0])

    app.push_screen(FilePickerDialog("Pick your syllabus (PDF, Word or text)"), picked)


def _read(app, file: Path) -> None:
    def work() -> None:
        try:
            plan, error = syllabus.read_syllabus(file, app.config.claude_model), None
        except (claude.ClaudeError, syllabus.SyllabusError, MaterialError, OSError) as err:
            plan, error = None, str(err)
        app.call_from_thread(_review, app, plan, error)

    app.run_worker(work, thread=True, group="syllabus", exclusive=True)


def _review(app, plan: Plan | None, error: str | None) -> None:
    if error:
        app.notify(error, title="Couldn't read the syllabus", severity="error", timeout=12)
        return
    if not plan.items:
        app.notify("No dates or grading found in that file. " + "; ".join(plan.skipped[:3]),
                   title="Syllabus", severity="warning", timeout=12)
        return

    def done(choice: dict | None) -> None:
        if not choice:
            return
        counts = syllabus.apply(app.config.vault, plan, choice["chosen"], choice["course"], choice["folder"])
        added = [f"{n} {what}" for what, n in (("events", counts["events"]), ("class meeting series", counts["meetings"]),
                                               ("tasks", counts["tasks"]), ("grade categories", counts["grades"])) if n]
        msg = ", ".join(added) or "nothing new"
        if counts["duplicates"]:
            msg += f" ({counts['duplicates']} already there, skipped)"
        app.notify(f"Added {msg}. A summary note is in {choice['folder'] or 'Classes/' + choice['course']}.",
                   title="Syllabus imported", timeout=12)
        app.refresh_views()

    app.push_screen(SyllabusReviewDialog(plan), done)
