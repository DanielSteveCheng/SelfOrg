from datetime import date, time
from zoneinfo import ZoneInfo

import pytest

from selforg.core import calendar_sync as cs
from selforg.core.events import CalendarStore

GOOGLE = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Google Inc//Google Calendar 70.9054//EN
X-WR-CALNAME:School
BEGIN:VTIMEZONE
TZID:America/Los_Angeles
BEGIN:STANDARD
TZOFFSETFROM:-0700
TZOFFSETTO:-0800
DTSTART:19701101T020000
RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU
END:STANDARD
BEGIN:DAYLIGHT
TZOFFSETFROM:-0800
TZOFFSETTO:-0700
DTSTART:19700308T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU
END:DAYLIGHT
END:VTIMEZONE
BEGIN:VEVENT
UID:lab@google.com
SUMMARY:Bio lab
DTSTART;TZID=America/Los_Angeles:20261103T110000
DTEND;TZID=America/Los_Angeles:20261103T123000
RRULE:FREQ=WEEKLY;COUNT=4
EXDATE;TZID=America/Los_Angeles:20261110T110000
LOCATION:Science Hall 2
END:VEVENT
BEGIN:VEVENT
UID:lab@google.com
RECURRENCE-ID;TZID=America/Los_Angeles:20261117T110000
SUMMARY:Bio lab (moved)
DTSTART;TZID=America/Los_Angeles:20261118T090000
DTEND;TZID=America/Los_Angeles:20261118T100000
END:VEVENT
BEGIN:VEVENT
UID:trip@google.com
SUMMARY:Thanksgiving break
DTSTART;VALUE=DATE:20261126
DTEND;VALUE=DATE:20261129
END:VEVENT
BEGIN:VEVENT
UID:x@google.com
SUMMARY:Cancelled thing
STATUS:CANCELLED
DTSTART:20261105T150000Z
DTEND:20261105T160000Z
END:VEVENT
BEGIN:VEVENT
UID:late@google.com
SUMMARY:Hackathon
DTSTART:20261120T230000Z
DTEND:20261122T030000Z
END:VEVENT
END:VCALENDAR
"""

OUTLOOK = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:Microsoft Exchange Server 2010
BEGIN:VTIMEZONE
TZID:Eastern Standard Time
BEGIN:STANDARD
DTSTART:16010101T020000
TZOFFSETFROM:-0400
TZOFFSETTO:-0500
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=1SU;BYMONTH=11
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:16010101T020000
TZOFFSETFROM:-0500
TZOFFSETTO:-0400
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=2SU;BYMONTH=3
END:DAYLIGHT
END:VTIMEZONE
BEGIN:VEVENT
UID:abc
SUMMARY:Team sync
DTSTART;TZID=Eastern Standard Time:20261102T140000
DTEND;TZID=Eastern Standard Time:20261102T150000
RRULE:FREQ=WEEKLY;BYDAY=MO;UNTIL=20261120T000000Z
END:VEVENT
END:VCALENDAR
"""


@pytest.fixture(autouse=True)
def eastern(monkeypatch):
    monkeypatch.setattr(cs, "LOCAL_TZ", ZoneInfo("America/New_York"))  # as if this computer were in New York


def feed(fid="school-abc123", color="green"):
    return cs.Feed(fid, "School", "https://example.com/basic.ics", color)


def test_google_feed_expands_recurrence_timezones_and_overrides():
    events = cs.parse_events(GOOGLE, feed(), date(2026, 11, 1), date(2026, 12, 1))
    labs = [(e.day, e.start, e.end, e.title) for e in events if e.title.startswith("Bio lab")]
    assert labs == [  # 11:00 Pacific = 14:00 Eastern; Nov 10 excluded; Nov 17 moved to the 18th 9:00 PT
        (date(2026, 11, 3), time(14), time(15, 30), "Bio lab"),
        (date(2026, 11, 18), time(12), time(13), "Bio lab (moved)"),
        (date(2026, 11, 24), time(14), time(15, 30), "Bio lab"),
    ]
    assert all(e.feed == "school-abc123" and e.color == "green" for e in events)
    assert next(e for e in events if e.title == "Bio lab").location == "Science Hall 2"
    breaks = [e.day for e in events if e.title == "Thanksgiving break"]
    assert breaks == [date(2026, 11, 26), date(2026, 11, 27), date(2026, 11, 28)]  # DTEND is exclusive
    assert all(e.start is None for e in events if e.title == "Thanksgiving break")
    assert not any(e.title == "Cancelled thing" for e in events)
    hack = [(e.day, e.start, e.end) for e in events if e.title == "Hackathon"]
    # 23:00Z Nov 20 → 03:00Z Nov 22 is 6 pm Nov 20 → 10 pm Nov 21 in New York: one piece per day
    assert hack == [(date(2026, 11, 20), time(18), time(23, 59)), (date(2026, 11, 21), time(0), time(22))]


def test_outlook_windows_timezone_names():
    events = cs.parse_events(OUTLOOK, feed(), date(2026, 11, 1), date(2026, 12, 1))
    assert [(e.day, e.start) for e in events] == [(date(2026, 11, d), time(14)) for d in (2, 9, 16)]


