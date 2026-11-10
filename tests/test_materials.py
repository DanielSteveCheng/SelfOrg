import asyncio
from pathlib import Path

import pytest

from selforg.core import learn
from selforg.core.claude import ClaudeResult
from selforg.core.materials import MaterialError, extract_text, parse_paths

PATH_MD = "# Learn Hashing\n## Module 1\n- [x] Learn: slides 1-2\n- [ ] Do: build a table\n"


# ---- sample files ---------------------------------------------------------------

def make_pptx(path: Path) -> Path:
    from pptx import Presentation
    prs = Presentation()
    for title, body, notes in (("Hash Tables", "Keys map to buckets", "Mention load factor"),
                               ("Collisions", "Chaining or open addressing", "")):
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = title
        slide.placeholders[1].text = body
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
    prs.save(path)
    return path


def make_docx(path: Path) -> Path:
    from docx import Document
    doc = Document()
    doc.add_heading("Chapter 3: Hashing", 1)
    doc.add_paragraph("A hash function maps keys to indexes.")
    doc.save(path)
    return path


def make_pdf(path: Path) -> Path:
    """A tiny one-page PDF with real text (hand-built, no extra libraries)."""
    stream = b"BT /F1 18 Tf 72 720 Td (Load factor equals n over m) Tj ET"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    path.write_bytes(bytes(out))
    return path


# ---- extraction -----------------------------------------------------------------

def test_extract_pptx_docx_pdf_txt(tmp_path):
    pptx = extract_text(make_pptx(tmp_path / "Lecture 3.pptx"))
    assert "--- Slide 1 ---\nHash Tables" in pptx and "(Speaker notes: Mention load factor)" in pptx
    assert "--- Slide 2 ---" in pptx
    docx = extract_text(make_docx(tmp_path / "ch3.docx"))
    assert docx.startswith("# Chapter 3: Hashing") and "maps keys to indexes" in docx
    pdf = extract_text(make_pdf(tmp_path / "notes.pdf"))
    assert "--- Page 1 ---" in pdf and "Load factor equals n over m" in pdf
    (tmp_path / "a.md").write_text("# hi\nthere", encoding="utf-8")
    assert extract_text(tmp_path / "a.md") == "# hi\nthere"


def test_extract_errors(tmp_path):
    (tmp_path / "pic.png").write_bytes(b"\x89PNG")
    with pytest.raises(MaterialError, match="can't read .png"):
        extract_text(tmp_path / "pic.png")
    (tmp_path / "empty.txt").write_text("   ", encoding="utf-8")
    with pytest.raises(MaterialError, match="no readable text"):
        extract_text(tmp_path / "empty.txt")
    (tmp_path / "bad.pptx").write_bytes(b"not a zip")
    with pytest.raises(MaterialError, match="couldn't read it"):
        extract_text(tmp_path / "bad.pptx")


def test_parse_paths_handles_drag_and_drop(tmp_path):
    a = tmp_path / "Lecture 3.pptx"
    b = tmp_path / "ch3.docx"
    a.write_text("x")
    b.write_text("x")
    assert parse_paths(f'"{a}"') == [a]  # Windows Terminal quotes dragged paths with spaces
    assert parse_paths(f"{a}; {b}") == [a, b]
    assert parse_paths(f'"{a}" "{b}"') == [a, b]  # two files dragged at once
    assert parse_paths(f"{a}\n{a}") == [a]  # duplicates dropped
    assert parse_paths("") == []


# ---- learn + materials ------------------------------------------------------------

def fake_ask(reply, calls):
    def ask(prompt, *, stdin, system_prompt, model="sonnet", json_schema=None, timeout=0):
        calls.append({"prompt": prompt, "stdin": stdin, "system": system_prompt})
        return ClaudeResult(reply)
    return ask


