// Obsidian-style live preview for CodeMirror 6 (replaces the TUI's live_preview.py).
// Lines you're not editing hide their Markdown symbols and show the formatting. The lines
// with the cursor or a selection stay raw; when the editor loses focus, every line is
// previewed. Code blocks always stay raw. The file on disk is always plain Markdown.
import { ensureSyntaxTree, syntaxTree } from "@codemirror/language";
import { type EditorState, type Extension, type Range, StateEffect, StateField } from "@codemirror/state";
import { Decoration, type DecorationSet, EditorView, WidgetType } from "@codemirror/view";
import type { SyntaxNode } from "@lezer/common";

export interface PreviewHandlers {
  openWiki(target: string): void;
  openUrl(url: string): void;
  /** Play a transcript block's recording from this second (audio: relative to the note's folder). */
  playAt(audio: string, seconds: number): void;
  /** Claude: notes from this transcript block. */
  cleanup(blockId: string): void;
}

const setFocus = StateEffect.define<boolean>();
/** Which transcript block is recording now (shown with a live badge), or null. */
export const setRecording = StateEffect.define<string | null>();

const TIME_RE = /\[(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\]/g;
const seconds = (h: string | undefined, m: string, s: string) => (h ? Number(h) * 3600 : 0) + Number(m) * 60 + Number(s);
const ATTR_RE = /(\w+)=(?:"([^"]*)"|(\S+))/g;

function blockAttrs(header: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of header.matchAll(ATTR_RE)) out[m[1]] = m[2] ?? m[3];
  return out;
}

