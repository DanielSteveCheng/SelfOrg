// The Notes tab: folder tree, the editor (live preview, autosave), Preview, and the Notes
// windows (search, tags, trash, export, Organize, study material, syllabus).
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, desktop, errorText, runJob } from "../api";
import { useToast } from "../components/toast";
import { ChoiceDialog, Empty, Panel, PromptDialog, Toolbar } from "../components/ui";
import { type NavTarget, useApp } from "../context";
import GenerateDialog, { type GenerateRequest, KIND_LABEL, type StudyKind } from "../study/GenerateDialog";
import { isTyping, keyOf, useOnFocus } from "../util";
import { formatting } from "./NoteEditor";
import NoteEditor, { type EditorHandle } from "./NoteEditor";
import { ExportDialog, SearchDialog, TagsDialog, TrashDialog } from "./dialogs";
import FolderTree, { findNode, type TreeHandle, type TreeNode } from "./FolderTree";
import { readSyllabus, SyllabusReviewDialog } from "./SyllabusDialog";

interface NoteFile {
  path: string;
  name: string;
  text: string;
  version: string;
  abs: string;
}

type Prompt = { kind: "note" | "folder" | "rename"; initial: string; folder: string; target?: string };

const AUTOSAVE_MS = 1000;
const parentOf = (p: string) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "");

