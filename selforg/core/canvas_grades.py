"""Grades from Canvas: your courses' weighted assignment groups and scores -> Grades classes.

Reads (never writes) two Canvas endpoints with the same personal token as core/canvas.py:
  GET /api/v1/courses?enrollment_state=active&include[]=total_scores
      -> courses, whether groups are weighted, and Canvas's own current score
  GET /api/v1/courses/:id/assignment_groups?include[]=assignments&include[]=submission
      -> groups (weight, drop-lowest rule) with each assignment's points and your score

A course you import is "linked" in <vault>/_canvas/grades.json, which remembers its name in
SelfOrg, the categories that came from Canvas (so they can be replaced on the next sync while
categories you added yourself stay), and Canvas's current score for comparison.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from selforg.core import canvas, grades
from selforg.core.files import atomic_write_json

LINKS = Path("_canvas") / "grades.json"
BACKUP = Path("_canvas") / "grades-backup.json"  # _grades.json as it was before the last import


@dataclass
class CanvasCourse:
    id: int
    name: str  # suggested name in SelfOrg: the course code, e.g. "CS 201"
    title: str  # Canvas's full course name
    weighted: bool  # False = Canvas grades by total points
    current_score: float | None  # Canvas's own current percentage (None if hidden)
    current_grade: str
    categories: list[grades.Category] = field(default_factory=list)
    graded: int = 0
    ungraded: int = 0


def _date(text) -> str:
    return str(text or "")[:10]


def parse_course(course: dict, groups: list) -> CanvasCourse:
    """One course's assignment groups -> Grades categories. Pure (no network)."""
    enrollment = next((e for e in course.get("enrollments") or []
                       if isinstance(e, dict) and "student" in str(e.get("type", "")).lower()), {})
    score = enrollment.get("computed_current_score")
    weighted = bool(course.get("apply_assignment_group_weights"))
    out = CanvasCourse(
        id=int(course["id"]),
        name=(course.get("course_code") or course.get("name") or f"Course {course['id']}").strip(),
        title=str(course.get("name") or "").strip(),
        weighted=weighted,
        current_score=float(score) if isinstance(score, (int, float)) else None,
        current_grade=str(enrollment.get("computed_current_grade") or ""),
    )
    points: list[float] = []  # total possible points per category (for unweighted courses)
    for g in sorted((g for g in groups if isinstance(g, dict)), key=lambda g: g.get("position") or 0):
        scores, possible = [], 0.0
        for a in g.get("assignments") or []:
            pts = a.get("points_possible")
            if a.get("omit_from_final_grade") or not isinstance(pts, (int, float)) or pts <= 0:
                continue  # doesn't count toward the grade (or extra credit with 0 points possible)
            possible += pts
            sub = a.get("submission") or {}
            earned = sub.get("score")
            if sub.get("excused") or not isinstance(earned, (int, float)):
                out.ungraded += 1  # not graded yet, not posted, or excused
                continue
            scores.append(grades.Score(str(a.get("name") or "Assignment").strip(), float(earned), float(pts),
                                       _date(sub.get("graded_at") or a.get("due_at"))))
            out.graded += 1
        weight = float(g.get("group_weight") or 0) if weighted else possible
        if weight <= 0 and not scores:
            continue  # counts for nothing
        rules = g.get("rules") or {}
        drop = rules.get("drop_lowest") if isinstance(rules, dict) else 0
        out.categories.append(grades.Category(str(g.get("name") or "Assignments").strip(), weight, scores,
                                              int(drop) if isinstance(drop, int) else 0))
        points.append(possible)
    if not weighted:  # Canvas weighs by points: each category's share of all the points
        total = sum(points)
        for cat, p in zip(out.categories, points):
            cat.weight = round(100 * p / total, 2) if total else 0.0
    return out


def fetch_courses(settings: canvas.Settings, only: set[int] | None = None, fetch=None) -> tuple[list[CanvasCourse], dict[str, str]]:
    """Your active courses with their grades. Returns (courses, {course: error}) so one course
    that hides its grades doesn't stop the rest."""
    fetch = fetch or canvas.fetch_json  # looked up at call time so tests can swap it
    if not settings.ready:
        raise canvas.CanvasError("Canvas isn't set up yet: add your Canvas address and token.")
    base = canvas.normalize_url(settings.url)
    courses = canvas.fetch_all(base, "/api/v1/courses", {"enrollment_state": "active", "include[]": ["total_scores"],
                                                          "per_page": 100}, settings.token, fetch)
    found, errors = [], {}
    for c in courses:
        if not isinstance(c, dict) or "id" not in c or c.get("access_restricted_by_date"):
            continue
        if only is not None and int(c["id"]) not in only:
            continue
        try:
            groups = canvas.fetch_all(base, f"/api/v1/courses/{c['id']}/assignment_groups",
                                      {"include[]": ["assignments", "submission"], "per_page": 100}, settings.token, fetch)
        except canvas.CanvasError as err:
            errors[str(c.get("course_code") or c.get("name") or c["id"])] = str(err)
            continue
        found.append(parse_course(c, groups))
    return found, errors


