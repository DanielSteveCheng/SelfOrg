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

    def ask(prompt, *, stdin, system_prompt, model):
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
    from selforg.api import create_app, testing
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
