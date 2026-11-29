// Ask your notes, as a chat in the Notes tab: a side panel next to the note, or expanded to fill
// the tab. Answers come only from your notes (core/ask.py: offline search, then Claude) and cite
// sources [n]; clicking one opens the note at that spot.
// What it searches (the scope) follows the open note's folder until you pick folders in
// ⋯ → Search in…, or ask Claude to search somewhere else ("search all my notes").
import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorText, waitJob } from "../api";
import { useToast } from "../components/toast";
import Markdown from "../components/Markdown";
import { Menu } from "../components/Menu";
import { Button, Dialog, Empty, inputCls, Panel } from "../components/ui";
import { useApp } from "../context";
import { flattenTree, type Job, type TreeNode } from "../types";

export interface Source {
  n: number;
  path: string;
  rel: string;
  title: string;
  line: number;
  kind: string;
  label: string;
  text: string;
}

interface Answer {
  text: string;
  cited: number[];
  sources: Source[];
  scope: string[] | null; // Claude changed what's searched ([] = all notes)
}

interface Turn {
  question: string;
  answer?: Answer;
  jobId?: string;
  error?: string;
}

/** "follow" = the open note's folder; otherwise these folders ([] = all notes). */
type Scope = { follow: true } | { follow: false; folders: string[] };

export const ASK_SCOPE_KEY = "desktop.ask_scope"; // the default: "note" (its folder) or "all"

const scopeLabel = (folders: string[]) =>
  folders.length === 0 ? "All notes" : folders.length === 1 ? folders[0] : `${folders[0]} + ${folders.length - 1} more`;

