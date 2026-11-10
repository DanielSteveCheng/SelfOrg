"""Build a printable cheat sheet (HTML) from cheat-sheet markup, using the fixed template.

    python build_cheatsheet.py sheet.md [sheet.html]

Standalone (Python standard library only) so the Claude Code skill can run it from
anywhere; SelfOrg imports build_html() from this same file. The page auto-fits the
font size in the browser. See writing-rules.md for the markup and formats.md for sizes.
"""

from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "template.html"
FORMATS = {  # name -> default columns (sizes live in template.html)
    "letter": 3, "legal": 3, "a4": 3, "half-letter": 2, "index-3x5": 4, "index-4x6": 4,
}
FONTS = ("condensed", "sans", "serif")
_CONTENT_RE = re.compile(r"<!--SHEET_CONTENT-->.*?<!--END_SHEET_CONTENT-->", re.S)
_CONFIG_RE = re.compile(r"/\*SHEET_CONFIG\*/.*?/\*END_SHEET_CONFIG\*/", re.S)


class SheetError(ValueError):
    pass


# ---- parsing ------------------------------------------------------------------

def split_front_matter(text: str) -> tuple[dict, str]:
    text = text.lstrip("﻿")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    meta: dict[str, str] = {}
    for i, line in enumerate(lines[1:], 1):
        if line.strip() == "---":
            return meta, "\n".join(lines[i + 1:])
        key, sep, value = line.partition(":")
        if sep:
            meta[key.strip().lower()] = value.strip().strip('"').strip("'")
    raise SheetError("Front matter starts with --- but never closes with ---")


def config_from(meta: dict) -> dict:
    fmt = meta.get("format", "letter").lower()
    if fmt not in FORMATS:
        raise SheetError(f"Unknown format '{fmt}'. Use one of: {', '.join(FORMATS)}")

    def num(key, default, lo, hi, cast=float):
        try:
            return max(lo, min(hi, cast(meta.get(key, default))))
        except (TypeError, ValueError):
            raise SheetError(f"'{key}' must be a number") from None

    font = meta.get("font", "condensed").lower()
    if font not in FONTS:
        raise SheetError(f"Unknown font '{font}'. Use one of: {', '.join(FONTS)}")
    return {
        "title": meta.get("title", "Cheat sheet"),
        "format": fmt,
        "sides": num("sides", 2, 1, 4, int),
        "columns": num("columns", FORMATS[fmt], 1, 8, int),
        "font": font,
        "max_font": num("max_font", 10, 4, 16),
        "min_font": num("min_font", 4.5, 3, 12),
        "print_on": meta.get("print_on", "letter").lower(),
    }


_MATH_RE = re.compile(r"(\$\$.+?\$\$|\$[^$\n]+?\$)")


def inline(text: str) -> str:
    """Escape HTML and apply **bold**, *italic*, `code`; leave $math$ for KaTeX."""
    out = []
    for i, part in enumerate(_MATH_RE.split(text)):
        if i % 2:  # math: keep as-is (escaped) for the in-browser renderer
            out.append(html.escape(part, quote=False))
            continue
        s = html.escape(part, quote=False)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", s)
        s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
        out.append(s)
    return "".join(out)


def _table(rows: list[str]) -> str:
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    cells = [r for r in cells if not all(re.fullmatch(r":?-{2,}:?", c) for c in r if c)]  # drop |---| rows
    if not cells:
        return ""
    head, body = cells[0], cells[1:]
    h = "".join(f"<th>{inline(c)}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body)
    return f'<table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>'


def to_html(body: str) -> str:
    """Convert cheat-sheet markup to HTML blocks."""
    out: list[str] = []
    lines = body.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i].rstrip()
        stripped = raw.strip()
        if not stripped:
            pass  # blank lines are ignored: density comes first on a cheat sheet
        elif stripped.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i])
                i += 1
            out.append(_table(rows))
            continue
        elif stripped.startswith("$$") and stripped.endswith("$$") and len(stripped) > 4:
            out.append(f'<div class="math-block">{html.escape(stripped, quote=False)}</div>')
        elif m := re.match(r"^(#{1,3})\s+(.*)$", stripped):
            tag = {1: "h1", 2: "h2", 3: "h3"}[len(m.group(1))]
            out.append(f"<{tag}>{inline(m.group(2))}</{tag}>")
        elif m := re.match(r"^( *)[-*•]\s+(.*)$", raw):
            level = min(4, len(m.group(1)) // 2 + 1)
            out.append(f'<p class="li l{level}">{inline(m.group(2))}</p>')
        else:
            indent = min(3, (len(raw) - len(raw.lstrip(" "))) // 2)
            cls = f' class="ind{indent}"' if indent else ""
            out.append(f"<p{cls}>{inline(stripped)}</p>")
        i += 1
    return "\n".join(out)


# ---- building -----------------------------------------------------------------

def build_html(markup: str, template: str | None = None) -> str:
    template = template if template is not None else TEMPLATE.read_text(encoding="utf-8")
    meta, body = split_front_matter(markup)
    config = config_from(meta)
    if not body.strip():
        raise SheetError("The cheat sheet has no content")
    if not (_CONTENT_RE.search(template) and _CONFIG_RE.search(template)):
        raise SheetError("Template is missing its SHEET_CONTENT / SHEET_CONFIG markers")
    config_js = json.dumps(config, ensure_ascii=False).replace("</", "<\\/")
    page = _CONFIG_RE.sub(lambda _: f"/*SHEET_CONFIG*/{config_js}/*END_SHEET_CONFIG*/", template, count=1)
    page = _CONTENT_RE.sub(lambda _: f"<!--SHEET_CONTENT-->\n{to_html(body)}\n<!--END_SHEET_CONTENT-->", page, count=1)
    return page.replace("<title>Cheat sheet</title>", f"<title>{html.escape(config['title'])}</title>", 1)


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    src = Path(argv[0])
    dest = Path(argv[1]) if len(argv) > 1 else src.with_suffix(".html")
    try:
        dest.write_text(build_html(src.read_text(encoding="utf-8")), encoding="utf-8")
    except (OSError, SheetError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(f"wrote {dest}  (open it in a browser; it auto-fits, then print with margins: None)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
