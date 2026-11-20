import asyncio

import pytest

from selforg.core import grades
from selforg.core.grades import Category, Course, Score


def course():
    return Course("CS201", [
        Category("Homework", 30, [Score("HW1", 18, 20), Score("HW2", 10, 20), Score("HW3", 20, 20)], drop_lowest=1),
        Category("Midterm", 30, [Score("Midterm", 85, 100)]),
        Category("Final", 40),
    ], target="A")


def test_math():
    c = course()
    hw = c.categories[0]
    assert [s.name for s in hw.counted()] == ["HW3", "HW1"] and hw.average() == pytest.approx(95.0)
    assert c.current() == pytest.approx((30 * 95 + 30 * 85) / 60)  # 90.0
    assert grades.letter(c.current()) == "A-"
    # A = 93: (93*100 - (30*95 + 30*85)) / 40 = 97.5
    assert c.needed(93) == pytest.approx(97.5)
    lines = grades.explain(c)
    assert lines[0] == "Current grade: 90.0% (A-)" and "97.5% on the remaining 40% (Final)" in lines[1]


def test_out_of_reach_locked_in_and_weights():
    c = course()
    c.target = "A"
    c.categories[1].scores[0].earned = 20
    assert "out of reach" in " ".join(grades.explain(c))
    c.target = "D-"
    locked = " ".join(grades.explain(Course("X", [Category("A", 70, [Score("a", 100, 100)]), Category("B", 30)], "D-")))
    assert "locked in a D-" in locked  # 70% of the grade at 100% already beats 60%
    assert "For a B (83%)" in " ".join(grades.explain(Course("X", [Category("A", 50, [Score("a", 80, 100)]),
                                                              Category("B", 50)], "B")))
    assert "add up to 80%" in " ".join(grades.explain(Course("X", [Category("A", 80, [Score("a", 9, 10)])])))
    assert grades.letter(None) == "—" and grades.letter(59.9) == "F" and grades.letter(93) == "A"


def test_storage_round_trip(tmp_path):
    grades.save(tmp_path, [course()])
    [c] = grades.load(tmp_path)
    assert c.name == "CS201" and c.categories[0].drop_lowest == 1 and c.categories[0].scores[1].earned == 10
    with pytest.raises(grades.GradeError):
        grades.parse_number("abc", "Weight")


def test_terms(tmp_path):
    from datetime import date
    old = Course("Bio", term="Fall 2026", archived=True)
    cur = [Course("CS201", term="Spring 2027"), Course("Math", term="Spring 2027"), old]
    assert grades.current_term(cur) == "Spring 2027"  # the newest term that isn't archived
    assert grades.current_term([old]) == "" and grades.current_term([]) == ""
    assert [grades.term_name(date(2026, m, 1)) for m in (1, 5, 6, 8, 12)] ==         ["Spring 2026", "Spring 2026", "Summer 2026", "Fall 2026", "Fall 2026"]
    grades.save(tmp_path, cur)
    assert [(c.term, c.archived) for c in grades.load(tmp_path)] == [("Spring 2027", False), ("Spring 2027", False), ("Fall 2026", True)]
    (tmp_path / grades.GRADES_FILE).write_text('[{"name": "Old", "categories": []}]')  # from before terms
    assert grades.load(tmp_path)[0].term == "" and not grades.load(tmp_path)[0].archived
    with pytest.raises(grades.GradeError, match="in Fall 2026"):
        grades.check_names([Course("bio", term="Spring 2027"), *cur][::-1])


def test_grades_tab_ui(tmp_path, monkeypatch):
    import tests.test_ui as ui
    from selforg.app import SelfOrgApp
    from selforg.config import Config
    from selforg.core import radar, stocks, weather
    from selforg.screens.grades import FormDialog, GradesView
    from textual.widgets import TabbedContent

    monkeypatch.setattr(stocks, "fetch_quote", ui.fake_quote)
    monkeypatch.setattr(radar, "fetch_radar", ui.fake_radar)
    monkeypatch.setattr(weather, "get_weather", lambda loc, unit: weather.Weather(error="offline"))

    async def fill(pilot, app, **values):
        assert isinstance(app.screen, FormDialog)
        for key, value in values.items():
            app.screen.query_one(f"#f-{key}").value = value
        await pilot.pause(0.6)  # two quick clicks on one button would count as a double-click
        await pilot.click("#save"); await pilot.pause(); await pilot.pause()

    async def run():
        app = SelfOrgApp(Config(vault=tmp_path / "vault"))
        async with app.run_test(size=(160, 46)) as pilot:
            await pilot.press("7"); await pilot.pause()
            assert app.query_one(TabbedContent).active == "grades"
            view = app.query_one(GradesView)
            await pilot.click(ui.btn(app, "add_course")); await pilot.pause()
            await fill(pilot, app, name="CS201")
            await pilot.click(ui.btn(app, "add_category")); await pilot.pause()
            await fill(pilot, app, name="Exams", weight="150")  # invalid: stays open with a message
            assert "0–100" in str(app.screen.query_one("#error").render())
            await fill(pilot, app, weight="60")
            await pilot.click(ui.btn(app, "add_category")); await pilot.pause()
            await fill(pilot, app, name="Final", weight="40")
            view.query_one("#categories").move_cursor(row=0)
            await pilot.pause()
            await pilot.click(ui.btn(app, "add_score")); await pilot.pause()
            await fill(pilot, app, name="Midterm", earned="88", possible="100")
            summary = str(view.query_one("#summary").render())
            assert "Current grade: 88.0% (B+)" in summary and "on the remaining 40% (Final)" in summary
            assert grades.load(tmp_path / "vault")[0].categories[0].scores[0].earned == 88

    asyncio.run(run())
