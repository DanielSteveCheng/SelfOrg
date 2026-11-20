"""Grade tracker: weighted categories, current grade, and what you need on the rest.

Stored in <vault>/_grades.json (syncs like everything else):
    [{"name": "CS201", "target": "A", "term": "Fall 2026", "archived": false, "categories": [
        {"name": "Exams", "weight": 50, "drop_lowest": 0,
         "scores": [{"name": "Midterm", "earned": 82, "possible": 100, "date": "2026-10-15"}]}]}]

Classes are grouped by term (semester). A term is just the classes' shared "term" text, so
there's no separate list to keep in sync; archiving a term archives each of its classes.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from selforg.core.files import atomic_write_json

GRADES_FILE = "_grades.json"
# Default US letter scale: minimum percentage for each letter.
SCALE = [("A", 93), ("A-", 90), ("B+", 87), ("B", 83), ("B-", 80), ("C+", 77), ("C", 73), ("C-", 70),
         ("D+", 67), ("D", 63), ("D-", 60), ("F", 0)]


class GradeError(ValueError):
    pass


@dataclass
class Score:
    name: str
    earned: float
    possible: float
    date: str = ""

    @property
    def percent(self) -> float:
        return 100 * self.earned / self.possible if self.possible else 0.0


@dataclass
class Category:
    name: str
    weight: float  # percent of the final grade
    scores: list[Score] = field(default_factory=list)
    drop_lowest: int = 0

    def counted(self) -> list[Score]:
        """Scores after dropping the lowest N (by percentage), keeping at least one."""
        if self.drop_lowest <= 0 or len(self.scores) <= 1:
            return list(self.scores)
        keep = max(1, len(self.scores) - self.drop_lowest)
        return sorted(self.scores, key=lambda s: s.percent, reverse=True)[:keep]

    def average(self) -> float | None:
        counted = self.counted()
        possible = sum(s.possible for s in counted)
        return 100 * sum(s.earned for s in counted) / possible if possible else None


@dataclass
class Course:
    name: str
    categories: list[Category] = field(default_factory=list)
    target: str = "A"
    term: str = ""  # e.g. "Fall 2026" ("" = no term yet)
    archived: bool = False  # a finished term: kept, out of the way, not synced or reviewed

    def total_weight(self) -> float:
        return sum(c.weight for c in self.categories)

    def current(self) -> float | None:
        """Grade so far, over the categories that have scores (weights rescaled)."""
        graded = [(c.weight, c.average()) for c in self.categories if c.average() is not None and c.weight > 0]
        weight = sum(w for w, _ in graded)
        return sum(w * a for w, a in graded) / weight if weight else None

    def remaining(self) -> list[Category]:
        return [c for c in self.categories if c.average() is None and c.weight > 0]

    def needed(self, target_pct: float) -> float | None:
        """Average needed on the not-yet-graded categories to finish at target_pct.
        None if everything is graded (or nothing has weight)."""
        rest = sum(c.weight for c in self.remaining())
        total = self.total_weight()
        if rest <= 0 or total <= 0:
            return None
        earned = sum(c.weight * c.average() for c in self.categories if c.average() is not None)
        return (target_pct * total - earned) / rest


def current_term(courses: list[Course]) -> str:
    """The term new classes join: the newest (last added) term that isn't archived."""
    return next((c.term for c in reversed(courses) if not c.archived), "")


def term_name(day: date) -> str:
    """A name for the term around `day`: Spring (Jan–May), Summer (Jun–Jul), Fall (Aug–Dec)."""
    season = "Spring" if day.month <= 5 else "Summer" if day.month <= 7 else "Fall"
    return f"{season} {day.year}"


def check_names(courses: list[Course]) -> None:
    """Class names identify classes (Canvas links, syllabus imports), so they must be unique."""
    seen: dict[str, Course] = {}
    for c in courses:
        if (other := seen.get(c.name.casefold())) is not None:
            where = f" (in {other.term})" if other.term else ""
            raise GradeError(f"There's already a class called {other.name}{where}. "
                             "Give this one a different name, e.g. with the term.")
        seen[c.name.casefold()] = c


def letter(pct: float | None) -> str:
    if pct is None:
        return "—"
    return next(name for name, minimum in SCALE if pct >= minimum - 1e-9)


def letter_min(name: str) -> float:
    return dict(SCALE).get(name, 93)


def explain(course: Course) -> list[str]:
    """Plain-English summary lines for the UI."""
    lines = []
    cur = course.current()
    lines.append(f"Current grade: {cur:.1f}% ({letter(cur)})" if cur is not None else "No scores yet.")
    total = course.total_weight()
    if course.categories and abs(total - 100) > 0.01:
        lines.append(f"⚠ Category weights add up to {total:g}%, not 100%.")
    rest = course.remaining()
    goal = letter_min(course.target)
    an = "an" if course.target[:1] in ("A", "F") else "a"  # an A / an F, a B
    need = course.needed(goal)
    if need is not None:
        names = ", ".join(c.name for c in rest)
        weight = sum(c.weight for c in rest)
        if need > 100:
            lines.append(f"{an.capitalize()} {course.target} ({goal:g}%) is out of reach: you'd need {need:.1f}% on the remaining "
                         f"{weight:g}% ({names}).")
        elif need <= 0:
            lines.append(f"You've locked in {an} {course.target} ({goal:g}%) even with 0% on the remaining {names}.")
        else:
            lines.append(f"For {an} {course.target} ({goal:g}%) you need {need:.1f}% on the remaining {weight:g}% ({names}).")
    elif cur is not None and course.categories:
        lines.append("Everything is graded.")
    return lines


# ---- storage ----------------------------------------------------------------------

def load(vault_root: Path) -> list[Course]:
    try:
        raw = json.loads((vault_root / GRADES_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    courses = []
    for c in raw if isinstance(raw, list) else []:
        try:
            cats = [Category(k["name"], float(k.get("weight", 0)),
                             [Score(s["name"], float(s["earned"]), float(s["possible"]), s.get("date", ""))
                              for s in k.get("scores", [])], int(k.get("drop_lowest", 0)))
                    for k in c.get("categories", [])]
            courses.append(Course(c["name"], cats, c.get("target", "A"), str(c.get("term") or ""),
                                  bool(c.get("archived", False))))
        except (KeyError, TypeError, ValueError):
            continue
    return courses


def save(vault_root: Path, courses: list[Course]) -> None:
    atomic_write_json(vault_root / GRADES_FILE, [asdict(c) for c in courses])


def parse_number(text: str, what: str) -> float:
    try:
        value = float(str(text).strip().rstrip("%"))
    except ValueError:
        raise GradeError(f"{what} must be a number") from None
    if value < 0:
        raise GradeError(f"{what} can't be negative")
    return value
