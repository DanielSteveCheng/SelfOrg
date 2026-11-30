"""Recording notes: transcript blocks, timestamps, the API flow and Claude's cleanup.
Whisper itself is replaced by a fake (no model download, no audio hardware)."""

import struct

import pytest

from selforg.core import claude, transcribe
from selforg.core.claude import ClaudeResult


def test_timestamps():
    assert transcribe.format_time(0) == "[00:00]"
    assert transcribe.format_time(75.9) == "[01:15]"
    assert transcribe.format_time(3725) == "[1:02:05]"
    assert transcribe.parse_time("[01:15] hello") == 75
    assert transcribe.parse_time("[1:02:05] x") == 3725
    assert transcribe.parse_time("no time") is None
    segs = [transcribe.Segment(5, 9, "Hello."), transcribe.Segment(65, 70, "Next.")]
    assert transcribe.lines_for(segs) == ["[00:05] Hello.", "[01:05] Next."]


def test_find_blocks():
    text = (
        "# Lecture\nmy notes\n"
        + transcribe.block_header("20261117-093000", "audio/Lecture 20261117-093000.webm") + "\n"
        "[00:00] One.\n[00:07] Two.\n```\n"
        "more notes\n```transcript id=b\n[00:01] unclosed"
    )
    a, b = transcribe.find_blocks(text)
    assert (a.id, a.audio, a.start, a.end, a.lines) == ("20261117-093000", "audio/Lecture 20261117-093000.webm", 2, 5, ["[00:00] One.", "[00:07] Two."])
    assert transcribe.transcript_text(a) == "[00:00] One.\n[00:07] Two."
    assert (b.id, b.audio, b.lines) == ("b", "", ["[00:01] unclosed"])


def test_pcm_conversion():
    pytest.importorskip("numpy")  # comes with the optional "transcribe" extra
    data = struct.pack("<3h", 0, 16384, -32768)
    assert list(transcribe.pcm16_to_float(data)) == [0.0, 0.5, -1.0]


def test_make_notes_uses_the_prompt_and_context():
    seen = {}

    def ask(prompt, *, stdin, system_prompt, model, **_):
        seen.update(stdin=stdin, system=system_prompt)
        return ClaudeResult("```markdown\n## Cells\n- **Mitochondria** make energy [00:05]\n```")

    notes = transcribe.make_notes("[00:05] mitochondria make energy", "sonnet", context="# Bio", ask=ask)
    assert notes == "## Cells\n- **Mitochondria** make energy [00:05]\n"
    assert "[12:34]" in seen["system"] and "# Bio" in seen["stdin"]
    with pytest.raises(transcribe.TranscribeError):
        transcribe.make_notes("  ", "sonnet", ask=ask)


# ---- the API ---------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import selforg_fakes as testing
    from selforg.api import create_app
    from selforg.config import Config
    monkeypatch.setattr(transcribe, "available", lambda: True)
    monkeypatch.setattr(transcribe, "load_model", lambda name="": testing._set_fake())
    monkeypatch.setattr(transcribe, "loaded", lambda: testing._fake)
    testing._fake = None
    (tmp_path / "v" / "Bio").mkdir(parents=True)
    (tmp_path / "v" / "Bio" / "Lecture 3.md").write_text("# Lecture 3\n", encoding="utf-8")
    app = create_app(Config(vault=tmp_path / "v"), "t")
    with TestClient(app, headers={"X-SelfOrg-Token": "t"}) as c:
        c.ctx = app.state.ctx
        c.vault = tmp_path / "v"
        yield c


