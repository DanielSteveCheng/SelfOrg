// Formatting commands for the note editor (the TUI's note_editor.py keys and format bar).
import { EditorSelection, type EditorState, type Line, type TransactionSpec } from "@codemirror/state";
import type { EditorView } from "@codemirror/view";

export const INDENT = "  "; // same as the TUI

/** Ctrl+B / Ctrl+I: wrap the selection, or unwrap it if it's already wrapped. With nothing
 * selected, insert the pair and put the cursor between ("start typing bold"). */
export function toggleWrap(marker: string) {
  return (view: EditorView): boolean => {
    const { state } = view;
    const n = marker.length;
    view.dispatch(
      state.changeByRange((range) => {
        const before = state.sliceDoc(range.from - n, range.from);
        const after = state.sliceDoc(range.to, range.to + n);
        if (before === marker && after === marker) {
          return {
            changes: [{ from: range.from - n, to: range.from }, { from: range.to, to: range.to + n }],
            range: EditorSelection.range(range.from - n, range.to - n),
          };
        }
        const text = state.sliceDoc(range.from, range.to);
        if (text.length >= 2 * n && text.startsWith(marker) && text.endsWith(marker)) {
          return {
            changes: { from: range.from, to: range.to, insert: text.slice(n, -n) },
            range: EditorSelection.range(range.from, range.to - 2 * n),
          };
        }
        return {
          changes: [{ from: range.from, insert: marker }, { from: range.to, insert: marker }],
          range: EditorSelection.range(range.from + n, range.to + n),
        };
      }),
    );
    return true;
  };
}

function selectedLines(state: EditorState): Line[] {
  const seen = new Set<number>();
  const lines: Line[] = [];
  for (const r of state.selection.ranges) {
    for (let n = state.doc.lineAt(r.from).number; n <= state.doc.lineAt(r.to).number; n++) {
      if (!seen.has(n)) {
        seen.add(n);
        lines.push(state.doc.line(n));
      }
    }
  }
  return lines;
}

function mapLines(view: EditorView, fn: (text: string, i: number) => string): boolean {
  const { state } = view;
  const changes = selectedLines(state)
    .map((line, i) => ({ from: line.from, to: line.to, insert: fn(line.text, i) }))
    .filter((c) => c.insert !== state.sliceDoc(c.from, c.to));
  if (changes.length) view.dispatch({ changes } as TransactionSpec);
  return true;
}

const BULLET = /^(\s*)[-*+] (\[[ xX]\] )?/;
const NUMBER = /^(\s*)\d+[.)] /;

/** Ctrl+L / "• List": bullets on or off for the current or selected lines. */
export function toggleBullets(view: EditorView): boolean {
  const lines = selectedLines(view.state);
  const allBullets = lines.every((l) => BULLET.test(l.text) || !l.text.trim());
  return mapLines(view, (text) => {
    if (!text.trim() && lines.length > 1) return text;
    if (allBullets) return text.replace(BULLET, "$1");
    return text.replace(NUMBER, "$1").replace(/^(\s*)/, "$1- ");
  });
}

/** "1. List": numbered list on or off. */
export function toggleNumbers(view: EditorView): boolean {
  const lines = selectedLines(view.state);
  const allNumbered = lines.every((l) => NUMBER.test(l.text) || !l.text.trim());
  let n = 0;
  return mapLines(view, (text) => {
    if (!text.trim() && lines.length > 1) return text;
    if (allNumbered) return text.replace(NUMBER, "$1");
    n += 1;
    return text.replace(BULLET, "$1").replace(/^(\s*)/, `$1${n}. `);
  });
}

/** "Heading": none → # → ## → ### → none. */
export function cycleHeading(view: EditorView): boolean {
  return mapLines(view, (text) => {
    const m = /^(#{1,6}) /.exec(text);
    const level = m ? m[1].length : 0;
    const body = m ? text.slice(m[0].length) : text;
    return level >= 3 ? body : `${"#".repeat(level + 1)} ${body}`;
  });
}

/** Tab: indent the selected lines (nests a bullet under the one above). With a plain
 * cursor outside a list, insert spaces instead. */
export function indent(view: EditorView): boolean {
  const { state } = view;
  const lines = selectedLines(state);
  const plainCursor = state.selection.ranges.every((r) => r.empty) && lines.every((l) => !BULLET.test(l.text) && !NUMBER.test(l.text));
  if (plainCursor) {
    view.dispatch(state.replaceSelection("    "));
    return true;
  }
  return mapLines(view, (text) => (text.trim() || lines.length === 1 ? INDENT + text : text));
}

/** Shift+Tab: outdent. */
export function outdent(view: EditorView): boolean {
  return mapLines(view, (text) => (text.startsWith(INDENT) ? text.slice(INDENT.length) : text.replace(/^\s+/, "")));
}
