import json
from pathlib import Path
import shutil
from datetime import date

import pytest

from selforg.core import claude, skills, srs, study
from selforg.core.claude import ClaudeResult
from selforg.core.vault import Vault

TODAY = date(2026, 11, 10)


@pytest.fixture
def vault(tmp_path):
    v = Vault(tmp_path)
    (tmp_path / "CS201").mkdir()
    (tmp_path / "CS201" / "lec4.md").write_text("# Hashing\nA hash table maps keys to buckets.\n", encoding="utf-8")
    (tmp_path / "CS201" / "lec5.md").write_text("# Trees\nA BST keeps keys ordered.\n", encoding="utf-8")
    return v


def fake_ask(reply=None, structured=None, calls=None):
    def ask(prompt, *, stdin, system_prompt, model="sonnet", json_schema=None, timeout=0, **_):
        if calls is not None:
            calls.append({"prompt": prompt, "stdin": stdin, "system": system_prompt, "schema": json_schema, "model": model})
        return ClaudeResult(text=reply or "", structured=structured)
    return ask


# ---- sources & paths ----------------------------------------------------------

def test_gather_folder_skips_study_outputs(vault):
    out = vault.root / "CS201" / "study"
    out.mkdir()
    (out / "lec4 - study guide.md").write_text("generated", encoding="utf-8")
    text, files, truncated = study.gather(vault, vault.root / "CS201")
    assert [f.name for f in files] == ["lec4.md", "lec5.md"] and not truncated
    assert "===== CS201/lec4.md =====" in text and "generated" not in text


def test_output_paths(vault):
    note, folder = vault.root / "CS201" / "lec4.md", vault.root / "CS201"
    assert study.output_path(note, "cards", ".json") == folder / "study" / "lec4 - flashcards.json"
    assert study.output_path(folder, "sheet", ".md") == folder / "study" / "CS201 - cheat sheet.md"


# ---- generation (fake Claude) -------------------------------------------------

def test_make_guide(vault):
    calls = []
    path = study.make_guide(vault, vault.root / "CS201" / "lec4.md", "haiku", ask=fake_ask("# Hashing — Study Guide\n...", calls=calls))
    assert path.name == "lec4 - study guide.md" and "Study Guide" in path.read_text(encoding="utf-8")
    assert "hash table" in calls[0]["stdin"] and "study guide" in calls[0]["system"].lower() and calls[0]["model"] == "haiku"


def test_make_flashcards_uses_skill_schema_and_keeps_progress(vault):
    note = vault.root / "CS201" / "lec4.md"
    deck = {"title": "Hashing", "cards": [{"front": "What is a hash table?", "back": "Maps keys to buckets"},
                                          {"front": "Collision?", "back": "Two keys, one bucket"}]}
    calls = []
    json_path, html_path, n = study.make_flashcards(vault, note, "sonnet", ask=fake_ask(structured=deck, calls=calls))
    assert n == 2 and calls[0]["schema"]["required"] == ["title", "cards"]
    assert "One idea per card" in calls[0]["system"]  # card-rules.md from the skill
    saved = study.load_deck(json_path)
    assert saved["source"] == "CS201/lec4.md" and all(c["id"] for c in saved["cards"])
    assert "What is a hash table?" in html_path.read_text(encoding="utf-8")
    # review one card, regenerate: progress is kept for unchanged cards
    saved["cards"][0]["review"] = srs.schedule(None, "good", TODAY)
    study.save_deck(json_path, saved)
    deck2 = {"title": "Hashing", "cards": [{"front": "What is a hash table?", "back": "new wording"},
                                           {"front": "Brand new card", "back": "x"}]}
    study.make_flashcards(vault, note, "sonnet", ask=fake_ask(structured=deck2))
    again = study.load_deck(json_path)
    assert again["cards"][0]["review"]["reps"] == 1 and "review" not in again["cards"][1]


def test_bad_deck_is_reported(vault):
    with pytest.raises(study.StudyError, match="malformed"):
        study.make_flashcards(vault, vault.root / "CS201" / "lec4.md", "sonnet",
                              ask=fake_ask(structured={"title": "x", "cards": []}))


def test_make_cheatsheet(vault):
    calls = []
    markup = "```\n---\ntitle: CS201\nformat: index-3x5\nsides: 2\n---\n# Hashing\n**Hash table** – maps keys\n```"
    md, html = study.make_cheatsheet(vault, vault.root / "CS201", "sonnet", fmt="index-3x5", sides=2,
                                     ask=fake_ask(markup, calls=calls))
    assert md.read_text(encoding="utf-8").startswith("---\ntitle: CS201")  # code fences stripped
    assert '"format": "index-3x5"' in html.read_text(encoding="utf-8")
    assert "exact wording" in calls[0]["system"] and "format: index-3x5" in calls[0]["system"]
    # editing the source and rebuilding updates the page
    md.write_text(md.read_text(encoding="utf-8").replace("maps keys", "maps keys to buckets"), encoding="utf-8")
    assert "maps keys to buckets" in study.rebuild_cheatsheet(md).read_text(encoding="utf-8")


