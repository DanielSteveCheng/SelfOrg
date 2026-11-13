"""Export a Markdown note to Word (.docx), PDF, or a web page (.html).

- HTML: markdown-it (comes with Textual) plus a clean, print-friendly stylesheet.
- PDF: that HTML printed by Edge / Chrome running headless (no extra installs).
- Word: python-docx, built from the Markdown structure (headings, lists, bold/italic,
  code, tables, quotes, checkboxes) so it's editable, not a picture of the note.
"""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from markdown_it import MarkdownIt

FORMATS = {"docx": "Word document (.docx)", "pdf": "PDF", "html": "Web page (.html)"}
_WIKI_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]")
_BOX_RE = re.compile(r"^(\s*[-*+]\s+)\[( |x|X)\]\s+", re.M)


class ExportError(RuntimeError):
    pass


def _prepare(text: str) -> str:
    """[[links]] -> their text, task checkboxes -> ☐ / ☑ (Markdown renderers drop them)."""
    text = _WIKI_RE.sub(lambda m: (m.group(2) or m.group(1)).strip(), text)
    return _BOX_RE.sub(lambda m: m.group(1) + ("☑ " if m.group(2) in "xX" else "☐ "), text)


def _md() -> MarkdownIt:
    return MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])


CSS = """
body { font: 11pt/1.5 "Segoe UI", system-ui, -apple-system, Roboto, Arial, sans-serif; color: #1d2330;
       max-width: 780px; margin: 40px auto; padding: 0 24px; }
h1 { font-size: 1.9em; text-align: center; margin: .2em 0 .8em; }
h2 { font-size: 1.4em; border-bottom: 1px solid #d9dde6; padding-bottom: .2em; margin-top: 1.4em; }
h3 { font-size: 1.15em; margin-top: 1.2em; }
code { font-family: Consolas, "SF Mono", monospace; background: #f1f3f7; padding: .1em .3em; border-radius: 4px; }
pre { background: #f1f3f7; padding: 12px 14px; border-radius: 6px; overflow-x: auto; }
pre code { background: none; padding: 0; }
blockquote { border-left: 4px solid #c8cfdb; margin: 1em 0; padding: .2em 1em; color: #4b5363; }
table { border-collapse: collapse; margin: 1em 0; }
th, td { border: 1px solid #c8cfdb; padding: .35em .7em; text-align: left; vertical-align: top; }
th { background: #eef1f6; }
hr { border: 0; border-top: 1px solid #d9dde6; margin: 1.6em 0; }
li { margin: .15em 0; }
@media print { body { margin: 0 auto; } }
"""


def to_html(text: str, title: str) -> str:
    body = _md().render(_prepare(text))
    return (f"<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<title>{html.escape(title)}</title><style>{CSS}</style></head>\n<body>\n{body}</body></html>\n")


# ---- PDF ---------------------------------------------------------------------------

def find_browser() -> str | None:
    """Edge or Chrome, used headless to print the HTML to PDF."""
    candidates = []
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
            if base:
                candidates += [Path(base) / "Microsoft/Edge/Application/msedge.exe",
                               Path(base) / "Google/Chrome/Application/chrome.exe"]
    else:
        candidates += [Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                       Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
        for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
            if found := shutil.which(name):
                candidates.append(Path(found))
    return next((str(p) for p in candidates if p.is_file()), None)


def to_pdf(text: str, title: str, dest: Path) -> Path:
    browser = find_browser()
    if browser is None:
        raise ExportError("PDF export needs Microsoft Edge or Google Chrome installed. "
                          "Export as a web page and print it to PDF instead.")
    with tempfile.TemporaryDirectory(prefix="selforg-export-") as tmp:
        page = Path(tmp) / "note.html"
        page.write_text(to_html(text, title), encoding="utf-8")
        for _ in range(2):  # headless browsers occasionally fail on a cold start
            subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-first-run",
                            f"--user-data-dir={Path(tmp) / 'profile'}", "--no-pdf-header-footer",
                            f"--print-to-pdf={dest}", page.as_uri()],
                           capture_output=True, timeout=120,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if dest.exists() and dest.stat().st_size > 0:
                return dest
    raise ExportError("The browser couldn't make the PDF. Try exporting as a web page and printing it.")


