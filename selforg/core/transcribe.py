"""Speech to text for recorded notes, on this computer (no cloud, no API costs).

Uses faster-whisper (Whisper on CTranslate2): the GPU (CUDA) when there is one, otherwise
the CPU. The desktop app streams microphone audio in ~10-second pieces; each piece comes back
as timestamped lines that go into a transcript block in the note:

    ```transcript id=20261117-093000 audio="audio/Lecture 3 20261117-093000.webm"
    [00:00] Today we're starting chapter four.
    [00:07] The key idea is ...
    ```

The block is plain Markdown (a fenced code block), so the note stays readable anywhere. The
audio file sits in an `audio/` folder next to the note and syncs with the vault.
"""

from __future__ import annotations

import os
import re
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from selforg.core import claude

SAMPLE_RATE = 16_000  # what Whisper expects: 16 kHz mono
GPU_MODEL = "large-v3-turbo"  # accurate and fast on a GPU
CPU_MODEL = "small"  # good enough and keeps up in real time on a laptop CPU
PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "transcript_notes.md"
BLOCK_INFO = "transcript"
_BLOCK_RE = re.compile(r'^```transcript\b(?P<attrs>[^\n]*)$')
_ATTR_RE = re.compile(r'(\w+)=(?:"([^"]*)"|(\S+))')
_TIME_RE = re.compile(r"^\[(\d{1,2}:)?(\d{1,2}):(\d{2})\]\s?")


class TranscribeError(RuntimeError):
    pass


@dataclass
class Segment:
    start: float  # seconds from the start of the recording
    end: float
    text: str


# ---- the model ---------------------------------------------------------------------------

def available() -> bool:
    """Is faster-whisper installed? (Checked without importing it: that's slow.)"""
    import importlib.util
    return importlib.util.find_spec("faster_whisper") is not None


def _add_cuda_dlls() -> None:
    """On Windows, the pip-installed CUDA libraries (nvidia-cublas-cu12, nvidia-cudnn-cu12) keep
    their DLLs in site-packages/nvidia/*/bin, which isn't on the DLL search path by default."""
    if sys.platform != "win32":
        return
    for base in sys.path:
        nvidia = Path(base) / "nvidia"
        if nvidia.is_dir():
            for bin_dir in nvidia.glob("*/bin"):
                os.add_dll_directory(str(bin_dir))
                os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


class Transcriber:
    """A loaded Whisper model. One at a time: GPU memory is limited and calls are serialized."""

    def __init__(self, model_name: str = ""):
        if not available():
            raise TranscribeError("Transcription isn't installed. Run: pip install -e \".[transcribe]\"")
        _add_cuda_dlls()
        import ctranslate2
        from faster_whisper import WhisperModel

        self.lock = threading.Lock()
        errors = []
        if ctranslate2.get_cuda_device_count() > 0:
            try:
                self.model = WhisperModel(model_name or GPU_MODEL, device="cuda", compute_type="float16")
                self.device, self.name = "cuda", model_name or GPU_MODEL
                self._warm_up()
                return
            except Exception as err:  # missing CUDA libraries etc.: use the CPU
                errors.append(f"GPU: {err}")
        try:
            self.model = WhisperModel(model_name or CPU_MODEL, device="cpu", compute_type="int8")
            self.device, self.name = "cpu", model_name or CPU_MODEL
        except Exception as err:  # any failure: report what went wrong on both devices
            raise TranscribeError(f"Couldn't load the speech model: {'; '.join(errors + [str(err)])}") from err

    def _warm_up(self) -> None:
        """Run once on silence so a broken GPU setup fails now (and falls back), not mid-lecture."""
        import numpy as np
        list(self.model.transcribe(np.zeros(SAMPLE_RATE, dtype="float32"), beam_size=1)[0])

    def transcribe(self, audio, offset: float = 0.0, prompt: str = "") -> list[Segment]:
        """audio: float32 samples at 16 kHz. offset: where this piece starts in the recording.
        prompt: the end of the previous text, which keeps names and terms consistent."""
        with self.lock:
            segments, _info = self.model.transcribe(
                audio, beam_size=5, vad_filter=True,  # skip silence (stops "Thank you." hallucinations)
                initial_prompt=prompt[-200:] or None, condition_on_previous_text=False)
            out = [Segment(offset + s.start, offset + s.end, s.text.strip()) for s in segments]
        return [s for s in out if s.text]


