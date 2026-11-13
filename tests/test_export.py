import asyncio
from pathlib import Path

import pytest

from selforg.core import export

NOTE = """# Pricing

## Strategies
- **Skimming** – high price, *high profit*
  - nested with `code`
1. Hash the key

| | Existing | New |
|---|---|---|
| **Mkt** | Penetration | Diversification |

> quote here

- [ ] todo item
- [x] done item

See [[ch10|branding notes]]
"""


def test_html_export(tmp_path):
    page = export.to_html(NOTE, "Pricing")
    assert "<h1>Pricing</h1>" in page and "<table>" in page and "<strong>Skimming</strong>" in page
    assert "☐ todo item" in page and "☑ done item" in page and "branding notes" in page and "[[" not in page


def test_docx_export_structure(tmp_path):
    from docx import Document
    out = export.to_docx(NOTE, "Pricing", tmp_path / "p.docx")
    doc = Document(str(out))
    styles = [(p.style.name, p.text) for p in doc.paragraphs]
    assert ("Heading 1", "Pricing") in styles and ("Heading 2", "Strategies") in styles
    assert ("List Bullet 2", "nested with code") in styles and ("List Number", "Hash the key") in styles
    assert ("Quote", "quote here") in styles
    bold = [r.text for p in doc.paragraphs for r in p.runs if r.bold]
    assert "Skimming" in bold
    assert len(doc.tables) == 1 and doc.tables[0].cell(1, 2).text == "Diversification"


def test_export_note_never_overwrites(tmp_path):
    note = tmp_path / "n.md"
    note.write_text(NOTE, encoding="utf-8")
    a = export.export_note(note, "html", tmp_path / "out")
    b = export.export_note(note, "html", tmp_path / "out")
    assert a.name == "n.html" and b.name == "n (2).html"
    with pytest.raises(export.ExportError):
        export.export_note(note, "rtf", tmp_path / "out")


@pytest.mark.skipif(export.find_browser() is None, reason="needs Edge or Chrome")
def test_pdf_export(tmp_path):
    from pypdf import PdfReader
    out = export.to_pdf(NOTE, "Pricing", tmp_path / "p.pdf")
    assert "Skimming" in PdfReader(str(out)).pages[0].extract_text()


def test_export_ui(tmp_path, monkeypatch):
    import tests.test_ui as ui
    from selforg.app import SelfOrgApp
    from selforg.config import Config
    from selforg.core import radar, state, stocks, weather
    from selforg.screens.export_dialog import ExportDialog
    from selforg.screens.notes import NotesView

    monkeypatch.setattr(stocks, "fetch_quote", ui.fake_quote)
    monkeypatch.setattr(radar, "fetch_radar", ui.fake_radar)
    monkeypatch.setattr(weather, "get_weather", lambda loc, unit: weather.Weather(error="offline"))
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
    opened = []
    vault = tmp_path / "vault"
    vault.mkdir()
    note = vault / "pricing.md"
    note.write_text(NOTE, encoding="utf-8")

    async def run():
        app = SelfOrgApp(Config(vault=vault))
        monkeypatch.setattr(app, "open_url", lambda url, **kw: opened.append(url))
        async with app.run_test(size=(160, 44)) as pilot:
            await pilot.press("2"); await pilot.pause()
            await app.query_one(NotesView).open_note(note); await pilot.pause()
            await pilot.click(ui.btn(app, "export")); await pilot.pause()
            assert isinstance(app.screen, ExportDialog)
            app.screen.query_one("#format").value = "docx"
            app.screen.query_one("#folder").value = str(tmp_path / "exports")
            await pilot.click("#go")
            for _ in range(40):
                await pilot.pause(0.1)
                if opened:
                    break
            assert (tmp_path / "exports" / "pricing.docx").exists() and opened[0].endswith("pricing.docx")

    asyncio.run(run())