def test_list_items(vault):
    note = vault.root / "CS201" / "lec4.md"
    deck = {"title": "Hashing", "cards": [{"front": "a?", "back": "a"}, {"front": "b?", "back": "b"}]}
    json_path, _, _ = study.make_flashcards(vault, note, "sonnet", ask=fake_ask(structured=deck))
    d = study.load_deck(json_path)
    d["cards"][0]["review"] = {"due": "2099-01-01", "interval": 9, "ease": 2.5, "reps": 3, "lapses": 0}
    study.save_deck(json_path, d)
    study.make_guide(vault, note, "sonnet", ask=fake_ask("# G"))
    items = study.list_items(vault, TODAY)
    assert [(i.kind, i.title, i.total, i.due, i.new) for i in items] == [("cards", "Hashing", 2, 0, 1), ("guide", "lec4", 0, 0, 0)]
    assert items[1].source == "CS201/lec4.md"


# ---- spaced repetition --------------------------------------------------------

def test_srs_progression():
    r = srs.schedule(None, "good", TODAY)
    assert (r["interval"], r["due"]) == (1, "2026-11-11")
    r = srs.schedule(r, "good", TODAY)
    assert r["interval"] == 3
    r = srs.schedule(r, "good", TODAY)
    assert r["interval"] == round(3 * 2.5)
    lapsed = srs.schedule(r, "again", TODAY)
    assert lapsed["interval"] == 0 and lapsed["lapses"] == 1 and srs.is_due(lapsed, TODAY)
    assert srs.schedule(None, "easy", TODAY)["interval"] == 4
    assert srs.preview(None, TODAY) == {"again": "now", "hard": "1 day", "good": "1 day", "easy": "4 days"}


# ---- claude wrapper -----------------------------------------------------------

def test_claude_missing_gives_helpful_error(monkeypatch):
    monkeypatch.setattr(claude, "find_claude", lambda: None)
    with pytest.raises(claude.ClaudeError, match="isn't installed"):
        claude.ask("x", stdin="y", system_prompt="z")


def test_claude_parses_json_output(monkeypatch, tmp_path):
    # A stand-in "claude" executable that prints a canned JSON result.
    script = tmp_path / "fake_claude.py"
    script.write_text('import json,sys; sys.stdin.read(); print(json.dumps({"is_error": False, "result": "hi", '
                      '"structured_output": {"ok": 1}}))', encoding="utf-8")
    import sys
    monkeypatch.setattr(claude, "find_claude", lambda: sys.executable)
    real_popen = claude.subprocess.Popen
    monkeypatch.setattr(claude.subprocess, "Popen", lambda cmd, **kw: real_popen([sys.executable, str(script)], **kw))
    result = claude.ask("x", stdin="notes", system_prompt="z", json_schema={"type": "object"})
    assert result.text == "hi" and result.structured == {"ok": 1}


def test_skills_present_and_installable(tmp_path, monkeypatch):
    import send2trash
    assert skills.available() == ["cheatsheet", "flashcards", "research-explorer", "schedule-finder"]
    installed = skills.install(tmp_path)
    assert (tmp_path / "flashcards" / "template.html").exists() and len(installed) == 4
    binned = []
    monkeypatch.setattr(send2trash, "send2trash", lambda p: (binned.append(Path(p).name), shutil.rmtree(p)))
    skills.install(tmp_path)  # again: the old copies go to the Recycle Bin, never deleted outright
    assert sorted(binned) == ["cheatsheet", "flashcards", "research-explorer", "schedule-finder"]
    assert json.loads(skills.read("flashcards", "deck.schema.json"))["required"] == ["title", "cards"]


def test_notes_for_claude_are_used_and_remembered(vault):
    note = vault.root / "CS201" / "lec4.md"
    calls = []
    instr = "focus on   collisions\nskip history"
    study.make_guide(vault, note, "haiku", ask=fake_ask("# G", calls=calls), instructions=instr)
    assert "Extra instructions from the student" in calls[-1]["system"]
    assert "focus on collisions skip history" in calls[-1]["system"]  # tidied to one line
    sheet = "---\ntitle: T\nformat: letter\nsides: 2\n---\n# A\n**x** – y"
    md, _ = study.make_cheatsheet(vault, note, "haiku", ask=fake_ask(sheet), instructions="only formulas")
    assert "instructions: only formulas" in md.read_text(encoding="utf-8")
    deck = {"title": "D", "cards": [{"front": "a?", "back": "a"}]}
    study.make_flashcards(vault, note, "haiku", ask=fake_ask(structured=deck), instructions="max 5 cards")
    by_kind = {i.kind: i.extra.get("instructions") for i in study.list_items(vault, TODAY)}
    assert by_kind == {"cards": "max 5 cards", "sheet": "only formulas", "guide": "focus on collisions skip history"}
    # no instructions: prompt unchanged, nothing stored
    study.make_flashcards(vault, note, "haiku", ask=fake_ask(structured=deck, calls=calls))
    assert "Extra instructions" not in calls[-1]["system"]
