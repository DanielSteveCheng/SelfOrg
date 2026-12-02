"""Daily task lists stored as Markdown checkbox files.

One file per day at <vault>/_tasks/YYYY-MM-DD.md, e.g.

    # 2026-11-10
    - [ ] Finish lab report !high due:2026-11-12
    - [x] Read chapter 4
    - [ ] Pack for the trip
      - [x] Toothbrush
      - [ ] Phone charger

A task can have a checklist: indented checkboxes right under it are its items (plain text).
Plain files keep the vault Obsidian-compatible and sync cleanly across machines.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from selforg.core.files import atomic_write

PRIORITIES = ("high", "normal", "low")
_LINE_RE = re.compile(r"^\s*- \[( |x|X)\] (.*)$")
_ITEM_RE = re.compile(r"^(?:\t| {2,})[-*] \[( |x|X)\] (.*)$")  # indented: an item of the task above
_FILE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.md$")


@dataclass
class SubItem:
    """One line of a task's checklist, e.g. "Toothbrush" under "Pack for the trip"."""
    text: str
    done: bool = False

    def to_line(self) -> str:
        return f"  - [{'x' if self.done else ' '}] {self.text}"


@dataclass
class Task:
    text: str
    done: bool = False
    priority: str = "normal"
    due: date | None = None
    source: str = ""  # where it came from, e.g. a Canvas item key (stored as "canvas:<key>")
    items: list[SubItem] = field(default_factory=list)  # its checklist (indented lines under it)

    def body(self) -> str:
        """Task text plus tokens, without the checkbox (used for editing)."""
        parts = [self.text]
        if self.priority != "normal":
            parts.append(f"!{self.priority}")
        if self.due:
            parts.append(f"due:{self.due.isoformat()}")
        if self.source:
            parts.append(f"canvas:{self.source}")
        return " ".join(parts)

    def to_line(self) -> str:
        return f"- [{'x' if self.done else ' '}] {self.body()}"

    def to_lines(self) -> list[str]:
        """The task's line, then one indented line per checklist item."""
        return [self.to_line()] + [i.to_line() for i in self.items]


def _parse_due(token: str, ref: date) -> date | None:
    value = token.lower()
    if value == "today":
        return ref
    if value == "tomorrow":
        return ref + timedelta(days=1)
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def parse_text(raw: str, ref: date | None = None) -> Task:
    """Parse free text like 'Essay draft !high due:tomorrow' into a Task."""
    ref = ref or date.today()
    task = Task(text="")
    words = []
    for tok in raw.split():
        if tok.lower() in ("!high", "!low"):
            task.priority = tok[1:].lower()
        elif tok.lower().startswith("due:") and (d := _parse_due(tok[4:], ref)):
            task.due = d
        elif tok.lower().startswith("canvas:") and len(tok) > 7:
            task.source = tok[7:]
        else:
            words.append(tok)
    task.text = " ".join(words)
    return task


def parse_line(line: str) -> Task | None:
    m = _LINE_RE.match(line)
    if not m:
        return None
    task = parse_text(m.group(2))
    task.done = m.group(1) in "xX"
    return task


def parse_lines(lines: list[str]) -> list[Task]:
    """A day file's tasks, with indented checkboxes attached as the items of the task above."""
    tasks: list[Task] = []
    for line in lines:
        if (m := _ITEM_RE.match(line)) and tasks:
            if text := m.group(2).strip():
                tasks[-1].items.append(SubItem(text, m.group(1) in "xX"))
        elif task := parse_line(line):
            tasks.append(task)
    return tasks


class TaskStore:
    def __init__(self, vault: Path):
        self.dir = vault / "_tasks"

    def path_for(self, day: date) -> Path:
        return self.dir / f"{day.isoformat()}.md"

    def load(self, day: date, today: date | None = None) -> list[Task]:
        """Load a day's tasks. Opening today for the first time carries over
        unfinished tasks from the most recent earlier day."""
        today = today or date.today()
        path = self.path_for(day)
        if path.exists():
            return parse_lines(path.read_text(encoding="utf-8").splitlines())
        if day == today and (prev := self._latest_before(day)):
            carried = [t for t in self.load(prev, today) if not t.done]
            if carried:
                self.save(day, carried)
            return carried
        return []

    def summary(self, day: date) -> tuple[int, int]:
        """(open, done) counts for a day. Read-only: never triggers carry-over."""
        path = self.path_for(day)
        if not path.exists():
            return (0, 0)
        tasks = parse_lines(path.read_text(encoding="utf-8").splitlines())  # (checklist items don't count)
        done = sum(t.done for t in tasks)
        return (len(tasks) - done, done)

    def open_due(self) -> dict[date, list[Task]]:
        """Unfinished tasks that have a due date, grouped by due date, across every day's list.
        A task carried over to several days counts once (its newest copy wins)."""
        if not self.dir.is_dir():
            return {}
        files = sorted(p for p in self.dir.iterdir() if _FILE_RE.match(p.name))
        signature = tuple((p.name, p.stat().st_mtime) for p in files)
        cached = getattr(self, "_due_cache", None)
        if cached and cached[0] == signature:
            return cached[1]
        latest: dict[tuple[str, date], Task] = {}
        for path in files:  # oldest first, so later copies override
            for task in parse_lines(path.read_text(encoding="utf-8").splitlines()):
                if task.due:
                    latest[(task.text.lower(), task.due)] = task
        out: dict[date, list[Task]] = {}
        for task in latest.values():
            if not task.done:
                out.setdefault(task.due, []).append(task)
        self._due_cache = (signature, out)
        return out

    def save(self, day: date, tasks: list[Task]) -> None:
        content = f"# {day.isoformat()}\n\n" + "".join(line + "\n" for t in tasks for line in t.to_lines())
        atomic_write(self.path_for(day), content)  # never leaves a half-written file to sync

    def _latest_before(self, day: date) -> date | None:
        if not self.dir.is_dir():
            return None
        days = [
            date.fromisoformat(p.stem)
            for p in self.dir.iterdir()
            if _FILE_RE.match(p.name)
        ]
        earlier = [d for d in days if d < day]
        return max(earlier) if earlier else None
