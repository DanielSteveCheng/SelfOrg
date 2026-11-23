import pytest



def test_edit_never_loses_the_event(tmp_path, monkeypatch):
    """OneDrive can lock a file mid-save ("Access is denied"). An edit is one write within a month,
    and across files it writes the new copy first and takes it back out if the second write fails."""
    from datetime import date, time

    from selforg.core import events as ev_mod
    from selforg.core.events import CalendarStore, Event
    store = CalendarStore(tmp_path)
    a, b = Event(date(2026, 11, 10), "A"), Event(date(2026, 11, 12), "Lab", start=time(9), end=time(10))
    store.add(a)
    store.add(b)
    store.replace(b, Event(date(2026, 11, 12), "Lab", start=time(14), end=time(15)))
    assert [(e.title, e.start) for e in ev_mod._read(store._path(2026, 11))] == [("A", None), ("Lab", time(14))]

    real = ev_mod._write
    calls = []

    def flaky(path, heading, events):
        calls.append(path.name)
        if len(calls) == 2:
            raise PermissionError("Access is denied")
        real(path, heading, events)

    monkeypatch.setattr(ev_mod, "_write", flaky)
    moved = Event(date(2026, 12, 3), "Lab", start=time(14), end=time(15))
    with pytest.raises(PermissionError):
        store.replace(Event(date(2026, 11, 12), "Lab", start=time(14), end=time(15)), moved)
    monkeypatch.setattr(ev_mod, "_write", real)
    assert any(e.title == "Lab" for e in store.month(2026, 11))  # still there
    assert not any(e.title == "Lab" for e in store.month(2026, 12))  # and not doubled


def test_atomic_write_waits_for_a_locked_file(tmp_path, monkeypatch):
    from pathlib import Path

    from selforg.core import files
    monkeypatch.setattr(files, "RETRY_DELAYS", (0, 0, 0))
    real = Path.replace
    fails = {"n": 2}

    def locked(self, target):
        if fails["n"]:
            fails["n"] -= 1
            raise PermissionError("[WinError 5] Access is denied")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", locked)
    files.atomic_write(tmp_path / "a.md", "hi")
    assert (tmp_path / "a.md").read_text(encoding="utf-8") == "hi"  # saved after two refusals
    fails["n"] = 99
    with pytest.raises(files.FileBusyError, match="OneDrive"):
        files.atomic_write(tmp_path / "a.md", "bye")
    assert (tmp_path / "a.md").read_text(encoding="utf-8") == "hi" and not (tmp_path / "a.md.tmp").exists()
