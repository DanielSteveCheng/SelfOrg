
import pytest

from selforg.core import ask, sample_data
from selforg.core.claude import ClaudeResult
from selforg.core.vault import Vault


@pytest.fixture
def vault(tmp_path):
    sample_data.create(tmp_path)
    return Vault(tmp_path)


def test_chunks_cover_notes_guides_sheets_and_learn(vault):
    chunks = ask.build_chunks(vault)
    kinds = {c.kind for c in chunks}
    assert {"note", "guide", "sheet", "learn"} <= kinds
    assert not any(c.path.name == "chat.md" for c in chunks)  # tutor chats aren't searched
    cs201 = ask.build_chunks(vault, vault.root / "Sample Classes" / "CS201 Data Structures")
    assert cs201 and all("CS201" in c.rel for c in cs201)


def test_search_ranks_the_right_note_first(vault):
    chunks = ask.build_chunks(vault)
    top = ask.search(chunks, "where does photosynthesis happen", k=3)
    assert top[0].path.name in ("photosynthesis.md", "photosynthesis - study guide.md")
    top = ask.search(chunks, "load factor rehash", k=2)
    assert any("Hash Tables" in c.label for c in top)
    assert ask.search(chunks, "the and of") == []  # only stopwords: nothing to search for


def test_materials_are_searched_by_slide(tmp_path):
    from selforg.core import learn
    from tests.test_materials import make_pptx
    v = Vault(tmp_path / "v")
    topic = learn.make_path(v.root, "Hashing", "x", "", "", "haiku", ask=lambda *a, **k: ClaudeResult("# P\n- [ ] x"),
                            files=[make_pptx(tmp_path / "Lecture 3.pptx")])
    chunks = ask.build_chunks(v)
    slide = next(c for c in chunks if c.kind == "material" and "Collisions" in c.text)
    assert slide.title == "Slide 2" and slide.path.parent == topic.materials_dir


def test_ask_sends_numbered_sources_and_history(vault):
    calls = []

    def fake(prompt, *, stdin, system_prompt, model="sonnet", json_schema=None, timeout=0, **_):
        calls.append((stdin, system_prompt))
        return ClaudeResult("Rehash when α > 0.75 [1].")

    result = ask.ask(vault, "when should I rehash?", history=[("what is a load factor?", "n / buckets [2]")],
                     ask_fn=fake)
    stdin, system = calls[0]
    assert stdin.startswith("Sources from the student's notes:\n\n[1] ")
    assert "Student: what is a load factor?" in stdin and stdin.endswith("Question: when should I rehash?")
    assert "Cite every claim" in system
    assert result.cited() == [1] and "Hash" in result.sources[0].label

    saved = ask.save_answer(vault, "when should I rehash?", result)
    text = saved.read_text(encoding="utf-8")
    assert saved.parent.name == "Ask" and "## Sources" in text and "[[" in text
    assert not any(c.rel.startswith("Ask/") for c in ask.build_chunks(vault))  # saved answers aren't re-searched




def test_chunks_are_cached_until_a_note_changes(tmp_path):
    import os

    from selforg.core import ask
    from selforg.core.vault import Vault
    note = tmp_path / "bio.md"
    note.write_text("# Cells\nMitochondria make energy.\n", encoding="utf-8")
    vault = Vault(tmp_path)
    first = ask.build_chunks(vault)
    assert ask.build_chunks(vault)[0].tokens is first[0].tokens  # unchanged: not re-read
    note.write_text("# Cells\nRibosomes make proteins.\n", encoding="utf-8")
    os.utime(note, (note.stat().st_atime, note.stat().st_mtime + 5))  # (a clearly newer time)
    assert "Ribosomes" in ask.build_chunks(vault)[0].text  # changed: read again
