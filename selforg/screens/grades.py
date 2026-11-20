"""The Grades tab: weighted categories, current grade, and what you need on the rest."""

from __future__ import annotations

from datetime import date

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label, ListItem, ListView, Select, Static

from selforg.core import grades
from selforg.core import canvas_grades
from selforg.core.grades import Category, Course, GradeError, Score
from selforg.core.vault import Vault
from selforg.screens.dialogs import ConfirmDialog
from selforg.screens.toolbar import Toolbar, ToolbarHost


class FormDialog(ModalScreen):
    """A small form. fields: [(id, label, value, placeholder)]. Dismisses with {id: text} or None.
    `check(values)` may raise GradeError/ValueError to show a message instead of closing."""

    DEFAULT_CSS = """
    FormDialog { align: center middle; }
    FormDialog > Vertical { width: 64; max-width: 95%; height: auto; padding: 1 2;
                            border: thick $accent; background: $surface; }
    FormDialog Label { margin-top: 1; color: $text-muted; }
    FormDialog #error { color: $error; height: auto; }
    FormDialog .buttons { height: auto; margin-top: 1; align-horizontal: right; }
    FormDialog .buttons Button { margin-left: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, title: str, fields: list[tuple[str, str, str, str]], check=None):
        super().__init__()
        self.title_text, self.fields, self.check = title, fields, check

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(f"[b]{self.title_text}[/b]")
            for fid, label, value, placeholder in self.fields:
                yield Label(label)
                yield Input(value, placeholder=placeholder, id=f"f-{fid}")
            yield Static("", id="error")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("Save", id="save", variant="primary")

    def _submit(self) -> None:
        values = {fid: self.query_one(f"#f-{fid}", Input).value.strip() for fid, *_ in self.fields}
        try:
            if self.check:
                self.check(values)
        except (GradeError, ValueError) as err:
            self.query_one("#error", Static).update(str(err))
            return
        self.dismiss(values)

    def on_input_submitted(self) -> None:
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self._submit() if event.button.id == "save" else self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class CourseItem(ListItem):
    def __init__(self, course: Course):
        cur = course.current()
        label = Text(course.name, style="dim bold" if course.archived else "bold")
        if course.term:
            label.append(f"  {course.term}{' · archived' if course.archived else ''}", style="dim")
        label.append(f"\n{cur:.1f}% · {grades.letter(cur)}" if cur is not None else "\nno scores yet",
                     style="green" if cur is not None and cur >= 90 and not course.archived else "dim")
        super().__init__(Label(label))
        self.course = course


def _check_score(v: dict) -> None:
    if not v["name"]:
        raise GradeError("Give it a name (e.g. Quiz 3)")
    earned = grades.parse_number(v["earned"], "Points earned")
    possible = grades.parse_number(v["possible"], "Points possible")
    if possible <= 0:
        raise GradeError("Points possible must be more than 0")
    if earned > possible * 1.5:
        raise GradeError("That's way over the points possible. Check the numbers")


def _check_category(v: dict) -> None:
    if not v["name"]:
        raise GradeError("Give the category a name (e.g. Exams)")
    if grades.parse_number(v["weight"], "Weight") > 100:
        raise GradeError("Weight is a percent of the final grade (0–100)")
    int(v.get("drop") or 0)


class GradesView(ToolbarHost, Horizontal):
    BINDINGS = [
        Binding("n", "add_course", "New class"),
        Binding("c", "add_category", "Category"),
        Binding("s", "add_score", "Score"),
        Binding("e", "edit", "Edit"),
        Binding("d,delete", "delete", "Delete"),
    ]
    DEFAULT_CSS = """
    GradesView #grades-left { width: 34; padding: 0 1; border-right: solid $panel-lighten-2; }
    GradesView #grades-title, GradesView #course-title { text-style: bold; padding: 1 0 0 0; }
    GradesView #courses { height: 1fr; }
    GradesView #grades-right { width: 1fr; padding: 0 1; }
    GradesView #summary { height: auto; margin: 1 0; padding: 1 2; background: $boost; }
    GradesView #target-row { height: auto; }
    GradesView #target { width: 22; }
    GradesView .table-title { color: $text-muted; margin-top: 1; }
    GradesView #categories { height: auto; max-height: 12; }
    GradesView #scores { height: 1fr; }
    """

    def __init__(self, vault: Vault, **kwargs):
        super().__init__(**kwargs)
        self.vault = vault
        self.courses: list[Course] = []
        self.course: Course | None = None
        self.last_table = "categories"

    def compose(self) -> ComposeResult:
        with Vertical(id="grades-left"):
            yield Static("Grades", id="grades-title")
            yield Toolbar(
                ("+ Class", "add_course", "Add a class (n)", "+"),
                ("Rename", "rename_course", "Rename the selected class", "Ren"),
                ("Delete", "delete_course", "Delete the selected class and its grades", "Del"),
                ("From syllabus", "from_syllabus", "Set up a class (and its calendar) from a syllabus file", "Syl"),
            )
            yield ListView(id="courses")
        with Vertical(id="grades-right"):
            yield Static("", id="course-title")
            with Horizontal(id="target-row"):
                yield Label("Target grade:  ")
                yield Select([(name, name) for name, _ in grades.SCALE[:-1]], value="A", allow_blank=False, id="target")
            yield Static("", id="summary")
            yield Toolbar(
                ("+ Category", "add_category", "Add a weighted category, e.g. Exams 40% (c)", "+Cat"),
                ("+ Score", "add_score", "Add a score to the selected category (s)", "+Sc"),
                ("Edit", "edit", "Edit the selected category or score (e), or double-click it", "Ed"),
                ("Delete", "delete", "Delete the selected category or score (d)", "Del"),
            )
            yield Static("Categories", classes="table-title")
            cats = DataTable(id="categories", cursor_type="row", zebra_stripes=True)
            cats.add_columns("Category", "Weight", "Average", "Scores")
            yield cats
            yield Static("Scores", classes="table-title", id="scores-title")
            scores = DataTable(id="scores", cursor_type="row", zebra_stripes=True)
            scores.add_columns("Name", "Score", "%", "Date")
            yield scores

    async def on_mount(self) -> None:
        await self.reload()

    # ---- data -----------------------------------------------------------------

    def save(self) -> bool:
        """Save, unless the change touches what Canvas owns (classes synced from Canvas are
        read-only there): then explain, and reload to undo it."""
        try:
            canvas_grades.save_checked(self.vault.root, self.courses)
            return True
        except GradeError as err:
            self.app.notify(str(err), title="Read-only", severity="warning", timeout=8)
            self.call_later(self.reload)
            return False

    async def reload(self, select: str | None = None) -> None:
        self.courses = grades.load(self.vault.root)
        keep = select or (self.course.name if self.course else None)
        lv = self.query_one("#courses", ListView)
        await lv.clear()
        shown = sorted(self.courses, key=lambda c: c.archived)  # archived terms last
        await lv.extend(CourseItem(c) for c in shown)
        names = [c.name for c in shown]
        if names:
            lv.index = names.index(keep) if keep in names else 0
            self.course = shown[lv.index]
        else:
            self.course = None
        self.show_course()

    def show_course(self) -> None:
        c = self.course
        cats = self.query_one("#categories", DataTable)
        keep = cats.cursor_row or 0
        cats.clear()
        if c is None:
            self.query_one("#course-title", Static).update("No classes yet")
            self.query_one("#summary", Static).update(
                "Click + Class to add one, or From syllabus to set one up (with its categories, exams and "
                "due dates) from your syllabus.")
            self.query_one("#scores", DataTable).clear()
            return
        self.query_one("#course-title", Static).update(c.name)
        target = self.query_one("#target", Select)
        if target.value != c.target:
            target.value = c.target
        self.query_one("#summary", Static).update("\n".join(grades.explain(c)))
        for cat in c.categories:
            avg = cat.average()
            drop = f" (drop {cat.drop_lowest})" if cat.drop_lowest else ""
            cats.add_row(Text(cat.name + drop, style="bold"), f"{cat.weight:g}%",
                         f"{avg:.1f}%" if avg is not None else Text("not graded", style="dim"), str(len(cat.scores)))
        if c.categories:
            cats.move_cursor(row=min(keep, len(c.categories) - 1))
        self.show_scores()

    def show_scores(self) -> None:
        table = self.query_one("#scores", DataTable)
        table.clear()
        cat = self.selected_category()
        self.query_one("#scores-title", Static).update(f"Scores · {cat.name}" if cat else "Scores")
        if cat is None:
            return
        dropped = {id(s) for s in cat.scores} - {id(s) for s in cat.counted()}
        for s in cat.scores:
            style = "dim strike" if id(s) in dropped else ""
            table.add_row(Text(s.name, style=style), f"{s.earned:g} / {s.possible:g}", f"{s.percent:.1f}%", s.date)

    def selected_category(self) -> Category | None:
        if not self.course or not self.course.categories:
            return None
        row = self.query_one("#categories", DataTable).cursor_row or 0
        return self.course.categories[min(row, len(self.course.categories) - 1)]

    def selected_score(self) -> Score | None:
        cat = self.selected_category()
        if not cat or not cat.scores:
            return None
        row = self.query_one("#scores", DataTable).cursor_row or 0
        return cat.scores[min(row, len(cat.scores) - 1)]

    # ---- events ---------------------------------------------------------------

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if isinstance(event.item, CourseItem):
            self.course = next((c for c in self.courses if c.name == event.item.course.name), None)
            self.show_course()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        self.last_table = event.data_table.id
        if event.data_table.id == "categories":
            self.show_scores()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self.last_table = event.data_table.id
        self.action_edit()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "target" and self.course and event.value != self.course.target:
            self.course.target = event.value
            self.save()
            self.query_one("#summary", Static).update("\n".join(grades.explain(self.course)))

    async def _changed(self) -> None:
        self.save()
        await self.reload()

    # ---- classes ---------------------------------------------------------------

    def action_add_course(self) -> None:
        async def done(v):
            if v:
                if any(c.name.lower() == v["name"].lower() for c in self.courses):
                    self.app.notify("You already have a class with that name.", severity="warning")
                    return
                self.courses.append(Course(v["name"], term=grades.current_term(self.courses)))
                self.save()
                await self.reload(select=v["name"])

        def check(v):
            if not v["name"]:
                raise GradeError("Enter the class name")
        self.app.push_screen(FormDialog("New class", [("name", "Class name", "", "e.g. CS201 Data Structures")], check), done)

    def action_rename_course(self) -> None:
        if not self.course:
            return
        course = self.course

        async def done(v):
            if v and v["name"]:
                course.name = v["name"]
                self.save()
                await self.reload(select=course.name)
        self.app.push_screen(FormDialog("Rename class", [("name", "Class name", course.name, "")]), done)

    def action_delete_course(self) -> None:
        if not self.course:
            return
        course = self.course

        async def done(yes):
            if yes:
                self.courses = [c for c in self.courses if c is not course]
                self.course = None
                await self._changed()
        self.app.push_screen(ConfirmDialog(f"Delete {course.name} and all its grades?"), done)

    def action_from_syllabus(self) -> None:
        self.app.action_import_syllabus()

    # ---- categories & scores ----------------------------------------------------

    def action_add_category(self) -> None:
        if not self.course:
            self.app.notify("Add a class first.", severity="warning")
            return
        course = self.course

        async def done(v):
            if v:
                course.categories.append(Category(v["name"], grades.parse_number(v["weight"], "Weight"),
                                                  drop_lowest=int(v.get("drop") or 0)))
                await self._changed()
        self.app.push_screen(FormDialog("New category", [
            ("name", "Category", "", "e.g. Exams, Homework, Final"),
            ("weight", "Weight (% of final grade)", "", "e.g. 40"),
            ("drop", "Drop lowest N scores (optional)", "0", "e.g. 1"),
        ], _check_category), done)

    def action_add_score(self) -> None:
        cat = self.selected_category()
        if cat is None:
            self.app.notify("Add a category first (e.g. Homework 30%).", severity="warning")
            return

        async def done(v):
            if v:
                cat.scores.append(Score(v["name"], grades.parse_number(v["earned"], "Points earned"),
                                        grades.parse_number(v["possible"], "Points possible"),
                                        v.get("date") or date.today().isoformat()))
                await self._changed()
        n = len(cat.scores) + 1
        self.app.push_screen(FormDialog(f"New score in {cat.name}", [
            ("name", "Name", f"{cat.name.rstrip('s')} {n}", ""),
            ("earned", "Points earned", "", "e.g. 18"),
            ("possible", "Out of", "100", "e.g. 20"),
            ("date", "Date (optional)", date.today().isoformat(), "YYYY-MM-DD"),
        ], _check_score), done)

    def action_edit(self) -> None:
        if self.last_table == "scores" and (score := self.selected_score()):
            async def done_s(v):
                if v:
                    score.name = v["name"]
                    score.earned = grades.parse_number(v["earned"], "Points earned")
                    score.possible = grades.parse_number(v["possible"], "Points possible")
                    score.date = v.get("date", "")
                    await self._changed()
            self.app.push_screen(FormDialog("Edit score", [
                ("name", "Name", score.name, ""), ("earned", "Points earned", f"{score.earned:g}", ""),
                ("possible", "Out of", f"{score.possible:g}", ""), ("date", "Date", score.date, "YYYY-MM-DD"),
            ], _check_score), done_s)
        elif cat := self.selected_category():
            async def done_c(v):
                if v:
                    cat.name = v["name"]
                    cat.weight = grades.parse_number(v["weight"], "Weight")
                    cat.drop_lowest = int(v.get("drop") or 0)
                    await self._changed()
            self.app.push_screen(FormDialog("Edit category", [
                ("name", "Category", cat.name, ""), ("weight", "Weight (% of final grade)", f"{cat.weight:g}", ""),
                ("drop", "Drop lowest N scores", str(cat.drop_lowest), ""),
            ], _check_category), done_c)

    def action_delete(self) -> None:
        if self.last_table == "scores" and (score := self.selected_score()):
            cat = self.selected_category()

            async def done_s(yes):
                if yes:
                    cat.scores.remove(score)
                    await self._changed()
            self.app.push_screen(ConfirmDialog(f"Delete the score '{score.name}'?"), done_s)
        elif cat := self.selected_category():
            course = self.course

            async def done_c(yes):
                if yes:
                    course.categories.remove(cat)
                    await self._changed()
            self.app.push_screen(ConfirmDialog(f"Delete the category '{cat.name}' and its {len(cat.scores)} score(s)?"),
                                 done_c)
