import asyncio
from datetime import date, timedelta

from selforg.core import grades, srs, study, weekly
from selforg.core.claude import ClaudeError, ClaudeResult
from selforg.core.events import CalendarStore, make_event
from selforg.core.tasks import Task, TaskStore

TODAY = date(2026, 11, 13)


def setup_vault(root):
    tasks = TaskStore(root)
    tasks.save(TODAY - timedelta(days=2), [Task("Essay draft", done=True), Task("Old HW", due=TODAY - timedelta(days=1))])
    tasks.save(TODAY, [Task("Lab report", due=TODAY + timedelta(days=3)), Task("Read ch 5", done=True)])
    cal = CalendarStore(root)
    cal.add(make_event(str(TODAY + timedelta(days=4)), "CS201 Midterm", "14:00"))
    cal.add(make_event(str(TODAY - timedelta(days=1)), "Club meeting", "18:00"))
    grades.save(root, [grades.Course("CS201", [grades.Category("Exams", 100, [grades.Score("Q", 90, 100)])])])
    deck_dir = root / "CS" / "study"
    deck_dir.mkdir(parents=True)
    (root / "CS" / "lec.md").write_text("# lec\n", encoding="utf-8")
    review = srs.schedule(None, "good", TODAY - timedelta(days=1))
    study.save_deck(deck_dir / "lec - flashcards.json",
                    {"title": "Lec", "cards": [{"front": "a?", "back": "a", "review": review}, {"front": "b?", "back": "b"}]})


def test_gather_facts(tmp_path):
    setup_vault(tmp_path)
    f = weekly.gather(tmp_path, TODAY)
    assert f.done == ["Essay draft", "Read ch 5"]
    assert f.overdue == ["Old HW (was due Thu Nov 12)"] and f.due_next == ["Lab report (due Mon Nov 16)"]
    assert f.exams_next == ["Tue Nov 17 14:00: CS201 Midterm"] and f.events_past == 1
    assert f.cards_reviewed == 1 and f.cards_due_now == 2  # reviewed yesterday (due again today) + 1 new
    assert f.grades == ["CS201: 90.0% (A-)"]
    md = weekly.facts_markdown(f)
    assert "**Tasks done** (2)" in md and "**Flashcards reviewed this week:** 1" in md


def test_write_review_with_and_without_claude(tmp_path):
    setup_vault(tmp_path)
    calls = []

    def fake(prompt, *, stdin, system_prompt, model="sonnet", json_schema=None, timeout=0):
        calls.append(stdin)
        return ClaudeResult("## How the week went\nGood week.")

    path, warning = weekly.write_review(tmp_path, "haiku", TODAY, ask=fake)
    text = path.read_text(encoding="utf-8")
    assert path.name == "2026-W46 review.md" and warning is None
    assert "Good week." in text and "## The numbers" in text and "CS201 Midterm" in calls[0]

    def broken(*a, **k):
        raise ClaudeError("usage limit")
    path, warning = weekly.write_review(tmp_path, "haiku", TODAY, ask=broken)
    assert warning == "usage limit" and "just the numbers" in path.read_text(encoding="utf-8")


def test_review_button_opens_note(tmp_path, monkeypatch):
    import tests.test_ui as ui
    from selforg.app import SelfOrgApp
    from selforg.config import Config
    from selforg.core import claude, radar, stocks, weather
    from selforg.screens.notes import NotesView
    from textual.widgets import TabbedContent

    monkeypatch.setattr(stocks, "fetch_quote", ui.fake_quote)
    monkeypatch.setattr(radar, "fetch_radar", ui.fake_radar)
    monkeypatch.setattr(weather, "get_weather", lambda loc, unit: weather.Weather(error="offline"))
    monkeypatch.setattr(claude, "ask", lambda prompt, **kw: ClaudeResult("## How the week went\nSolid."))

    async def run():
        app = SelfOrgApp(Config(vault=tmp_path / "vault"))
        async with app.run_test(size=(160, 44)) as pilot:
            await pilot.pause(0.3)
            await pilot.click(ui.btn(app, "weekly_review"))
            for _ in range(40):
                await pilot.pause(0.1)
                if app.query_one(TabbedContent).active == "notes":
                    break
            await pilot.pause(0.3)
            current = app.query_one(NotesView).current
            assert current and current.parent.name == "Reviews" and "Solid." in current.read_text(encoding="utf-8")

    asyncio.run(run())
