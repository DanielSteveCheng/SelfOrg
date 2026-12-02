
from selforg.core import learn
from selforg.core.claude import ClaudeResult

PATH_MD = "# Learn SQL\n## Module 1: SELECT\n- [x] Learn: SELECT\n- [ ] Do: query a table\n- [ ] Check: quiz\n"


def fake_ask(reply, calls=None):
    def ask(prompt, *, stdin, system_prompt, model="sonnet", json_schema=None, timeout=0, **_):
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