def test_feeds_add_sync_store_and_remove(tmp_path):
    with pytest.raises(cs.SyncError, match="https://"):
        cs.add_feed(tmp_path, "x", "not a link")
    f = cs.add_feed(tmp_path, "School", "webcal://example.com/basic.ics", "green")
    assert f.url == "https://example.com/basic.ics" and cs.load_feeds(tmp_path) == [f]
    with pytest.raises(cs.SyncError, match="already"):
        cs.add_feed(tmp_path, "Again", "https://example.com/basic.ics")
    n = cs.sync_feed(tmp_path, f, today=date(2026, 11, 13), fetch=lambda url: GOOGLE)
    when, count = cs.last_synced(tmp_path, f.id)
    assert n == count > 0 and when is not None
    store = CalendarStore(tmp_path)
    nov = store.month(2026, 11)
    assert any(e.title == "Bio lab" and e.feed == f.id for e in nov)  # imported events show in the calendar
    # a failed download keeps the last good copy
    def broken(url):
        raise cs.SyncError("offline")
    assert cs.sync_all(tmp_path, fetch=broken) == {f.id: "offline"}
    assert any(e.title == "Bio lab" for e in CalendarStore(tmp_path).month(2026, 11))
    cs.remove_feed(tmp_path, f.id)
    assert cs.load_feeds(tmp_path) == [] and not any(e.feed for e in CalendarStore(tmp_path).month(2026, 11))
    from selforg.core import keychain
    assert keychain.get(f"calendar-url:{f.id}") == ""  # its address is gone from the keychain too


def test_calendar_addresses_stay_out_of_the_vault(tmp_path, monkeypatch):
    """The secret iCal address lets anyone read the calendar: it's kept in this computer's keychain."""
    import json

    from selforg.core import keychain
    f = cs.add_feed(tmp_path, "School", "https://example.com/secret-abc.ics")
    assert "secret-abc" not in (tmp_path / cs.FEEDS_FILE).read_text(encoding="utf-8")
    assert keychain.get(f"calendar-url:{f.id}") == "https://example.com/secret-abc.ics"
    # An older vault with the address in feeds.json: moved to the keychain on first read.
    (tmp_path / cs.FEEDS_FILE).write_text(json.dumps([{"id": "old-1", "name": "Old", "url": "https://example.com/old.ics"}]),
                                          encoding="utf-8")
    assert cs.load_feeds(tmp_path)[0].url == "https://example.com/old.ics"
    assert "old.ics" not in (tmp_path / cs.FEEDS_FILE).read_text(encoding="utf-8")
    # Another computer (an empty keychain) sees the calendar but needs its address once.
    monkeypatch.setattr(keychain, "_memory", {})
    feed = cs.load_feeds(tmp_path)[0]
    assert feed.url == ""
    with pytest.raises(cs.SyncError, match="Paste this calendar's address"):
        cs.sync_feed(tmp_path, feed, fetch=lambda url: GOOGLE)
    assert cs.set_url(tmp_path, "old-1", "webcal://example.com/old.ics").url == "https://example.com/old.ics"
    assert cs.sync_feed(tmp_path, cs.load_feeds(tmp_path)[0], today=date(2026, 11, 13), fetch=lambda url: GOOGLE) > 0


def test_two_computers_no_doubles(tmp_path):
    """Both computers sync the same feeds into the OneDrive vault. An unchanged calendar isn't
    rewritten (no conflict copies), and conflict copies that exist anyway don't show twice."""
    f = cs.add_feed(tmp_path, "School", "https://example.com/basic.ics")
    cs.sync_feed(tmp_path, f, today=date(2026, 11, 13), fetch=lambda url: GOOGLE)
    cache = tmp_path / "_calendar" / "_imported" / f"{f.id}.md"
    before = cache.read_bytes()
    cache_mtime = cache.stat().st_mtime_ns
    cs.sync_feed(tmp_path, f, today=date(2026, 11, 13), fetch=lambda url: GOOGLE)
    assert cache.read_bytes() == before and cache.stat().st_mtime_ns == cache_mtime  # untouched
    assert cs.last_synced(tmp_path, f.id)[0] is not None  # this computer's sync time is in state.json

    (cache.parent / f"{f.id}-LAPTOP.md").write_bytes(before)  # what OneDrive leaves after a conflict
    labs = [e for e in CalendarStore(tmp_path).month(2026, 11) if e.title == "Bio lab"]
    assert labs and len(labs) == len({e.day for e in labs})  # once per day, not twice


def test_fetch_rejects_web_pages(monkeypatch):
    from selforg.core import net
    monkeypatch.setattr(net, "get", lambda url, **kw: net.Response(b"<html>Google Calendar</html>", {}))
    with pytest.raises(cs.SyncError, match="iCal / ICS"):
        cs.fetch_ics("https://calendar.google.com/calendar/u/0/r")


# ---- an imported .ics file (e.g. a class schedule from the school's student system) ------

