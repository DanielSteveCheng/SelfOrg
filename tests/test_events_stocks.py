from datetime import date, time

import pytest

from selforg.core.events import CalendarStore, Event, EventError, make_event, parse_line
from selforg.core.stocks import Watchlist, normalize_symbol, parse_chart, sparkline
from selforg.screens.calendar_panel import month_grid, shift_month

D = date(2026, 11, 10)


# ---- events -----------------------------------------------------------------

def test_event_line_roundtrip():
    e = Event(D, "CS201 lecture", time(14), time(15, 30), "Room 204")
    assert e.to_line() == "- 2026-11-10 | 14:00-15:30 | CS201 lecture | Room 204"
    assert parse_line(e.to_line()) == e


def test_all_day_and_pipes_in_title():
    e = Event(D, "A | B")
    assert parse_line(e.to_line()) == Event(D, "A / B")


@pytest.mark.parametrize("args, msg", [
    (("2026-11-10", ""), "Title"),
    (("nope", "x"), "Date"),
    (("2026-11-10", "x", "25:00"), "Time"),
    (("2026-11-10", "x", "", "10:00"), "start time"),
    (("2026-11-10", "x", "10:00", "09:00"), "after"),
])
def test_make_event_validation(args, msg):
    with pytest.raises(EventError, match=msg):
        make_event(*args)


def test_store_add_replace_remove_across_months(tmp_path):
    store = CalendarStore(tmp_path)
    a = make_event("2026-11-10", "Lab", "09:00")
    b = make_event("2026-11-10", "Birthday")
    store.add(a)
    store.add(b)
    assert store.on(D) == [b, a]  # all-day sorts first
    moved = make_event("2026-12-01", "Lab", "09:00")
    store.replace(a, moved)
    assert store.on(D) == [b] and store.on(date(2026, 12, 1)) == [moved]
    store.remove(b)
    assert store.on(D) == []


def test_repeat_rules():
    weekly = make_event("2026-11-10", "Lecture", "14:00", repeat="weekly", until_text="2026-11-24")
    assert [weekly.occurs_on(date(2026, 11, n)) for n in (3, 10, 17, 24, 25)] == [False, True, True, True, False]
    assert not weekly.occurs_on(date(2026, 12, 1))  # past 'until'
    yearly = make_event("2000-03-14", "Mom's birthday", repeat="yearly")
    assert yearly.occurs_on(date(2031, 3, 14)) and not yearly.occurs_on(date(2031, 3, 15))
    monthly = make_event("2026-01-31", "Rent", repeat="monthly")
    assert monthly.occurs_on(date(2026, 3, 31)) and not monthly.occurs_on(date(2026, 2, 28))
    daily = make_event("2026-11-10", "Stretch", repeat="daily")
    assert daily.occurs_on(date(2027, 1, 1)) and not daily.occurs_on(date(2026, 11, 9))


@pytest.mark.parametrize("kwargs, msg", [
    (dict(until_text="2026-12-01"), "only applies"),
    (dict(repeat="weekly", until_text="2026-01-01"), "on or after"),
    (dict(repeat="hourly"), "Unknown"),
])
def test_repeat_validation(kwargs, msg):
    with pytest.raises(EventError, match=msg):
        make_event("2026-11-10", "x", **kwargs)


def test_repeat_line_roundtrip():
    e = make_event("2000-03-14", "Birthday", repeat="yearly", until_text="2050-01-01")
    e = Event(**{**e.__dict__, "skips": (date(2027, 3, 14),)})
    line = e.to_line()
    assert line == "- 2000-03-14 | all-day | Birthday |  | repeat:yearly until:2050-01-01 skip:2027-03-14"
    assert parse_line(line) == e


def test_store_repeating_events(tmp_path):
    store = CalendarStore(tmp_path)
    store.add(make_event("2000-11-12", "Mom's birthday", repeat="yearly"))
    store.add(make_event("2026-11-02", "Lab", "09:00", repeat="weekly"))
    store.add(make_event("2026-11-10", "Dentist", "11:00"))
    nov = store.month(2026, 11)
    assert [(e.day.day, e.title) for e in nov] == [
        (2, "Lab"), (9, "Lab"), (10, "Dentist"), (12, "Mom's birthday"), (16, "Lab"), (23, "Lab"), (30, "Lab")]
    assert not (tmp_path / "_calendar" / "2000-11.md").exists()  # repeats stored once, in recurring.md

    # delete one occurrence, then the series
    lab_16 = next(e for e in nov if e.day.day == 16)
    store.remove_occurrence(lab_16)
    assert [e.day.day for e in store.month(2026, 11) if e.title == "Lab"] == [2, 9, 23, 30]
    store.remove(next(e for e in store.on(date(2026, 11, 9))))
    assert [e.title for e in store.month(2026, 11)] == ["Dentist", "Mom's birthday"]

    # editing an occurrence edits the whole series
    bday = store.on(date(2026, 11, 12))[0]
    store.replace(bday, Event(**{**bday.series().__dict__, "title": "Mom's bday 🎂"}))
    assert store.on(date(2030, 11, 12))[0].title == "Mom's bday 🎂"


