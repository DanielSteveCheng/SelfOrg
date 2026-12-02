// The Notes tab: folder tree, the editor (live preview, autosave), Preview, and the Notes
// windows (search, tags, trash, export, Organize, study material, syllabus).
import { forwardRef, type Ref, useCallback, useEffect, useImperativeHandle, useRef, useState } from "react";
import { api, ApiError, desktop, errorText, pageUrl } from "../api";
import { useToast } from "../components/toast";
import { ChoiceDialog, Empty, Panel, PromptDialog, Toolbar } from "../components/ui";
import { type TabHandle, useApp } from "../context";
import GenerateDialog, { type GenerateRequest, KIND_LABEL, type StudyKind } from "../study/GenerateDialog";
import { handleKeys, isTyping, useLatest, useLoad, useOnFocus } from "../util";
import { useAutosave } from "./useAutosave";
import { useClaudeNotes } from "./useClaudeNotes";
import { type RecordingSession, useRecording } from "./useRecording";
import * as formatting from "./commands";
import NoteEditor, { type EditorHandle } from "./NoteEditor";
import { ExportDialog, SearchDialog, TagsDialog, TrashDialog } from "./dialogs";
import FolderTree, { findNode, type TreeHandle } from "./FolderTree";
import type { TreeNode } from "../types";
import { readSyllabus, SyllabusReviewDialog } from "../syllabus/SyllabusDialog";
import AskPanel, { type Source } from "./AskPanel";
import { FoundItems } from "./FoundItems";
import type { NoteFile } from "../types";

type Prompt = { kind: "note" | "folder" | "rename"; initial: string; folder: string; target?: string };

const parentOf = (p: string) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "");

