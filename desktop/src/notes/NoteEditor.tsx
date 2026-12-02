// The note editor: CodeMirror 6 + Markdown + live preview (replaces note_editor.py).
import { defaultKeymap, history, historyKeymap, redo, undo } from "@codemirror/commands";
import { markdown, markdownLanguage } from "@codemirror/lang-markdown";
import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { Compartment, EditorSelection, EditorState } from "@codemirror/state";
import { drawSelection, EditorView, keymap, placeholder } from "@codemirror/view";
import { tags as t } from "@lezer/highlight";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { useLatest } from "../util";
import { indent, outdent, toggleBullets, toggleWrap } from "./commands";
import { livePreview, type PreviewHandlers, setRecording } from "./livePreview";
import { protectBlock } from "./transcriptBlock";

export interface EditorHandle {
  view(): EditorView | null;
  run(cmd: (view: EditorView) => boolean): void;
  undo(): void;
  redo(): void;
  focus(): void;
  goToLine(line: number): void; // 0-based, like the API's search hits
  /** Start (block id) or stop (null) recording into a transcript block: protects the block
   * from typing and shows its live badge. */
  record(blockId: string | null): void;
}

interface Props extends PreviewHandlers {
  docKey: string; // a new key loads a new document (fresh undo history)
  text: string;
  live: boolean;
  onChange(text: string): void;
  onSave(): void;
  onEscape(): void;
  onTogglePreview(): void;
}

// Raw Markdown (lines being edited): headings bold, symbols dimmed.
const rawStyle = HighlightStyle.define([
  { tag: t.heading, fontWeight: "700" },
  { tag: t.strong, fontWeight: "700" },
  { tag: t.emphasis, fontStyle: "italic" },
  { tag: t.strikethrough, textDecoration: "line-through" },
  { tag: [t.processingInstruction, t.meta, t.contentSeparator], color: "var(--so-muted)" },
  { tag: [t.link, t.url], color: "var(--so-accent)" },
  { tag: t.monospace, fontFamily: "var(--so-font-mono)" },
  { tag: t.quote, color: "var(--so-muted)" },
]);

const NoteEditor = forwardRef<EditorHandle, Props>(function NoteEditor(props, ref) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const live = useRef(new Compartment());
  const latest = useLatest(props);
  // Stable handlers that always call the latest props.
  const [handlers] = useState<PreviewHandlers>(() => ({
    openWiki: (target) => latest.current.openWiki(target),
    openUrl: (url) => latest.current.openUrl(url),
    playAt: (audio, seconds) => latest.current.playAt(audio, seconds),
    cleanup: (blockId) => latest.current.cleanup(blockId),
  }));
  const guard = useRef(new Compartment());
  const loadedKey = useRef(props.docKey);

  // Create the editor once (latest, handlers and the compartments never change); later documents
  // are loaded into it.
  useEffect(() => {
    const v = new EditorView({
      parent: host.current!,
      state: makeState(latest.current.text, latest.current.live, live.current, guard.current, handlers, latest),
    });
    view.current = v;
    return () => v.destroy();
  }, [latest, handlers]);

  // A different note (docKey): load its text, with a fresh undo history.
  useEffect(() => {
    if (!view.current || loadedKey.current === props.docKey) return;
    loadedKey.current = props.docKey;
    view.current.setState(makeState(latest.current.text, latest.current.live, live.current, guard.current, handlers, latest));
  }, [props.docKey, latest, handlers]);

  useEffect(() => {
    view.current?.dispatch({ effects: live.current.reconfigure(props.live ? livePreview(handlers) : []) });
  }, [props.live, handlers]);

  useImperativeHandle(ref, () => ({
    view: () => view.current,
    run: (cmd) => {
      if (view.current) {
        cmd(view.current);
        view.current.focus();
      }
    },
    undo: () => view.current && (undo(view.current), view.current.focus()),
    redo: () => view.current && (redo(view.current), view.current.focus()),
    focus: () => view.current?.focus(),
    record: (blockId) => {
      view.current?.dispatch({
        effects: [guard.current.reconfigure(blockId ? protectBlock(blockId) : []), setRecording.of(blockId)],
      });
    },
    goToLine: (line) => {
      const v = view.current;
      if (!v) return;
      const l = v.state.doc.line(Math.min(Math.max(1, line + 1), v.state.doc.lines));
      v.dispatch({ selection: EditorSelection.cursor(l.from), effects: EditorView.scrollIntoView(l.from, { y: "center" }) });
      v.focus();
    },
  }));

  return <div ref={host} className="so-editor h-full overflow-hidden" />;
});

export default NoteEditor;

/** A fresh editor state for `text`: Markdown, live preview (if on), keys and the change listener. */
function makeState(text: string, on: boolean, liveComp: Compartment, guardComp: Compartment,
handlers: PreviewHandlers, latest: { current: Props }) {
  return EditorState.create({
    doc: text,
    extensions: [
      history(),
      drawSelection(),
      EditorView.lineWrapping,
      markdown({ base: markdownLanguage }), // GFM: tables, task lists, strikethrough; Enter continues lists
      syntaxHighlighting(rawStyle),
      liveComp.of(on ? livePreview(handlers) : []),
      guardComp.of([]),
      placeholder("Start writing…"),
      keymap.of([
        { key: "Mod-b", run: toggleWrap("**") },
        { key: "Mod-i", run: toggleWrap("*") },
        { key: "Mod-t", run: toggleWrap("*") }, // the TUI's italic key
        { key: "Mod-l", run: toggleBullets },
        { key: "Tab", run: indent },
        { key: "Shift-Tab", run: outdent },
        { key: "Mod-s", run: () => (latest.current.onSave(), true) },
        { key: "Mod-r", run: () => (latest.current.onTogglePreview(), true) },
        { key: "Escape", run: () => (latest.current.onEscape(), true) },
        { key: "Mod-y", run: redo },
        ...historyKeymap,
        ...defaultKeymap,
      ]),
      EditorView.updateListener.of((u) => {
        if (u.docChanged) latest.current.onChange(u.state.doc.toString());
      }),
      EditorView.contentAttributes.of({ "aria-label": "Note text", spellcheck: "true" }),
    ],
  });
}