def test_record_flow(client):
    pytest.importorskip("numpy")
    assert client.post("/transcribe/sessions", json={"note": "Bio/Lecture 3.md"}).status_code == 409  # not loaded
    job = client.post("/transcribe/load").json()
    assert client.ctx.jobs.wait(job["id"]).result == {"device": "fake", "model": "fake"}
    assert client.get("/transcribe/status").json()["loaded"]

    s = client.post("/transcribe/sessions", json={"note": "Bio/Lecture 3.md"}).json()
    assert s["audio"] == f"audio/Lecture 3 {s['block_id']}.webm"
    assert s["header"] == f'```transcript id={s["block_id"]} audio="{s["audio"]}"'

    pcm = b"\0\0" * (16000 * 10)  # 10 s of silence
    r = client.post(f"/transcribe/sessions/{s['session']}/chunk?offset=70", content=pcm,
                    headers={"Content-Type": "application/octet-stream"}).json()
    assert r["lines"] == ["[01:10] Heard 10 seconds of audio."]
    assert client.post(f"/transcribe/sessions/{s['session']}/chunk?offset=0", content=b"\0").status_code == 400

    saved = client.post(f"/transcribe/sessions/{s['session']}/audio", content=b"OggS fake webm").json()
    assert saved["path"] == f"Bio/audio/Lecture 3 {s['block_id']}.webm"
    assert (client.vault / saved["path"]).read_bytes() == b"OggS fake webm"
    assert client.post(f"/transcribe/sessions/{s['session']}/chunk?offset=0", content=pcm).status_code == 404  # ended

    played = client.get("/audio", params={"path": saved["path"]}, headers={"Range": "bytes=5-8"})
    assert played.status_code == 206 and played.content == b"fake"  # seeking works
    assert client.get("/audio", params={"path": "Bio/Lecture 3.md"}).status_code == 400


def test_cleanup_job(client, monkeypatch):
    note = client.vault / "Bio" / "Lecture 3.md"
    note.write_text("# Lecture 3\nmine\n" + transcribe.block_header("x1", "audio/a.webm") + "\n[00:05] cells\n```\n", encoding="utf-8")
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("## Cells\n- cells [00:05]"))
    job = client.post("/transcribe/cleanup", json={"path": "Bio/Lecture 3.md", "block_id": "x1"}).json()
    done = client.ctx.jobs.wait(job["id"])
    assert done.result == {"path": "Bio/Lecture 3.md", "block_id": "x1", "text": "## Cells\n- cells [00:05]\n"}
    assert client.post("/transcribe/cleanup", json={"path": "Bio/Lecture 3.md", "block_id": "nope"}).status_code == 404


def test_schedule_finder_job(client, monkeypatch):
    """The schedule-finder skill's rules + schema go to Claude; bad dates and times come back blank."""
    note = client.vault / "Bio" / "Lecture 3.md"
    note.write_text("# Lecture 3\n" + transcribe.block_header("20261117-093000", "audio/Lecture 3 20261117-093000.webm")
                    + "\n[00:05] problem set four is due next Friday at midnight\n[01:00] quiz soon\n```\n", encoding="utf-8")
    seen = {}

    def fake(prompt, *, stdin, system_prompt, json_schema=None, **_):
        seen.update(stdin=stdin, rules=system_prompt, schema=json_schema)
        return ClaudeResult("", structured={"items": [
            {"title": "Problem Set 4", "kind": "assignment", "date": "2026-11-27", "start": "23:59", "end": "",
             "location": "", "detail": "", "quote": "problem set four is due next Friday at midnight", "time": "[00:05]"},
            {"title": "Quiz 3", "kind": "quiz", "date": "sometime", "start": "25:00", "end": "", "location": "",
             "detail": "", "quote": "quiz soon", "time": "at [01:00]"},
            {"title": "Problem  Set 4", "kind": "assignment", "date": "2026-11-27", "start": "", "end": "",
             "location": "", "detail": "", "quote": "", "time": ""}]})

    monkeypatch.setattr(claude, "ask", fake)
    job = client.post("/transcribe/find", json={"path": "Bio/Lecture 3.md", "block_id": "20261117-093000"}).json()
    done = client.ctx.jobs.wait(job["id"])
    assert seen["stdin"].startswith("Recorded on Tuesday 2026-11-17.")  # relative dates are counted from it
    assert "office hours" in seen["rules"].lower() and "items" in seen["schema"]["properties"]
    ps, quiz = done.result["items"]  # the repeat is dropped
    assert (ps["title"], ps["date"], ps["start"], ps["target"]) == ("Problem Set 4", "2026-11-27", "23:59", "task")
    assert (quiz["date"], quiz["start"], quiz["time"], quiz["target"]) == ("", "", "[01:00]", "event")  # no date: still listed


