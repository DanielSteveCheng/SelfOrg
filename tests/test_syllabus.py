import asyncio
from datetime import date, time

from selforg.core import grades, syllabus
from selforg.core.claude import ClaudeResult
from selforg.core.events import CalendarStore
from selforg.core.tasks import TaskStore

TODAY = date(2026, 9, 1)
DATA = {
    "course": "CS 201", "term_start": "2026-09-01", "term_end": "2026-12-11",
    "meetings": [{"label": "Lecture", "days": ["Mon", "Wed"], "start": "14:00", "end": "15:15", "location": "Room 204"},
                 {"label": "Lab", "days": [], "start": "", "end": "", "location": ""}],
    "items": [
        {"title": "Midterm 1", "kind": "exam", "date": "2026-10-14", "time": "14:00", "end_time": "15:15", "notes": ""},
        {"title": "Quiz 2", "kind": "quiz", "date": "2026-09-23", "time": "", "end_time": "", "notes": ""},
        {"title": "HW 1: Big-O", "kind": "assignment", "date": "2026-09-12", "time": "23:59", "end_time": "", "notes": ""},
        {"title": "Project", "kind": "project", "date": "2026-11-20", "time": "", "end_time": "", "notes": ""},
        {"title": "HW 9", "kind": "assignment", "date": "", "time": "", "end_time": "", "notes": "date TBA"},
    ],
    "grading": [{"category": "Homework", "weight": 30, "drop_lowest": 1}, {"category": "Exams", "weight": 50, "drop_lowest": 0},
                {"category": "Project", "weight": 20, "drop_lowest": 0}],
    "summary": "- **Instructor:** Dr. Lee (lee@uni.edu)\n- **Office hours:** Tue 2–4",
}


def make_plan(tmp_path):
    src = tmp_path / "CS201 syllabus.txt"
    src.write_text("Syllabus text here", encoding="utf-8")
    calls = []

    def fake(prompt, *, stdin, system_prompt, model="sonnet", json_schema=None, timeout=0):
        calls.append((stdin, json_schema))
        return ClaudeResult("", DATA)

    plan = syllabus.read_syllabus(src, "haiku", today=TODAY, ask=fake)
    assert "Today's date: 2026-09-01" in calls[0][0] and calls[0][1]["required"][0] == "course"
    return plan


def test_plan_items_and_skips(tmp_path):
    plan = make_plan(tmp_path)
    kinds = [i.kind for i in plan.items]
    assert kinds.count("meeting") == 1 and kinds.count("event") == 2 and kinds.count("task") == 2 and kinds.count("grade") == 3
    assert any("Lab" in s for s in plan.skipped) and any("HW 9" in s for s in plan.skipped)


def test_apply_creates_everything_once(tmp_path):
    plan = make_plan(tmp_path)
    vault = tmp_path / "vault"
    chosen = {i.key for i in plan.items}
    counts = syllabus.apply(vault, plan, chosen, today=TODAY)
    assert counts == {"events": 2, "meetings": 2, "tasks": 2, "grades": 3, "duplicates": 0}
    cal = CalendarStore(vault)
    mid = [e for e in cal.on(date(2026, 10, 14)) if "Midterm" in e.title]
    assert mid[0].title == "CS 201: Midterm 1" and mid[0].start == time(14) and mid[0].color == "red"
    lectures = [e for e in cal.on(date(2026, 9, 2)) if "Lecture" in e.title]  # first Wednesday
    assert lectures and lectures[0].repeat == "weekly" and lectures[0].until == date(2026, 12, 11)
    assert any("Lecture" in e.title for e in cal.on(date(2026, 12, 7)))  # still repeating in December
    tasks = TaskStore(vault)
    assert [t.text for t in tasks.load(date(2026, 9, 9), today=date(2026, 9, 9))] == ["CS 201: HW 1: Big-O"]  # 3 days early
    assert tasks.open_due()[date(2026, 11, 20)][0].priority == "high"
    [course] = grades.load(vault)
    assert course.name == "CS 201" and [c.name for c in course.categories] == ["Homework", "Exams", "Project"]
    assert course.categories[0].drop_lowest == 1
    note = vault / "Classes" / "CS 201" / "CS 201 - syllabus summary.md"
    text = note.read_text(encoding="utf-8")
    assert "Dr. Lee" in text and "Midterm 1" in text and "Homework: 30%" in text
    assert (vault / "Classes" / "CS 201" / "CS201 syllabus.txt").exists()
    again = syllabus.apply(vault, plan, chosen, today=TODAY)  # importing twice adds nothing
    assert again["duplicates"] == 9 and sum(again[k] for k in ("events", "meetings", "tasks", "grades")) == 0


def test_syllabus_review_ui(tmp_path, monkeypatch):
    import tests.test_ui as ui
    from selforg.app import SelfOrgApp
    from selforg.config import Config
    from selforg.core import claude, radar, stocks, weather
    from selforg.screens.learn import FilePickerDialog
    from selforg.screens.syllabus import SyllabusReviewDialog
    from textual.widgets import SelectionList

    monkeypatch.setattr(stocks, "fetch_quote", ui.fake_quote)
    monkeypatch.setattr(radar, "fetch_radar", ui.fake_radar)
    monkeypatch.setattr(weather, "get_weather", lambda loc, unit: weather.Weather(error="offline"))
    monkeypatch.setattr(claude, "ask", lambda prompt, **kw: ClaudeResult("", DATA))
    src = tmp_path / "syllabus.txt"
    src.write_text("text", encoding="utf-8")
    vault = tmp_path / "vault"

    async def run():
        app = SelfOrgApp(Config(vault=vault))
        async with app.run_test(size=(160, 46)) as pilot:
            await pilot.press("7"); await pilot.pause()
            await pilot.click(ui.btn(app, "from_syllabus")); await pilot.pause()
            assert isinstance(app.screen, FilePickerDialog)
            app.screen.query_one("#paths").value = str(src)
            await pilot.click("#add")
            for _ in range(30):
                await pilot.pause(0.1)
                if isinstance(app.screen, SyllabusReviewDialog):
                    break
            review = app.screen
            assert isinstance(review, SyllabusReviewDialog)
            items = review.query_one(SelectionList)
            assert len(items.selected) == 8
            items.deselect(next(i.key for i in review.plan.items if i.kind == "grade"))  # untick one category
            review.query_one("#course").value = "CS201"
            await pilot.click("#import"); await pilot.pause(0.5)
            [course] = grades.load(vault)
            assert course.name == "CS201" and len(course.categories) == 2
            assert any("CS201: Midterm 1" == e.title for e in CalendarStore(vault).on(date(2026, 10, 14)))

    asyncio.run(run())
