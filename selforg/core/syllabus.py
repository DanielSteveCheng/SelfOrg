"""Syllabus import: Claude reads a syllabus; you review; SelfOrg fills in everything.

read_syllabus(file) -> Plan (via headless Claude with a JSON schema)
apply(vault, plan, chosen) creates, skipping anything already there:
  - calendar events for exams / quizzes / labs / presentations
  - weekly repeating events for class meetings (needs the term's start/end dates)
  - tasks with due dates for assignments / projects / readings, placed on the list
    LEAD_DAYS before the due date (or today, if that's later)
  - a class in the grade tracker with the syllabus's grading categories
  - a summary note (+ a copy of the syllabus) in Classes/<course>/
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from pathlib import Path

from selforg.core import claude, grades
from selforg.core.events import CalendarStore, Event, make_event
from selforg.core.files import atomic_write
from selforg.core.materials import extract_text
from selforg.core.tasks import Task, TaskStore

PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "syllabus.md"
LEAD_DAYS = 3
EVENT_KINDS = {"exam": "red", "quiz": "orange", "lab": "cyan", "presentation": "purple"}
TASK_KINDS = {"assignment", "project", "reading", "other"}
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

SCHEMA = {
    "type": "object",
    "properties": {
        "course": {"type": "string", "description": "Short course name, e.g. 'CS 201' or 'MKT 301'"},
        "term_start": {"type": "string", "description": "First day of classes, YYYY-MM-DD, or ''"},
        "term_end": {"type": "string", "description": "Last day of classes / finals, YYYY-MM-DD, or ''"},
        "meetings": {"type": "array", "items": {"type": "object", "properties": {
            "label": {"type": "string"}, "days": {"type": "array", "items": {"type": "string", "enum": DAYS}},
            "start": {"type": "string"}, "end": {"type": "string"}, "location": {"type": "string"}},
            "required": ["label", "days", "start", "end", "location"], "additionalProperties": False}},
        "items": {"type": "array", "items": {"type": "object", "properties": {
            "title": {"type": "string"},
            "kind": {"type": "string", "enum": ["exam", "quiz", "assignment", "project", "reading", "presentation",
                                               "lab", "other"]},
            "date": {"type": "string"}, "time": {"type": "string"}, "end_time": {"type": "string"},
            "notes": {"type": "string"}},
            "required": ["title", "kind", "date", "time", "end_time", "notes"], "additionalProperties": False}},
        "grading": {"type": "array", "items": {"type": "object", "properties": {
            "category": {"type": "string"}, "weight": {"type": "number"}, "drop_lowest": {"type": "integer"}},
            "required": ["category", "weight", "drop_lowest"], "additionalProperties": False}},
        "summary": {"type": "string", "description": "Markdown: instructor, contact, office hours, materials, key policies"},
    },
    "required": ["course", "term_start", "term_end", "meetings", "items", "grading", "summary"],
    "additionalProperties": False,
}


class SyllabusError(RuntimeError):
    pass


@dataclass
class Item:
    """One thing that can be imported (shown with a checkbox in the review)."""
    key: str
    kind: str  # event | meeting | task | grade
    label: str
    data: dict = field(default_factory=dict)


@dataclass
class Plan:
    course: str
    source: Path
    items: list[Item]
    summary: str = ""
    term_start: date | None = None
    term_end: date | None = None
    skipped: list[str] = field(default_factory=list)  # entries we couldn't use, and why


def _date(text: str) -> date | None:
    try:
        return date.fromisoformat(str(text).strip()[:10])
    except ValueError:
        return None


def _time(text: str) -> time | None:
    m = re.match(r"^\s*(\d{1,2}):(\d{2})", str(text or ""))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    return time(h, mi) if h < 24 and mi < 60 else None


def build_plan(data: dict, source: Path) -> Plan:
    """Turn Claude's JSON into checkable import items (dropping anything unusable)."""
    course = (data.get("course") or source.stem).strip()[:60]
    plan = Plan(course, source, [], (data.get("summary") or "").strip(),
                _date(data.get("term_start", "")), _date(data.get("term_end", "")))
    for i, m in enumerate(data.get("meetings") or []):
        days = [d for d in m.get("days", []) if d in DAYS]
        start, end = _time(m.get("start")), _time(m.get("end"))
        label = m.get("label") or "Class"
        if not days or not start:
            plan.skipped.append(f"Class meeting '{label}' (no days or start time)")
            continue
        if not (plan.term_start and plan.term_end):
            plan.skipped.append(f"Class meeting '{label}' (the syllabus doesn't give the term's start and end dates)")
            continue
        when = f"{'/'.join(days)} {start:%H:%M}" + (f"–{end:%H:%M}" if end else "")
        plan.items.append(Item(f"meeting:{i}", "meeting",
                               f"🔁 {label}: {when}, {plan.term_start:%b %d} – {plan.term_end:%b %d}"
                               + (f" @ {m['location']}" if m.get("location") else ""),
                               {"label": label, "days": days, "start": start, "end": end,
                                "location": m.get("location", "")}))
    for i, it in enumerate(data.get("items") or []):
        title, kind, day = (it.get("title") or "").strip(), it.get("kind", "other"), _date(it.get("date", ""))
        if not title or not day:
            plan.skipped.append(f"'{title or '?'}' (no exact date)")
            continue
        start, end = _time(it.get("time")), _time(it.get("end_time"))
        when = f"{day:%a %b %d}" + (f" {start:%H:%M}" if start else "")
        if kind in EVENT_KINDS:
            plan.items.append(Item(f"event:{i}", "event", f"📅 {kind.title()}: {title} · {when}",
                                   {"title": title, "kind": kind, "day": day, "start": start, "end": end,
                                    "notes": it.get("notes", "")}))
        else:
            plan.items.append(Item(f"task:{i}", "task", f"✓ {kind.title()}: {title} · due {when}",
                                   {"title": title, "kind": kind, "day": day}))
    for i, g in enumerate(data.get("grading") or []):
        try:
            weight = float(g.get("weight", 0))
        except (TypeError, ValueError):
            continue
        if g.get("category") and weight > 0:
            drop = int(g.get("drop_lowest") or 0)
            plan.items.append(Item(f"grade:{i}", "grade",
                                   f"% Grade category: {g['category']} {weight:g}%" + (f" (drop lowest {drop})" if drop else ""),
                                   {"category": g["category"], "weight": weight, "drop": drop}))
    return plan


