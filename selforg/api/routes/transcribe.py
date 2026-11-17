"""Recording notes: live speech-to-text (core/transcribe.py), the audio file, playback, and
Claude's cleanup. The desktop app records the microphone; this side never touches the network
except to download the speech model the first time."""

from __future__ import annotations

import re
import secrets
import threading
from dataclasses import dataclass, field
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.core import transcribe
from selforg.core.files import atomic_write_bytes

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
    note = ctx.path(body.path, text=True)
    text = note.read_text(encoding="utf-8", errors="replace")
    block = next((b for b in transcribe.find_blocks(text) if b.id == body.block_id), None)
    if block is None:
        raise HTTPException(404, "That transcript isn't in the note (save it first)")
    lines = text.splitlines()
    context = "\n".join(lines[:block.start] + lines[block.end + 1:])

    def work(job):
        notes = transcribe.make_notes(transcribe.transcript_text(block), ctx.model, context)
        return {"path": body.path, "block_id": body.block_id, "text": notes}

    return ctx.jobs.submit("transcript-notes", work, "Writing notes from the recording").to_json()
