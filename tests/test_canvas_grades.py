"""Grades from Canvas (core/canvas_grades.py). Canvas is always a fake `fetch`."""

import json
from datetime import datetime

import pytest

from selforg.core import canvas, canvas_grades, grades

SETTINGS = canvas.Settings("https://school.instructure.com", "tok")

COURSES = [
    {"id": 1, "name": "Data Structures", "course_code": "CS 201", "apply_assignment_group_weights": True,
     "enrollments": [{"type": "student", "computed_current_score": 88.5, "computed_current_grade": "B+"}]},
    {"id": 2, "name": "Intro Psych", "course_code": "PSY 101", "apply_assignment_group_weights": False,
     "enrollments": [{"type": "student"}]},
    {"id": 3, "name": "Old course", "access_restricted_by_date": True},
]

GROUPS = {
    1: [
        {"name": "Exams", "position": 1, "group_weight": 60, "rules": {"drop_lowest": 0}, "assignments": [
            {"name": "Midterm", "points_possible": 100, "due_at": "2026-10-10T12:00:00Z",
             "submission": {"score": 85, "graded_at": "2026-10-12T09:00:00Z"}},
            {"name": "Final", "points_possible": 100, "submission": {"score": None}},
        ]},
        {"name": "Homework", "position": 2, "group_weight": 40, "rules": {"drop_lowest": 1}, "assignments": [
            {"name": "HW1", "points_possible": 10, "submission": {"score": 10}},
            {"name": "HW2", "points_possible": 10, "submission": {"score": 6}},
            {"name": "HW3", "points_possible": 10, "submission": {"excused": True, "score": None}},
            {"name": "Bonus", "points_possible": 0, "submission": {"score": 2}},
            {"name": "Practice", "points_possible": 5, "omit_from_final_grade": True, "submission": {"score": 5}},
        ]},
        {"name": "Unused", "position": 3, "group_weight": 0, "assignments": []},
    ],
    2: [
        {"name": "Quizzes", "position": 1, "assignments": [{"name": "Q1", "points_possible": 20, "submission": {"score": 18}}]},
        {"name": "Paper", "position": 2, "assignments": [{"name": "Essay", "points_possible": 80, "submission": {}}]},
    ],
}


def fake_fetch(url, token):
    assert token == "tok"
    if "/assignment_groups" in url:
        assert "include%5B%5D=assignments" in url and "include%5B%5D=submission" in url
        cid = int(url.split("/courses/")[1].split("/")[0])
        if cid not in GROUPS:
            raise canvas.CanvasError("Canvas refused access (403).")
        return GROUPS[cid], None
    assert "include%5B%5D=total_scores" in url
    return COURSES, None


def test_parse_weighted_course():
    found, errors = canvas_grades.fetch_courses(SETTINGS, fetch=fake_fetch)
    assert errors == {} and [c.id for c in found] == [1, 2]  # date-restricted course skipped
    cs = found[0]
    assert (cs.name, cs.title, cs.weighted, cs.current_score, cs.current_grade) == ("CS 201", "Data Structures", True, 88.5, "B+")
    assert [(c.name, c.weight, c.drop_lowest) for c in cs.categories] == [("Exams", 60, 0), ("Homework", 40, 1)]
    hw = cs.categories[1].scores
    assert [(s.name, s.earned, s.possible) for s in hw] == [("HW1", 10, 10), ("HW2", 6, 10)]  # excused/0-pt/omitted skipped
    assert cs.categories[0].scores[0].date == "2026-10-12"
    assert (cs.graded, cs.ungraded) == (3, 2)


def test_points_based_course_gets_proportional_weights():
    found, _ = canvas_grades.fetch_courses(SETTINGS, {2}, fetch=fake_fetch)
    psy = found[0]
    assert [(c.name, c.weight) for c in psy.categories] == [("Quizzes", 20.0), ("Paper", 80.0)]
    assert psy.current_score is None


def test_one_hidden_course_doesnt_stop_the_rest():
    courses = COURSES + [{"id": 9, "name": "Hidden", "course_code": "HID 1"}]

    def fetch(url, token):
        return (courses, None) if "assignment_groups" not in url else fake_fetch(url, token)

    found, errors = canvas_grades.fetch_courses(SETTINGS, fetch=fetch)
    assert [c.id for c in found] == [1, 2] and "HID 1" in errors