def test_event_color_roundtrip():
    e = make_event("2026-11-10", "Exam", "09:00", color="red")
    assert e.to_line() == "- 2026-11-10 | 09:00 | Exam |  | color:red"
    assert parse_line(e.to_line()) == e
    r = make_event("2000-03-14", "Bday", repeat="yearly", color="green")
    assert parse_line(r.to_line()) == r and r.to_line().endswith("repeat:yearly color:green")
    assert make_event("2026-11-10", "Plain").to_line() == "- 2026-11-10 | all-day | Plain |"  # default color not written
    with pytest.raises(EventError, match="color"):
        make_event("2026-11-10", "x", color="chartreuse")


def test_task_dots_and_summary(tmp_path):
    from selforg.core.tasks import Task, TaskStore
    from selforg.screens.calendar_panel import task_dots

    assert task_dots(2, 1).plain == "●●○"
    assert task_dots(4, 3).plain == "●●●●○+2"  # capped at 5 dots
    assert task_dots(0, 0).plain == ""
    store = TaskStore(tmp_path)
    assert store.summary(D) == (0, 0) and not store.path_for(D).exists()  # no side effects
    store.save(D, [Task("a"), Task("b", done=True), Task("c")])
    assert store.summary(D) == (2, 1)


def test_month_grid_and_shift():
    grid = month_grid(D)
    assert len(grid) == 42 and D in grid and grid[0].weekday() == 6  # Sunday start
    assert shift_month(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert shift_month(date(2026, 1, 15), -1) == date(2025, 12, 15)


# ---- stocks -----------------------------------------------------------------

def test_parse_chart_ok():
    data = {"chart": {"result": [{
        "meta": {"regularMarketPrice": 110.0, "chartPreviousClose": 100.0, "shortName": "Acme", "currency": "USD"},
        "indicators": {"quote": [{"close": [100, None, 105, 110]}]},
    }]}}
    q = parse_chart("ACME", data)
    assert (q.price, q.change, round(q.change_pct, 2), q.closes) == (110.0, 10.0, 10.0, [100, 105, 110])


def test_parse_chart_error():
    q = parse_chart("ZZZ", {"chart": {"result": None, "error": {"description": "No data found"}}})
    assert q.error == "No data found" and q.change is None


def test_symbols_and_sparkline(tmp_path):
    assert normalize_symbol(" brk-b ") == "BRK-B"
    assert normalize_symbol("^gspc") == "^GSPC"
    with pytest.raises(ValueError):
        normalize_symbol("not a ticker")
    assert sparkline([1, 2, 3, 4]) == "▁▃▆█"
    wl = Watchlist(tmp_path)
    assert wl.load() == Watchlist.DEFAULT  # created on first use
    wl.save(["NVDA", "TSLA"])
    assert wl.load() == ["NVDA", "TSLA"]


def test_timegrid_layout_math():
    from datetime import time
    from selforg.screens.calendar_timegrid import (
        SLOTS, assign_lanes, event_slots, first_visible_slot, overlap_clusters, slot_time, week_days,
    )
    lec = make_event("2026-11-10", "Lecture", "09:00", "10:30")
    grp = make_event("2026-11-10", "Group", "10:00", "11:00")
    gym = make_event("2026-11-10", "Gym", "12:00", "12:20")
    noend = make_event("2026-11-10", "Call", "15:00")
    assert event_slots(lec) == (18, 21) and event_slots(gym) == (24, 25) and event_slots(noend) == (30, 32)
    assert [[e.title for e, _, _ in lane] for lane in assign_lanes([lec, grp, gym])] == [["Lecture", "Gym"], ["Group"]]
    # Only the overlapping run is split; Gym gets the full width on its own
    assert [(s, t, [e.title for e in evs]) for s, t, evs in overlap_clusters([lec, grp, gym])] == [
        (18, 22, ["Lecture", "Group"]), (24, 25, ["Gym"])]
    assert slot_time(19) == time(9, 30) and SLOTS == 48
    assert first_visible_slot([lec], None, []) == 16  # just before 9:00
    assert first_visible_slot([], None, []) == 14  # 8:00 default (minus 2 rows)
    assert week_days(date(2026, 11, 11), 6)[0] == date(2026, 11, 8)  # Sunday-start week
