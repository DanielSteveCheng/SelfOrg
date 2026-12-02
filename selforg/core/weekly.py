"""Weekly review: the week's real numbers, written up by Claude as a note.

gather() collects facts (no Claude); write_review() turns them into
<vault>/Reviews/<year>-W<week> review.md, falling back to just the numbers if
Claude isn't available.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from selforg.core import claude, grades, learn, study
from selforg.core.events import CalendarStore
from selforg.core.files import atomic_write
from selforg.core.tasks import TaskStore, parse_line
from selforg.core.vault import Vault

PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "weekly_review.md"
REVIEWS_DIR = "Reviews"
_EXAM_RE = re.compile(r"\b(exam|midterm|final|quiz|test)\b", re.I)


@dataclass
class Facts:
    start: date
    end: date
    done: list[str] = field(default_factory=list)
    overdue: list[str] = field(default_factory=list)
    open_today: list[str] = field(default_factory=list)
    due_next: list[str] = field(default_factory=list)
    events_past: int = 0
    upcoming: list[str] = field(default_factory=list)
    exams_next: list[str] = field(default_factory=list)
    cards_reviewed: int = 0
    cards_due_now: int = 0
    notes_edited: list[str] = field(default_factory=list)
    grades: list[str] = field(default_factory=list)
    learning: list[str] = field(default_factory=list)


def gather(vault_root: Path, today: date | None = None) -> Facts:
    today = today or date.today()
    start = today - timedelta(days=6)
    f = Facts(start, today)
    tasks = TaskStore(vault_root)
    # Done this week: any task ticked on a list dated within the week (deduped by text).
    done: dict[str, None] = {}
    for offset in range(7):
        path = tasks.path_for(start + timedelta(days=offset))
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                t = parse_line(line)
                if t and t.done:
                    done[t.text] = None
    f.done = list(done)
    today_path = tasks.path_for(today)
    if today_path.exists():
        f.open_today = [t.text for t in (parse_line(line) for line in today_path.read_text(encoding="utf-8").splitlines())
                        if t and not t.done]
    for due, items in sorted(tasks.open_due().items()):
        for t in items:
            if due < today:
                f.overdue.append(f"{t.text} (was due {due:%a %b %d})")
            elif due <= today + timedelta(days=7):
                f.due_next.append(f"{t.text} (due {due:%a %b %d})")
    cal = CalendarStore(vault_root)
    for offset in range(7):
        f.events_past += len(cal.on(start + timedelta(days=offset)))
    for offset in range(1, 8):
        day = today + timedelta(days=offset)
        for e in cal.on(day):
            item = f"{day:%a %b %d} {e.time_label()}: {e.title}"
            f.upcoming.append(item)
            if _EXAM_RE.search(e.title):
                f.exams_next.append(item)
    vault = Vault(vault_root)
    for item in study.list_items(vault, today):
        if item.kind == "cards":
            f.cards_due_now += item.due + item.new
            try:
                for card in study.load_deck(item.path)["cards"]:
                    last = (card.get("review") or {}).get("last")
                    if last and start.isoformat() <= last <= today.isoformat():
                        f.cards_reviewed += 1
            except study.StudyError:
                pass
    since = datetime.combine(start, datetime.min.time()).timestamp()
    edited = [(p.stat().st_mtime, p) for p in vault.notes() if p.stat().st_mtime >= since
              and REVIEWS_DIR not in p.relative_to(vault_root).parts]
    f.notes_edited = [vault.rel(p) for _, p in sorted(edited, reverse=True)]
    for course in grades.load(vault_root):
        if course.archived:
            continue
        cur = course.current()
        if cur is not None:
            f.grades.append(f"{course.name}: {cur:.1f}% ({grades.letter(cur)})")
    for topic in learn.list_topics(vault_root):
        done_steps, total = topic.progress()
        f.learning.append(f"{topic.name}: {done_steps}/{total} steps")
    return f


def facts_markdown(f: Facts) -> str:
    def section(title: str, items: list[str], limit: int = 15, empty: str = "none") -> list[str]:
        lines = [f"**{title}** ({len(items)})" if items else f"**{title}**: {empty}"]
        lines += [f"- {i}" for i in items[:limit]]
        if len(items) > limit:
            lines.append(f"- … and {len(items) - limit} more")
        return lines + [""]

    out = [f"Week of {f.start:%b %d} – {f.end:%b %d, %Y}", ""]
    out += section("Tasks done", f.done)
    out += section("Overdue", f.overdue)
    out += section("Still open on today's list", f.open_today)
    out += section("Due in the next 7 days", f.due_next)
    out += section("Exams / quizzes in the next 7 days", f.exams_next)
    out += section("Calendar next 7 days", f.upcoming, limit=25)
    out += [f"**Events this past week:** {f.events_past}",
            f"**Flashcards reviewed this week:** {f.cards_reviewed} · **due now:** {f.cards_due_now}", ""]
    out += section("Notes edited this week", f.notes_edited, limit=10)
    out += section("Grades", f.grades, empty="no grades tracked")
    out += section("Learning", f.learning, empty="no Learn skills")
    return "\n".join(out).strip() + "\n"


def review_path(vault_root: Path, today: date) -> Path:
    iso = today.isocalendar()
    return vault_root / REVIEWS_DIR / f"{iso.year}-W{iso.week:02d} review.md"


def write_review(vault_root: Path, model: str, today: date | None = None, ask=None) -> tuple[Path, str | None]:
    """Write this week's review note. Returns (path, warning) — warning is set if Claude
    couldn't write the summary and only the numbers were saved."""
    today = today or date.today()
    facts = facts_markdown(gather(vault_root, today))
    warning = None
    try:
        reply = (ask or claude.ask)("Write the weekly review from the facts on stdin.", purpose="weekly-review", stdin=facts,
                                    system_prompt=PROMPT.read_text(encoding="utf-8"), model=model).text.strip()
    except (claude.ClaudeError, OSError) as err:
        reply, warning = "", str(err)
    iso = today.isocalendar()
    title = f"# Weekly review · {iso.year} week {iso.week} ({today - timedelta(days=6):%b %d} – {today:%b %d})"
    body = [title, ""]
    if reply:
        body += [claude._strip_fences(reply), ""]
    else:
        body += ["*Claude couldn't write a summary this time, so here are just the numbers.*", ""]
    body += ["## The numbers", "", facts]
    path = review_path(vault_root, today)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, "\n".join(body))
    return path, warning
