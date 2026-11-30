"""Things to schedule in a lecture recording: assignments, due dates, quizzes, exams, office hours...

Claude reads the transcript with the rules and JSON schema of the `schedule-finder` skill
(<repo>/skills/schedule-finder/), so the app and the Claude Code skill find the same things.
Nothing is added here: the app shows each item as a prompt, and the student adds the ones
they want to their tasks or calendar.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from difflib import SequenceMatcher

from selforg.core import claude, skills

SKILL = "schedule-finder"
KINDS = ("assignment", "exam", "quiz", "reading", "office_hours", "class_change", "other")
TASK_KINDS = {"assignment", "reading"}  # suggested as a task with a due date; the rest as events
_AUDIO_DATE_RE = re.compile(r"(\d{8})-\d{6}")  # recordings are named "<note> 20261117-093000.webm"
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_STAMP_RE = re.compile(r"\[\d+:\d\d(?::\d\d)?\]")


class FinderError(RuntimeError):
    pass


@dataclass
class Found:
    title: str
    kind: str
    date: str = ""  # YYYY-MM-DD, or "" when no day was said
    start: str = ""  # HH:MM
    end: str = ""
    location: str = ""
    detail: str = ""
    quote: str = ""
    time: str = ""  # "[12:34]" in the transcript
    target: str = "event"  # what the app suggests: "task" | "event"
    matches: list[Existing] = field(default_factory=list)  # similar things already scheduled

    def to_json(self) -> dict:
        return asdict(self)


@dataclass
class Existing:
    """Something already on the to-do list or calendar."""
    where: str  # "task" | "event" | "canvas"
    title: str
    date: str = ""  # YYYY-MM-DD, or "" (an open task with no due date)
    start: str = ""


# ---- "is it already there?" ---------------------------------------------------------
# Loose on wording ("PS 4" = "Problem Set four" = "problem set 4 due"), strict on numbers
# ("Quiz 3" is not "Quiz 4") and on dates (more than a week apart = something else).

MATCH_AT = 0.75
MATCH_DAYS = 7
_NUMBERS = {w: str(n) for n, w in enumerate(
    ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen"])}
_NUMBERS.update({w: str(n) for n, w in enumerate(
    ["zeroth", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"]) if n})
_ABBREV = {"hw": "homework", "hwk": "homework", "pset": "problem set", "ps": "problem set", "oh": "office hours",
           "assn": "assignment", "asgn": "assignment", "hmwk": "homework", "ch": "chapter", "chap": "chapter",
           "proj": "project", "pres": "presentation", "exam": "exam", "test": "exam", "midterms": "midterm"}
_STOP = {"the", "a", "an", "for", "of", "on", "in", "to", "due", "and", "my", "our", "your", "is", "at", "by",
         "with", "do", "finish", "submit", "turn", "complete", "start", "next", "this", "class", "lecture"}


def _tokens(text: str) -> list[str]:
    out = []
    for word in re.findall(r"[a-z]+|\d+", text.lower().replace("’", "'")):
        word = _NUMBERS.get(word, word)
        if word.isdigit():
            word = str(int(word))
        out += _ABBREV.get(word, word).split()
    return [w for w in out if w not in _STOP]


def similarity(a: str, b: str) -> float:
    """0..1: how likely two titles name the same thing."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    na, nb = {t for t in ta if t.isdigit()}, {t for t in tb if t.isdigit()}
    if na and nb and na.isdisjoint(nb):
        return 0.0  # different numbers: Quiz 3 / Quiz 4
    words_a, words_b = set(ta) - na, set(tb) - nb
    shared = words_a & words_b
    if not shared:
        return 0.0
    contained = len(shared) / min(len(words_a), len(words_b))  # one title's words all in the other
    ratio = SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()
    return max(ratio, contained * (0.95 if na == nb or not (na and nb) else 0.8))


def _days_apart(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def find_similar(item: Found, existing: list[Existing], limit: int = 3) -> list[Existing]:
    """What's already scheduled that looks like this item (closest first), at most one per title."""
    scored: dict[str, tuple[float, int, Existing]] = {}
    for ex in existing:
        apart = _days_apart(item.date, ex.date) if item.date and ex.date else 0
        if apart > MATCH_DAYS:
            continue
        score = similarity(item.title, ex.title)
        if score < MATCH_AT:
            continue
        key = ex.title.lower()
        if key not in scored or (score, -apart) > scored[key][:2]:
            scored[key] = (score, -apart, ex)
    best = sorted(scored.values(), key=lambda s: (s[0], s[1]), reverse=True)
    return [ex for _, _, ex in best[:limit]]


def recorded_on(audio: str, fallback: date | None = None) -> date:
    """The day a recording was made, from its file name (else the fallback, else today)."""
    m = _AUDIO_DATE_RE.search(audio or "")
    if m:
        try:
            s = m.group(1)
            return date(int(s[:4]), int(s[4:6]), int(s[6:]))
        except ValueError:
            pass
    return fallback or date.today()


def _day(text: str) -> str:
    try:
        return date.fromisoformat(text.strip()).isoformat()
    except (ValueError, AttributeError):
        return ""


def _hhmm(text: str) -> str:
    m = _TIME_RE.match((text or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else ""


def clean(raw: object) -> list[Found]:
    """Claude's items, checked: real dates and times only (else blank), known kinds, no repeats."""
    items = raw.get("items") if isinstance(raw, dict) else None
    out: list[Found] = []
    seen: set[tuple[str, str]] = set()
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        title = " ".join(str(it.get("title") or "").split())[:200]
        if not title:
            continue
        kind = it.get("kind") if it.get("kind") in KINDS else "other"
        day, start, end = _day(str(it.get("date") or "")), _hhmm(str(it.get("start") or "")), _hhmm(str(it.get("end") or ""))
        if not start or (end and end <= start):
            end = ""
        key = (title.lower(), day)
        if key in seen:
            continue
        seen.add(key)
        stamp = _STAMP_RE.search(str(it.get("time") or ""))
        out.append(Found(
            title=title, kind=kind, date=day, start=start, end=end,
            location=" ".join(str(it.get("location") or "").split())[:200],
            detail=" ".join(str(it.get("detail") or "").split())[:300],
            quote=" ".join(str(it.get("quote") or "").split())[:400],
            time=stamp.group(0) if stamp else "",
            target="task" if kind in TASK_KINDS else "event",
        ))
    return out


def find(transcript: str, model: str, recorded: date, ask=None,
         existing: list[Existing] | None = None) -> list[Found]:
    """Claude lists what could go on the calendar or to-do list, each with any similar
    `existing` items (so the app can ask before adding a duplicate). Raises FinderError."""
    ask = ask or claude.ask  # looked up at call time so tests can swap it
    if not transcript.strip():
        return []
    stdin = f"Recorded on {recorded:%A} {recorded.isoformat()}.\n\n{transcript}"
    result = ask("List everything in the lecture transcript on stdin that a student could schedule.", purpose="schedule-finder",
                 stdin=stdin, system_prompt=skills.read(SKILL, "rules.md"), model=model,
                 json_schema=json.loads(skills.read(SKILL, "found.schema.json")))
    if not isinstance(result.structured, dict):
        raise FinderError("Claude's list of things to schedule wasn't readable. Try again.")
    items = clean(result.structured)
    for item in items:
        item.matches = find_similar(item, existing or [])
    return items
