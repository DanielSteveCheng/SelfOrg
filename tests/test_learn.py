import asyncio
import tempfile
from pathlib import Path

from selforg.core import learn
from selforg.core.claude import ClaudeResult

PATH_MD = "# Learn SQL\n## Module 1: SELECT\n- [x] Learn: SELECT\n- [ ] Do: query a table\n- [ ] Check: quiz\n"


def fake_ask(reply, calls=None):
    def ask(prompt, *, stdin, system_prompt, model="sonnet", json_schema=None, timeout=0):
        if calls is not None:
            calls.append((stdin, system_prompt))
        return ClaudeResult(reply)
    return ask


def test_make_path_progress_chat_export(tmp_path):
    calls = []
    topic = learn.make_path(tmp_path, "SQL: basics?", "total beginner", "query data", "1 week", "haiku",
                            ask=fake_ask("```markdown\n" + PATH_MD + "```", calls))
    assert topic.path_file == tmp_path / "Learn" / "SQL  basics" / "path.md"
    assert topic.path_file.read_text(encoding="utf-8").startswith("# Learn SQL")
    assert "Time available: 1 week" in calls[0][0] and topic.progress() == (1, 3)
    assert [t.name for t in learn.list_topics(tmp_path)] == ["SQL  basics"]

    reply = learn.ask_tutor(topic, "start", "haiku", ask=fake_ask("Let's write SELECT * FROM t;", calls))
    assert reply.startswith("Let's") and "Module 1: SELECT" in calls[-1][1]  # path is in the tutor's context
    learn.ask_tutor(topic, "next?", "haiku", ask=fake_ask("Now WHERE.", calls))
    assert "Student: start" in calls[-1][0] and "Tutor: Let's write" in calls[-1][0]  # history is sent
    assert learn.load_chat(topic) == [("you", "start"), ("tutor", "Let's write SELECT * FROM t;"),
                                      ("you", "next?"), ("tutor", "Now WHERE.")]

    skill = learn.export_skill(topic, tmp_path / "skills")
    text = (skill / "SKILL.md").read_text(encoding="utf-8")
    assert skill.name == "learn-sql-basics" and "name: learn-sql-basics" in text
    assert topic.path_file.resolve().as_posix() in text


def test_learn_tab_ui(tmp_path, monkeypatch):
    from selforg.app import SelfOrgApp
    from selforg.config import Config
    from selforg.core import claude, radar, state, stocks, weather
    from selforg.screens.learn import LearnView, NewTopicDialog

    import tests.test_ui as ui
    monkeypatch.setattr(stocks, "fetch_quote", ui.fake_quote)
    monkeypatch.setattr(radar, "fetch_radar", ui.fake_radar)
    monkeypatch.setattr(weather, "get_weather", lambda loc, unit: weather.Weather(error="offline"))
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(claude, "ask", lambda prompt, **kw: ClaudeResult(
        PATH_MD if "learning path" in prompt else "Great, try SELECT 1;"))

    async def run():
        app = SelfOrgApp(Config(vault=tmp_path / "vault"))
        async with app.run_test(size=(150, 44)) as pilot:
            await pilot.press("4"); await pilot.pause()
            view = app.query_one(LearnView)
            await pilot.click(ui.btn(app, "new")); await pilot.pause()
            assert isinstance(app.screen, NewTopicDialog)
            app.screen.query_one("#topic").value = "SQL"
            await pilot.click("#go")
            for _ in range(20):
                await pilot.pause(0.1)
                if view.topic:
                    break
            assert view.topic and view.topic.name == "SQL"
            assert "1/3 steps" in str(app.query("TopicItem").first().query_one("Label").render())
            view.query_one("#ask").focus()
            await pilot.press(*"start", "enter")
            for _ in range(20):
                await pilot.pause(0.1)
                if not view.busy:
                    break
            texts = [str(m.render()) for m in view.query(".msg")]
            assert any("You: start" in t for t in texts) and len(view.query(".msg.tutor")) >= 2
            assert learn.load_chat(view.topic)[-1] == ("tutor", "Great, try SELECT 1;")

    asyncio.run(run())