function NotesView(_props: object, ref: Ref<TabHandle>) {
  const toast = useToast();
  const { state, navigate, vaultPath } = useApp();
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<string | null>(null);
  const [note, setNote] = useState<NoteFile | null>(null);
  const [docKey, setDocKey] = useState("");
  const [mode, setMode] = useState<"edit" | "preview">("edit");
  const [previewHtml, setPreviewHtml] = useState("");
  const [live, setLive] = useState(state.live_preview !== false);
  const [prompt, setPrompt] = useState<Prompt | null>(null);
  const [dialog, setDialog] = useState<null | "search" | "trash" | "export" | { tags: string } | { generate: GenerateRequest }>(null);
  const [syllabus, setSyllabus] = useState<{ jobId: string; plan: Parameters<typeof SyllabusReviewDialog>[0]["plan"] } | null>(null);
  const recorder = useRef<RecordingSession | null>(null); // a recording in progress (see useRecording)
  const [confirmAccept, setConfirmAccept] = useState(false);
  const [ask, setAsk] = useState<"closed" | "side" | "full">("closed"); // the Ask chat (bubble, bottom right)

  const editor = useRef<EditorHandle>(null);
  const tree = useRef<TreeHandle>(null);
  const noteRef = useLatest<NoteFile | null>(note);
  const pendingLine = useRef<number | null>(null);
  const focusOnLoad = useRef(false); // a brand-new note: start typing right away

  const fetchTree = useCallback(() => api.get<TreeNode[]>("/notes/tree"), []);
  const treeLoad = useLoad(fetchTree, (err) => toast(errorText(err), { kind: "error", title: "Couldn't read the vault" }));
  const nodes = treeLoad.data ?? [];
  const loadTree = treeLoad.reload;

  // ---- saving (see useAutosave) -----------------------------------------------------------

  const { dirty, draft, saved, saveNow, onChange, loaded } = useAutosave({ noteRef, setNote, onSyncedCopy: loadTree });

  // ---- opening ---------------------------------------------------------------------------

  const expandTo = (path: string) =>
    setExpanded((s) => {
      const next = new Set(s);
      const parts = path.split("/");
      for (let i = 1; i < parts.length; i++) next.add(parts.slice(0, i).join("/"));
      return next;
    });

  const openNote = useCallback(async (path: string, line?: number) => {
    if (recorder.current && path !== recorder.current.note) {
      toast("Stop the recording first: the live transcript goes into this note.", { kind: "warning" });
      return;
    }
    await saveNow();
    try {
      const file = await api.get<NoteFile>(`/notes/file?path=${encodeURIComponent(path)}`);
      loaded(file.text);
      setNote(file);
      setMode("edit");
      setSelected(path);
      expandTo(path);
      pendingLine.current = line ?? null;
      setDocKey(`${path}:${Date.now()}`);
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  }, [saveNow, toast, loaded]);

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

  // Other tabs open notes and tags here (weekly review, Ask citations, Map, ...): App's navigate().
  useImperativeHandle(ref, () => ({
    open(target) {
      if (target.kind === "note") void openNote(target.path, target.line);
      else if (target.kind === "tag") setDialog({ tags: target.tag });
    },
  }), [openNote]);

  // Picked up changes from other computers when the window comes back (if nothing unsaved).
  useOnFocus(async () => {
    void loadTree();
    const n = noteRef.current;
    if (!n || draft.current !== saved.current) return;
    try {
      const file = await api.get<NoteFile>(`/notes/file?path=${encodeURIComponent(n.path)}`);
      if (file.version !== n.version && file.text !== saved.current) {
        loaded(file.text);
        setNote(file);
        setDocKey(`${n.path}:${Date.now()}`);
      }
    } catch {
      /* deleted elsewhere: keep what's on screen; saving recreates it */
    }
  });

  const closeNote = () => {
    setNote(null);
    loaded("");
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
  /** New notes and folders go in the highlighted folder (or next to the highlighted note);
   * with nothing highlighted (click the empty space below the tree, or Esc) at the top level. */
  const folderForNew = () => {
    const t = selected ? findNode(nodes, selected) : null;
    if (!t) return "";
    return t.type === "folder" ? t.path : parentOf(t.path);
  };

  /** Rename or move `from` to `to` (relative to the vault), keeping the open note open. */
  // Recording: the live transcript goes into the open note (or a new "Recording …" note).
  const recording = useRecording({
    sessionRef: recorder, editor, noteRef, saveNow,
    ensureNote: async () => {
      if (noteRef.current) return noteRef.current;
      const d = new Date();
      const name = `Recording ${d.toISOString().slice(0, 10)} ${String(d.getHours()).padStart(2, "0")}${String(d.getMinutes()).padStart(2, "0")}`;
      const file = await api.post<NoteFile>("/notes/note", { folder: folderForNew(), name });
      await loadTree();
      await openNote(file.path);
      return file;
    },
    onSaved: (blockId) => recordingSaved(blockId),
  });
  const { rec, player, playAt, audioEl } = recording;

  // Claude: Organize, notes from a recording, Found prompts, the study guide (see useClaudeNotes).
  const claudeNotes = useClaudeNotes({ noteRef, draft, editor, saveNow, loadTree, openNote });
  const { organize, setOrganize, found, setFound, acceptOrganized, saveOrganizedAsNew } = claudeNotes;

  const move = async (from: string, to: string) => {
    await saveNow();
    const { path } = await api.post<{ path: string }>("/notes/rename", { path: from, new_path: to });
    await loadTree();
    setSelected(path);
    expandTo(path);
    const n = noteRef.current;
    if (n && (n.path === from || n.path.startsWith(from + "/"))) {
      const moved = path + n.path.slice(from.length);
      setNote({ ...n, path: moved, name: moved.split("/").pop()! });
    }
    return path;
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
      await move(p.target, value);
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
    record: recording.toggle,
    cleanup: claudeNotes.cleanup,
    organize: claudeNotes.organizeNote,
  };

  function recordingSaved(blockId: string) {
    void loadTree();
    toast("Recording saved with its transcript.", {
      kind: "success", timeout: 12000,
      action: { label: "Notes with Claude", run: () => void actions.cleanup(blockId) },
    });
  }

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
    handleKeys(e, map);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.defaultPrevented) return; // the editor already handled it (its own ctrl+R / ctrl+S)
    const ctrl = e.ctrlKey || e.metaKey;
    const k = e.key.toLowerCase();
    if (ctrl && !e.shiftKey && k === "j") {
      e.preventDefault();
      setAsk((a) => (a === "closed" ? "side" : "closed"));
      if (ask !== "closed") requestAnimationFrame(() => (note ? editor.current?.focus() : tree.current?.focus()));
      return;
    }
    if (ctrl && e.shiftKey && k === "m") {
      e.preventDefault();
      return actions.record();
    }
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

  const openSource = useCallback((s: Source) => {
    if (s.kind === "material") return void desktop.openPath(vaultPath(s.path)); // slides / PDFs open in their app
    setAsk((a) => (a === "full" ? "side" : a)); // show the note next to the chat
    void openNote(s.path, s.line >= 0 ? s.line : undefined);
  }, [openNote, vaultPath]);

  const cols = ask === "full" ? "grid-cols-1"
    : ask === "side" ? "grid-cols-[minmax(200px,17rem)_minmax(0,1fr)_minmax(300px,26rem)]"
    : "grid-cols-[minmax(240px,20rem)_minmax(0,1fr)]";

  return (
    <div className={`relative grid h-full gap-3 p-3 ${cols}`} onKeyDown={onKeyDown}>
      <Panel
        className={ask === "full" ? "hidden" : ""}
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
          onDeselect={() => setSelected(null)}
          onMove={async (from, folder) => {
            const name = from.split("/").pop()!;
            try {
              const path = await move(from, folder ? `${folder}/${name}` : name);
              toast(`Moved to ${path}`, {
                action: { label: "Undo", run: async () => { await move(path, from).catch((e) => toast(errorText(e), { kind: "error" })); } },
              });
            } catch (e) {
              toast(errorText(e), { kind: "error" });
            }
          }}
        />
      </Panel>

      <div className={`grid min-h-0 gap-3 ${organize || found ? "grid-cols-2" : "grid-cols-1"} ${ask === "full" ? "hidden" : ""}`}>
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
                [<span key="r" className={rec ? "text-danger" : ""}>{rec ? "■ Stop" : "🎙 Record"}</span>, actions.record,
                  rec ? "Stop recording (ctrl+shift+M)" : "Record from the microphone with a live transcript (ctrl+shift+M)"],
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
          bodyClass="relative flex flex-col"
        >
          {rec && (
            <div role="status" aria-label="Recording" className="flex items-center gap-3 border-b border-line bg-danger/10 px-3 py-1.5 text-[0.85rem]">
              <span className={`h-2.5 w-2.5 rounded-full bg-danger ${rec.blockId ? "animate-pulse" : "opacity-40"}`} />
              <span className="font-mono">{`${Math.floor(rec.seconds / 60)}:${String(Math.floor(rec.seconds % 60)).padStart(2, "0")}`}</span>
              <span className="h-1.5 w-24 overflow-hidden rounded bg-bg" title="Microphone level">
                <span className="block h-full bg-danger transition-[width] duration-150" style={{ width: `${Math.round(rec.level * 100)}%` }} />
              </span>
              <span className="text-muted">{rec.status}{rec.waiting > 1 ? ` · transcribing (${rec.waiting} pieces waiting)` : ""}</span>
              <button className="ml-auto rounded-md bg-danger px-2.5 py-0.5 text-on-accent hover:opacity-90" onClick={actions.record} title="Stop recording (ctrl+shift+M)">
                ■ Stop
              </button>
            </div>
          )}
          {!note && <Empty>Pick a note on the left, or press n in the tree for a new one. 🎙 Record starts a new note if none is open.</Empty>}
          <div className={note && mode === "edit" ? "min-h-0 flex-1" : "hidden"}>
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
              playAt={playAt}
              cleanup={(id) => void actions.cleanup(id)}
            />
          </div>
          {note && mode === "preview" && <HtmlPage html={previewHtml} onWiki={(t) => void openWiki(t)} label="Preview" />}
          {player && (
            <div className="flex items-center gap-2 border-t border-line px-3 py-1.5">
              <span className="max-w-60 truncate text-[0.8rem] text-muted" title={player.path}>🎧 {player.path.split("/").pop()}</span>
              <audio ref={audioEl} controls src={pageUrl(`/audio?path=${encodeURIComponent(player.path)}`)} className="h-8 flex-1" aria-label="Recording player" />
              <button className="text-muted hover:text-fg" title="Close the player" onClick={recording.closePlayer}>✕</button>
            </div>
          )}
        </Panel>

        {(organize || found) && (
        <div className="flex min-h-0 min-w-0 flex-col gap-3">
        {found && (
          <Panel
            label="To schedule"
            title="Found in the recording"
            className={organize ? "max-h-[50%] shrink-0" : "flex-1"}
            right={<Toolbar items={[["✕ Close", () => setFound(null), "Hide these (nothing more is added)"]]} />}
            bodyClass="overflow-auto"
          >
            <FoundItems
              key={`${found.path}#${found.blockId}#${found.n}`}
              items={found.items}
              onDone={() => setFound(null)}
              onPlay={(t) => {
                if (noteRef.current?.path !== found.path) return toast("Open the note to play its recording.", { kind: "warning" });
                const p = t.replace(/[[\]]/g, "").split(":").map(Number);
                playAt(found.audio, p.reduce((s, x) => s * 60 + x, 0));
              }}
            />
          </Panel>
        )}
        {organize && (
          <Panel
            label="Organized version"
            className="flex-1"
            title={organize.blockId ? "Notes from the recording" : "Organized by Claude"}
            right={
              <Toolbar
                items={[
                  organize.blockId
                    ? ["✓ Insert below the transcript", acceptOrganized, "Add these notes under the transcript (Ctrl+Z undoes it)"]
                    : ["✓ Accept", () => (draft.current !== organize.source ? setConfirmAccept(true) : acceptOrganized()), "Replace your note (Ctrl+Z undoes it)"],
                  ["Save as new", () => void saveOrganizedAsNew(), organize.blockId ? "Save them as a separate note, “(notes)”" : "Keep your note; save this next to it as “(organized)”"],
                  ["↻ Try again", () => void (organize.blockId ? actions.cleanup(organize.blockId, true) : actions.organize(organize.path)), "Ask for another version"],
                  ["✕ Close", () => setOrganize(null), "Discard this version"],
                ]}
              />
            }
            bodyClass="relative"
          >
            {organize.busy ? <Empty>{organize.blockId ? "Claude is writing notes from the transcript… (about 20–60 seconds)" : "Claude is organizing your note… (about 15–40 seconds)"}</Empty>
              : <HtmlPage html={organize.html} onWiki={() => {}} label="Organized preview" />}
          </Panel>
        )}
        </div>
        )}
      </div>

      <div className={ask === "closed" ? "hidden" : "flex min-h-0 min-w-0 flex-col *:flex-1"}>
        <AskPanel
          mode={ask}
          noteFolder={note ? parentOf(note.path) : ""}
          onMode={(m) => {
            setAsk(m);
            if (m === "closed") requestAnimationFrame(() => (note ? editor.current?.focus() : tree.current?.focus()));
          }}
          onOpenSource={openSource}
        />
      </div>
      {ask === "closed" && (
        <button
          onClick={() => setAsk("side")}
          title="Ask your notes (Ctrl+J)"
          aria-label="Ask your notes"
          className="absolute right-6 bottom-6 z-20 flex h-12 w-12 items-center justify-center rounded-full bg-accent text-on-accent shadow-lg shadow-black/30 transition-transform hover:scale-105 focus-visible:ring-2 focus-visible:ring-fg"
        >
          <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            {/* a round bubble centered in the button (12, 11.5), a small tail at the lower left, and three dots in its middle */}
            <path d="M20 11.5A8 8 0 0 1 8.3 18.6L4.5 20l.57-4.5A8 8 0 1 1 20 11.5Z" />
            <path d="M8.5 11.5h.01M12 11.5h.01M15.5 11.5h.01" strokeWidth="2.6" />
          </svg>
        </button>
      )}

      {prompt && (
        <PromptDialog
          title={prompt.kind === "note" ? "New note" : prompt.kind === "folder" ? "New folder" : "Rename or move"}
          label={prompt.kind === "rename" ? "New path (relative to the vault)" : `Name (in ${prompt.folder || "the top level"})`}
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
function HtmlPage({ html, onWiki, label }: { html: string; onWiki(target: string): void; label: string }) {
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

export default forwardRef(NotesView);
