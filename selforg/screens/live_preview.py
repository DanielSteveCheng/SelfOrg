"""Obsidian-style "live preview" for one Markdown line.

`conceal(raw)` turns a raw line into what it should *look* like when you're not
editing it — `**bold**` shows as bold without the asterisks, `- ` becomes `•`,
`- [ ]` becomes ☐, `## Title` becomes a colored heading, and so on.

The result is always exactly as long as the raw line (padded with spaces), so the
editor's cursor, wrapping and selection maths keep working. `mapping[i]` is the raw
column that visual column i came from, used to put the cursor where you clicked.
"""

from __future__ import annotations

import re

from rich.style import Style
from rich.text import Text

HEADING = {
    1: Style(color="#7aa2f7", bold=True, underline=True),
    2: Style(color="#7dcfff", bold=True),
    3: Style(color="#bb9af7", bold=True),
    4: Style(color="#9ece6a", bold=True),
    5: Style(color="#9ece6a"),
    6: Style(color="#9ece6a", dim=True),
}
BOLD = Style(bold=True, color="#ffffff")
ITALIC = Style(italic=True)
STRIKE = Style(strike=True, dim=True)
CODE = Style(color="#e5c07b", bgcolor="#2d333b")
LINK = Style(color="#7aa2f7", underline=True)
WIKILINK = Style(color="#73daca", underline=True)
TAG = Style(color="#0b0e14", bgcolor="#73daca")
BULLET = Style(color="#e0af68", bold=True)
QUOTE = Style(color="#8b93a3", italic=True)
RULE = Style(color="#3b4048")
DONE = Style(strike=True, color="#6b7280")
BOX_OPEN = Style(color="#e0af68", bold=True)
BOX_DONE = Style(color="#9ece6a", bold=True)

_HEADING_RE = re.compile(r"^(#{1,6})\s+")
_QUOTE_RE = re.compile(r"^(\s*)>\s?")
_RULE_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_LIST_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])(\s+)(\[([ xX])\]\s+)?")
_INLINE_RE = re.compile(
    r"(?P<code>`[^`]+`)"
    r"|(?P<tag>(?<![\w#&/=])#[A-Za-z][\w/-]*)"
    r"|(?P<wiki>\[\[[^\]]+\]\])"
    r"|(?P<link>\[[^\]\n]+\]\([^)\s]+\))"
    r"|(?P<bold>\*\*(?=\S).+?(?<=\S)\*\*|__(?=\S).+?(?<=\S)__)"
    r"|(?P<strike>~~(?=\S).+?(?<=\S)~~)"
    r"|(?P<italic>(?<![*\w])\*(?=[^\s*]).+?(?<=[^\s*])\*(?![*\w])|(?<![_\w])_(?=[^\s_]).+?(?<=[^\s_])_(?![_\w]))"
)


class _Builder:
    def __init__(self) -> None:
        self.text = Text(end="", no_wrap=True)
        self.mapping: list[int] = []

    def add(self, s: str, style: Style | None, raw_start: int, one_to_one: bool = True) -> None:
        """Append visible text. one_to_one: char k came from raw_start + k; otherwise all
        chars point at raw_start (for replaced markers like '•')."""
        if not s:
            return
        self.text.append(s, style)
        self.mapping.extend(raw_start + k if one_to_one else raw_start for k in range(len(s)))


def _combine(base: Style | None, extra: Style) -> Style:
    return extra if base is None else base + extra


def _inline(b: _Builder, s: str, offset: int, base: Style | None) -> None:
    pos = 0
    for m in _INLINE_RE.finditer(s):
        b.add(s[pos:m.start()], base, offset + pos)
        kind, token, start = m.lastgroup, m.group(), offset + m.start()
        if kind == "code":
            b.add(token[1:-1], _combine(base, CODE), start + 1)
        elif kind == "tag":
            b.add(token, _combine(base, TAG), start)
        elif kind == "wiki":
            inner = token[2:-2]
            target, _, alias = inner.partition("|")
            shown, shown_at = (alias, 2 + len(target) + 1) if alias else (target.split("#")[0], 2)
            b.add(shown, _combine(base, WIKILINK), start + shown_at)
        elif kind == "link":
            label = token[1:token.index("]")]
            b.add(label, _combine(base, LINK), start + 1)
        elif kind == "bold":
            _inline(b, token[2:-2], start + 2, _combine(base, BOLD))
        elif kind == "strike":
            _inline(b, token[2:-2], start + 2, _combine(base, STRIKE))
        else:  # italic
            _inline(b, token[1:-1], start + 1, _combine(base, ITALIC))
        pos = m.end()
    b.add(s[pos:], base, offset + pos)


# ---- full-width lines (drawn after layout, so they may use the whole editor width) ----

_TABLE_RE = re.compile(r"^\s*\|.*\|\s*$")
_SEP_RE = re.compile(r"^\s*\|?(\s*:?-{2,}:?\s*\|)*\s*:?-{2,}:?\s*\|?\s*$")
BORDER = Style(color="#8b93a3")
TABLE_HEAD = Style(bold=True, color="#ffffff")


def is_table_line(raw: str) -> bool:
    return bool(_TABLE_RE.match(raw))


def table_blocks(lines: list[str]) -> list[list[int]]:
    """Runs of consecutive table lines (each run = one table), as row indexes."""
    blocks: list[list[int]] = []
    for i, line in enumerate(lines):
        if is_table_line(line):
            if blocks and blocks[-1][-1] == i - 1:
                blocks[-1].append(i)
            else:
                blocks.append([i])
    return blocks