def test_apply_links_keeps_your_categories_and_backs_up(tmp_path):
    grades.save(tmp_path, [grades.Course("cs 201", [grades.Category("Participation", 5, [grades.Score("Week 1", 1, 1)])], "B")])
    before = (tmp_path / grades.GRADES_FILE).read_text()
    found, _ = canvas_grades.fetch_courses(SETTINGS, fetch=fake_fetch)
    counts = canvas_grades.apply(tmp_path, found, {1}, now=datetime(2026, 11, 17, 9))
    assert counts == {"courses": 1, "new": 0, "scores": 3}
    (course,) = grades.load(tmp_path)  # matched the existing class by name, case-insensitively
    assert course.name == "cs 201" and course.target == "B"
    assert [c.name for c in course.categories] == ["Exams", "Homework", "Participation"]
    assert (tmp_path / canvas_grades.BACKUP).read_text() == before
    links = canvas_grades.load_links(tmp_path)
    assert links["1"]["name"] == "cs 201" and links["1"]["current_score"] == 88.5
    assert links["1"]["categories"] == ["Exams", "Homework"] and links["1"]["synced"] == "2026-11-17T09:00:00"

    # Canvas renames a group: the old synced category goes, yours stays.
    GROUPS[1][1]["name"] = "Problem sets"
    try:
        canvas_grades.sync_linked(tmp_path, SETTINGS, fetch=fake_fetch)
    finally:
        GROUPS[1][1]["name"] = "Homework"
    (course,) = grades.load(tmp_path)
    assert [c.name for c in course.categories] == ["Exams", "Problem sets", "Participation"]


def test_apply_new_course_with_custom_name_and_unlink(tmp_path):
    found, _ = canvas_grades.fetch_courses(SETTINGS, fetch=fake_fetch)
    counts = canvas_grades.apply(tmp_path, found, {2}, names={2: "Psychology"})
    assert counts["new"] == 1 and [c.name for c in grades.load(tmp_path)] == ["Psychology"]
    assert canvas_grades.sync_linked(tmp_path, SETTINGS, fetch=fake_fetch)["courses"] == 1
    canvas_grades.unlink(tmp_path, 2)
    assert canvas_grades.load_links(tmp_path) == {}
    assert canvas_grades.sync_linked(tmp_path, SETTINGS, fetch=fake_fetch) == {"courses": 0, "new": 0, "scores": 0}
    assert [c.name for c in grades.load(tmp_path)] == ["Psychology"]  # the class stays


def test_archived_classes_stop_syncing_and_new_ones_join_the_current_term(tmp_path):
    grades.save(tmp_path, [grades.Course("Old", term="Fall 2026", archived=True), grades.Course("Math", term="Spring 2027")])
    found, _ = canvas_grades.fetch_courses(SETTINGS, fetch=fake_fetch)
    canvas_grades.apply(tmp_path, found, {2}, names={2: "Psychology"})
    assert grades.load(tmp_path)[-1].term == "Spring 2027"
    courses = grades.load(tmp_path)
    courses[-1].archived = True  # archiving is allowed on a Canvas class (it isn't Canvas's data)
    canvas_grades.save_checked(tmp_path, courses)
    assert canvas_grades.sync_linked(tmp_path, SETTINGS, fetch=fake_fetch)["courses"] == 0
    assert canvas_grades.load_links(tmp_path)  # still linked: restoring the term syncs it again


def test_not_set_up():
    with pytest.raises(canvas.CanvasError):
        canvas_grades.fetch_courses(canvas.Settings(), fetch=fake_fetch)


def test_canvas_owned_parts_are_read_only(tmp_path):
    found, _ = canvas_grades.fetch_courses(SETTINGS, fetch=fake_fetch)
    canvas_grades.apply(tmp_path, found, {1})
    courses = grades.load(tmp_path)

    # Your own category and the target: fine.
    courses[0].categories.append(grades.Category("Participation", 5))
    courses[0].target = "B"
    canvas_grades.save_checked(tmp_path, courses)

    for change in (lambda c: c[0].categories[0].scores[0].__setattr__("earned", 100),  # a Canvas score
                   lambda c: c[0].categories[1].__setattr__("weight", 10),  # a Canvas weight
                   lambda c: c[0].categories.pop(0),  # delete a Canvas category
                   lambda c: c[0].__setattr__("name", "Renamed"),  # rename the class
                   lambda c: c.pop(0)):  # delete the class
        copy = grades.load(tmp_path)
        change(copy)
        with pytest.raises(grades.GradeError):
            canvas_grades.save_checked(tmp_path, copy)
    assert grades.load(tmp_path)[0].categories[0].scores[0].earned == 85  # unchanged

    canvas_grades.unlink(tmp_path, 1)  # after "Stop syncing" it's all yours
    copy = grades.load(tmp_path)
    copy[0].name = "Renamed"
    canvas_grades.save_checked(tmp_path, copy)