# ---- links (which SelfOrg classes follow which Canvas course) ---------------------------

def load_links(vault_root: Path) -> dict[str, dict]:
    try:
        data = json.loads((vault_root / LINKS).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_links(vault_root: Path, links: dict[str, dict]) -> None:
    atomic_write_json(vault_root / LINKS, links)


def unlink(vault_root: Path, course_id: int) -> None:
    """Stop syncing a course. Its class and scores stay in Grades."""
    links = load_links(vault_root)
    if links.pop(str(course_id), None) is not None:
        save_links(vault_root, links)


def apply(vault_root: Path, found: list[CanvasCourse], chosen: set[int],
          names: dict[int, str] | None = None, now: datetime | None = None) -> dict[str, int]:
    """Add or update the chosen courses in _grades.json and link them. Categories that came from
    Canvas are replaced; categories you added yourself are kept. Backs up _grades.json first."""
    names = names or {}
    links = load_links(vault_root)
    courses = grades.load(vault_root)
    src = vault_root / grades.GRADES_FILE
    if src.exists():
        (vault_root / BACKUP).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, vault_root / BACKUP)
    counts = {"courses": 0, "new": 0, "scores": 0}
    stamp = (now or datetime.now()).isoformat(timespec="seconds")
    for cc in found:
        if cc.id not in chosen:
            continue
        link = links.get(str(cc.id), {})
        name = (names.get(cc.id) or link.get("name") or cc.name).strip() or cc.name
        course = next((c for c in courses if c.name.casefold() == name.casefold()), None)
        if course is None:
            course = grades.Course(name, [], "A", grades.current_term(courses))
            courses.append(course)
            counts["new"] += 1
        replaced = {n.casefold() for n in link.get("categories", [])} | {c.name.casefold() for c in cc.categories}
        mine = [c for c in course.categories if c.name.casefold() not in replaced]
        course.categories = cc.categories + mine
        links[str(cc.id)] = {"name": course.name, "title": cc.title, "categories": [c.name for c in cc.categories],
                             "current_score": cc.current_score, "current_grade": cc.current_grade, "synced": stamp}
        counts["courses"] += 1
        counts["scores"] += cc.graded
    grades.save(vault_root, courses)
    save_links(vault_root, links)
    return counts


def sync_linked(vault_root: Path, settings: canvas.Settings, fetch=None) -> dict[str, int]:
    """Refresh every linked course (used by the regular Canvas sync)."""
    # Classes in an archived term stay as they ended (un-archive the term to sync them again).
    archived = {c.name.casefold() for c in grades.load(vault_root) if c.archived}
    links = {k: v for k, v in load_links(vault_root).items() if str(v.get("name", "")).casefold() not in archived}
    if not links:
        return {"courses": 0, "new": 0, "scores": 0}
    found, _ = fetch_courses(settings, {int(k) for k in links}, fetch)
    return apply(vault_root, found, {c.id for c in found})


# ---- read-only: what Canvas owns can't be edited here ----------------------------------

def check_locked(vault_root: Path, before: list[grades.Course], after: list[grades.Course]) -> None:
    """Classes synced from Canvas are read-only where Canvas owns them: the class's name (it's how
    the link is matched) and the categories / scores that came from Canvas. Your own categories and
    the target grade stay editable. Raises GradeError explaining what to do instead."""
    for link in load_links(vault_root).values():
        name = str(link.get("name", "")).casefold()
        old = next((c for c in before if c.name.casefold() == name), None)
        if old is None:
            continue
        new = next((c for c in after if c.name.casefold() == name), None)
        if new is None:
            raise grades.GradeError(f"{old.name} is synced from Canvas. Use “Stop syncing” first to rename or delete it.")
        locked = {str(n).casefold() for n in link.get("categories", [])}
        mine = {c.name.casefold(): asdict(c) for c in old.categories if c.name.casefold() in locked}
        theirs = {c.name.casefold(): asdict(c) for c in new.categories if c.name.casefold() in locked}
        if mine != theirs:
            changed = next((k for k in mine.keys() | theirs.keys() if mine.get(k) != theirs.get(k)), "")
            label = next((c.name for c in old.categories + new.categories if c.name.casefold() == changed), changed)
            raise grades.GradeError(f"“{label}” in {old.name} comes from Canvas and is read-only here. "
                                    "Change it in Canvas; it syncs every 30 minutes. You can add your own categories.")


def save_checked(vault_root: Path, courses: list[grades.Course]) -> None:
    """grades.save, refusing edits to what Canvas owns (see check_locked)."""
    check_locked(vault_root, grades.load(vault_root), courses)
    grades.save(vault_root, courses)
