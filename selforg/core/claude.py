"""Run Claude Code headless (`claude -p`) — uses your Claude subscription, no API key.

Notes go in on stdin and the instructions in a short custom system prompt with all
tools disabled, so each call is a plain "text in, text/JSON out" request. On Windows
we call claude.exe directly instead of the npm `claude.cmd` shim, because cmd.exe
mangles quotes in long arguments (like a JSON schema).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

DEFAULT_TIMEOUT = 15 * 60  # long notes can take a while


class ClaudeError(RuntimeError):
    pass


@dataclass
class ClaudeResult:
    text: str
    structured: object | None = None  # parsed JSON when a schema was given


_running: set[subprocess.Popen] = set()
_lock = threading.Lock()


def find_claude() -> str | None:
    """Path to the Claude Code executable, preferring the real .exe over npm shims."""
    override = os.environ.get("SELFORG_CLAUDE")
    if override:
        return override
    found = shutil.which("claude")
    if not found:
        return None
    path = Path(found)
    if path.suffix.lower() in (".cmd", ".ps1", "") and os.name == "nt":
        exe = path.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if exe.is_file():
            return str(exe)
        cmd = path.with_suffix(".cmd")
        if cmd.is_file():
            return str(cmd)
    return found


def available() -> bool:
    return find_claude() is not None


def ask(prompt: str, *, stdin: str, system_prompt: str, model: str = "sonnet",
        json_schema: dict | None = None, timeout: int = DEFAULT_TIMEOUT, purpose: str = "") -> ClaudeResult:
    """One headless request. Raises ClaudeError with a readable message on failure.
    `purpose` names the feature asking (e.g. "flashcards"); the test fakes answer by it."""
    exe = find_claude()
    if exe is None:
        raise ClaudeError("Claude Code isn't installed or isn't on PATH. Install it from "
                          "https://claude.com/claude-code and run `claude` once to log in.")
    cmd = [exe, "-p", prompt, "--output-format", "json", "--tools", "", "--model", model,
           "--no-session-persistence", "--system-prompt", system_prompt]
    if json_schema is not None:
        cmd += ["--json-schema", json.dumps(json_schema)]
    # Run from an empty folder so no project CLAUDE.md gets pulled into the request.
    with tempfile.TemporaryDirectory(prefix="selforg-claude-") as cwd:
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, encoding="utf-8", errors="replace", cwd=cwd,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as err:
            raise ClaudeError(f"Couldn't start Claude Code: {err}") from err
        with _lock:
            _running.add(proc)
        try:
            out, err = proc.communicate(stdin, timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise ClaudeError(f"Claude took longer than {timeout // 60} minutes and was stopped.") from None
        finally:
            with _lock:
                _running.discard(proc)
    if proc.returncode in (-9, 1) and not out.strip() and not err.strip():
        raise ClaudeError("Claude Code was stopped.")
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        detail = (err or out).strip().splitlines()
        raise ClaudeError("Claude Code failed: " + (detail[-1] if detail else f"exit code {proc.returncode}")) from None
    if data.get("is_error") or proc.returncode != 0:
        msg = str(data.get("result") or data.get("subtype") or "unknown error")
        if "login" in msg.lower() or "auth" in msg.lower():
            msg += " (run `claude` in a terminal once to log in)"
        raise ClaudeError(f"Claude Code reported an error: {msg}")
    structured = data.get("structured_output")
    if json_schema is not None and structured is None:
        try:  # fall back to parsing the text reply
            structured = json.loads(_strip_fences(data.get("result") or ""))
        except json.JSONDecodeError:
            raise ClaudeError("Claude's reply wasn't valid JSON. Try again.") from None
    return ClaudeResult(text=data.get("result") or "", structured=structured)


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    return text.strip()


def stop_all() -> None:
    """Kill any running Claude processes (called when the app quits)."""
    with _lock:
        procs = list(_running)
    for proc in procs:
        try:
            proc.kill()
        except OSError:
            pass
