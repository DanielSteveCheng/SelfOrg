from datetime import date

from selforg.core.tasks import Task, TaskStore, parse_line, parse_text

REF = date(2026, 11, 10)


def test_parse_text_tokens():
    t = parse_text("Finish lab report !high due:tomorrow", REF)
    assert t == Task("Finish lab report", priority="high", due=date(2026, 11, 11))


def test_bad_due_stays_in_text():
    assert parse_text("Call due:someday", REF).text == "Call due:someday"


def test_line_roundtrip():
    t = Task("Read ch 4", done=True, priority="low", due=date(2026, 11, 12))
    assert parse_line(t.to_line()) == t


def test_carry_over_unfinished(tmp_path):
    store = TaskStore(tmp_path)
    store.save(date(2026, 11, 8), [Task("old done", done=True), Task("still todo")])
    assert [t.text for t in store.load(REF, today=REF)] == ["still todo"]
    assert store.path_for(REF).exists()


def test_past_day_does_not_carry(tmp_path):
    store = TaskStore(tmp_path)
    store.save(date(2026, 11, 8), [Task("x")])
    assert store.load(date(2026, 11, 9), today=REF) == []
