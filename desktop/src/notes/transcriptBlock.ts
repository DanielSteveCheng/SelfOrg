// The live transcript box inside a note: a fenced ```transcript block (see core/transcribe.py).
// While recording, new lines are appended into it, and typing inside it is blocked so the live
// text and your own typing never collide. The rest of the note stays editable.
import { Annotation, EditorState, type Extension, type Text, Transaction } from "@codemirror/state";
import type { EditorView } from "@codemirror/view";

/** Marks our own edits (live lines), which the protection lets through. */
export const liveEdit = Annotation.define<boolean>();

export interface BlockRange {
  from: number; // start of the ```transcript line
  closeFrom: number; // start of the closing ``` line (new lines go here)
  to: number; // end of the closing ``` line
}

export function findBlock(doc: Text, id: string): BlockRange | null {
  for (let n = 1; n <= doc.lines; n++) {
    const line = doc.line(n);
    if (!line.text.startsWith("```transcript") || !new RegExp(`\\bid=${id}\\b`).test(line.text)) continue;
    for (let m = n + 1; m <= doc.lines; m++) {
      const close = doc.line(m);
      if (close.text.startsWith("```")) return { from: line.from, closeFrom: close.from, to: close.to };
    }
    return null;
  }
  return null;
}

const ours = (spec: Parameters<EditorView["dispatch"]>[0]) =>
  ({ ...spec, annotations: [liveEdit.of(true), Transaction.addToHistory.of(false)] });

/** Insert an empty transcript block on its own lines below the cursor's line. */
export function insertBlock(view: EditorView, header: string): void {
  const { state } = view;
  const line = state.doc.lineAt(state.selection.main.head);
  const before = line.text.trim() ? "\n\n" : "";
  const after = line.to === state.doc.length ? "\n" : "";
  view.dispatch(ours({ changes: { from: line.to, insert: `${before}${header}\n\`\`\`${after}` } }));
}

/** Append live lines at the end of the block (above its closing fence). */
export function appendLines(view: EditorView, id: string, lines: string[]): boolean {
  const block = findBlock(view.state.doc, id);
  if (!block || !lines.length) return !!block;
  view.dispatch(ours({ changes: { from: block.closeFrom, insert: lines.join("\n") + "\n" } }));
  return true;
}

/** Block typing inside the recording's block (our live lines still get in). */
export function protectBlock(id: string): Extension {
  return EditorState.changeFilter.of((tr) => {
    if (tr.annotation(liveEdit)) return true;
    const block = findBlock(tr.startState.doc, id);
    return block ? [block.from, block.to] : true;
  });
}
