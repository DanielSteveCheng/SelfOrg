"""Canvas sync: parsing planner items, adding/ticking tasks, settings, and the UI. Never hits the network."""
import asyncio
from datetime import date, timedelta, timezone
from pathlib import Path

import pytest

from selforg.core import canvas
from selforg.core.tasks import TaskStore, parse_line

TODAY = date(2026, 11, 17)
BASE = "https://school.instructure.com"


@pytest.fixture(autouse=True)
def _utc(monkeypatch):
    monkeypatch.setattr(canvas, "LOCAL_TZ", timezone.utc)


def planner_item(pid, title, due, kind="assignment", course_id=1, subs=None, marked=False, context="Data Structures"):
    return {
        "plannable_type": kind, "plannable_id": pid, "course_id": course_id, "context_name": context,
        "plannable_date": f"{due.isoformat()}T23:59:00Z",
        "plannable": {"id": pid, "title": title, "points_possible": 10},
        "html_url": f"/courses/{course_id}/assignments/{pid}",
        "submissions": subs if subs is not None else {"submitted": False, "missing": False},
        "planner_override": {"marked_complete": True} if marked else None,
    }


def fake_fetch(pages):
    """pages: {path prefix: [page1, page2, …]}. Pages are chained with fake next links."""
    calls = []

    def fetch(url, token):
        calls.append(url)
        assert token == "tok"
        for prefix, data in pages.items():
            if prefix in url:
                n = int(url.split("page=")[-1]) if "&page=" in url else 0
                nxt = f"{BASE}{prefix}?x=1&page={n + 1}" if n + 1 < len(data) else None
                return data[n], nxt
        raise AssertionError(url)
    fetch.calls = calls
    return fetch


def test_normalize_url():
    assert canvas.normalize_url("school.instructure.com") == BASE
    assert canvas.normalize_url(" https://School.Instructure.com/courses/12 ") == BASE
    assert canvas.normalize_url("") == ""
    with pytest.raises(canvas.CanvasError):
        canvas.normalize_url("nonsense")


def test_settings_roundtrip(tmp_path):
    path = tmp_path / "canvas.json"
    assert not canvas.load_settings(path).ready
    canvas.save_settings(canvas.Settings(BASE, "tok"), path)
    assert canvas.load_settings(path) == canvas.Settings(BASE, "tok")


def test_task_source_token_roundtrip():
    task = parse_line("- [ ] CS 201: HW 3 due:2026-11-20 canvas:assignment-7")
    assert task.text == "CS 201: HW 3" and task.source == "assignment-7" and task.due == date(2026, 11, 20)
    assert parse_line(task.to_line()) == task


def test_parse_items():
    raw = [
        planner_item(7, "HW 3", TODAY + timedelta(days=2)),
        planner_item(8, "Quiz 2", TODAY + timedelta(days=1), kind="quiz", subs={"submitted": True, "graded": True}),
        planner_item(9, "Lab", TODAY - timedelta(days=1), subs={"missing": True}),
        planner_item(10, "Reading", TODAY, marked=True, subs=False),
        {"plannable_type": "announcement", "plannable_id": 11, "plannable": {"title": "Hi"}},
    ]
    items = {i.key: i for i in canvas.parse_items(raw, BASE, {1: "CS 201"})}
    assert set(items) == {"assignment-7", "quiz-8", "assignment-9", "assignment-10"}
    hw = items["assignment-7"]
    assert hw.course == "CS 201" and hw.url == f"{BASE}/courses/1/assignments/7"
    assert hw.due == f"{TODAY + timedelta(days=2)}T23:59" and not hw.done and hw.points == 10
    assert items["quiz-8"].done and items["quiz-8"].status == "graded"
    assert items["assignment-9"].status == "missing" and not items["assignment-9"].done
    assert items["assignment-10"].done  # marked done in the Canvas planner
    # no course list: falls back to the planner's course name
    assert canvas.parse_items(raw[:1], BASE)[0].course == "Data Structures"


def test_sync_adds_ticks_and_never_readds(tmp_path):
    raw = [
        planner_item(1, "HW 1", TODAY + timedelta(days=3)),
        planner_item(2, "Project", TODAY + timedelta(days=30)),  # too far out: calendar only
        planner_item(3, "Lab", TODAY - timedelta(days=2), subs={"missing": True}),
        planner_item(4, "Quiz", TODAY + timedelta(days=1), subs={"submitted": True}),  # already done
        planner_item(5, "Lecture", TODAY + timedelta(days=1), kind="calendar_event"),
    ]
    fetch = fake_fetch({"/api/v1/planner/items": [raw[:2], raw[2:]],
                        "/api/v1/courses": [[{"id": 1, "course_code": "CS 201"}]]})
    settings = canvas.Settings("school.instructure.com", "tok")
    result = canvas.sync(tmp_path, settings, TODAY, fetch)
    assert len([c for c in fetch.calls if "planner" in c]) == 2  # followed the next link
    assert result.items == 5 and sorted(result.added) == ["CS 201: HW 1", "CS 201: Lab"]
    store = TaskStore(tmp_path)
    tasks = {t.text: t for t in store.load(TODAY, TODAY)}
    assert tasks["CS 201: Lab"].priority == "high"  # missing work stands out
    assert tasks["CS 201: HW 1"].source == "assignment-1" and tasks["CS 201: HW 1"].due == TODAY + timedelta(days=3)

    # the user deletes HW 1; then they submit the Lab
    store.save(TODAY, [tasks["CS 201: Lab"]])
    raw[2]["submissions"] = {"submitted": True, "late": True}
    result = canvas.sync(tmp_path, settings, TODAY, fake_fetch({"/api/v1/planner/items": [raw],
                                                                 "/api/v1/courses": [[{"id": 1, "course_code": "CS 201"}]]}))
    assert result.added == [] and result.ticked == ["CS 201: Lab"]
    assert [(t.text, t.done) for t in store.load(TODAY, TODAY)] == [("CS 201: Lab", True)]

    # weeks later the project comes into range and is added (on that day's list)
    later = TODAY + timedelta(days=25)
    canvas.apply_items(tmp_path, canvas.parse_items(raw, BASE, {1: "CS 201"}), later)
    assert "CS 201: Project" in [t.text for t in store.load(later, later)]

    snap = canvas.load_snapshot(tmp_path)
    assert snap.synced and len(snap.items) == 5 and "assignment-1" in snap.added
    assert canvas.find_url(tmp_path, "assignment-2") == f"{BASE}/courses/1/assignments/2"


