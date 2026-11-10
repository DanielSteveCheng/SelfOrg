"""A word-processor-feeling editor for notes.

Notes are still saved as Markdown (so they sync, open in Obsidian, and Claude can read
them), but editing works like a normal text editor:
  - Ctrl+B bold, Ctrl+T italic (Ctrl+I can't be used: terminals send it as Tab),
    Ctrl+L bullet list; the same actions are on the formatting toolbar
  - Word-style selection: Ctrl+A select all, Ctrl+Shift+←/→ by word, Ctrl+Shift+↑/↓ by
    line, Ctrl+Shift+Home/End to the start/end of the note
  - Tab / Shift+Tab indent and outdent (and nest bullets)
  - Enter continues a bullet / numbered / checkbox list; Enter on an empty item ends it
  - **bold** and *italic* text is shown bold / italic, with the ** and * markers dimmed
  - Live preview (like Obsidian): lines you're not editing hide the Markdown symbols
    (see live_preview.py); the line with the cursor shows the raw text
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace

from rich.style import Style
from rich.text import Text
from textual import events
from textual.binding import Binding
from textual.widgets import TextArea
from textual.widgets.text_area import Selection, TextAreaTheme

from selforg.core import state
from rich.segment import Segment
from textual.strip import Strip

from selforg.screens.live_preview import (
    _HEADING_RE as _H_RE, _RULE_RE, centered_heading, conceal, render_table, rule_line, table_blocks,
)

INDENT = "  "
_LIST_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?")
_HEADING_RE = re.compile(r"^(#{1,6})\s+")
_BOLD_RE = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_ITALIC_RE = re.compile(r"(?<![*\w])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![*\w])|(?<![_\w])_(?=[^\s_])(.+?)(?<=[^\s_])_(?![_\w])")
THEME_NAME = "selforg-notes"
_FENCE_RE = re.compile(r"^\s*(```|~~~)")


class _Highlights(defaultdict):
    """The TextArea's syntax highlights, except for a line we're drawing in live preview
    (that line brings its own styling, and the raw byte offsets wouldn't match)."""

    def __init__(self, owner: "NoteEditor"):
        super().__init__(list)
        self.owner = owner

    def __getitem__(self, key):
        if key == self.owner._suppress_row:
            return []
        return super().__getitem__(key)


def _byte(line: str, index: int) -> int:
    """TextArea highlights use UTF-8 byte offsets."""
    return len(line[:index].encode("utf-8"))


class NoteEditor(TextArea):
    BINDINGS = [
        Binding("ctrl+b", "fmt('bold')", "Bold", show=False),
        Binding("ctrl+t", "fmt('italic')", "Italic", show=False),
        Binding("ctrl+l", "fmt('bullets')", "Bullets", show=False),
        # Word-style selection (Ctrl+Shift+←/→ for words is built into TextArea)
        Binding("ctrl+a", "select_all", "Select all", show=False),
        # Ctrl(+Shift)+↑/↓ go line by line, same as ↑/↓ (and Shift+↑/↓ to select)
        Binding("ctrl+up", "cursor_up", "Line up", show=False),
        Binding("ctrl+down", "cursor_down", "Line down", show=False),
        Binding("ctrl+shift+up", "cursor_up(True)", "Select line up", show=False),
        Binding("ctrl+shift+down", "cursor_down(True)", "Select line down", show=False),
        Binding("ctrl+home", "doc_edge(-1, False)", "Start of note", show=False),
        Binding("ctrl+end", "doc_edge(1, False)", "End of note", show=False),
        Binding("ctrl+shift+home", "doc_edge(-1, True)", "Select to start", show=False),
        Binding("ctrl+shift+end", "doc_edge(1, True)", "Select to end", show=False),
    ]

    def __init__(self, **kwargs):
        kwargs.setdefault("language", "markdown")
        kwargs.setdefault("soft_wrap", True)
        super().__init__(tab_behavior="indent", **kwargs)
        self.live_preview = bool(state.load_state().get("live_preview", True))
        self._suppress_row: int | None = None
        self._conceal_maps: dict[int, list[int]] = {}
        self._fence_rows: set[int] = set()
        self._table_of: dict[int, list[int]] = {}  # row -> rows of the table it belongs to
        self._wide_cache: dict[tuple[int, int], tuple[Text, list[int]] | None] = {}
        self._wide_maps: dict[int, list[int]] = {}  # rows drawn full-width -> visual col to raw col
        self._highlights = _Highlights(self)

    def on_mount(self) -> None:
        base = TextAreaTheme.get_builtin_theme("vscode_dark")
        styles = dict(base.syntax_styles)
        styles.update({
            "md.bold": Style(bold=True, color="#ffffff"),
            "md.italic": Style(italic=True),
            "md.marker": Style(color="#5c6370", bold=False, italic=False),
            "heading": Style(color="#7aa2f7", bold=True),
            "heading.marker": Style(color="#5c6370"),
            "list.marker": Style(color="#e0af68", bold=True),
        })
        self.register_theme(replace(base, name=THEME_NAME, syntax_styles=styles))
        self.theme = THEME_NAME

    # ---- bold / italic display ----------------------------------------------------

    def _build_highlight_map(self) -> None:
        self._suppress_row = None
        super()._build_highlight_map()
        # Code blocks always show raw (their contents aren't Markdown).
        self._fence_rows, inside = set(), False
        for row, line in enumerate(self.document.lines):
            fence = bool(_FENCE_RE.match(line))
            if inside or fence:
                self._fence_rows.add(row)
            if fence:
                inside = not inside
        self._table_of = {}
        for block in table_blocks(self.document.lines):
            for row in block:
                if row not in self._fence_rows:
                    self._table_of[row] = block
        self._wide_cache = {}  # (also runs during TextArea.__init__, before our attributes exist)
        highlights = self._highlights
        for row, line in enumerate(self.document.lines):
            for m in _BOLD_RE.finditer(line):
                s, e, w = m.start(), m.end(), len(m.group(1))
                highlights[row].append((_byte(line, s), _byte(line, e), "md.bold"))
                highlights[row].append((_byte(line, s), _byte(line, s + w), "md.marker"))
                highlights[row].append((_byte(line, e - w), _byte(line, e), "md.marker"))
            for m in _ITALIC_RE.finditer(line):
                s, e = m.start(), m.end()
                highlights[row].append((_byte(line, s), _byte(line, e), "md.italic"))
                highlights[row].append((_byte(line, s), _byte(line, s + 1), "md.marker"))
                highlights[row].append((_byte(line, e - 1), _byte(line, e), "md.marker"))

    # ---- live preview -------------------------------------------------------------

    def _raw_rows(self) -> set[int]:
        """Lines shown as raw Markdown: the one being edited (and any selection)."""
        if not self.has_focus:
            return set()  # not editing: preview everything
        (r1, _), (r2, _) = sorted(self.selection)
        return set(range(r1, r2 + 1))

    def get_line(self, line_index: int) -> Text:
        raw = self.document.get_line(line_index)
        self._suppress_row = None
        if self.live_preview and line_index not in self._fence_rows and line_index not in self._raw_rows():
            result = conceal(raw)
            if result is not None:
                text, mapping = result
                self._conceal_maps[line_index] = mapping
                self._suppress_row = line_index
                return text
        self._conceal_maps.pop(line_index, None)
        return Text(raw, end="", no_wrap=True)

    def get_target_document_location(self, event) -> tuple[int, int]:
        """Clicking a previewed line: put the cursor on the character you clicked,
        not the raw column under the mouse."""
        row, col = super().get_target_document_location(event)
        if row in self._raw_rows():
            return row, col
        wide = self._wide_maps.get(row)
        if wide:  # full-width line (centered title, table, rule): map the real mouse column
            x = event.x - self.gutter_width + self.scroll_offset.x - self.gutter.left
            return row, wide[max(0, min(x, len(wide) - 1))]
        mapping = self._conceal_maps.get(row)
        if mapping:
            col = mapping[min(col, len(mapping) - 1)]
        return row, col

    # ---- full-width lines -------------------------------------------------------
    # Most previewed lines must stay as wide as their raw text (so wrapping and the
    # cursor maths hold). A few kinds look much better using the whole width, so
    # we redraw those rows here, after the TextArea has laid them out.

    def _wide_line(self, row: int, width: int) -> tuple[Text, list[int]] | None:
        key = (row, width)
        if key in self._wide_cache:
            return self._wide_cache[key]
        raw = self.document.get_line(row)
        result = None
        if row in self._table_of:
            block = self._table_of[row]
            rendered = render_table([self.document.get_line(r) for r in block], width)
            if rendered is not None:
                for r, item in zip(block, rendered):
                    self._wide_cache[(r, width)] = item
                return self._wide_cache[key]
        elif _RULE_RE.match(raw):
            result = rule_line(width)
        elif (m := _H_RE.match(raw)) and len(m.group(1)) == 1:
            result = centered_heading(raw, width)
        self._wide_cache[key] = result
        return result

    def render_line(self, y: int) -> Strip:
        strip = super().render_line(y)
        if not self.live_preview:
            return strip
        try:
            row, section = self.wrapped_document._offset_to_line_info[y + self.scroll_offset.y]
        except (IndexError, TypeError):
            return strip
        if (row in self._raw_rows() or row in self._fence_rows
                or self.wrapped_document.get_offsets(row)):  # being edited, code, or wrapped
            self._wide_maps.pop(row, None)
            return strip
        if row in self._table_of and any(r in self._raw_rows() for r in self._table_of[row]):
            self._wide_maps.pop(row, None)  # editing a row of this table: keep it raw so columns line up
            return strip
        width = strip.cell_length
        wide = self._wide_line(row, width)
        if wide is None:
            self._wide_maps.pop(row, None)
            return strip
        text, mapping = wide
        self._wide_maps[row] = mapping
        theme = self._theme
        base = theme.base_style if theme and theme.base_style else self.rich_style
        segments = [Segment(seg.text, base + seg.style if seg.style else base)
                    for seg in text.render(self.app.console)]
        return Strip(segments).adjust_cell_length(width, base)

    def on_resize(self) -> None:
        self._wide_cache = {}  # full-width lines depend on the width

    def _redraw(self) -> None:
        self._line_cache.clear()
        self.refresh()

    def on_focus(self) -> None:
        self._redraw()

    def on_blur(self) -> None:
        self._redraw()

    def on_text_area_selection_changed(self, event: TextArea.SelectionChanged) -> None:
        self._redraw()  # the raw line follows the cursor

    def toggle_live_preview(self) -> None:
        self.live_preview = not self.live_preview
        state.save_state("live_preview", self.live_preview)
        self._redraw()
        self.notify("Live preview on: Markdown symbols are hidden except on the line you're editing"
                    if self.live_preview else "Live preview off: showing raw Markdown everywhere", timeout=3)

    # ---- keys ---------------------------------------------------------------------

    def check_consume_key(self, key: str, character: str | None) -> bool:
        if key == "shift+tab":
            return True  # outdent instead of moving focus
        return super().check_consume_key(key, character)

    async def _on_key(self, event: events.Key) -> None:
        handled = False
        if event.key == "enter":
            handled = self._enter()
        elif event.key == "tab":
            handled = self._tab()
        elif event.key == "shift+tab":
            self.format("outdent")
            handled = True
        if handled:
            event.stop()
            event.prevent_default()
            return
        await super()._on_key(event)

    def _enter(self) -> bool:
        """Continue lists on Enter. Returns True if handled."""
        if self.selection.start != self.selection.end:
            return False
        row, col = self.cursor_location
        line = self.document.get_line(row)
        m = _LIST_RE.match(line)
        if not m or col < m.end():
            return False
        indent, marker, box = m.group(1), m.group(2), m.group(3)
        if not line[m.end():].strip():  # empty item: step out one level, or end the list
            if indent:
                self._set_line(row, line[len(INDENT):] if line.startswith(INDENT) else line.lstrip())
            else:
                self._set_line(row, "")
            return True
        nxt = f"{int(marker[:-1]) + 1}{marker[-1]}" if marker[0].isdigit() else marker
        self.insert("\n" + indent + nxt + " " + ("[ ] " if box else ""))
        return True

    def _tab(self) -> bool:
        start, end = self.selection
        row, col = self.cursor_location
        line = self.document.get_line(row)
        leading = len(line) - len(line.lstrip())
        if start[0] != end[0] or _LIST_RE.match(line) or col <= leading:
            self.format("indent")
        else:
            self.insert("    ")
        return True

    # ---- moving / selecting ---------------------------------------------------------

    def _move_to(self, target: tuple[int, int], select: bool) -> None:
        anchor = self.selection.start if select else target
        self.selection = Selection(anchor, target)
        self.scroll_cursor_visible()

    def action_doc_edge(self, direction: int, select: bool) -> None:
        lines = self.document.lines
        target = (0, 0) if direction < 0 else (len(lines) - 1, len(lines[-1]))
        self._move_to(target, select)

    # ---- formatting ---------------------------------------------------------------

    def action_fmt(self, kind: str) -> None:
        self.format(kind)

    def _rows(self) -> range:
        (r1, _), (r2, _) = sorted(self.selection)
        return range(r1, r2 + 1)

    def _set_line(self, row: int, text: str) -> None:
        old = self.document.get_line(row)
        if text != old:
            self.replace(text, (row, 0), (row, len(old)), maintain_selection_offset=False)

    def _map_lines(self, fn) -> None:
        """Apply fn(line, index) to each selected line, keeping the cursor sensible."""
        sel = self.selection
        deltas = {}
        for i, row in enumerate(self._rows()):
            old = self.document.get_line(row)
            new = fn(old, i)
            deltas[row] = len(new) - len(old)
            self._set_line(row, new)

        def shift(loc):
            r, c = loc
            return (r, max(0, c + deltas.get(r, 0)))

        self.selection = Selection(shift(sel.start), shift(sel.end))

    def format(self, kind: str) -> None:
        if kind == "live":
            self.toggle_live_preview()
            return
        if kind in ("undo", "redo"):
            self.undo() if kind == "undo" else self.redo()
            self.focus()
            return
        if kind in ("bold", "italic"):
            self._wrap("**" if kind == "bold" else "*")
        elif kind == "bullets":
            self._toggle_list(numbered=False)
        elif kind == "numbers":
            self._toggle_list(numbered=True)
        elif kind == "indent":
            self._map_lines(lambda line, i: INDENT + line if line.strip() or len(self._rows()) == 1 else line)
        elif kind == "outdent":
            self._map_lines(lambda line, i: line[len(INDENT):] if line.startswith(INDENT)
                            else line.lstrip(" \t") if line[:1] in (" ", "\t") else line)
        elif kind == "heading":
            def cycle(line: str, i: int) -> str:
                m = _HEADING_RE.match(line)
                level = len(m.group(1)) if m else 0
                body = line[m.end():] if m else line.lstrip()
                return ("#" * (level + 1) + " " + body) if level < 3 else body
            self._map_lines(cycle)
        self.focus()

    def _wrap(self, marker: str) -> None:
        start, end = sorted(self.selection)
        text = self.selected_text
        n = len(marker)
        if not text:
            self.insert(marker * 2, start)
            self.move_cursor((start[0], start[1] + n))
            return
        if text.startswith(marker) and text.endswith(marker) and len(text) >= 2 * n and \
                not (marker == "*" and text.startswith("**") and not text.startswith("***")):
            new = text[n:-n]  # already formatted: remove it
        else:
            new = f"{marker}{text}{marker}"
        result = self.replace(new, start, end)
        self.selection = Selection(start, result.end_location)

    def _toggle_list(self, numbered: bool) -> None:
        rows = list(self._rows())
        lines = [self.document.get_line(r) for r in rows]
        content = [ln for ln in lines if ln.strip()]

        def is_kind(ln: str) -> bool:
            m = _LIST_RE.match(ln)
            return bool(m) and (m.group(2)[0].isdigit() == numbered)

        removing = bool(content) and all(is_kind(ln) for ln in content)
        counter = {"n": 0}

        def convert(line: str, i: int) -> str:
            if not line.strip() and len(rows) > 1:
                return line
            m = _LIST_RE.match(line)
            indent = m.group(1) if m else line[: len(line) - len(line.lstrip())]
            body = line[m.end():] if m else line.lstrip()
            if removing:
                return indent + body
            counter["n"] += 1
            return indent + (f"{counter['n']}. " if numbered else "- ") + body

        self._map_lines(convert)