def test_make_path_with_files_and_rebuild(tmp_path):
    slides = make_pptx(tmp_path / "Lecture 3.pptx")
    calls = []
    topic = learn.make_path(tmp_path / "vault", "Hashing", "knows a little", "", "", "haiku",
                            ask=fake_ask(PATH_MD, calls), files=[slides])
    assert [f.name for f in learn.list_materials(topic)] == ["Lecture 3.pptx"]
    assert slides.exists()  # copied, not moved
    assert "===== Lecture 3.pptx =====" in calls[0]["stdin"] and "Keys map to buckets" in calls[0]["stdin"]
    assert "student's own materials" in calls[0]["system"]  # the prompt tells Claude how to use them

    learn.add_material(topic, make_docx(tmp_path / "ch3.docx"))
    assert len(learn.list_materials(topic)) == 2
    learn.add_material(topic, slides)  # same name again: kept as a copy
    assert "Lecture 3 (2).pptx" in [f.name for f in learn.list_materials(topic)]

    learn.rebuild_path(topic, "haiku", ask=fake_ask("# Learn Hashing (rebuilt)\n- [x] Learn: slides 1-2\n", calls))
    assert "Current path:" in calls[-1]["stdin"] and "- [x] Learn: slides 1-2" in calls[-1]["stdin"]
    assert topic.path_file.read_text(encoding="utf-8").startswith("# Learn Hashing (rebuilt)")
    assert (topic.folder / "path (before rebuild).md").read_text(encoding="utf-8") == PATH_MD

    learn.ask_tutor(topic, "quiz me", "haiku", ask=fake_ask("What is chaining?", calls))
    assert "Chapter 3: Hashing" in calls[-1]["system"]  # the tutor sees your files too


def test_rebuild_needs_files_and_budget_trims(tmp_path):
    topic = learn.make_path(tmp_path, "X", "total beginner", "", "", "haiku", ask=fake_ask(PATH_MD, []))
    with pytest.raises(learn.LearnError, match="Add some files"):
        learn.rebuild_path(topic, "haiku", ask=fake_ask(PATH_MD, []))
    big = tmp_path / "big.txt"
    big.write_text("word " * 50_000, encoding="utf-8")
    learn.add_material(topic, big)
    text, truncated = learn.materials_text(topic, budget=10_000)
    assert truncated and len(text) < 11_000 and "trimmed to fit" in text


def test_learn_files_ui(tmp_path, monkeypatch):
    import tests.test_ui as ui
    from selforg.app import SelfOrgApp
    from selforg.config import Config
    from selforg.core import claude, radar, state, stocks, weather
    from selforg.screens.learn import FilePickerDialog, LearnView, MaterialItem, NewTopicDialog

    monkeypatch.setattr(stocks, "fetch_quote", ui.fake_quote)
    monkeypatch.setattr(radar, "fetch_radar", ui.fake_radar)
    monkeypatch.setattr(weather, "get_weather", lambda loc, unit: weather.Weather(error="offline"))
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
    calls = []
    monkeypatch.setattr(claude, "ask", fake_ask(PATH_MD, calls))
    slides = make_pptx(tmp_path / "Lecture 3.pptx")
    doc = make_docx(tmp_path / "ch3.docx")

    async def wait_for(pilot, cond):
        for _ in range(40):
            await pilot.pause(0.1)
            if cond():
                return True
        return False

    async def run():
        app = SelfOrgApp(Config(vault=tmp_path / "vault"))
        async with app.run_test(size=(160, 46)) as pilot:
            await pilot.press("4"); await pilot.pause()
            view = app.query_one(LearnView)
            await pilot.click(ui.btn(app, "new")); await pilot.pause()
            dialog = app.screen
            assert isinstance(dialog, NewTopicDialog)
            dialog.query_one("#topic").value = "Hashing"
            dialog.query_one("#files").value = "C:/definitely/missing.pptx"
            await pilot.click("#go"); await pilot.pause()
            assert "Can't find" in str(dialog.query_one("#error").render())  # bad path caught up front
            dialog.query_one("#files").value = f'"{slides}"'
            await pilot.pause(0.6)
            await pilot.click("#go")
            assert await wait_for(pilot, lambda: view.topic is not None and view.query(MaterialItem))
            assert "Keys map to buckets" in calls[0]["stdin"]
            assert [i.path.name for i in view.query(MaterialItem)] == ["Lecture 3.pptx"]

            await pilot.click(next(b for b in view.query("Button") if b.name == "add_files")); await pilot.pause()
            picker = app.screen
            assert isinstance(picker, FilePickerDialog)
            picker.query_one("#paths").value = str(doc)
            await pilot.click("#add")
            assert await wait_for(pilot, lambda: len(view.query(MaterialItem)) == 2)

            await pilot.click(next(b for b in view.query("Button") if b.name == "rebuild_path"))
            assert await wait_for(pilot, lambda: (view.topic.folder / "path (before rebuild).md").exists())

            view.query_one("#materials").index = 0
            await pilot.click(next(b for b in view.query("Button") if b.name == "remove_file")); await pilot.pause()
            await pilot.click("#yes")
            assert await wait_for(pilot, lambda: len(view.query(MaterialItem)) == 1)
            assert any(".trash" in str(p) for p in (tmp_path / "vault").rglob("*ch3*.docx")) or \
                any("Lecture 3" in p.name for p in (tmp_path / "vault" / ".trash").iterdir())

    asyncio.run(run())