def test_sync_errors(tmp_path):
    with pytest.raises(canvas.CanvasError):
        canvas.sync(tmp_path, canvas.Settings(), TODAY, fake_fetch({}))

    def denied(url, token):
        raise canvas.CanvasError("Canvas rejected the token.")
    with pytest.raises(canvas.CanvasError, match="token"):
        canvas.sync(tmp_path, canvas.Settings(BASE, "tok"), TODAY, denied)
    assert not (tmp_path / canvas.SNAPSHOT).exists()  # a failed sync never writes anything


def test_canvas_ui(tmp_path, monkeypatch):
    from selforg.app import SelfOrgApp
    from selforg.config import Config
    from selforg.core import radar, stocks, weather
    from selforg.screens.calendar_feeds import EventInfoDialog
    from selforg.screens.calendar_panel import CANVAS_FEED, TASK_FEED, CalendarPanel
    from selforg.screens.canvas import CanvasDialog
    from selforg.screens.task_panel import TaskPanel
    from textual.widgets import Button, DataTable, Input

    today = date.today()
    raw = [planner_item(1, "HW 1", today + timedelta(days=2)),
           planner_item(2, "Essay", today + timedelta(days=3), subs={"submitted": True})]
    monkeypatch.setattr(canvas, "fetch_json", fake_fetch({"/api/v1/planner/items": [raw],
                                                          "/api/v1/courses": [[{"id": 1, "course_code": "CS 201"}]]}))
    monkeypatch.setattr(canvas, "LOCAL_TZ", None)
    from tests.test_ui import fake_quote, fake_radar
    from selforg.core.weather import Weather
    monkeypatch.setattr(stocks, "fetch_quote", fake_quote)
    monkeypatch.setattr(weather, "get_weather", lambda loc, unit: Weather(
        place="Testville", temp=50, code=0, high=60, low=40, rain_chance=5, lat=35.0, lon=-78.0))
    monkeypatch.setattr(radar, "fetch_radar", fake_radar)
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url))

    async def run():
        app = SelfOrgApp(Config(vault=tmp_path / "vault"))
        async with app.run_test(size=(160, 46)) as pilot:
            await pilot.pause(0.5)
            panel = app.query_one(TaskPanel)
            assert not panel.canvas_syncing and not panel.tasks  # not set up: nothing happens
            button = next(b for b in app.query(Button) if b.name == "canvas" and b.region.width)
            await pilot.click(button); await pilot.pause(0.3)
            assert isinstance(app.screen, CanvasDialog)
            app.screen.query_one("#cv-url", Input).value = "school.instructure.com"
            app.screen.query_one("#cv-token", Input).value = "tok"
            await pilot.click("#save"); await pilot.pause(1.0)
            assert canvas.load_settings() == canvas.Settings(BASE, "tok")
            table = app.screen.query_one(DataTable)
            assert table.row_count == 2
            table.focus(); table.move_cursor(row=0)
            await pilot.click("#open"); await pilot.pause()
            assert opened == [f"{BASE}/courses/1/assignments/1"]
            await pilot.press("escape"); await pilot.pause(0.3)

            assert [t.text for t in panel.tasks] == ["CS 201: HW 1"]
            cal = app.query_one(CalendarPanel)
            by_day = cal._events_by_day([today + timedelta(days=2), today + timedelta(days=3)])
            hw = by_day[today + timedelta(days=2)]
            assert [e.feed for e in hw] == [CANVAS_FEED]  # no duplicate ⚑ task entry
            assert hw[0].title.startswith("◆ CS 201: HW 1")
            assert by_day[today + timedelta(days=3)][0].title.startswith("✓ CS 201: Essay")
            assert TASK_FEED not in [e.feed for e in hw]
            cal._edit(hw[0]); await pilot.pause(0.3)
            assert isinstance(app.screen, EventInfoDialog)
            await pilot.click("#open"); await pilot.pause(0.3)
            assert opened[-1] == f"{BASE}/courses/1/assignments/1"

            panel.query_one("#tasks").focus(); await pilot.press("o"); await pilot.pause()
            assert len(opened) == 3

    asyncio.run(run())
