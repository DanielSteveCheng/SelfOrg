// The Learn tab: learning paths with checkable steps, a tutor chat that knows the path (and
// your files), materials, and "Export skill" for Claude Code. core/learn.py does the work.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, desktop, errorText, runJob } from "../api";
import { useToast } from "../components/toast";
import { Button, ChoiceDialog, Dialog, Empty, Field, inputCls, Panel, Toolbar } from "../components/ui";
import { type NavTarget, useApp } from "../context";
import { isTyping, keyOf } from "../util";

interface Summary {
  name: string;
  done: number;
  total: number;
  materials: number;
}

interface Topic extends Summary {
  path: string;
  text: string;
  version: string;
  chat: { role: "you" | "tutor"; text: string }[];
  files: { name: string; path: string; abs: string; size: number }[];
}

const SUPPORTED = ["pdf", "pptx", "docx", "txt", "md", "markdown", "csv"];

export default function LearnView({ request, active }: { request: (NavTarget & { n: number }) | null; active: boolean }) {
  const toast = useToast();
  const { navigate } = useApp();
  const [topics, setTopics] = useState<Summary[] | null>(null);
  const [sel, setSel] = useState(0);
  const [topic, setTopic] = useState<Topic | null>(null);
  const [question, setQuestion] = useState("");
  const [thinking, setThinking] = useState(false);
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState("");
  const chatEnd = useRef<HTMLDivElement>(null);
  const want = useRef<string | null>(null);

  const loadTopics = useCallback(async () => {
    const list = await api.get<Summary[]>("/learn/topics");
    setTopics(list);
    if (want.current) {
      const i = list.findIndex((t) => t.name === want.current);
      if (i >= 0) setSel(i);
      want.current = null;
    }
    return list;
  }, []);

  useEffect(() => {
    if (active) void loadTopics();
  }, [active, loadTopics]);

  useEffect(() => {
    if (request?.kind === "learn") {
      want.current = request.name;
      void loadTopics();
    }
  }, [request, loadTopics]);

  const name = topics?.[sel]?.name;
  const loadTopic = useCallback(async () => {
    if (!name) return setTopic(null);
    try {
      setTopic(await api.get<Topic>(`/learn/topics/${encodeURIComponent(name)}`));
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  }, [name, toast]);
  useEffect(() => void loadTopic(), [loadTopic]);
  useEffect(() => chatEnd.current?.scrollIntoView({ block: "end" }), [topic?.chat.length, thinking]);

  const url = (n: string) => `/learn/topics/${encodeURIComponent(n)}`;

  /** Tick / untick a step in path.md (line index in the text). */
  const toggleStep = async (lineIndex: number) => {
    if (!topic) return;
    const lines = topic.text.split("\n");
    lines[lineIndex] = lines[lineIndex].replace(/\[( |x|X)\]/, (m) => (m === "[ ]" ? "[x]" : "[ ]"));
    const text = lines.join("\n");
    setTopic({ ...topic, text });
    try {
      const r = await api.put<Summary & { version: string }>(`${url(topic.name)}/path`, { text, version: topic.version });
      setTopic((t) => (t ? { ...t, version: r.version, done: r.done, total: r.total } : t));
      setTopics((ts) => ts?.map((x) => (x.name === topic.name ? { ...x, done: r.done, total: r.total } : x)) ?? ts);
    } catch (err) {
      toast(err instanceof ApiError && err.status === 409 ? "The path changed somewhere else; reloaded it." : errorText(err), { kind: "warning" });
      void loadTopic();
    }
  };

  const ask = async () => {
    const q = question.trim();
    if (!topic || !q || thinking) return;
    setQuestion("");
    setTopic({ ...topic, chat: [...topic.chat, { role: "you", text: q }] });
    setThinking(true);
    try {
      await runJob(`${url(topic.name)}/ask`, { question: q });
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "The tutor didn't answer" });
    } finally {
      setThinking(false);
      void loadTopic();
    }
  };

  const addFiles = async (paths: string[]) => {
    if (!topic || !paths.length) return;
    const r = await api.post<{ added: string[]; errors: Record<string, string> }>(`${url(topic.name)}/materials`, { paths });
    if (r.added.length) toast(`Added ${r.added.join(", ")}. Click Rebuild path to build the path around them.`, { kind: "success", timeout: 8000 });
    for (const [file, err] of Object.entries(r.errors)) toast(`${file}: ${err}`, { kind: "error" });
    void loadTopic();
    void loadTopics();
  };

  const actions = {
    open: () => topic && navigate({ kind: "note", path: topic.path }),
    exportSkill: async () => {
      if (!topic) return;
      const r = await api.post<{ folder: string }>(`${url(topic.name)}/export-skill`);
      toast(`Saved as a Claude Code skill in ${r.folder}. Ask Claude Code to continue your ${topic.name} lessons.`, { kind: "success", timeout: 10000 });
    },
    rebuild: async () => {
      if (!topic) return;
      setBusy("Rebuilding the path around your files… (about 30–60 seconds)");
      try {
        await runJob(`${url(topic.name)}/rebuild`);
        toast("Path rebuilt. The old one is saved as “path (before rebuild).md”.", { kind: "success" });
        void loadTopic();
      } catch (err) {
        toast(errorText(err), { kind: "error" });
      } finally {
        setBusy("");
      }
    },
    remove: async () => {
      if (!topic) return;
      await api.post("/notes/trash", { path: topic.path.replace(/\/path\.md$/, "") });
      toast(`Moved ${topic.name} to the Trash.`);
      setSel(0);
      void loadTopics();
    },
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (isTyping(e)) return;
    const map: Record<string, () => unknown> = {
      ArrowDown: () => setSel((s) => Math.min(s + 1, (topics?.length ?? 1) - 1)),
      ArrowUp: () => setSel((s) => Math.max(s - 1, 0)),
      n: () => setCreating(true),
      o: actions.open,
      e: actions.exportSkill,
      d: () => topic && setDeleting(true),
      Delete: () => topic && setDeleting(true),
    };
    const run = map[keyOf(e) ?? ""];
    if (run) {
      e.preventDefault();
      e.stopPropagation();
      void run();
    }
  };

  return (
    <div className="grid h-full grid-cols-[minmax(220px,17rem)_minmax(0,1fr)_minmax(320px,28rem)] gap-3 p-3" onKeyDown={onKeyDown}>
      <Panel
        label="Skills"
        title="Learn"
        toolbar={
          <Toolbar
            items={[
              ["＋ New skill", () => setCreating(true), "Build a new learning path (n)"],
              ["Open path", actions.open, "Open the path in Notes (o)"],
              ["Export skill", () => void actions.exportSkill(), "Make this tutor a Claude Code skill (e)"],
              ["Delete", () => topic && setDeleting(true), "Move the skill to the Trash (d)"],
            ]}
          />
        }
      >
        <ul role="listbox" aria-label="Skills" tabIndex={0} data-autofocus className="h-full overflow-y-auto p-1.5 outline-none">
          {topics && topics.length === 0 && <Empty>No skills yet. Press n to build a learning path.</Empty>}
          {topics?.map((t, i) => (
            <li key={t.name} role="option" aria-selected={i === sel} onClick={() => setSel(i)}
              className={`rounded-md px-3 py-2 text-[0.9rem] ${i === sel ? "bg-raised ring-1 ring-accent/50" : "hover:bg-raised/50"}`}>
              <div className="font-medium">{t.name}</div>
              <div className="mt-1 h-1.5 overflow-hidden rounded bg-bg">
                <div className="h-full bg-ok" style={{ width: `${t.total ? (100 * t.done) / t.total : 0}%` }} />
              </div>
              <div className="mt-0.5 text-[0.75rem] text-muted">{t.done}/{t.total} steps{t.materials ? ` · ${t.materials} files` : ""}</div>
            </li>
          ))}
        </ul>
      </Panel>

      <Panel label="Learning path" title={topic ? `${topic.name} · path` : "Path"} bodyClass="overflow-y-auto px-5 py-3">
        {!topic ? <Empty>Pick a skill.</Empty> : <PathView text={topic.text} onToggle={(i) => void toggleStep(i)} />}
      </Panel>

      <div className="grid min-h-0 grid-rows-[minmax(0,1fr)_auto] gap-3">
        <Panel label="Tutor" title="Tutor" bodyClass="flex flex-col">
          <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3 py-2">
            {topic && topic.chat.length === 0 && <Empty>Ask the tutor anything about {topic.name}: “teach me step 1”, “quiz me”.</Empty>}
            {topic?.chat.map((m, i) => (
              <div key={i} className={`rounded-panel px-3 py-2 text-[0.9rem] whitespace-pre-wrap ${m.role === "you" ? "ml-8 bg-accent/15" : "mr-4 bg-raised"}`}>
                {m.text}
              </div>
            ))}
            {thinking && <div className="mr-4 rounded-panel bg-raised px-3 py-2 text-[0.9rem] text-muted">Thinking…</div>}
            <div ref={chatEnd} />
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
              placeholder={topic ? "Ask the tutor…  (Enter sends, shift+Enter for a new line)" : ""}
              disabled={!topic}
              aria-label="Ask the tutor"
            />
            <Button variant="primary" type="submit" disabled={!topic || thinking}>Send</Button>
          </form>
        </Panel>

        <Panel
          label="Your files"
          title="Your files"
          right={
            <Toolbar
              items={[
                ["＋ Add files", async () => addFiles(await desktop.pickFiles({ multiple: true, filters: [{ name: "Slides, PDFs, docs", extensions: SUPPORTED }] })), "Slides, PDFs, Word docs or text (you can also drop files here)"],
                ["Rebuild path", () => void actions.rebuild(), "Update the path to follow your files (finished steps stay)"],
              ]}
            />
          }
          bodyClass="max-h-48 overflow-y-auto"
        >
          <div
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              void addFiles([...e.dataTransfer.files].map((f) => desktop.pathForFile(f)).filter(Boolean));
            }}
            className="min-h-16 px-2 pb-2"
          >
            {busy && <p className="px-1 py-1 text-[0.8rem] text-warn">{busy}</p>}
            {topic?.files.length === 0 && <p className="px-1 py-3 text-center text-[0.8rem] text-muted">Drop slides, PDFs or docs here. The path and tutor will use them.</p>}
            {topic?.files.map((f) => (
              <div key={f.name} className="group flex items-center gap-2 rounded px-1 py-0.5 text-[0.85rem] hover:bg-raised/50"
                onDoubleClick={() => void desktop.openPath(f.abs)}>
                <span className="flex-1 truncate">{f.name}</span>
                <span className="text-[0.75rem] text-muted">{(f.size / 1024).toFixed(0)} KB</span>
                <button className="text-[0.75rem] text-muted opacity-0 group-hover:opacity-100 hover:text-danger"
                  onClick={async () => { await api.post(`${url(topic.name)}/materials/trash`, { name: f.name }); void loadTopic(); }}>
                  Remove
                </button>
              </div>
            ))}
          </div>
        </Panel>
      </div>

      {creating && (
        <NewSkillDialog
          onClose={() => setCreating(false)}
          onCreated={(n) => {
            want.current = n;
            void loadTopics();
          }}
        />
      )}
      {deleting && topic && (
        <ChoiceDialog
          title="Delete skill"
          message={<>Move {topic.name} (its path, chat and files) to the Trash?</>}
          choices={[{ label: "Delete", key: "d", variant: "danger", run: () => void actions.remove() }]}
          onClose={() => setDeleting(false)}
        />
      )}
    </div>
  );
}

