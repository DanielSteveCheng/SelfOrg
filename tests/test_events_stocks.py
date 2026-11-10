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
