"""Recording notes: live speech-to-text (core/transcribe.py), the audio file, playback, and
Claude's cleanup. The desktop app records the microphone; this side never touches the network
except to download the speech model the first time."""

from __future__ import annotations

import re
import secrets
import threading
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.core import canvas, schedule_finder, study, transcribe
from selforg.core.files import atomic_write_bytes
from selforg.core.tasks import parse_lines

router = APIRouter(tags=["transcribe"])

AUDIO_DIR = "audio"  # next to the note
AUDIO_TYPES = {".webm": "audio/webm", ".ogg": "audio/ogg", ".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav"}
MAX_CHUNK_BYTES = 120 * 2 * transcribe.SAMPLE_RATE  # 2 minutes of 16-bit PCM
MAX_AUDIO_BYTES = 500 * 1024 * 1024


@dataclass
class Session:
    id: str
    note: str  # vault-relative note path
    audio: str  # audio path relative to the note's folder, e.g. "audio/Lecture 3 20261117-093000.webm"
    text: str = ""  # everything so far (the tail is the prompt for the next piece)
    lock: threading.Lock = field(default_factory=threading.Lock)


def _sessions(ctx: Context) -> dict[str, Session]:
    return ctx.cache.setdefault("transcribe_sessions", {})


@router.get("/transcribe/status")
def status(ctx: Context = Depends(get_ctx)) -> dict:
    model = transcribe.loaded()
    return {"available": transcribe.available(), "loaded": model is not None,
            "device": model.device if model else None, "model": model.name if model else None}


@router.post("/transcribe/load")
def load(ctx: Context = Depends(get_ctx)) -> dict:
    """Job: load the speech model (downloading it the first time). Result: {device, model}."""
    if not transcribe.available():
        raise HTTPException(400, "Transcription isn't installed. In the SelfOrg folder run: pip install -e \".[transcribe]\"")

    def work(job):
        m = transcribe.load_model(ctx.config.transcribe_model)
        return {"device": m.device, "model": m.name}

    running = [j for j in ctx.jobs.list("transcribe-load") if j.status == "running"]
    return (running[0] if running else ctx.jobs.submit("transcribe-load", work, "Loading the speech model")).to_json()


class NewSession(BaseModel):
    note: str


@router.post("/transcribe/sessions")
def new_session(body: NewSession, ctx: Context = Depends(get_ctx)) -> dict:
    """Start a recording for a note. Returns the block id and where its audio will be saved."""
    if transcribe.loaded() is None:
        raise HTTPException(409, "Load the speech model first")
    note = ctx.path(body.note, text=True)
    block_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    stem = re.sub(r"[^\w\- ]+", " ", note.stem).strip() or "Recording"
    audio = f"{AUDIO_DIR}/{stem} {block_id}.webm"
    s = Session(block_id + "-" + secrets.token_hex(3), body.note, audio)
    _sessions(ctx)[s.id] = s
    return {"session": s.id, "block_id": block_id, "audio": audio,
            "header": transcribe.block_header(block_id, audio)}


def _session(ctx: Context, sid: str) -> Session:
    s = _sessions(ctx).get(sid)
    if s is None:
        raise HTTPException(404, "That recording has ended")
    return s


@router.post("/transcribe/sessions/{sid}/chunk")
async def chunk(sid: str, offset: float, request: Request, ctx: Context = Depends(get_ctx)) -> dict:
    """Transcribe one piece: raw 16-bit little-endian PCM, 16 kHz mono, starting `offset`
    seconds into the recording. Returns its lines, timestamped from the recording's start."""
    s = _session(ctx, sid)
    data = await request.body()
    if len(data) > MAX_CHUNK_BYTES or len(data) % 2:
        raise HTTPException(400, "Bad audio piece")
    model = transcribe.loaded()
    if model is None:
        raise HTTPException(409, "The speech model isn't loaded")

    def run():
        with s.lock:  # pieces of one recording in order
            segs = model.transcribe(transcribe.pcm16_to_float(data), offset, s.text)
            s.text = (s.text + " " + " ".join(x.text for x in segs)).strip()[-2000:]
            return segs

    import anyio
    segs = await anyio.to_thread.run_sync(run)
    return {"lines": transcribe.lines_for(segs),
            "segments": [{"start": x.start, "end": x.end, "text": x.text} for x in segs]}


@router.post("/transcribe/sessions/{sid}/audio")
async def save_audio(sid: str, request: Request, ctx: Context = Depends(get_ctx)) -> dict:
    """The finished recording (WebM/Opus from the app): saved next to the note, in audio/."""
    s = _session(ctx, sid)
    data = await request.body()
    if not data or len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(400, "Bad audio file")
    note = ctx.path(s.note, text=True)
    dest = ctx.path(f"{ctx.rel(note.parent)}/{s.audio}" if note.parent != ctx.root else s.audio, exists=False)
    atomic_write_bytes(dest, data)
    _sessions(ctx).pop(sid, None)
    return {"path": ctx.rel(dest)}


@router.delete("/transcribe/sessions/{sid}")
def end_session(sid: str, ctx: Context = Depends(get_ctx)) -> dict:
    _sessions(ctx).pop(sid, None)
    return {"ok": True}