def _cells(raw: str) -> list[tuple[str, int]]:
    """[(cell text, raw column where it starts)] for a | a | b | row."""
    s = raw.rstrip()
    start = len(s) - len(s.lstrip())
    inner = s[start + 1: len(s) - 1] if s.lstrip().startswith("|") and s.endswith("|") else s
    base = start + 1
    out, pos = [], 0
    for part in inner.split("|"):
        out.append((part.strip(), base + pos + (len(part) - len(part.lstrip()))))
        pos += len(part) + 1
    return out


def render_table(raws: list[str], width: int) -> list[tuple[Text, list[int]]] | None:
    """Box-drawn, column-aligned rendering of a Markdown table (one entry per line),
    or None if it won't fit in `width` columns."""
    seps = [bool(_SEP_RE.match(r)) and "-" in r for r in raws]
    rows = [_cells(r) for r in raws]
    data = [r for r, sep in zip(rows, seps) if not sep]
    if not data:
        return None
    ncol = max(len(r) for r in data)
    rendered: list[list[tuple[Text, list[int]]] | None] = []
    for cells, sep in zip(rows, seps):
        if sep:
            rendered.append(None)
            continue
        row = []
        for k in range(ncol):
            text, at = cells[k] if k < len(cells) else ("", len(raws[0]))
            b = _Builder()
            _inline(b, text, at, None)
            row.append((b.text, b.mapping))
        rendered.append(row)
    widths = [max(3, *(row[k][0].cell_len for row in rendered if row)) for k in range(ncol)]
    if sum(widths) + 3 * ncol + 1 > width:
        return None
    header = 0 if len(seps) > 1 and seps[1] else None
    out = []
    for i, (row, raw) in enumerate(zip(rendered, raws)):
        text, mapping = Text(end="", no_wrap=True), []
        if row is None:  # the |---| line becomes the rule under the header
            text.append("├" + "┼".join("─" * (w + 2) for w in widths) + "┤", BORDER)
            mapping = [0] * text.cell_len
        else:
            style = TABLE_HEAD if i == header else None
            for k, (cell, cmap) in enumerate(row):
                start = cmap[0] if cmap else _cells(raw)[min(k, len(_cells(raw)) - 1)][1]
                text.append("│ ", BORDER)
                mapping += [start, start]
                cell = cell.copy()
                if style:
                    cell.stylize(style)
                text.append_text(cell)
                mapping += cmap or []
                pad = widths[k] - cell.cell_len + 1
                text.append(" " * pad)
                mapping += [cmap[-1] + 1 if cmap else start] * pad
            text.append("│", BORDER)
            mapping.append(len(raw))
        out.append((text, mapping))
    return out


def rule_line(width: int) -> tuple[Text, list[int]]:
    return Text("─" * width, RULE, end="", no_wrap=True), [0] * width


def centered_heading(raw: str, width: int) -> tuple[Text, list[int]] | None:
    """A level-1 heading centered in the full width (like the rendered preview)."""
    m = _HEADING_RE.match(raw)
    if not m or len(m.group(1)) != 1:
        return None
    b = _Builder()
    _inline(b, raw[m.end():].rstrip(), m.end(), HEADING[1])
    if b.text.cell_len >= width:
        return None
    shift = (width - b.text.cell_len) // 2
    text = Text(" " * shift, end="", no_wrap=True)
    text.append_text(b.text)
    return text, [m.end()] * shift + b.mapping


def conceal(raw: str) -> tuple[Text, list[int]] | None:
    """The live-preview rendering of one line, or None to show it raw."""
    if not raw.strip() or "\t" in raw:
        return None
    b = _Builder()
    if m := _HEADING_RE.match(raw):
        _inline(b, raw[m.end():], m.end(), HEADING[len(m.group(1))])
    elif _RULE_RE.match(raw):
        b.add("─" * len(raw), RULE, 0, one_to_one=False)
    elif m := _QUOTE_RE.match(raw):
        b.add(m.group(1), None, 0)
        b.add("▌ ", Style(color="#5c6370"), len(m.group(1)), one_to_one=False)
        _inline(b, raw[m.end():], m.end(), QUOTE)
    elif m := _LIST_RE.match(raw):
        indent, marker, gap, box, mark = m.groups()
        b.add(indent, None, 0)
        at = len(indent)
        if box is not None:
            done = mark in "xX"
            b.add("☑ " if done else "☐ ", BOX_DONE if done else BOX_OPEN, at, one_to_one=False)
            _inline(b, raw[m.end():], m.end(), DONE if done else None)
        else:
            shown = marker if marker[0].isdigit() else "•"
            b.add(shown, BULLET, at, one_to_one=marker[0].isdigit())
            b.add(gap, None, at + len(marker))
            _inline(b, raw[m.end():], m.end(), None)
    else:
        _inline(b, raw, 0, None)

    if b.text.plain == raw and not b.text.spans:
        return None  # nothing to hide or style: render normally (keeps syntax highlighting)
    pad = len(raw) - len(b.text)
    if pad < 0:  # can't happen (we only ever remove characters), but stay safe
        return None
    b.text.append(" " * pad)
    b.mapping.extend([len(raw)] * pad)
    return b.text, b.mapping
