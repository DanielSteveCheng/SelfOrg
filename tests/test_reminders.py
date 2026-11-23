from datetime import date, datetime, time

from selforg.core import reminders, state
from selforg.core.events import Event
from selforg.core.tasks import Task

DAY = date(2026, 11, 13)  # a Friday


def test_event_reminder_window():
    lec = Event(DAY, "CS201 lecture", time(14), time(15), "Room 204")
    allday = Event(DAY, "Birthday")
    at = lambda h, m: reminders.due_reminders(datetime(2026, 11, 13, h, m), [lec, allday], [], [], 10)  # noqa: E731
    assert at(13, 40) == []  # too early
    [r] = at(13, 52)
    assert r.title == "CS201 lecture in 8 min" and "Room 204" in r.message
    assert at(14, 1) == []  # already started
    sent = {r.key}
    assert reminders.due_reminders(datetime(2026, 11, 13, 13, 55), [lec], [], [], 10, sent=sent) == []  # once only


def test_task_summary_after_reminder_time():
    due = [Task("Essay"), Task("Lab"), Task("Quiz prep"), Task("Reading")]
    over = [Task("Old HW")]
    assert reminders.due_reminders(datetime(2026, 11, 13, 7, 0), [], due, over, task_time=time(8)) == []
    [r] = reminders.due_reminders(datetime(2026, 11, 13, 9, 30), [], due, over, task_time=time(8))
    assert r.title == "4 tasks due today" and "Essay, Lab, Quiz prep …" in r.message and "1 overdue" in r.message
    [r] = reminders.due_reminders(datetime(2026, 11, 13, 9, 30), [], [], over)
    assert r.title == "Overdue tasks"


def test_weekly_review_on_sunday_evening():
    sunday = datetime(2026, 11, 15, 18, 30)
    [r] = reminders.due_reminders(sunday, [], [], [])
    assert r.key == "weekly:2026-W46" and "weekly review" in r.title.lower()
    assert reminders.due_reminders(datetime(2026, 11, 15, 12, 0), [], [], []) == []


def test_sent_keys_persist_and_expire(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
    reminders.mark_sent(["tasks:2026-11-13", "event:2026-11-01:1400:x", "weekly:2026-W46"], DAY)
    assert reminders.load_sent(DAY) == {"tasks:2026-11-13", "weekly:2026-W46"}  # old event key dropped
    assert reminders.parse_time("21:05") == time(21, 5) and reminders.parse_time("bad") == time(8)


def test_app_sends_due_reminders(tmp_path, monkeypatch):
    import asyncio
    import tests.test_ui as ui
    from selforg.app import SelfOrgApp
    from selforg.config import Config
    from selforg.core import notify, radar, stocks, weather
    from selforg.core.tasks import TaskStore

    monkeypatch.setattr(stocks, "fetch_quote", ui.fake_quote)
    monkeypatch.setattr(radar, "fetch_radar", ui.fake_radar)
    monkeypatch.setattr(weather, "get_weather", lambda loc, unit: weather.Weather(error="offline"))
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
    shown = []
    monkeypatch.setattr(notify, "send", lambda title, message: shown.append(title) or True)
    vault = tmp_path / "vault"
    TaskStore(vault).save(date.today(), [Task("Essay", due=date.today())])

    async def run():
        app = SelfOrgApp(Config(vault=vault, task_reminder_time="00:00"))
        async with app.run_test(size=(140, 40)) as pilot:
            app.check_reminders()
            for _ in range(20):
                await pilot.pause(0.1)
                if shown:
                    break
            app.check_reminders()  # second check: nothing new
            await pilot.pause(0.3)
        weekly = ["Time for your weekly review"] if date.today().weekday() == 6 else []  # Sundays also nudge
        assert shown == ["1 task due today"] + weekly

    asyncio.run(run())


def test_config_booleans_round_trip(tmp_path):
    from selforg.config import Config, load_config, write_config
    path = tmp_path / "config.toml"
    write_config(Config(vault=tmp_path, notifications=False), path)
    assert "notifications = false" in path.read_text(encoding="utf-8")
    assert load_config(path).notifications is False
    path.write_text('vault = "x"\nnotifications = "no"\n', encoding="utf-8")
    assert load_config(path).notifications is False