_loaded: Transcriber | None = None
_load_lock = threading.Lock()


def load_model(model_name: str = "") -> Transcriber:
    """The shared model, loaded (and downloaded the first time, ~1.6 GB on a GPU) on first use."""
    global _loaded
    with _load_lock:
        if _loaded is None:
            _loaded = Transcriber(model_name)
        return _loaded


def loaded() -> Transcriber | None:
    return _loaded


def pcm16_to_float(data: bytes):
    """Little-endian 16-bit PCM (what the app sends) -> float32 samples in [-1, 1]."""
    import numpy as np
    return np.frombuffer(data, dtype="<i2").astype("float32") / 32768.0


# ---- timestamps and the transcript block ------------------------------------------------

def format_time(seconds: float) -> str:
    """[mm:ss], or [h:mm:ss] from an hour on."""
    s = max(0, int(seconds))
    h, m, sec = s // 3600, s % 3600 // 60, s % 60
    return f"[{h}:{m:02d}:{sec:02d}]" if h else f"[{m:02d}:{sec:02d}]"


def parse_time(text: str) -> float | None:
    m = _TIME_RE.match(text)
    if not m:
        return None
    hours = int(m.group(1)[:-1]) if m.group(1) else 0
    return hours * 3600 + int(m.group(2)) * 60 + int(m.group(3))


def lines_for(segments: list[Segment]) -> list[str]:
    return [f"{format_time(s.start)} {s.text}" for s in segments]


@dataclass
class Block:
    id: str
    audio: str  # audio file, relative to the note's folder ("" = none)
    start: int  # line number of the opening ``` (0-based)
    end: int  # line number of the closing ``` (or the last line if it isn't closed)
    lines: list[str]  # the transcript lines between them


def find_blocks(text: str) -> list[Block]:
    lines = text.splitlines()
    out, i = [], 0
    while i < len(lines):
        m = _BLOCK_RE.match(lines[i])
        if not m:
            i += 1
            continue
        attrs = {k: (a if a else b) for k, a, b in _ATTR_RE.findall(m.group("attrs"))}
        j = i + 1
        while j < len(lines) and not lines[j].startswith("```"):
            j += 1
        out.append(Block(attrs.get("id", ""), attrs.get("audio", ""), i, min(j, len(lines) - 1), lines[i + 1:j]))
        i = j + 1
    return out


def block_header(block_id: str, audio_rel: str) -> str:
    return f'```{BLOCK_INFO} id={block_id} audio="{audio_rel}"'


def transcript_text(block: Block) -> str:
    return "\n".join(block.lines).strip()


# ---- notes from a transcript (Claude) -----------------------------------------------------

def make_notes(transcript: str, model: str, context: str = "", ask=None) -> str:
    """Claude turns a transcript into organized notes that cite [mm:ss] timestamps."""
    ask = ask or claude.ask  # looked up at call time so tests can swap it
    if not transcript.strip():
        raise TranscribeError("The transcript is empty: nothing to clean up yet.")
    stdin = transcript if not context.strip() else f"{transcript}\n\n---\nThe student's own notes so far (for context):\n{context}"
    result = ask("Turn the lecture transcript on stdin into notes.", purpose="transcript-notes", stdin=stdin,
                 system_prompt=PROMPT.read_text(encoding="utf-8"), model=model)
    notes = claude._strip_fences(result.text).strip()
    if not notes:
        raise TranscribeError("Claude returned empty notes. Try again.")
    return notes + "\n"
