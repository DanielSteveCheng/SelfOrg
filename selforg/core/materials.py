"""Text extraction from files you add (slides, PDFs, Word docs, text).

Used by the Learn tab so learning paths and the tutor can build on material you
already have. Slide and page numbers are kept ("--- Slide 4 ---") so Claude can
point you at them.
"""

from __future__ import annotations

import re
from pathlib import Path

SUPPORTED = {".pdf", ".pptx", ".docx", ".txt", ".md", ".markdown", ".csv"}
MAX_FILE_BYTES = 50 * 1024 * 1024


class MaterialError(ValueError):
    pass


def extract_text(path: Path) -> str:
    """Plain text of a supported file. Raises MaterialError with a readable message."""
    ext = path.suffix.lower()
    if ext not in SUPPORTED:
        raise MaterialError(f"{path.name}: can't read {ext or 'this'} files. "
                            f"Supported: {', '.join(sorted(SUPPORTED))}")
    if not path.is_file():
        raise MaterialError(f"{path} isn't a file")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise MaterialError(f"{path.name} is over {MAX_FILE_BYTES // (1024 * 1024)} MB")
    try:
        if ext == ".pdf":
            text = _pdf(path)
        elif ext == ".pptx":
            text = _pptx(path)
        elif ext == ".docx":
            text = _docx(path)
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
    except MaterialError:
        raise
    except Exception as err:  # corrupt / password-protected files etc.
        raise MaterialError(f"{path.name}: couldn't read it ({err.__class__.__name__}: {err})") from err
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise MaterialError(f"{path.name} has no readable text (scanned slides or images can't be read yet)")
    return text


def _pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            raise MaterialError(f"{path.name} is password-protected") from None
    pages = []
    for i, page in enumerate(reader.pages, 1):
        body = (page.extract_text() or "").strip()
        if body:
            pages.append(f"--- Page {i} ---\n{body}")
    return "\n\n".join(pages)


def _pptx(path: Path) -> str:
    from pptx import Presentation

    slides = []
    for i, slide in enumerate(Presentation(str(path)).slides, 1):
        parts = []
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                parts.append(shape.text_frame.text.strip())
            elif getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    parts.append(" | ".join(cell.text.strip() for cell in row.cells))
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                parts.append(f"(Speaker notes: {notes})")
        if parts:
            slides.append(f"--- Slide {i} ---\n" + "\n".join(parts))
    return "\n\n".join(slides)


def _docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    parts = []
    for para in doc.paragraphs:
        t = para.text.strip()
        if not t:
            continue
        style = (para.style.name or "").lower() if para.style is not None else ""
        if style.startswith("heading"):
            level = "".join(ch for ch in style if ch.isdigit()) or "1"
            t = "#" * min(int(level), 6) + " " + t
        parts.append(t)
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(parts)


def parse_paths(text: str) -> list[Path]:
    """Paths typed, pasted or dragged into a box. Handles quotes (Windows Terminal quotes
    dragged paths that contain spaces) and several paths separated by ; or new lines."""
    paths: list[Path] = []
    for chunk in re.split(r"[;\n]", text):
        chunk = chunk.strip()
        if not chunk:
            continue
        plain = Path(chunk.strip("\"'")).expanduser()
        if plain.exists():
            paths.append(plain)
            continue
        # several dragged paths on one line: "C:\a b.pdf" "C:\c.pptx" or C:\x.pdf C:\y.pdf
        for double, single, bare in re.findall(r"\"([^\"]+)\"|'([^']+)'|(\S+)", chunk):
            paths.append(Path(double or single or bare).expanduser())
    seen, out = set(), []
    for p in paths:
        key = str(p).lower()
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out