def test_transcript_study_guide(client, monkeypatch):
    note = client.vault / "Bio" / "Lecture 3.md"
    note.write_text("# Lecture 3\n" + transcribe.block_header("x1", "audio/a.webm")
                    + "\n[00:05] A cell is the basic unit of life.\n```\n", encoding="utf-8")
    calls = []

    def fake(prompt, *, stdin, system_prompt, **_):
        calls.append(stdin)
        assert "exact words" in system_prompt
        return ClaudeResult(f"# Bio — Study Guide\n\n- **Cell**: the basic unit of life [00:05] (v{len(calls)})")

    monkeypatch.setattr(claude, "ask", fake)
    guide = client.vault / "Bio" / "study" / "Lecture 3 - study guide.md"
    for n in (1, 2):
        job = client.post("/transcribe/guide", json={"path": "Bio/Lecture 3.md", "block_id": "x1"}).json()
        done = client.ctx.jobs.wait(job["id"])
        assert done.result == {"path": "Bio/study/Lecture 3 - study guide.md", "created": n == 1}
    assert "Current study guide" not in calls[0] and "(v1)" in calls[1]  # the second run gets the guide to add to
    text = guide.read_text(encoding="utf-8")
    assert text.startswith("<!-- generated by SelfOrg from Bio/Lecture 3.md") and "(v2)" in text
    assert any(i.original == "Bio/study/Lecture 3 - study guide.md" for i in client.ctx.vault.trash_items())  # v1 kept


def test_similar_titles():
    from selforg.core.schedule_finder import similarity
    assert similarity("Problem Set 4", "PS 4") >= 0.75
    assert similarity("Problem Set 4", "Finish problem set four") >= 0.75
    assert similarity("Midterm 2", "BIO 110 midterm 2 exam") >= 0.75
    assert similarity("Office hours", "Prof. Lee office hours") >= 0.75
    assert similarity("Quiz 3", "Quiz 4") == 0  # different numbers
    assert similarity("Problem Set 4", "Lab report") < 0.75


def test_found_items_flag_what_is_already_scheduled(client, monkeypatch):
    from datetime import date

    from selforg.core.events import Event
    from selforg.core.tasks import Task

    client.ctx.tasks.save(date.today(), [Task("Finish PS four", due=date(2026, 11, 27)), Task("Quiz 4 review")])
    client.ctx.calendar.add(Event(date(2026, 12, 9), "BIO midterm exam"))
    note = client.vault / "Bio" / "Lecture 3.md"
    note.write_text("# L\n" + transcribe.block_header("20261117-093000", "audio/L 20261117-093000.webm")
                    + "\n[00:05] stuff\n```\n", encoding="utf-8")
    item = {"kind": "other", "start": "", "end": "", "location": "", "detail": "", "quote": "", "time": ""}
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("", structured={"items": [
        {**item, "title": "Problem Set 4", "date": "2026-11-28"},
        {**item, "title": "Midterm", "date": "2026-12-08"},
        {**item, "title": "Midterm", "date": "2027-01-20"},  # a different midterm, weeks later
        {**item, "title": "Quiz 3", "date": ""}]}))
    job = client.post("/transcribe/find", json={"path": "Bio/Lecture 3.md", "block_id": "20261117-093000"}).json()
    ps, mid, later, quiz = client.ctx.jobs.wait(job["id"]).result["items"]
    assert ps["matches"] == [{"where": "task", "title": "Finish PS four", "date": "2026-11-27", "start": ""}]
    assert [m["title"] for m in mid["matches"]] == ["BIO midterm exam"]
    assert later["matches"] == [] and quiz["matches"] == []
    # Edited on the card: checked again.
    assert client.post("/transcribe/similar", json={"title": "quiz 4", "date": ""}).json()[0]["title"] == "Quiz 4 review"
    assert client.post("/transcribe/similar", json={"title": "Essay", "date": "2026-11-28"}).json() == []
