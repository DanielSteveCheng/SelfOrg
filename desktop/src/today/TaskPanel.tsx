// The day's task list (core/tasks.py through /tasks). Keys match the TUI's TaskPanel.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, desktop, errorText, runJob } from "../api";
import { useToast } from "../components/toast";
import { Empty, inputCls, Panel, Toolbar } from "../components/ui";
import { useApp } from "../context";
import type { CanvasItem, Priority, Task, TaskList } from "../types";
import { fmtDay, isTyping, keyOf, todayIso, useInterval, useOnFocus } from "../util";
import CanvasDialog from "./CanvasDialog";

const PRIORITIES: Priority[] = ["high", "normal", "low"];

export default function TaskPanel({ day, onChanged, active }: { day: string; onChanged: () => void; active: boolean }) {
  const toast = useToast();
  const { navigate } = useApp();
  const [list, setList] = useState<TaskList | null>(null);
  const [sel, setSel] = useState(0);
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState("");
  const [newText, setNewText] = useState("");
  const [canvasOpen, setCanvasOpen] = useState(false);
  const listRef = useRef<HTMLUListElement>(null);
  const addRef = useRef<HTMLInputElement>(null);
  const listVersion = useRef(0);

  const load = useCallback(async () => {
    try {
      const data = await api.get<TaskList>(`/tasks/${day}`);
      setList((old) => (old && old.day === data.day && old.version === data.version ? old : data));
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Couldn't load tasks" });
    }
  }, [day, toast]);

  useEffect(() => {
    setEditing(null);
    void load();
  }, [load]);
  useInterval(() => active && editing === null && void load(), 30_000);
  useOnFocus(() => editing === null && void load());

  const tasks = list?.tasks ?? [];
  useEffect(() => setSel((s) => Math.max(0, Math.min(s, tasks.length - 1))), [tasks.length]);

  // The latest list, for callbacks created earlier (e.g. a toast's Undo) that would
  // otherwise send an old version and be refused as a conflict.
  const latest = useRef(list);
  latest.current = list;

  /** Save the whole list (the API replaces the day's file atomically). */
  const save = async (next: Task[], select?: number) => {
    const list = latest.current;
    if (!list) return;
    const prev = list;
    setList({ ...list, tasks: next });
    if (select !== undefined) setSel(select);
    const mine = ++listVersion.current;
    try {
      const saved = await api.put<TaskList>(`/tasks/${day}`, { tasks: next, version: list.version });
      if (mine === listVersion.current) setList(saved);
      onChanged();
    } catch (err) {
      setList(prev);
      if (err instanceof ApiError && err.status === 409) {
        toast("This list changed somewhere else (a sync or another computer). Reloaded it, try again.", { kind: "warning" });
        await load();
      } else toast(errorText(err), { kind: "error", title: "Couldn't save tasks" });
    }
  };

  const focusList = () => requestAnimationFrame(() => listRef.current?.focus());

  const actions = {
    add: async () => {
      const text = newText.trim();
      if (!text) return;
      try {
        const saved = await api.post<TaskList>(`/tasks/${day}`, { text });
        setList(saved);
        setSel(saved.tasks.length - 1);
        setNewText("");
        onChanged();
      } catch (err) {
        toast(errorText(err), { kind: "error" });
      }
    },
    focusInput: () => addRef.current?.focus(),
    toggle: (i = sel) => tasks[i] && save(tasks.map((t, j) => (j === i ? { ...t, done: !t.done } : t)), i),
    edit: (i = sel) => {
      if (!tasks[i]) return;
      setSel(i);
      setEditing(i);
      setDraft(tasks[i].body);
    },
    commitEdit: async () => {
      if (editing === null) return;
      const i = editing;
      setEditing(null);
      focusList();
      if (draft.trim() && draft.trim() !== tasks[i].body) {
        // "raw" is parsed by core/tasks.py (!high, due:fri, ...), keeping done.
        await save(tasks.map((t, j) => (j === i ? ({ raw: draft, done: t.done } as unknown as Task) : t)), i);
      }
    },
    remove: (i = sel) => {
      if (!tasks[i]) return;
      const before = tasks;
      void save(tasks.filter((_, j) => j !== i), Math.max(0, i - 1));
      toast(`Deleted “${tasks[i].text}”`, { action: { label: "Undo", run: () => void save(before, i) } });
    },
    cyclePriority: (i = sel) => {
      const t = tasks[i];
      if (!t) return;
      const priority = PRIORITIES[(PRIORITIES.indexOf(t.priority) + 1) % PRIORITIES.length];
      void save(tasks.map((x, j) => (j === i ? { ...x, priority } : x)), i);
    },
    move: (delta: number) => {
      const j = sel + delta;
      if (!tasks[sel] || j < 0 || j >= tasks.length) return;
      const next = [...tasks];
      [next[sel], next[j]] = [next[j], next[sel]];
      void save(next, j);
    },
    openCanvas: async (i = sel) => {
      const t = tasks[i];
      if (!t?.source) return toast("That task didn't come from Canvas.", { kind: "warning" });
      const { items } = await api.get<{ items: CanvasItem[] }>("/canvas/items");
      const url = items.find((x) => x.key === t.source)?.url;
      if (url) desktop.openExternal(url);
      else toast("No Canvas link for that task any more (sync Canvas to refresh).", { kind: "warning" });
    },
    weeklyReview: async () => {
      toast("Writing your weekly review… (about 20–40 seconds)", { title: "Weekly review", timeout: 6000 });
      try {
        const r = await runJob<{ path: string; warning: string | null }>("/weekly-review");
        if (r.warning) toast(`Claude couldn't write the summary (${r.warning}); saved just the numbers.`, { kind: "warning" });
        toast(`Saved ${r.path}`, {
          kind: "success",
          title: "Weekly review",
          timeout: 12000,
          action: { label: "Open", run: () => navigate({ kind: "note", path: r.path }) },
        });
      } catch (err) {
        toast(errorText(err), { kind: "error", title: "Weekly review failed" });
      }
    },
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (isTyping(e)) return;
    const k = keyOf(e);
    const map: Record<string, () => unknown> = {
      ArrowDown: () => setSel((s) => Math.min(s + 1, tasks.length - 1)),
      ArrowUp: () => setSel((s) => Math.max(s - 1, 0)),
      Home: () => setSel(0),
      End: () => setSel(tasks.length - 1),
      space: () => actions.toggle(),
      a: actions.focusInput,
      e: () => actions.edit(),
      Enter: () => actions.edit(),
      d: () => actions.remove(),
      Delete: () => actions.remove(),
      p: () => actions.cyclePriority(),
      "shift+ArrowUp": () => actions.move(-1),
      "shift+ArrowDown": () => actions.move(1),
      i: () => setCanvasOpen(true),
      o: () => actions.openCanvas(),
    };
    if (k && map[k]) {
      e.preventDefault();
      e.stopPropagation();
      map[k]();
    }
  };

  useEffect(() => {
    listRef.current?.querySelector(`[data-index="${sel}"]`)?.scrollIntoView({ block: "nearest" });
  }, [sel]);

  const isToday = day === todayIso();
  const done = tasks.filter((t) => t.done).length;

  return (
    <Panel
      label="Tasks"
      title={
        <>
          Tasks · {isToday ? "Today" : fmtDay(day)}
          {tasks.length > 0 && <span className="ml-2 text-[0.8rem] font-normal text-muted">{done}/{tasks.length} done</span>}
        </>
      }
      onKeyDown={onKeyDown}
      toolbar={
        <Toolbar
          items={[
            ["Done", () => actions.toggle(), "Mark done / not done (space)"],
            ["Edit", () => actions.edit(), "Edit the selected task (e)"],
            ["Delete", () => actions.remove(), "Delete the selected task (d)"],
            ["Priority", () => actions.cyclePriority(), "Cycle priority: high → normal → low (p)"],
            ["↑", () => actions.move(-1), "Move up (shift+↑)"],
            ["↓", () => actions.move(1), "Move down (shift+↓)"],
            null,
            ["Canvas", () => setCanvasOpen(true), "Canvas assignments and settings (i)"],
            ["Weekly review", actions.weeklyReview, "Write this week's review note with Claude"],
          ]}
        />
      }
      bodyClass="flex flex-col"
    >
      <form
        className="px-3 pt-2"
        onSubmit={(e) => {
          e.preventDefault();
          void actions.add();
        }}
      >
        <input
          ref={addRef}
          value={newText}
          onChange={(e) => setNewText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              setNewText("");
              listRef.current?.focus();
            } else if (e.key === "ArrowDown") listRef.current?.focus();
          }}
          className={inputCls}
          placeholder="Add a task…  (!high  !low  due:tomorrow  due:2026-12-01)"
          aria-label="New task"
        />
      </form>
      <ul
        ref={listRef}
        data-autofocus
        tabIndex={0}
        role="listbox"
        aria-label="Tasks"
        aria-activedescendant={tasks[sel] ? `task-${sel}` : undefined}
        className="min-h-0 flex-1 overflow-y-auto px-1.5 py-2 outline-none"
      >
        {list && tasks.length === 0 && <Empty>No tasks for this day. Press a to add one.</Empty>}
        {tasks.map((t, i) => (
          <li
            key={`${i}-${t.text}`}
            id={`task-${i}`}
            data-index={i}
            role="option"
            aria-selected={i === sel}
            onClick={() => setSel(i)}
            onDoubleClick={() => actions.edit(i)}
            className={`group flex items-start gap-2 rounded-md px-2 py-1.5 ${
              i === sel ? "bg-raised ring-1 ring-accent/50" : "hover:bg-raised/60"
            }`}
          >
            <button
              aria-label={t.done ? "Mark not done" : "Mark done"}
              tabIndex={-1}
              onClick={(e) => {
                e.stopPropagation();
                void actions.toggle(i);
              }}
              className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded border text-[0.7rem] ${
                t.done ? "border-ok bg-ok text-bg" : "border-muted hover:border-accent"
              }`}
            >
              {t.done ? "✓" : ""}
            </button>
            {editing === i ? (
              <input
                autoFocus
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onBlur={() => void actions.commitEdit()}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void actions.commitEdit();
                  if (e.key === "Escape") {
                    setEditing(null);
                    focusList();
                  }
                  e.stopPropagation();
                }}
                className={`${inputCls} py-0.5`}
                aria-label="Edit task"
              />
            ) : (
              <TaskText task={t} />
            )}
          </li>
        ))}
      </ul>
      {canvasOpen && (
        <CanvasDialog
          onClose={() => setCanvasOpen(false)}
          onSynced={() => {
            void load();
            onChanged();
          }}
        />
      )}
    </Panel>
  );
}

function TaskText({ task }: { task: Task }) {
  const overdue = !task.done && task.due !== null && task.due < todayIso();
  return (
    <div className="min-w-0 flex-1 text-[0.9rem] leading-snug">
      <span className={task.done ? "text-muted line-through" : ""}>{task.text}</span>
      <span className="ml-1.5 inline-flex flex-wrap gap-1 align-middle">
        {task.priority === "high" && <Badge cls="bg-danger/15 text-danger">high</Badge>}
        {task.priority === "low" && <Badge cls="bg-raised text-muted">low</Badge>}
        {task.due && (
          <Badge cls={overdue ? "bg-danger/15 text-danger" : "bg-accent/15 text-accent"}>
            due {task.due === todayIso() ? "today" : fmtDay(task.due, { month: "short", day: "numeric" })}
          </Badge>
        )}
        {task.source && <Badge cls="bg-warn/15 text-warn">◆ Canvas</Badge>}
      </span>
    </div>
  );
}

function Badge({ children, cls }: { children: React.ReactNode; cls: string }) {
  return <span className={`rounded px-1.5 py-px text-[0.7rem] ${cls}`}>{children}</span>;
}