export default function NotesView({ request }: { request: (NavTarget & { n: number }) | null }) {
  const toast = useToast();
  const { state, navigate, vaultPath } = useApp();
  const [nodes, setNodes] = useState<TreeNode[]>([]);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<string | null>(null);
  const [note, setNote] = useState<NoteFile | null>(null);
  const [docKey, setDocKey] = useState("");
  const [dirty, setDirty] = useState(false);
  const [mode, setMode] = useState<"edit" | "preview">("edit");
  const [previewHtml, setPreviewHtml] = useState("");
  const [live, setLive] = useState(state.live_preview !== false);
  const [prompt, setPrompt] = useState<Prompt | null>(null);
  const [dialog, setDialog] = useState<null | "search" | "trash" | "export" | { tags: string } | { generate: GenerateRequest }>(null);
  const [syllabus, setSyllabus] = useState<{ jobId: string; plan: Parameters<typeof SyllabusReviewDialog>[0]["plan"] } | null>(null);
  const [organize, setOrganize] = useState<null | { path: string; source: string; text: string | null; html: string; busy: boolean }>(null);
  const [confirmAccept, setConfirmAccept] = useState(false);

  const editor = useRef<EditorHandle>(null);
  const tree = useRef<TreeHandle>(null);
  const draft = useRef(""); // the editor's current text
  const saved = useRef(""); // the text last saved / loaded
  const noteRef = useRef<NoteFile | null>(null);
  noteRef.current = note;
  const timer = useRef(0);
  const pendingLine = useRef<number | null>(null);
  const focusOnLoad = useRef(false); // a brand-new note: start typing right away

  const loadTree = useCallback(async () => {
    try {
      setNodes(await api.get<TreeNode[]>("/notes/tree"));
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Couldn't read the vault" });
    }
  }, [toast]);
  useEffect(() => void loadTree(), [loadTree]);

  // ---- saving --------------------------------------------------------------------------

  const saveNow = useCallback(async (keepalive = false) => {
    clearTimeout(timer.current);
    const n = noteRef.current;
    if (!n || draft.current === saved.current) return;
    const text = draft.current;
    try {
      // keep_both: if another computer changed it meanwhile, their version is kept as a
      // "(synced copy …)" note next to it, like the TUI.
      const r = await api.put<{ version: string; synced_copy: string | null }>(
        "/notes/file", { path: n.path, text, version: n.version, keep_both: true }, keepalive);
      saved.current = text;
      noteRef.current = { ...n, version: r.version };
      setNote((cur) => (cur && cur.path === n.path ? { ...cur, version: r.version } : cur));
      setDirty(draft.current !== text);
      if (r.synced_copy) {
        toast(`This note changed on another device; their version is saved as ${r.synced_copy}.`, { kind: "warning", timeout: 10000 });
        void loadTree();
      }
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Couldn't save" });
    }
  }, [toast, loadTree]);

  useEffect(() => {
    const flush = () => void saveNow(true);
    window.addEventListener("beforeunload", flush);
    return () => window.removeEventListener("beforeunload", flush);
  }, [saveNow]);

  const onChange = (text: string) => {
    draft.current = text;
    setDirty(text !== saved.current);
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void saveNow(), AUTOSAVE_MS);
  };

  // ---- opening ---------------------------------------------------------------------------

  const expandTo = (path: string) =>
    setExpanded((s) => {
      const next = new Set(s);
      const parts = path.split("/");
      for (let i = 1; i < parts.length; i++) next.add(parts.slice(0, i).join("/"));
      return next;
    });

  const openNote = useCallback(async (path: string, line?: number) => {
    await saveNow();
    try {
      const file = await api.get<NoteFile>(`/notes/file?path=${encodeURIComponent(path)}`);
      draft.current = saved.current = file.text;
      setNote(file);
      setDirty(false);
      setMode("edit");
      setSelected(path);
      expandTo(path);
      pendingLine.current = line ?? null;
      setDocKey(`${path}:${Date.now()}`);
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  }, [saveNow, toast]);

  useEffect(() => {
    if (!docKey) return;
    // After the editor is visible (and any dialog has closed and handed focus back).
    const id = window.setTimeout(() => {
      if (pendingLine.current !== null) editor.current?.goToLine(pendingLine.current);
      else if (focusOnLoad.current) editor.current?.focus();
      pendingLine.current = null;
      focusOnLoad.current = false;
    }, 30);
    return () => clearTimeout(id);
  }, [docKey]);

  // Requests from other tabs (weekly review, Ask citations, Map, ...).
  useEffect(() => {
    if (request?.kind === "note") void openNote(request.path, request.line);
    else if (request?.kind === "tag") setDialog({ tags: request.tag });
  }, [request, openNote]);

  // Picked up changes from other computers when the window comes back (if nothing unsaved).
  useOnFocus(async () => {
    void loadTree();
    const n = noteRef.current;
    if (!n || draft.current !== saved.current) return;
    try {
      const file = await api.get<NoteFile>(`/notes/file?path=${encodeURIComponent(n.path)}`);
      if (file.version !== n.version && file.text !== saved.current) {
        draft.current = saved.current = file.text;
        setNote(file);
        setDocKey(`${n.path}:${Date.now()}`);
      }
    } catch {
      /* deleted elsewhere: keep what's on screen; saving recreates it */
    }
  });

  const closeNote = () => {
    setNote(null);
    draft.current = saved.current = "";
    setDirty(false);
  };

  const openWiki = async (target: string) => {
    try {
      const { path } = await api.get<{ path: string }>(`/notes/link?target=${encodeURIComponent(target)}`);
      await openNote(path);
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 404)) return toast(errorText(err), { kind: "error" });
      // Like the TUI: a link to a missing note creates it.
      try {
        const created = await api.post<NoteFile>("/notes/note", { folder: "", name: target });
        await loadTree();
        await openNote(created.path);
        toast(`Created ${created.path}`);
      } catch (e) {
        toast(errorText(e), { kind: "error" });
      }
    }
  };

  // ---- tree actions ----------------------------------------------------------------------

  /** Rename / Delete act on the highlighted item, or the open note if nothing is highlighted. */
  const target = () => selected ?? note?.path ?? null;
  const folderForNew = () => {
    const t = selected ? findNode(nodes, selected) : null;
    if (!t) return note ? parentOf(note.path) : "";
    return t.type === "folder" ? t.path : parentOf(t.path);
  };

  const submitPrompt = async (p: Prompt, value: string) => {
    if (p.kind === "note") {
      const file = await api.post<NoteFile>("/notes/note", { folder: p.folder, name: value });
      await loadTree();
      focusOnLoad.current = true;
      await openNote(file.path);
    } else if (p.kind === "folder") {
      const { path } = await api.post<{ path: string }>("/notes/folder", { folder: p.folder, name: value });
      await loadTree();
      expandTo(path + "/x");
      setSelected(path);
    } else if (p.target) {
      await saveNow();
      const { path } = await api.post<{ path: string }>("/notes/rename", { path: p.target, new_path: value });
      await loadTree();
      setSelected(path);
      expandTo(path);
      const n = noteRef.current;
      if (n && (n.path === p.target || n.path.startsWith(p.target + "/"))) {
        const moved = path + n.path.slice(p.target.length);
        setNote({ ...n, path: moved, name: moved.split("/").pop()! });
      }
    }
  };

  const actions = {
    newNote: () => setPrompt({ kind: "note", initial: "", folder: folderForNew() }),
    newFolder: () => setPrompt({ kind: "folder", initial: "", folder: folderForNew() }),
    rename: () => {
      const t = target();
      if (t) setPrompt({ kind: "rename", initial: t, folder: "", target: t });
    },
    remove: async () => {
      const t = target();
      if (!t) return;
      const n = noteRef.current;
      if (n && (n.path === t || n.path.startsWith(t + "/"))) {
        await saveNow();
        closeNote();
      }
      try {
        const { id } = await api.post<{ id: string }>("/notes/trash", { path: t });
        setSelected(null);
        await loadTree();
        toast(`Moved ${t} to the Trash.`, {
          action: { label: "Undo", run: async () => { await api.post("/trash/restore", { ids: [id] }); await loadTree(); } },
        });
      } catch (err) {
        toast(errorText(err), { kind: "error" });
      }
    },
    generate: (kind: StudyKind) => {
      const t = target();
      if (!t) return toast("Select a note or folder first.", { kind: "warning" });
      setDialog({ generate: { kind, target: t } });
    },
    syllabus: async () => {
      const r = await readSyllabus(toast);
      if (r) setSyllabus(r);
    },
    togglePreview: async () => {
      if (mode === "preview") {
        setMode("edit");
        requestAnimationFrame(() => editor.current?.focus());
        return;
      }
      if (!note) return;
      const { html } = await api.post<{ html: string }>("/notes/render", { text: draft.current, title: note.name });
      setPreviewHtml(html);
      setMode("preview");
    },
    toggleLive: () => {
      setLive((on) => {
        void api.put("/state/live_preview", { value: !on }); // shared with the terminal app
        return !on;
      });
    },
    organize: async (path = note?.path) => {
      if (!path) return toast("Open a note to organize first.", { kind: "warning" });
      await saveNow();
      const source = draft.current;
      setOrganize({ path, source, text: null, html: "", busy: true });
      try {
        const r = await runJob<{ text: string }>("/notes/organize", { path });
        const { html } = await api.post<{ html: string }>("/notes/render", { text: r.text, title: "Organized" });
        setOrganize((o) => (o && o.path === path ? { ...o, text: r.text, html, busy: false } : o));
      } catch (err) {
        setOrganize(null);
        toast(errorText(err), { kind: "error", title: "Couldn't organize" });
      }
    },
  };

  const acceptOrganized = () => {
    const v = editor.current?.view();
    if (!organize?.text || !v || note?.path !== organize.path) return;
    // A normal edit, so Ctrl+Z / Undo brings the original back.
    v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: organize.text } });
    void saveNow();
    setOrganize(null);
    toast("Note replaced with the organized version. Ctrl+Z (or ↶) undoes it.", { timeout: 6000 });
  };

  const saveOrganizedAsNew = async () => {
    if (!organize?.text) return;
    const { path } = await api.post<{ path: string }>("/notes/save-copy", { path: organize.path, text: organize.text });
    setOrganize(null);
    await loadTree();
    await openNote(path);
    toast(`Saved as ${path}. Your original note is unchanged.`);
  };

  const studyDone = async (r: { kind: StudyKind; path: string }) => {
    await loadTree();
    toast(`Made ${KIND_LABEL[r.kind]}: ${r.path}`, {
      kind: "success",
      timeout: 12000,
      action: { label: "Open in Study", run: () => navigate({ kind: "study", path: r.path }) },
    });
  };

  // ---- keys -------------------------------------------------------------------------------

  const treeKeys = (e: React.KeyboardEvent) => {
    if (isTyping(e)) return;
    const map: Record<string, () => unknown> = {
      n: actions.newNote,
      f: actions.newFolder,
      r: actions.rename,
      x: actions.remove,
      Delete: actions.remove,
      t: () => setDialog("trash"),
      "/": () => setDialog("search"),
      "#": () => setDialog({ tags: "" }),
      g: () => actions.generate("guide"),
      c: () => actions.generate("cards"),
      s: () => actions.generate("sheet"),
    };
    const run = map[keyOf(e) ?? ""];
    if (run) {
      e.preventDefault();
      e.stopPropagation();
      void run();
    }
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.defaultPrevented) return; // the editor already handled it (its own ctrl+R / ctrl+S)
    const ctrl = e.ctrlKey || e.metaKey;
    const k = e.key.toLowerCase();
    if (ctrl && k === "f") {
      e.preventDefault();
      setDialog("search");
    } else if (ctrl && k === "r" && note) {
      e.preventDefault();
      void actions.togglePreview();
    } else if (ctrl && k === "s") {
      e.preventDefault();
      void saveNow();
    } else if (!isTyping(e) && e.key === "/" && !ctrl) {
      e.preventDefault();
      setDialog("search");
    }
  };

  const run = (cmd: Parameters<EditorHandle["run"]>[0]) => editor.current?.run(cmd);

  return (
    <div className="grid h-full grid-cols-[minmax(240px,20rem)_minmax(0,1fr)] gap-3 p-3" onKeyDown={onKeyDown}>
      <Panel
        label="Folders"
        title="Notes"
        toolbar={
          <Toolbar
            items={[
              ["＋ Note", actions.newNote, "New note in the selected folder (n). Type Sub/Name to make folders too."],
              ["＋ Folder", actions.newFolder, "New folder (f)"],
              ["Rename", actions.rename, "Rename or move: change the folder part to move it (r)"],
              ["Delete", actions.remove, "Move to the Trash (x / Delete)"],
              ["Trash", () => setDialog("trash"), "Restore deleted items (t)"],
              null,
              ["Search", () => setDialog("search"), "Search all notes (/ or ctrl+F)"],
              ["Tags", () => setDialog({ tags: "" }), "Browse #tags (#)"],
              null,
              ["Guide", () => actions.generate("guide"), "Claude makes a study guide from the selected note or folder (g)"],
              ["Cards", () => actions.generate("cards"), "Claude makes flashcards (c)"],
              ["Sheet", () => actions.generate("sheet"), "Claude makes a printable cheat sheet (s)"],
              ["Syllabus", actions.syllabus, "Import a syllabus: dates, tasks and grading"],
            ]}
          />
        }
      >
        <FolderTree
          ref={tree}
          nodes={nodes}
          expanded={expanded}
          selected={selected}
          current={note?.path ?? null}
          onSelect={setSelected}
          onToggle={(p) => setExpanded((s) => {
            const next = new Set(s);
            if (next.has(p)) next.delete(p);
            else next.add(p);
            return next;
          })}
          onOpen={(n) => {
            if (n.type === "note") void openNote(n.path);
            else if (n.type === "folder") setExpanded((s) => new Set(s).add(n.path));
            else void desktop.openPath(vaultPath(n.path)); // not a note: open it with its app
          }}
          onKeyDown={treeKeys}
        />
      </Panel>

      <div className={`grid min-h-0 gap-3 ${organize ? "grid-cols-2" : "grid-cols-1"}`}>
        <Panel
          label="Note"
          title={
            note ? (
              <>
                {note.path.replace(/\.md$/, "")}
                <span className="ml-2 text-[0.75rem] font-normal text-muted">{dirty ? "• editing" : "saved"}</span>
              </>
            ) : "No note open"
          }
          right={note && (
            <Toolbar
              items={[
                [mode === "preview" ? "Edit" : "Preview", actions.togglePreview, "Switch between editing and the rendered view (ctrl+R)"],
                ["Save", () => void saveNow(), "Save now (ctrl+S). Notes also save by themselves."],
                ["Export", () => setDialog("export"), "Save as Word, PDF or a web page"],
                ["Organize", () => void actions.organize(), "Claude tidies up this note; you see it side by side first"],
              ]}
            />
          )}
          toolbar={note && mode === "edit" && (
            <Toolbar
              items={[
                ["↶", () => editor.current?.undo(), "Undo (ctrl+Z)"],
                ["↷", () => editor.current?.redo(), "Redo (ctrl+Y)"],
                null,
                [<b key="b">B</b>, () => run(formatting.toggleWrap("**")), "Bold (ctrl+B)"],
                [<i key="i">I</i>, () => run(formatting.toggleWrap("*")), "Italic (ctrl+I)"],
                ["• List", () => run(formatting.toggleBullets), "Bullet list (ctrl+L)"],
                ["1. List", () => run(formatting.toggleNumbers), "Numbered list"],
                ["→", () => run(formatting.indent), "Indent / nest (Tab)"],
                ["←", () => run(formatting.outdent), "Outdent (shift+Tab)"],
                ["Heading", () => run(formatting.cycleHeading), "Heading: # → ## → ### → none"],
                null,
                [<span key="l" className={live ? "text-accent" : ""}>Live</span>, actions.toggleLive, "Live preview on / off"],
              ]}
            />
          )}
          bodyClass="relative"
        >
          {!note && <Empty>Pick a note on the left, or press n in the tree for a new one.</Empty>}
          <div className={note && mode === "edit" ? "h-full" : "hidden"}>
            <NoteEditor
              ref={editor}
              docKey={docKey}
              text={note?.text ?? ""}
              live={live}
              onChange={onChange}
              onSave={() => void saveNow()}
              onEscape={() => tree.current?.focus()}
              onTogglePreview={() => void actions.togglePreview()}
              openWiki={(t) => void openWiki(t)}
              openUrl={(u) => desktop.openExternal(u)}
            />
          </div>
          {note && mode === "preview" && <HtmlPage html={previewHtml} onWiki={(t) => void openWiki(t)} label="Preview" />}
        </Panel>

        {organize && (
          <Panel
            label="Organized version"
            title="Organized by Claude"
            right={
              <Toolbar
                items={[
                  ["✓ Accept", () => (draft.current !== organize.source ? setConfirmAccept(true) : acceptOrganized()), "Replace your note (Ctrl+Z undoes it)"],
                  ["Save as new", () => void saveOrganizedAsNew(), "Keep your note; save this next to it as “(organized)”"],
                  ["↻ Try again", () => void actions.organize(organize.path), "Ask for another version"],
                  ["✕ Close", () => setOrganize(null), "Discard this version"],
                ]}
              />
            }
            bodyClass="relative"
          >
            {organize.busy ? <Empty>Claude is organizing your note… (about 15–40 seconds)</Empty>
              : <HtmlPage html={organize.html} onWiki={() => {}} label="Organized preview" />}
          </Panel>
        )}
      </div>

      {prompt && (
        <PromptDialog
          title={prompt.kind === "note" ? "New note" : prompt.kind === "folder" ? "New folder" : "Rename or move"}
          label={prompt.kind === "rename" ? "New path (relative to the vault)" : `Name${prompt.folder ? ` (in ${prompt.folder})` : ""}`}
          hint={prompt.kind === "rename" ? "Change the folder part to move it, e.g. Classes/CS201/lec4" : prompt.kind === "note" ? "Type Sub/Name to create folders too." : undefined}
          initial={prompt.initial}
          okLabel={prompt.kind === "rename" ? "Rename" : "Create"}
          onOk={async (v) => {
            try {
              await submitPrompt(prompt, v);
            } catch (err) {
              return errorText(err);
            }
          }}
          onClose={() => setPrompt(null)}
        />
      )}
      {dialog === "search" && <SearchDialog onOpen={(p, l) => void openNote(p, l)} onClose={() => setDialog(null)} />}
      {dialog === "trash" && <TrashDialog onChanged={() => void loadTree()} onClose={() => setDialog(null)} />}
      {dialog === "export" && note && <ExportDialog path={note.path} beforeExport={() => saveNow()} onClose={() => setDialog(null)} />}
      {dialog && typeof dialog === "object" && "tags" in dialog && (
        <TagsDialog initial={dialog.tags} onOpen={(p, l) => void openNote(p, l)} onClose={() => setDialog(null)} />
      )}
      {dialog && typeof dialog === "object" && "generate" in dialog && (
        <GenerateDialog
          request={dialog.generate}
          onStarted={(m) => toast(m, { timeout: 8000 })}
          onDone={(r) => void studyDone(r)}
          onError={(m) => toast(m, { kind: "error", title: "Claude couldn't finish" })}
          onClose={() => setDialog(null)}
        />
      )}
      {syllabus && (
        <SyllabusReviewDialog jobId={syllabus.jobId} plan={syllabus.plan} onDone={() => void loadTree()} onClose={() => setSyllabus(null)} />
      )}
      {confirmAccept && (
        <ChoiceDialog
          title="Replace your note?"
          message="You edited the note while Claude was working. Replace it with Claude's version anyway? (Ctrl+Z undoes it.)"
          choices={[{ label: "Replace", key: "y", run: acceptOrganized }]}
          onClose={() => setConfirmAccept(false)}
        />
      )}
    </div>
  );
}

/** Rendered Markdown in a sandboxed frame (no scripts). [[links]] and web links are handled here. */
export function HtmlPage({ html, onWiki, label }: { html: string; onWiki(target: string): void; label: string }) {
  const frame = useRef<HTMLIFrameElement>(null);
  return (
    <iframe
      ref={frame}
      title={label}
      sandbox="allow-same-origin"
      srcDoc={html}
      className="absolute inset-0 h-full w-full rounded-b-panel bg-white"
      onLoad={() => {
        const doc = frame.current?.contentDocument;
        doc?.addEventListener("click", (e) => {
          const a = (e.target as HTMLElement).closest("a");
          if (!a) return;
          e.preventDefault();
          const href = a.getAttribute("href") ?? "";
          if (href.startsWith("wiki:")) onWiki(decodeURIComponent(href.slice(5)));
          else if (/^https?:\/\//.test(href)) desktop.openExternal(href);
        });
      }}
    />
  );
}

export type { NavTarget };