export default function AskPanel({ mode, noteFolder, onMode, onOpenSource }: {
  mode: "side" | "full" | "closed";
  noteFolder: string; // the open note's folder ("" = top level / no note)
  onMode(mode: "side" | "full" | "closed"): void;
  onOpenSource(s: Source): void;
}) {
  const toast = useToast();
  const { state, navigate } = useApp();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [scope, setScope] = useState<Scope>(() => (state[ASK_SCOPE_KEY] === "all" ? { follow: false, folders: [] } : { follow: true }));
  const [picking, setPicking] = useState(false);
  const [shown, setShown] = useState<number | null>(null); // which answer's sources the side list shows
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  const folders = scope.follow ? (noteFolder ? [noteFolder] : []) : scope.folders;

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" }); // (braces: it returns a Promise in newer Chromium)
  }, [turns]);
  useEffect(() => {
    if (mode !== "closed") requestAnimationFrame(() => input.current?.focus());
  }, [mode]);

  const ask = async () => {
    const q = question.trim();
    if (!q || busy) return;
    setQuestion("");
    setBusy(true);
    const history = turns.filter((t) => t.answer).map((t) => [t.question, t.answer!.text]);
    const index = turns.length;
    setTurns((ts) => [...ts, { question: q }]);
    try {
      const job = await api.post<Job<Answer>>("/ask", { question: q, history, scope: folders });
      const answer = await waitJob(job, 800);
      setTurns((ts) => ts.map((t, i) => (i === index ? { ...t, answer, jobId: job.id } : t)));
      setShown(index);
      if (answer.scope) setScope({ follow: false, folders: answer.scope }); // Claude switched folders
    } catch (err) {
      setTurns((ts) => ts.map((t, i) => (i === index ? { ...t, error: errorText(err) } : t)));
    } finally {
      setBusy(false);
    }
  };

  const last = [...turns].reverse().find((t) => t.answer && t.jobId);
  const save = async () => {
    if (!last?.jobId) return toast("Ask something first.", { kind: "warning" });
    try {
      const { path } = await api.post<{ path: string }>("/ask/save", { job_id: last.jobId });
      toast(`Saved as ${path}`, { kind: "success", action: { label: "Open", run: () => navigate({ kind: "note", path }) } });
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  };
  const newChat = () => {
    setTurns([]);
    setShown(null);
    input.current?.focus();
  };

  const full = mode === "full";
  const sources = shown !== null ? turns[shown]?.answer : last?.answer;

  const chat = (
    <Panel
      label="Ask your notes"
      title="Ask your notes"
      className="min-w-0"
      right={
        <div className="flex items-center gap-0.5">
          <button className="rounded-md px-2 py-0.5 text-muted hover:bg-raised hover:text-fg" onClick={() => onMode(full ? "side" : "full")}
            title={full ? "Back to the side panel (Esc)" : "Expand to the whole tab"} aria-label={full ? "Shrink to the side" : "Expand"}>
            {full ? "⤡" : "⤢"}
          </button>
          <Menu
            label="⋯"
            title="Ask options"
            items={[
              { label: "Search in…", run: () => setPicking(true), hint: scopeLabel(folders) },
              { label: "Save answer as a note", run: () => void save(), hint: "Ctrl+S", disabled: !last },
              { label: "New chat", run: newChat, disabled: !turns.length },
              null,
              { label: full ? "Shrink to the side" : "Expand to the whole tab", run: () => onMode(full ? "side" : "full") },
              { label: "Close", run: () => onMode("closed"), hint: "Ctrl+J" },
            ]}
          />
          <button className="rounded-md px-2 py-0.5 text-muted hover:bg-raised hover:text-fg" onClick={() => onMode("closed")} title="Close (Ctrl+J)" aria-label="Close Ask">
            ✕
          </button>
        </div>
      }
      bodyClass="flex flex-col"
      onKeyDown={(e) => {
        const ctrl = e.ctrlKey || e.metaKey;
        if (ctrl && e.key.toLowerCase() === "s") {
          e.preventDefault();
          e.stopPropagation();
          void save();
        } else if (e.key === "Escape" && full && !document.querySelector("[role=dialog], [role=menu]")) {
          e.preventDefault();
          onMode("side");
        }
      }}
    >
      <button
        onClick={() => setPicking(true)}
        title="What Ask searches. Click to change it, or just ask, e.g. “search all my notes”."
        className="mx-3 mb-1 flex items-center gap-1.5 self-start rounded-full border border-line px-2.5 py-0.5 text-[0.78rem] text-muted hover:border-accent hover:text-fg"
      >
        <span aria-hidden>🔎</span>
        <span>Searching: <b className="font-medium text-fg">{scopeLabel(folders)}</b>{scope.follow && " (this note's folder)"}</span>
      </button>
      <div className={`min-h-0 flex-1 space-y-4 overflow-y-auto py-3 ${full ? "px-6" : "px-3"}`}>
        {turns.length === 0 && (
          <Empty>
            Ask anything about your notes, study guides, cheat sheets, Learn paths and files.
            <br />Answers use only your notes and cite them, like [1].
          </Empty>
        )}
        {turns.map((t, i) => (
          <div key={i} className="space-y-2">
            <div className="ml-auto w-fit max-w-[85%] rounded-panel bg-accent/15 px-3 py-2 text-[0.92rem]">{t.question}</div>
            <div
              className={`max-w-[95%] rounded-panel bg-raised px-3 py-2 text-[0.92rem] ${full && shown === i ? "ring-1 ring-accent/40" : ""}`}
              onClick={() => t.answer && setShown(i)}
            >
              {t.answer?.scope && (
                <div className="mb-1.5 text-[0.78rem] text-muted">🔎 Now searching: {scopeLabel(t.answer.scope)}</div>
              )}
              {t.error ? <span className="text-danger">{t.error}</span>
                : t.answer ? <AnswerText answer={t.answer} onOpen={onOpenSource} />
                : <span className="text-muted">Searching your notes and asking Claude…</span>}
              {t.answer && !full && t.answer.sources.length > 0 && (
                <details className="mt-2 text-[0.82rem]">
                  <summary className="cursor-pointer text-muted">Sources ({t.answer.cited.length} cited)</summary>
                  <SourceList answer={t.answer} onOpen={onOpenSource} />
                </details>
              )}
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t border-line p-2" onSubmit={(e) => { e.preventDefault(); void ask(); }}>
        <textarea
          ref={input}
          className={`${inputCls} h-16 resize-none`}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void ask();
            }
          }}
          placeholder="Ask about your notes…  (Enter asks)"
          aria-label="Question"
        />
        <Button variant="primary" type="submit" disabled={busy || !question.trim()}>Ask</Button>
      </form>
    </Panel>
  );

  return (
    <>
      {full ? (
        <div className="grid h-full min-h-0 grid-cols-[minmax(0,1fr)_minmax(280px,24rem)] gap-3">
          {chat}
          <Panel label="Sources" title="Sources" bodyClass="overflow-y-auto px-2 py-1">
            {sources ? <SourceList answer={sources} onOpen={onOpenSource} />
              : <Empty>The excerpts Claude was given appear here. Cited ones come first.</Empty>}
          </Panel>
        </div>
      ) : chat}
      {picking && (
        <ScopeDialog
          scope={scope}
          noteFolder={noteFolder}
          onPick={(s) => setScope(s)}
          onClose={() => {
            setPicking(false);
            input.current?.focus();
          }}
        />
      )}
    </>
  );
}

