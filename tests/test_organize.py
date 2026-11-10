import asyncio

import pytest

from selforg.core import study
from selforg.core.claude import ClaudeResult

MESSY = "hash tables map keys to buckets\ncollisions happen. chaining = list per bucket\n"
TIDY = "# Hash Tables\n\n- **Hash table** – maps keys to buckets\n- **Collision**: handled by **chaining** (a list per bucket)\n"


def test_organize_note_prompt_and_cleanup():
    calls = []

    def ask(prompt, *, stdin, system_prompt, model="sonnet", json_schema=None, timeout=0):
        calls.append((stdin, system_prompt, model))
        return ClaudeResult("```markdown\n" + TIDY + "```")

    assert study.organize_note(MESSY, "haiku", ask=ask) == TIDY
    stdin, system, model = calls[0]
    assert stdin == MESSY and model == "haiku" and "exact vocabulary terms" in system
    with pytest.raises(study.StudyError, match="empty"):
        study.organize_note("   ", "haiku", ask=ask)


def test_organize_panel_ui(tmp_path, monkeypatch):
    import tests.test_ui as ui
    from selforg.app import SelfOrgApp
    from selforg.config import Config
    from selforg.core import claude, radar, state, stocks, weather
    from selforg.screens.notes import NotesView

    monkeypatch.setattr(stocks, "fetch_quote", ui.fake_quote)
    monkeypatch.setattr(radar, "fetch_radar", ui.fake_radar)
    monkeypatch.setattr(weather, "get_weather", lambda loc, unit: weather.Weather(error="offline"))
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
    replies = [ClaudeResult(TIDY)]
    monkeypatch.setattr(claude, "ask", lambda prompt, **kw: replies[0])
    vault = tmp_path / "vault"
    (vault / "CS201").mkdir(parents=True)
    note = vault / "CS201" / "lec2.md"
    note.write_text(MESSY, encoding="utf-8")

    async def wait_for(pilot, cond):
        for _ in range(30):
            await pilot.pause(0.1)
            if cond():
                return True
        return False

    async def run():
        app = SelfOrgApp(Config(vault=vault))
        async with app.run_test(size=(160, 44)) as pilot:
            await pilot.press("2"); await pilot.pause()
            nv = app.query_one(NotesView)
            await nv.open_note(note); await pilot.pause()
            panel = nv.query_one("#organize-panel")
            assert not panel.display  # hidden until used

            await pilot.click(ui.btn(app, "organize"))
            assert await wait_for(pilot, lambda: nv.organize_result == TIDY)
            assert panel.display and panel.region.x > nv.query_one("#note-pane").region.x  # to the right
            assert note.read_text(encoding="utf-8") == MESSY  # nothing changed until you accept

            await pilot.click(ui.btn(app, "organize_accept")); await pilot.pause()
            assert nv.editor.text == TIDY and note.read_text(encoding="utf-8") == TIDY and not panel.display
            await pilot.press("ctrl+z"); await pilot.pause()
            assert nv.editor.text == MESSY  # undo brings the original back

            nv.save_now()
            await pilot.click(ui.btn(app, "organize"))
            assert await wait_for(pilot, lambda: nv.organize_result == TIDY)
            await pilot.click(ui.btn(app, "organize_save_new")); await pilot.pause(0.3)
            new = vault / "CS201" / "lec2 (organized).md"
            assert new.read_text(encoding="utf-8") == TIDY and note.read_text(encoding="utf-8") == MESSY
            assert nv.current == new

            replies[0] = None  # make Claude fail
            def boom(prompt, **kw):
                raise claude.ClaudeError("usage limit reached")
            monkeypatch.setattr(claude, "ask", boom)
            await nv.open_note(note); await pilot.pause()
            await pilot.click(ui.btn(app, "organize"))
            assert await wait_for(pilot, lambda: "usage limit" in str(nv.query_one("#org-status").render()))
            await pilot.click(ui.btn(app, "organize_close")); await pilot.pause()
            assert not panel.display and note.read_text(encoding="utf-8") == MESSY

    asyncio.run(run())
