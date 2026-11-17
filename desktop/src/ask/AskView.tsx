// The Ask tab: ask questions answered only from your notes (core/ask.py: offline search, then
// Claude). Answers cite sources [n]; clicking one opens the note at that spot.
import { useEffect, useRef, useState } from "react";
import { api, desktop, errorText, waitJob } from "../api";
import { useToast } from "../components/toast";
import { Button, Empty, inputCls, Panel, Toolbar } from "../components/ui";
import { useApp } from "../context";
import type { TreeNode } from "../notes/FolderTree";
import type { Job } from "../types";

interface Source {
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
}

interface Turn {
  question: string;
  answer?: Answer;
  jobId?: string;
  error?: string;
}

export default function AskView({ active }: { active: boolean }) {
  const toast = useToast();
  const { navigate, vaultPath } = useApp();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [scope, setScope] = useState("");
  const [folders, setFolders] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [shown, setShown] = useState<number | null>(null); // which turn's sources are listed
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!active) return;
    void api.get<TreeNode[]>("/notes/tree").then((tree) => {
      const out: string[] = [];
      const walk = (ns: TreeNode[]) => ns.forEach((n) => n.type === "folder" && (out.push(n.path), walk(n.children ?? [])));
      walk(tree);
      setFolders(out);
    });
  }, [active]);
  useEffect(() => end.current?.scrollIntoView({ block: "end" }), [turns]);

  const ask = async () => {
    const q = question.trim();
    if (!q || busy) return;
    setQuestion("");
    setBusy(true);
    const history = turns.filter((t) => t.answer).map((t) => [t.question, t.answer!.text]);
    const index = turns.length;
    setTurns((ts) => [...ts, { question: q }]);
    try {
      const job = await api.post<Job<Answer>>("/ask", { question: q, history, scope });
      const answer = await waitJob(job, 800);
      setTurns((ts) => ts.map((t, i) => (i === index ? { ...t, answer, jobId: job.id } : t)));
      setShown(index);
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

  const openSource = (s: Source) => {
    if (s.kind === "material") void desktop.openPath(vaultPath(s.path));
    else navigate({ kind: "note", path: s.path, line: s.line >= 0 ? s.line : undefined });
  };

  const sources = shown !== null ? turns[shown]?.answer : last?.answer;

  return (
    <div
      className="grid h-full grid-cols-[minmax(0,1fr)_minmax(300px,26rem)] gap-3 p-3"
      onKeyDown={(e) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
          e.preventDefault();
          void save();
        }
      }}
    >
      <Panel
        label="Ask your notes"
        title="Ask your notes"
        right={
          <div className="flex items-center gap-2">
            <select className={`${inputCls} w-56 py-1`} value={scope} onChange={(e) => setScope(e.target.value)} aria-label="Scope" title="Search everything, or one folder">
              <option value="">Everything</option>
              {folders.map((f) => <option key={f} value={f}>{f}</option>)}
            </select>
            <Toolbar
              items={[
                ["Save answer", () => void save(), "Save the last answer as a note in Ask/ (ctrl+S)"],
                ["New chat", () => { setTurns([]); setShown(null); }, "Start over (follow-ups use this conversation)"],
              ]}
            />
          </div>
        }
        bodyClass="flex flex-col"
      >
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-3">
          {turns.length === 0 && (
            <Empty>
              Ask anything about your notes, study guides, cheat sheets, Learn paths and files.
              <br />Answers use only your notes and cite them, like [1].
            </Empty>
          )}
          {turns.map((t, i) => (
            <div key={i} className="space-y-2">
              <div className="ml-auto max-w-[80%] rounded-panel bg-accent/15 px-3 py-2 text-[0.92rem]">{t.question}</div>
              <div
                className={`max-w-[92%] rounded-panel bg-raised px-3 py-2 text-[0.92rem] leading-relaxed whitespace-pre-wrap ${shown === i ? "ring-1 ring-accent/40" : ""}`}
                onClick={() => t.answer && setShown(i)}
              >
                {t.error ? <span className="text-danger">{t.error}</span>
                  : t.answer ? <Cited text={t.answer.text} sources={t.answer.sources} onOpen={openSource} />
                  : <span className="text-muted">Searching your notes and asking Claude…</span>}
              </div>
            </div>
          ))}
          <div ref={end} />
        </div>
        <form className="flex gap-2 border-t border-line p-2" onSubmit={(e) => { e.preventDefault(); void ask(); }}>
          <textarea
            className={`${inputCls} h-16 resize-none`}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void ask();
              }
            }}
            placeholder="Ask a question…  (Enter asks, shift+Enter for a new line)"
            aria-label="Question"
            data-autofocus
          />
          <Button variant="primary" type="submit" disabled={busy || !question.trim()}>Ask</Button>
        </form>
      </Panel>

      <Panel label="Sources" title="Sources" bodyClass="overflow-y-auto px-2 py-1">
        {!sources ? (
          <Empty>The excerpts Claude was given appear here. Cited ones come first.</Empty>
        ) : (
          [...sources.sources]
            .sort((a, b) => Number(sources.cited.includes(b.n)) - Number(sources.cited.includes(a.n)) || a.n - b.n)
            .map((s) => (
              <button key={s.n} onClick={() => openSource(s)} title="Open it at this spot"
                className={`mb-1 block w-full rounded-md px-2 py-1.5 text-left text-[0.85rem] hover:bg-raised ${sources.cited.includes(s.n) ? "" : "opacity-60"}`}>
                <div><span className="font-mono text-accent">[{s.n}]</span> <span className="font-medium">{s.label}</span></div>
                <div className="line-clamp-2 text-[0.8rem] text-muted">{s.text}</div>
              </button>
            ))
        )}
      </Panel>
    </div>
  );
}

/** The answer with its [n] citations as links to the source. */
function Cited({ text, sources, onOpen }: { text: string; sources: Source[]; onOpen(s: Source): void }) {
  const parts = text.split(/(\[\d+\])/g);
  return (
    <>
      {parts.map((p, i) => {
        const m = /^\[(\d+)\]$/.exec(p);
        const s = m ? sources[Number(m[1]) - 1] : undefined;
        return s ? (
          <button key={i} className="mx-0.5 font-mono text-[0.8rem] text-accent hover:underline" title={s.label} onClick={() => onOpen(s)}>
            {p}
          </button>
        ) : (
          <span key={i}>{p.replace(/\*\*(.+?)\*\*/g, "$1")}</span>
        );
      })}
    </>
  );
}