function SourceList({ answer, onOpen }: { answer: Answer; onOpen(s: Source): void }) {
  return (
    <>
      {[...answer.sources]
        .sort((a, b) => Number(answer.cited.includes(b.n)) - Number(answer.cited.includes(a.n)) || a.n - b.n)
        .map((s) => (
          <button key={s.n} onClick={() => onOpen(s)} title="Open it at this spot"
            className={`mb-1 block w-full rounded-md px-2 py-1.5 text-left text-[0.85rem] hover:bg-bg ${answer.cited.includes(s.n) ? "" : "opacity-60"}`}>
            <div><span className="font-mono text-accent">[{s.n}]</span> <span className="font-medium">{s.label}</span></div>
            <div className="line-clamp-2 text-[0.8rem] text-muted">{s.text}</div>
          </button>
        ))}
    </>
  );
}

/** An answer in Markdown; its [n] citations open the source. */
function AnswerText({ answer, onOpen }: { answer: Answer; onOpen(s: Source): void }) {
  const onCite = useCallback((n: number) => {
    const s = answer.sources[n - 1];
    if (s) onOpen(s);
  }, [answer, onOpen]);
  return <Markdown text={answer.text} onCite={onCite} />;
}

/** Search in…: the open note's folder, all notes, or the folders you tick. */
function ScopeDialog({ scope, noteFolder, onPick, onClose }: {
  scope: Scope;
  noteFolder: string;
  onPick(s: Scope): void;
  onClose(): void;
}) {
  const [all, setAll] = useState<{ path: string; depth: number }[]>([]);
  const [choice, setChoice] = useState<"follow" | "all" | "pick">(scope.follow ? "follow" : scope.folders.length ? "pick" : "all");
  const [ticked, setTicked] = useState<Set<string>>(new Set(scope.follow ? [] : scope.folders));

  useEffect(() => {
    void api.get<TreeNode[]>("/notes/tree").then((tree) =>
      setAll(flattenTree(tree).filter((n) => n.type === "folder").map((n) => ({ path: n.path, depth: n.path.split("/").length - 1 }))));
  }, []);

  const tick = (path: string) => {
    setChoice("pick");
    setTicked((t) => {
      const next = new Set(t);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  };
  const ok = () => {
    if (choice === "follow") onPick({ follow: true });
    else onPick({ follow: false, folders: choice === "all" ? [] : [...ticked] });
    onClose();
  };
  const radio = (value: typeof choice, label: string, hint: string) => (
    <label className="flex cursor-pointer items-start gap-2 py-1">
      <input type="radio" name="scope" className="mt-1" checked={choice === value} onChange={() => setChoice(value)} />
      <span>
        <span className="font-medium">{label}</span>
        <span className="block text-[0.8rem] text-muted">{hint}</span>
      </span>
    </label>
  );

  return (
    <Dialog
      title="Search in"
      onClose={onClose}
      width="max-w-lg"
      footer={
        <>
          <Button variant="primary" onClick={ok} disabled={choice === "pick" && ticked.size === 0}>Search these</Button>
          <Button onClick={onClose}>Cancel</Button>
        </>
      }
    >
      <fieldset className="text-[0.9rem]" onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), ok())}>
        <legend className="sr-only">What Ask searches</legend>
        {radio("follow", "The open note's folder", noteFolder ? `Now: ${noteFolder}. It changes as you open other notes.` : "No note in a folder is open, so: all notes.")}
        {radio("all", "All notes", "Everything in the vault: notes, study guides, sheets, Learn paths and files.")}
        {radio("pick", "Choose folders", "Tick one or more below (each includes its subfolders).")}
        <div role="group" aria-label="Folders" className="mt-1 max-h-72 overflow-y-auto rounded-md border border-line p-1.5">
          {all.length === 0 && <div className="p-2 text-[0.85rem] text-muted">No folders yet.</div>}
          {all.map((f) => (
            <label key={f.path} className="flex cursor-pointer items-center gap-2 rounded px-1 py-0.5 hover:bg-raised" style={{ paddingLeft: `${f.depth * 1.1 + 0.25}rem` }}>
              <input type="checkbox" checked={ticked.has(f.path)} onChange={() => tick(f.path)} />
              <span className="truncate">{f.path.split("/").pop()}</span>
            </label>
          ))}
        </div>
        <p className="mt-2 text-[0.78rem] text-muted">You can also just ask: “search all my notes” or “look in Biology too”.</p>
      </fieldset>
    </Dialog>
  );
}