SCHEDULE = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//School//Class Schedule//EN
BEGIN:VEVENT
UID:cs201-lec@school
SUMMARY:CS 201 - LEC
LOCATION:Science Hall 210
DTSTART;TZID=America/New_York:20261117T093000
DTEND;TZID=America/New_York:20261117T104500
RRULE:FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20261210T235959Z
EXDATE;TZID=America/New_York:20261126T093000
END:VEVENT
BEGIN:VEVENT
UID:cs201-final@school
SUMMARY:CS 201 Final Exam
DTSTART;TZID=America/New_York:20261215T120000
DTEND;TZID=America/New_York:20261215T135000
END:VEVENT
END:VCALENDAR
"""


def test_import_ics_file(tmp_path):
    from selforg.core.events import CalendarStore
    today = date(2026, 11, 17)
    feed, n = cs.import_file(tmp_path, "Class schedule", SCHEDULE, "cyan", today=today)
    assert (feed.url, feed.file, feed.color) == ("", f"_calendar/files/{feed.id}.ics", "cyan")
    assert (tmp_path / feed.file).read_bytes() == SCHEDULE  # a copy in the vault (syncs)
    # Tue/Thu from Nov 17 to Dec 10, minus Thanksgiving (Nov 26) = 7 lectures, plus the final.
    assert n == 8
    nov = CalendarStore(tmp_path).month(2026, 11)
    lec = [e for e in nov if e.title == "CS 201 - LEC"]
    assert [e.day.day for e in lec] == [17, 19, 24]  # 26 skipped
    assert lec[0].start == time(9, 30) and lec[0].location == "Science Hall 210" and lec[0].feed == feed.id

    # Importing a newer file under the same name replaces it (no second calendar).
    newer = SCHEDULE.replace(b"Science Hall 210", b"Room 101")
    again, _ = cs.import_file(tmp_path, "class SCHEDULE", newer, today=today)
    assert again.id == feed.id and len(cs.load_feeds(tmp_path)) == 1
    assert next(e for e in CalendarStore(tmp_path).month(2026, 11) if e.title == "CS 201 - LEC").location == "Room 101"

    # The regular sync reads the file; it never tries the network for it.
    def no_network(url):
        raise AssertionError("an imported file must not be downloaded")
    assert cs.sync_all(tmp_path, fetch=no_network) == {feed.id: None}

    # Removing it sends the stored copy to the vault's Trash (restorable).
    cs.remove_feed(tmp_path, feed.id)
    assert cs.load_feeds(tmp_path) == [] and not (tmp_path / feed.file).exists()
    from selforg.core.vault import Vault
    assert [i.name for i in Vault(tmp_path).trash_items()] == [f"{feed.id}.ics"]


def test_import_rejects_non_calendars(tmp_path):
    with pytest.raises(cs.SyncError, match="isn't a calendar"):
        cs.import_file(tmp_path, "x", b"<html>schedule</html>")
    with pytest.raises(cs.SyncError, match="Couldn't read"):
        cs.import_file(tmp_path, "x", b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:garbage\n")
    assert cs.load_feeds(tmp_path) == [] and not (tmp_path / "_calendar" / "files").exists()


def test_class_schedule_first_day_is_not_a_phantom_class():
    """PeopleSoft starts every class on the first day of term (a Monday) with RRULE BYDAY=TU,TH:
    no Monday meeting. Lessons with a date but no time are left off and listed separately."""
    ics = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0",
        "BEGIN:VEVENT", "UID:bus@x", "SUMMARY:BUS 1001", "DTSTART:20270111T093000", "DTEND:20270111T104500",
        "RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=TU,TH;UNTIL=20270123T235959", "EXDATE:20270118T093000", "END:VEVENT",
        "BEGIN:VEVENT", "UID:mon@x", "SUMMARY:Seminar", "DTSTART:20270111T140000", "DTEND:20270111T150000",
        "RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=2", "END:VEVENT",
        "BEGIN:VEVENT", "UID:violin@x", "SUMMARY:MUSIC 0515", "DTSTART;VALUE=DATE-TIME:20270111", "DTEND;VALUE=DATE-TIME:20270111",
        "RRULE:FREQ=WEEKLY;COUNT=1", "END:VEVENT",
        "END:VCALENDAR", ""]).encode()
    feed = cs.Feed(id="s", name="School", url="")
    evs = cs.parse_events(ics, feed, date(2027, 1, 10), date(2027, 1, 25))
    bus = [e.day.strftime("%a %d") for e in evs if e.title == "BUS 1001"]
    assert bus == ["Tue 12", "Thu 14", "Tue 19", "Thu 21"]  # no Monday the 11th
    assert [e.day.day for e in evs if e.title == "Seminar"] == [11, 18]  # a Monday rule keeps its Monday start
    assert not any(e.title == "MUSIC 0515" for e in evs)  # no set time: not on the calendar...
    (violin,) = cs.untimed_classes(ics)  # ...but listed, so the app can ask for its time
    assert (violin.title, violin.first, violin.days) == ("MUSIC 0515", "2027-01-11", [])