@router.get("/audio")
def audio(path: str, ctx: Context = Depends(get_ctx)) -> FileResponse:
    """A recording, for the player (supports seeking). Frames / <audio> pass ?t=<token>."""
    file = ctx.path(path)
    kind = AUDIO_TYPES.get(file.suffix.lower())
    if kind is None or not file.is_file():
        raise HTTPException(400, "Not an audio file")
    return FileResponse(file, media_type=kind)


class Cleanup(BaseModel):
    path: str  # the note
    block_id: str


@router.post("/transcribe/cleanup")
def cleanup(body: Cleanup, ctx: Context = Depends(get_ctx)) -> dict:
    """Job: Claude turns one transcript block into notes. Result: {path, block_id, text}.
    Nothing is written; the app shows it and inserts it if you accept."""
    note, text, block = _block(ctx, body)
    lines = text.splitlines()
    context = "\n".join(lines[:block.start] + lines[block.end + 1:])

    def work(job):
        notes = transcribe.make_notes(transcribe.transcript_text(block), ctx.model, context)
        return {"path": body.path, "block_id": body.block_id, "text": notes}

    return ctx.jobs.submit("transcript-notes", work, "Writing notes from the recording").to_json()


def _block(ctx: Context, body: Cleanup):
    note = ctx.path(body.path, text=True)
    text = note.read_text(encoding="utf-8", errors="replace")
    block = next((b for b in transcribe.find_blocks(text) if b.id == body.block_id), None)
    if block is None:
        raise HTTPException(404, "That transcript isn't in the note (save it first)")
    return note, text, block


@router.post("/transcribe/find")
def find_schedule(body: Cleanup, ctx: Context = Depends(get_ctx)) -> dict:
    """Job: assignments, quizzes, office hours... said in one transcript block (the schedule-finder
    skill). Result: {path, block_id, recorded, audio, items: [Found]}. Nothing is added: the app asks first."""
    note, _, block = _block(ctx, body)
    recorded = schedule_finder.recorded_on(block.audio, date.fromtimestamp(note.stat().st_mtime))

    def work(job):
        existing = _scheduled(ctx, recorded)
        items = schedule_finder.find(transcribe.transcript_text(block), ctx.model, recorded, existing=existing)
        return {"path": body.path, "block_id": body.block_id, "recorded": recorded.isoformat(),
                "audio": block.audio, "items": [i.to_json() for i in items]}

    return ctx.jobs.submit("transcript-schedule", work, "Looking for due dates and events").to_json()


def _scheduled(ctx: Context, around: date) -> list[schedule_finder.Existing]:
    """What's already on the to-do lists, the calendar (yours and subscribed ones) and Canvas,
    from a month before `around` to six months after it."""
    Ex = schedule_finder.Existing
    out: list[Ex] = []
    first = date(around.year, around.month, 1) - timedelta(days=1)
    first = date(first.year, first.month, 1)
    last = around + timedelta(days=183)
    with ctx.lock:
        for due, tasks in ctx.tasks.open_due().items():
            out += [Ex("task", t.text, due.isoformat()) for t in tasks]
        today_file = ctx.tasks.path_for(date.today())
        if today_file.exists():
            out += [Ex("task", t.text) for t in parse_lines(today_file.read_text(encoding="utf-8").splitlines())
                    if not t.done and not t.due]
        y, m, seen = first.year, first.month, set()
        while date(y, m, 1) <= last:
            for e in ctx.calendar.month(y, m):
                key = (e.title.lower(), e.day)
                if key not in seen:
                    seen.add(key)
                    out.append(Ex("event", e.title, e.day.isoformat(), e.start.strftime("%H:%M") if e.start else ""))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    for item in (canvas.load_snapshot(ctx.root).items if ctx.config.is_on("canvas") else []):
        if not item.done:
            out.append(Ex("canvas", item.title, item.due[:10], item.due[11:16] if len(item.due) > 10 else ""))
    return out


class Similar(BaseModel):
    title: str
    date: str = ""


@router.post("/transcribe/similar")
def similar(body: Similar, ctx: Context = Depends(get_ctx)) -> list[dict]:
    """Already-scheduled things that look like this one (checked again when you edit a Found card)."""
    day = schedule_finder._day(body.date)
    item = schedule_finder.Found(title=body.title, kind="other", date=day)
    matches = schedule_finder.find_similar(item, _scheduled(ctx, date.fromisoformat(day) if day else date.today()))
    return [asdict(m) for m in matches]


@router.post("/transcribe/guide")
def transcript_guide(body: Cleanup, ctx: Context = Depends(get_ctx)) -> dict:
    """Job: add what's new in one transcript block to the note's study guide, in the speaker's
    words (the old version goes to the Trash). Result: {path, created}."""
    note, _, block = _block(ctx, body)

    def work(job):
        path, created = study.add_transcript_to_guide(ctx.vault, note, transcribe.transcript_text(block), ctx.model)
        return {"path": ctx.vault.rel(path), "created": created}

    return ctx.jobs.submit("transcript-guide", work, "Updating the study guide").to_json()
