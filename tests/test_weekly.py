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

    def fake(prompt, *, stdin, system_prompt, model="sonnet", json_schema=None, timeout=0, **_):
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