// Same rules as core/vault.py find_tags: not after a word char, '#', '&', '/' or '='.
const TAG_RE = /(?<![\w#&/=])#([A-Za-z][\w/-]*)/g;
const WIKI_RE = /\[\[([^\]|#]+)(#[^\]|]*)?(?:\|([^\]]+))?\]\]/g;

class TextWidget extends WidgetType {
  constructor(readonly text: string, readonly cls: string) {
    super();
  }
  eq(other: TextWidget) {
    return other.text === this.text && other.cls === this.cls;
  }
  toDOM() {
    const span = document.createElement("span");
    span.className = this.cls;
    span.textContent = this.text;
    return span;
  }
}

class CheckboxWidget extends WidgetType {
  constructor(readonly checked: boolean, readonly pos: number) {
    super();
  }
  eq(other: CheckboxWidget) {
    return other.checked === this.checked && other.pos === this.pos;
  }
  toDOM(view: EditorView) {
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = this.checked;
    box.className = "cm-lp-check";
    box.setAttribute("aria-label", this.checked ? "Done" : "Not done");
    box.addEventListener("mousedown", (e) => {
      e.preventDefault(); // tick without moving the cursor onto the line
      view.dispatch({ changes: { from: this.pos + 1, to: this.pos + 2, insert: this.checked ? " " : "x" } });
    });
    return box;
  }
  ignoreEvent() {
    return true;
  }
}

/** A transcript block: a box with a header (date, length, Play, Notes) and timestamped lines. */
class TranscriptWidget extends WidgetType {
  constructor(readonly source: string, readonly recording: boolean, readonly handlers: PreviewHandlers) {
    super();
  }
  eq(other: TranscriptWidget) {
    return other.source === this.source && other.recording === this.recording;
  }
  toDOM(view: EditorView) {
    const [header, ...rest] = this.source.split("\n");
    const lines = rest.filter((l) => !l.startsWith("```"));
    const { id = "", audio = "" } = blockAttrs(header);
    const box = document.createElement("div");
    box.className = "cm-lp-transcript";
    box.dataset.block = id;

    const head = document.createElement("div");
    head.className = "cm-lp-transcript-head";
    const m = /^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})/.exec(id);
    const when = m ? new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "";
    const last = [...(lines.at(-1) ?? "").matchAll(TIME_RE)][0];
    const title = document.createElement("span");
    title.textContent = `🎙 Transcript${when ? ` · ${when}` : ""}${last ? ` · ${last[0].slice(1, -1)}` : ""}`;
    head.appendChild(title);
    if (this.recording) {
      const live = document.createElement("span");
      live.className = "cm-lp-transcript-live";
      live.textContent = "● Recording";
      head.appendChild(live);
    }
    const button = (label: string, tip: string, run: () => void) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = label;
      b.title = tip;
      b.addEventListener("mousedown", (e) => {
        e.preventDefault();
        run();
      });
      head.appendChild(b);
    };
    if (audio) button("▶ Play", "Play the recording from the start", () => this.handlers.playAt(audio, 0));
    if (!this.recording && lines.length) {
      button("✨ Notes with Claude", "Claude writes organized notes from this transcript", () => this.handlers.cleanup(id));
      button("Edit", "Edit the transcript text", () => {
        const pos = view.posAtDOM(box);
        const line = view.state.doc.lineAt(pos);
        const target = line.number < view.state.doc.lines ? view.state.doc.line(line.number + 1).from : line.from;
        view.dispatch({ selection: { anchor: target } });
        view.focus();
      });
    }
    box.appendChild(head);

    const body = document.createElement("div");
    body.className = "cm-lp-transcript-body";
    for (const line of lines) {
      const row = document.createElement("div");
      const t = /^\[(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\]\s?(.*)$/.exec(line);
      if (t && audio) {
        const at = seconds(t[1], t[2], t[3]);
        const time = document.createElement("button");
        time.type = "button";
        time.className = "cm-lp-time";
        time.textContent = line.slice(0, line.indexOf("]") + 1);
        time.title = "Play from here";
        time.addEventListener("mousedown", (e) => {
          e.preventDefault();
          this.handlers.playAt(audio, at);
        });
        row.appendChild(time);
        row.append(" " + t[4]);
      } else row.textContent = line;
      body.appendChild(row);
    }
    if (!lines.length) {
      const empty = document.createElement("div");
      empty.className = "cm-lp-transcript-empty";
      empty.textContent = this.recording ? "Listening… the first lines appear after about 10 seconds." : "(empty)";
      body.appendChild(empty);
    }
    box.appendChild(body);
    return box;
  }
  ignoreEvent() {
    return true;
  }
}

class RuleWidget extends WidgetType {
  eq() {
    return true;
  }
  toDOM() {
    const el = document.createElement("span");
    el.className = "cm-lp-hr";
    return el;
  }
}

class TableWidget extends WidgetType {
  constructor(readonly source: string) {
    super();
  }
  eq(other: TableWidget) {
    return other.source === this.source;
  }
  toDOM() {
    const rows = this.source.split("\n").map(splitRow);
    const align = (rows[1] ?? []).map((c) => (/^:-+:$/.test(c) ? "center" : /-+:$/.test(c) ? "right" : "left"));
    const table = document.createElement("table");
    table.className = "cm-lp-table";
    rows.forEach((cells, i) => {
      if (i === 1) return; // the |---| row
      const tr = table.insertRow();
      cells.forEach((cell, j) => {
        const td = document.createElement(i === 0 ? "th" : "td");
        td.textContent = cell.replace(/\*\*(.+?)\*\*/g, "$1").replace(/`([^`]+)`/g, "$1");
        td.style.textAlign = align[j] ?? "left";
        tr.appendChild(td);
      });
    });
    const wrap = document.createElement("div");
    wrap.className = "cm-lp-table-wrap";
    wrap.appendChild(table);
    return wrap;
  }
  ignoreEvent() {
    return false; // a click puts the cursor in the table, which shows it raw for editing
  }
}

function splitRow(line: string): string[] {
  let s = line.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|")) s = s.slice(0, -1);
  return s.split("|").map((c) => c.trim());
}

const hide = Decoration.replace({});

function activeLines(state: EditorState, focused: boolean): Set<number> {
  const lines = new Set<number>();
  if (!focused) return lines;
  for (const r of state.selection.ranges) {
    const first = state.doc.lineAt(r.from).number, last = state.doc.lineAt(r.to).number;
    for (let n = first; n <= last; n++) lines.add(n);
  }
  return lines;
}

function build(state: EditorState, focused: boolean, recording: string | null = null, handlers?: PreviewHandlers): DecorationSet {
  const tree = ensureSyntaxTree(state, state.doc.length, 200) ?? syntaxTree(state);
  const active = activeLines(state, focused);
  const doc = state.doc;
  const out: Range<Decoration>[] = [];
  const isActive = (from: number, to = from) => {
    for (let n = doc.lineAt(from).number; n <= doc.lineAt(to).number; n++) if (active.has(n)) return true;
    return false;
  };
  const codeLines = new Set<number>(); // inside fenced code: no tags / wikilinks there
  let firstHeading = true;
  const blocks: { line: number; audio: string }[] = []; // transcript blocks, for [mm:ss] elsewhere

  tree.iterate({
    enter(ref) {
      const node = ref.node;
      const name = node.name;
      if (name === "FencedCode" || name === "CodeBlock") {
        for (let n = doc.lineAt(node.from).number; n <= doc.lineAt(node.to).number; n++) codeLines.add(n);
        const first = doc.lineAt(node.from);
        if (name === "FencedCode" && first.text.startsWith("```transcript") && handlers) {
          const { id = "", audio = "" } = blockAttrs(first.text);
          blocks.push({ line: first.number, audio });
          // The box, unless you're editing inside it (then it's raw text). While recording it
          // always shows as the box: typing inside is blocked then anyway.
          if (id === recording || !isActive(node.from, node.to)) {
            const from = first.from, to = doc.lineAt(node.to).to;
            out.push(Decoration.replace({
              widget: new TranscriptWidget(doc.sliceString(from, to), id === recording, handlers), block: true,
            }).range(from, to));
          }
          return false;
        }
        out.push(...lineClasses(state, node.from, node.to, "cm-lp-codeblock"));
        return false; // code blocks always stay raw
      }
      if (name === "Table") {
        if (!isActive(node.from, node.to)) {
          const from = doc.lineAt(node.from).from, to = doc.lineAt(node.to).to;
          out.push(Decoration.replace({ widget: new TableWidget(doc.sliceString(from, to)), block: true }).range(from, to));
        }
        return false;
      }
      const heading = /^ATXHeading(\d)$/.exec(name);
      if (heading) {
        const level = Number(heading[1]);
        const line = doc.lineAt(node.from);
        // The note's first top-level heading is its title: centered, like the TUI.
        const title = level === 1 && firstHeading;
        firstHeading = false;
        out.push(Decoration.line({ class: `cm-lp-h${level}${title ? " cm-lp-title" : ""}` }).range(line.from));
        if (!isActive(node.from)) {
          const mark = node.getChild("HeaderMark");
          if (mark) out.push(hide.range(mark.from, Math.min(mark.to + 1, line.to)));
        }
        return;
      }
      if (name === "SetextHeading1" || name === "SetextHeading2") firstHeading = false;
      if (isActive(node.from, node.to)) {
        // Raw, but keep line-level styling for quotes so the block doesn't jump around.
        if (name === "Blockquote") out.push(...lineClasses(state, node.from, node.to, "cm-lp-quote"));
        return;
      }
      switch (name) {
        case "StrongEmphasis":
        case "Emphasis":
        case "Strikethrough":
        case "InlineCode": {
          const cls = { StrongEmphasis: "cm-lp-strong", Emphasis: "cm-lp-em", Strikethrough: "cm-lp-strike", InlineCode: "cm-lp-code" }[name];
          out.push(Decoration.mark({ class: cls }).range(node.from, node.to));
          hideMarks(node, ["EmphasisMark", "StrikethroughMark", "CodeMark"], out);
          break;
        }
        case "Link": {
          const marks = childrenOf(node, "LinkMark");
          const url = node.getChild("URL");
          if (marks.length >= 2 && url) {
            const href = doc.sliceString(url.from, url.to);
            out.push(hide.range(node.from, marks[0].to));
            out.push(Decoration.mark({ class: "cm-lp-link", attributes: { "data-href": href, title: href } }).range(marks[0].to, marks[1].from));
            out.push(hide.range(marks[1].from, node.to));
          }
          return false;
        }
        case "ListMark": {
          const text = doc.sliceString(node.from, node.to);
          const task = node.parent?.getChild("Task");
          if (/[-*+]/.test(text)) {
            if (task) out.push(hide.range(node.from, Math.min(node.to + 1, task.from)));
            else out.push(Decoration.replace({ widget: new TextWidget("•", "cm-lp-bullet") }).range(node.from, node.to));
          }
          break;
        }
        case "TaskMarker": {
          const checked = /x/i.test(doc.sliceString(node.from, node.to));
          out.push(Decoration.replace({ widget: new CheckboxWidget(checked, node.from) }).range(node.from, node.to));
          if (checked) {
            const line = doc.lineAt(node.from);
            if (node.to + 1 < line.to) out.push(Decoration.mark({ class: "cm-lp-done" }).range(node.to + 1, line.to));
          }
          break;
        }
        case "Blockquote":
          out.push(...lineClasses(state, node.from, node.to, "cm-lp-quote"));
          break;
        case "QuoteMark":
          out.push(Decoration.replace({ widget: new TextWidget("▌", "cm-lp-quotemark") }).range(node.from, node.to));
          break;
        case "HorizontalRule": {
          const line = doc.lineAt(node.from);
          out.push(Decoration.line({ class: "cm-lp-hr-line" }).range(line.from));
          out.push(Decoration.replace({ widget: new RuleWidget() }).range(node.from, node.to));
          break;
        }
      }
    },
  });

  // Wikilinks and #tags aren't in the Markdown grammar: find them per line.
  for (let n = 1; n <= doc.lines; n++) {
    if (codeLines.has(n)) continue;
    const line = doc.line(n);
    const text = line.text;
    const lineActive = active.has(n);
    for (const m of text.matchAll(WIKI_RE)) {
      const from = line.from + m.index!, to = from + m[0].length;
      if (inCode(tree, from)) continue;
      const target = m[1].trim();
      const shownFrom = m[3] ? to - 2 - m[3].length : from + 2;
      const shownTo = to - 2;
      if (!lineActive) {
        out.push(hide.range(from, shownFrom));
        out.push(hide.range(shownTo, to));
      }
      out.push(Decoration.mark({ class: "cm-lp-wiki", attributes: { "data-wiki": target, title: `Open ${target}` } }).range(lineActive ? from : shownFrom, lineActive ? to : shownTo));
    }
    // [12:34] outside a transcript box (e.g. in Claude's notes): plays the closest box above it.
    if (blocks.length) {
      const owner = [...blocks].reverse().find((b) => b.line < n) ?? blocks[0];
      for (const m of text.matchAll(TIME_RE)) {
        const from = line.from + m.index!;
        if (owner.audio && !inCode(tree, from)) {
          out.push(Decoration.mark({ class: "cm-lp-time", attributes: {
            "data-seek": String(seconds(m[1], m[2], m[3])), "data-audio": owner.audio, title: "Play from here" } })
            .range(from, from + m[0].length));
        }
      }
    }
    for (const m of text.matchAll(TAG_RE)) {
      const from = line.from + m.index!;
      if (/^#{1,6}\s/.test(text) && m.index === 0) continue;
      if (inCode(tree, from)) continue;
      out.push(Decoration.mark({ class: "cm-lp-tag" }).range(from, from + m[0].length));
    }
  }
  return Decoration.set(out, true);
}

function inCode(tree: ReturnType<typeof syntaxTree>, pos: number): boolean {
  for (let n: SyntaxNode | null = tree.resolveInner(pos, 1); n; n = n.parent) {
    if (n.name === "InlineCode" || n.name === "FencedCode" || n.name === "CodeText" || n.name === "URL") return true;
  }
  return false;
}

function childrenOf(node: SyntaxNode, name: string): SyntaxNode[] {
  const out: SyntaxNode[] = [];
  for (let c = node.firstChild; c; c = c.nextSibling) if (c.name === name) out.push(c);
  return out;
}

function hideMarks(node: SyntaxNode, names: string[], out: Range<Decoration>[]) {
  for (let c = node.firstChild; c; c = c.nextSibling) if (names.includes(c.name)) out.push(hide.range(c.from, c.to));
}

function lineClasses(state: EditorState, from: number, to: number, cls: string): Range<Decoration>[] {
  const out: Range<Decoration>[] = [];
  for (let n = state.doc.lineAt(from).number; n <= state.doc.lineAt(to).number; n++) {
    out.push(Decoration.line({ class: cls }).range(state.doc.line(n).from));
  }
  return out;
}

interface PreviewState {
  focused: boolean;
  recording: string | null;
  active: string; // the raw (being edited) lines, e.g. "4,5": moving within them changes nothing
  decorations: DecorationSet;
}

const activeKey = (state: EditorState, focused: boolean) => [...activeLines(state, focused)].join(",");

function previewField(handlers: PreviewHandlers) {
  return StateField.define<PreviewState>({
  create: (state) => ({ focused: false, recording: null, active: "", decorations: build(state, false, null, handlers) }),
  update(value, tr) {
    let { focused, recording } = value;
    for (const e of tr.effects) {
      if (e.is(setFocus)) focused = e.value;
      if (e.is(setRecording)) recording = e.value;
    }
    const active = activeKey(tr.state, focused);
    // Rebuild only when the text changes or the cursor moves to other lines (not on every
    // arrow key within a line), which keeps long notes fast.
    if (!tr.docChanged && !tr.reconfigured && active === value.active && recording === value.recording) {
      return value.focused === focused ? value : { ...value, focused };
    }
    return { focused, recording, active, decorations: build(tr.state, focused, recording, handlers) };
  },
  provide: (f) => EditorView.decorations.from(f, (v) => v.decorations),
  });
}

/** The live preview extension. Clicking a link opens it (the cursor doesn't move there). */
export function livePreview(handlers: PreviewHandlers): Extension {
  return [
    previewField(handlers),
    EditorView.focusChangeEffect.of((_state, focusing) => setFocus.of(focusing)),
    EditorView.domEventHandlers({
      mousedown(e) {
        const time = (e.target as HTMLElement).closest<HTMLElement>("[data-seek]");
        if (time && e.button === 0) {
          e.preventDefault();
          handlers.playAt(time.dataset.audio!, Number(time.dataset.seek));
          return true;
        }
        const el = (e.target as HTMLElement).closest<HTMLElement>("[data-wiki], [data-href]");
        if (!el || e.button !== 0) return false;
        // Links on raw (edited) lines are text you're editing; only preview links open.
        if (el.dataset.wiki && !el.textContent?.startsWith("[[")) {
          e.preventDefault();
          handlers.openWiki(el.dataset.wiki);
          return true;
        }
        if (el.dataset.href) {
          e.preventDefault();
          const href = el.dataset.href;
          if (/^https?:\/\//.test(href)) handlers.openUrl(href);
          else handlers.openWiki(decodeURIComponent(href.replace(/\.md$/, "")));
          return true;
        }
        return false;
      },
    }),
  ];
}