def read_syllabus(file: Path, model: str, today: date | None = None, ask=None) -> Plan:
    ask = ask or claude.ask
    text = extract_text(file)
    today = today or date.today()
    request = f"Today's date: {today.isoformat()}\nFile name: {file.name}\n\nSyllabus text:\n\n{text[:120_000]}"
    result = ask("Extract the course information from the syllabus on stdin.", purpose="syllabus", stdin=request,
                 system_prompt=PROMPT.read_text(encoding="utf-8"), model=model, json_schema=SCHEMA)
    if not isinstance(result.structured, dict):
        raise SyllabusError("Claude couldn't read that syllabus. Try again.")
    return build_plan(result.structured, file)


# ---- importing ----------------------------------------------------------------------

def _first_on_or_after(start: date, weekday: int) -> date:
    return start + timedelta(days=(weekday - start.weekday()) % 7)


def apply(vault_root: Path, plan: Plan, chosen: set[str], course: str | None = None,
          folder: str | None = None, today: date | None = None) -> dict[str, int]:
    """Create everything chosen. Returns counts of what was added (and skipped as duplicates)."""
    today = today or date.today()
    course = (course or plan.course).strip() or plan.course
    counts = {"events": 0, "meetings": 0, "tasks": 0, "grades": 0, "duplicates": 0}
    cal, tasks = CalendarStore(vault_root), TaskStore(vault_root)
    existing_events = {(e.title, e.day) for e in cal.recurring()}

    def event_exists(title: str, day: date) -> bool:
        return (title, day) in existing_events or any(e.title == title for e in cal.on(day))

    for item in (i for i in plan.items if i.key in chosen):
        d = item.data
        if item.kind == "event":
            title = f"{course}: {d['title']}"
            if event_exists(title, d["day"]):
                counts["duplicates"] += 1
                continue
            end = d["end"] if d["end"] and d["start"] and d["end"] > d["start"] else None
            cal.add(Event(d["day"], title, d["start"], end, "", color=EVENT_KINDS[d["kind"]]))
            counts["events"] += 1
        elif item.kind == "meeting":
            for day_name in d["days"]:
                first = _first_on_or_after(plan.term_start, DAYS.index(day_name))
                title = f"{course} {d['label']}".strip()
                if event_exists(title, first):
                    counts["duplicates"] += 1
                    continue
                end = d["end"] if d["end"] and d["end"] > d["start"] else None
                ev = make_event(first.isoformat(), title, d["start"].strftime("%H:%M"),
                                end.strftime("%H:%M") if end else "", d["location"], "weekly",
                                plan.term_end.isoformat(), "blue")
                cal.add(ev)
                existing_events.add((ev.title, ev.day))
                counts["meetings"] += 1
        elif item.kind == "task":
            text = f"{course}: {d['title']}"
            due = d["day"]
            if any(t.text == text for t in tasks.open_due().get(due, [])):
                counts["duplicates"] += 1
                continue
            on = max(today, due - timedelta(days=LEAD_DAYS))
            day_tasks = tasks.load(on, today)
            day_tasks.append(Task(text, priority="high" if d["kind"] == "project" else "normal", due=due))
            tasks.save(on, day_tasks)
            counts["tasks"] += 1
    grade_items = [i for i in plan.items if i.key in chosen and i.kind == "grade"]
    if grade_items:
        courses = grades.load(vault_root)
        target = next((c for c in courses if c.name.lower() == course.lower()), None)
        if target is None:
            target = grades.Course(course, term=grades.current_term(courses))
            courses.append(target)
        for item in grade_items:
            if any(c.name.lower() == item.data["category"].lower() for c in target.categories):
                counts["duplicates"] += 1
                continue
            target.categories.append(grades.Category(item.data["category"], item.data["weight"],
                                                     drop_lowest=item.data["drop"]))
            counts["grades"] += 1
        grades.save(vault_root, courses)
    _write_summary(vault_root, plan, course, folder)
    return counts


def _write_summary(vault_root: Path, plan: Plan, course: str, folder: str | None) -> Path:
    safe = re.sub(r'[<>:"/\\|?*]+', " ", course).strip() or "Course"
    target = vault_root / (folder.strip().strip("/\\") if folder else f"Classes/{safe}")
    target.mkdir(parents=True, exist_ok=True)
    copy = target / plan.source.name
    if not copy.exists() and plan.source.exists():
        shutil.copy2(plan.source, copy)
    lines = [f"# {course}: Syllabus summary", "", f"*Imported from {plan.source.name} on {date.today()}.*", ""]
    if plan.summary:
        lines += [plan.summary, ""]
    dated = sorted((i for i in plan.items if i.kind in ("event", "task")), key=lambda i: i.data["day"])
    if dated:
        lines += ["## Dates", ""] + [f"- {i.data['day']:%a %b %d}: {i.data['title']} ({i.data['kind']})" for i in dated] + [""]
    weights = [i for i in plan.items if i.kind == "grade"]
    if weights:
        lines += ["## Grading", ""] + [f"- {i.data['category']}: {i.data['weight']:g}%" for i in weights] + [""]
    note = target / f"{safe} - syllabus summary.md"
    atomic_write(note, "\n".join(lines))
    return note