/** path.md, readable: headings, paragraphs, and checkable steps (click to tick). */
function PathView({ text, onToggle }: { text: string; onToggle(line: number): void }) {
  const lines = text.split("\n");
  return (
    <div className="space-y-1 text-[0.92rem] leading-relaxed">
      {lines.map((line, i) => {
        const h = /^(#{1,6})\s+(.*)/.exec(line);
        if (h) return <div key={i} className={`${h[1].length <= 2 ? "mt-4 text-lg text-accent" : "mt-3"} font-semibold`}>{plain(h[2])}</div>;
        const step = /^(\s*)[-*+] \[( |x|X)\] (.*)/.exec(line);
        if (step) {
          const done = step[2] !== " ";
          return (
            <label key={i} className="flex cursor-pointer items-start gap-2" style={{ paddingLeft: `${step[1].length * 0.6}rem` }}>
              <input type="checkbox" className="mt-1.5 accent-[var(--so-ok)]" checked={done} onChange={() => onToggle(i)} />
              <span className={done ? "text-muted line-through" : ""}>{plain(step[3])}</span>
            </label>
          );
        }
        const bullet = /^(\s*)[-*+] (.*)/.exec(line);
        if (bullet) return <div key={i} style={{ paddingLeft: `${bullet[1].length * 0.6 + 0.4}rem` }}>• {plain(bullet[2])}</div>;
        return line.trim() ? <p key={i}>{plain(line)}</p> : null;
      })}
    </div>
  );
}

const plain = (s: string) => s.replace(/\*\*(.+?)\*\*/g, "$1").replace(/\*(.+?)\*/g, "$1").replace(/`([^`]+)`/g, "$1").replace(/\[\[([^\]|]+)\|?([^\]]*)\]\]/g, (_m, a, b) => b || a);

function NewSkillDialog({ onClose, onCreated }: { onClose(): void; onCreated(name: string): void }) {
  const toast = useToast();
  const [topic, setTopic] = useState("");
  const [level, setLevel] = useState("beginner");
  const [goal, setGoal] = useState("");
  const [time, setTime] = useState("");
  const [files, setFiles] = useState<string[]>([]);

  const start = async () => {
    if (!topic.trim()) return;
    onClose();
    toast(`Claude is planning ${topic}… (about 30–60 seconds)`, { title: "New skill", timeout: 8000 });
    try {
      const r = await runJob<{ name: string }>("/learn/topics", { topic, level, goal, time_budget: time, files });
      toast(`${r.name} is ready.`, { kind: "success" });
      onCreated(r.name);
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Couldn't build the path" });
    }
  };

  return (
    <Dialog
      title="New skill"
      onClose={onClose}
      footer={
        <>
          <Button variant="primary" onClick={start} disabled={!topic.trim()}>Build my path</Button>
          <Button onClick={onClose}>Cancel</Button>
        </>
      }
    >
      <Field label="What do you want to learn?">
        <input className={inputCls} value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. Rust, Organic chemistry, Watercolor" data-autofocus />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Your level">
          <select className={inputCls} value={level} onChange={(e) => setLevel(e.target.value)}>
            <option value="beginner">Beginner</option>
            <option value="some experience">Some experience</option>
            <option value="intermediate">Intermediate</option>
            <option value="advanced">Advanced</option>
          </select>
        </Field>
        <Field label="Time available">
          <input className={inputCls} value={time} onChange={(e) => setTime(e.target.value)} placeholder="about 1 hour a day for 2 weeks" />
        </Field>
      </div>
      <Field label="Goal (optional)">
        <input className={inputCls} value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="e.g. pass the midterm, build a small app" />
      </Field>
      <Field label="Your files (optional)" hint="Slides, PDFs, docs: the path follows them, and the tutor quizzes you on them.">
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            setFiles((f) => [...f, ...[...e.dataTransfer.files].map((x) => desktop.pathForFile(x)).filter(Boolean)]);
          }}
          className="rounded-md border border-dashed border-line p-2 text-[0.85rem]"
        >
          {files.map((f) => <div key={f} className="truncate">{f}</div>)}
          <Button className="mt-1" onClick={async () => {
            const picked = await desktop.pickFiles({ multiple: true, filters: [{ name: "Slides, PDFs, docs", extensions: SUPPORTED }] });
            setFiles((f) => [...f, ...picked]);
          }}>Browse… (or drop files here)</Button>
        </div>
      </Field>
    </Dialog>
  );
}