# ---- Word --------------------------------------------------------------------------

def to_docx(text: str, title: str, dest: Path) -> Path:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.core_properties.title = title
    tokens = _md().parse(_prepare(text))
    lists: list[str] = []  # stack of "bullet" / "ordered"
    para_style: str | None = None
    quote = 0
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        t = tok.type
        if t in ("bullet_list_open", "ordered_list_open"):
            lists.append("bullet" if t.startswith("bullet") else "ordered")
        elif t in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
        elif t == "blockquote_open":
            quote += 1
        elif t == "blockquote_close":
            quote -= 1
        elif t == "heading_open":
            level = int(tok.tag[1])
            inline = tokens[i + 1]
            _runs(doc.add_heading(level=min(level, 4)), inline)
            i += 3
            continue
        elif t == "paragraph_open":
            inline = tokens[i + 1]
            if lists:
                base = "List Bullet" if lists[-1] == "bullet" else "List Number"
                style = base if len(lists) == 1 else f"{base} {min(len(lists), 3)}"
            else:
                style = "Quote" if quote else None
            p = doc.add_paragraph(style=style)
            _runs(p, inline)
            i += 3
            continue
        elif t in ("fence", "code_block"):
            p = doc.add_paragraph()
            run = p.add_run(tok.content.rstrip("\n"))
            run.font.name = "Consolas"
            run.font.size = Pt(9.5)
        elif t == "hr":
            doc.add_paragraph("─" * 40)
        elif t == "table_open":
            i = _table(doc, tokens, i)
            continue
        i += 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(dest))
    return dest


def _runs(paragraph, inline) -> None:
    """Add an inline token's children to a python-docx paragraph as formatted runs."""
    from docx.shared import Pt

    bold = italic = strike = False
    for child in inline.children or []:
        c = child.type
        if c == "strong_open":
            bold = True
        elif c == "strong_close":
            bold = False
        elif c == "em_open":
            italic = True
        elif c == "em_close":
            italic = False
        elif c == "s_open":
            strike = True
        elif c == "s_close":
            strike = False
        elif c in ("text", "code_inline"):
            run = paragraph.add_run(child.content)
            run.bold, run.italic, run.font.strike = bold or None, italic or None, strike or None
            if c == "code_inline":
                run.font.name = "Consolas"
                run.font.size = Pt(9.5)
        elif c in ("softbreak", "hardbreak"):
            paragraph.add_run().add_break() if c == "hardbreak" else paragraph.add_run(" ")


def _table(doc, tokens, i: int) -> int:
    """Read table tokens starting at tokens[i] (table_open); return the index after table_close."""
    rows: list[list] = []
    while tokens[i].type != "table_close":
        tok = tokens[i]
        if tok.type == "tr_open":
            rows.append([])
        elif tok.type == "inline" and rows:
            rows[-1].append(tok)
        i += 1
    if rows:
        ncol = max(len(r) for r in rows)
        table = doc.add_table(rows=len(rows), cols=ncol)
        table.style = "Table Grid"
        for r, row in enumerate(rows):
            for c, inline in enumerate(row):
                cell = table.cell(r, c)
                _runs(cell.paragraphs[0], inline)
                if r == 0:
                    for run in cell.paragraphs[0].runs:
                        run.bold = True
    return i + 1


# ---- one entry point ---------------------------------------------------------------

def export_note(note: Path, fmt: str, folder: Path | None = None) -> Path:
    """Export `note` to `folder` (default: Downloads). Never overwrites: adds (2), (3)…"""
    if fmt not in FORMATS:
        raise ExportError(f"Unknown format {fmt}")
    folder = folder or default_folder()
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{note.stem}.{fmt}"
    n = 2
    while dest.exists():
        dest = folder / f"{note.stem} ({n}).{fmt}"
        n += 1
    text = note.read_text(encoding="utf-8", errors="replace")
    if fmt == "html":
        dest.write_text(to_html(text, note.stem), encoding="utf-8")
        return dest
    if fmt == "pdf":
        return to_pdf(text, note.stem, dest)
    return to_docx(text, note.stem, dest)


def default_folder() -> Path:
    downloads = Path.home() / "Downloads"
    return downloads if downloads.is_dir() else Path.home()
