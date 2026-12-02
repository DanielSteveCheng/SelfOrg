// The day's task list (core/tasks.py through /tasks). Keys match the TUI's TaskPanel.
import { useCallback, useRef, useState } from "react";
import { api, ApiError, desktop, errorText, runJob } from "../api";
import { icons } from "../components/icons";
import { useToast } from "../components/toast";
import { Badge, Empty, inputCls, Panel, type ToolItem, Toolbar, rowCls } from "../components/ui";
import { isOn, useApp } from "../context";
import type { CanvasItem, Priority, SubItem, Task, TaskList } from "../types";
import { daysBetween, fmtDay, isTyping, todayIso, useInterval, useLatest, useListSelection, useLoad, useOnFocus, handleKeys } from "../util";
import CanvasDialog from "./CanvasDialog";

const PRIORITIES: Priority[] = ["high", "normal", "low"];

export default function TaskPanel({ day, onChanged, active }: { day: string; onChanged: () => void; active: boolean }) {
  const toast = useToast();
  const { navigate, config } = useApp();
  const canvasOn = isOn(config, "canvas"); // Settings → General → Tabs and features
  const [editing, setEditing] = useState<number | null>(null);
  // Another day: stop editing (adjusted during render, React's pattern for "reset when a prop changes").
  const [shownDay, setShownDay] = useState(day);
  if (shownDay !== day) {
    setShownDay(day);
    setEditing(null);
  }
  const [draft, setDraft] = useState("");
  const [newText, setNewText] = useState("");
  const [canvasOpen, setCanvasOpen] = useState(false);
  // Checklists: the task whose "add item" box is open, and the item being edited.
  const [addingItem, setAddingItem] = useState<number | null>(null);
  const [itemDraft, setItemDraft] = useState("");
  const [editingItem, setEditingItem] = useState<{ task: number; item: number; text: string } | null>(null);
  const cancelItemEdit = useRef(false); // Esc: the blur that follows mustn't save
  // Drag to reorder: the task being dragged, and where it would land (index to insert before).
  const [dragging, setDragging] = useState<number | null>(null);
  const [dropAt, setDropAt] = useState<number | null>(null);
  // Checklists you opened or closed with the arrow (by task text, until the app restarts).
  // Otherwise: a finished list (task done, or every item ticked) is folded unless its task is
  // selected, and an unfinished one is open.
  const [folded, setFolded] = useState<Record<string, boolean>>({}); // text -> open?
  const isOpen = (t: Task, i: number) => folded[t.text] ?? (i === sel || !(t.done || t.items.every((x) => x.done)));
  const toggleOpen = (t: Task, i: number) => setFolded((f) => ({ ...f, [t.text]: !isOpen(t, i) }));
  const addRef = useRef<HTMLInputElement>(null);
  const listVersion = useRef(0);

  const fetchDay = useCallback(() => api.get<TaskList>(`/tasks/${day}`), [day]);
  const { data: list, setData: setList, reload: load } =
    useLoad(fetchDay, (err) => toast(errorText(err), { kind: "error", title: "Couldn't load tasks" }));
  useInterval(() => active && editing === null && void load(), 30_000);
  useOnFocus(() => editing === null && void load());

  const tasks = list?.tasks ?? [];
  const { sel, setSel, next, prev, listRef } = useListSelection<HTMLUListElement>(tasks.length);

  // The latest list, for callbacks created earlier (e.g. a toast's Undo) that would
  // otherwise send an old version and be refused as a conflict.
  const latestRef = useLatest(list);

  /** Save the whole list (the API replaces the day's file atomically). Saves run one at a time,
   * each with the version the previous one returned, so quick edits in a row (ticking, adding
   * checklist items) never collide with each other. */
  const saving = useRef<Promise<void>>(Promise.resolve());
  const save = (next: Task[], select?: number): Promise<void> => {
    const list = latestRef.current;
    if (!list) return Promise.resolve();
    const prev = list;
    latestRef.current = { ...list, tasks: next }; // later edits build on this one
    setList(latestRef.current);
    if (select !== undefined) setSel(select);
    const mine = ++listVersion.current;
    const run = async () => {
      try {
        const saved = await api.put<TaskList>(`/tasks/${day}`, { tasks: next, version: latestRef.current?.version ?? list.version });
        if (mine === listVersion.current) latestRef.current = saved;
        else if (latestRef.current) latestRef.current = { ...latestRef.current, version: saved.version };
        setList(latestRef.current);
        onChanged();
      } catch (err) {
        latestRef.current = prev;
        setList(prev);
        if (err instanceof ApiError && err.status === 409) {
          toast("This list changed somewhere else (a sync or another computer). Reloaded it, try again.", { kind: "warning" });
          await load();
        } else toast(errorText(err), { kind: "error", title: "Couldn't save tasks" });
      }
    };
    saving.current = saving.current.then(run, run);
    return saving.current;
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
    toggle: (i = sel) => {
      const t = tasks[i];
      if (!t) return;
      // Ticking a task folds its checklist; unticking opens it again.
      if (t.items.length) setFolded((f) => ({ ...f, [t.text]: t.done }));
      void save(tasks.map((x, j) => (j === i ? { ...x, done: !x.done } : x)), i);
    },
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
        await save(tasks.map((t, j) => (j === i ? ({ raw: draft, done: t.done, items: t.items } as unknown as Task) : t)), i);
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
    /** Drag and drop: put task `from` before position `to` (0..length). */
    moveTo: (from: number, to: number) => {
      if (!tasks[from] || to === from || to === from + 1) return;
      const next = [...tasks];
      const [task] = next.splice(from, 1);
      const at = to > from ? to - 1 : to;
      next.splice(at, 0, task);
      void save(next, at);
    },
    // ---- checklists ----
    // Built on the newest list (latestRef), not this render's: two quick changes (Enter, Enter) must both land.
    setItems: (i: number, items: SubItem[] | ((old: SubItem[]) => SubItem[])) => {
      const now = latestRef.current?.tasks ?? tasks;
      if (!now[i]) return;
      const next = typeof items === "function" ? items(now[i].items) : items;
      void save(now.map((t, j) => (j === i ? { ...t, items: next } : t)), i);
    },
    startItem: (i = sel) => {
      if (!tasks[i]) return;
      setSel(i);
      setItemDraft("");
      setAddingItem(i);
    },
    // (The text comes from the box itself: state may lag the last keystroke when Enter follows fast.)
    commitItem: (value = itemDraft) => {
      const i = addingItem;
      const text = value.trim();
      if (i === null || !tasks[i]) return;
      if (!text) { // Enter on an empty box: done adding
        setAddingItem(null);
        focusList();
        return;
      }
      setItemDraft(""); // stays open for the next one
      actions.setItems(i, (old) => [...old, { text, done: false }]);
    },
    toggleItem: (i: number, k: number) =>
      actions.setItems(i, (old) => old.map((x, j) => (j === k ? { ...x, done: !x.done } : x))),
    removeItem: (i: number, k: number) => {
      const before = (latestRef.current?.tasks ?? tasks)[i]?.items;
      if (!before?.[k]) return;
      actions.setItems(i, before.filter((_, j) => j !== k));
      toast(`Removed “${before[k].text}”`, { action: { label: "Undo", run: () => actions.setItems(i, before) } });
    },
    commitItemEdit: (value?: string) => {
      const e = editingItem;
      setEditingItem(null);
      if (cancelItemEdit.current) {
        cancelItemEdit.current = false;
        return;
      }
      if (!e || !tasks[e.task]) return;
      const text = (value ?? e.text).trim();
      if (!text) return actions.removeItem(e.task, e.item);
      actions.setItems(e.task, (items) => (text === items[e.item]?.text ? items : items.map((x, j) => (j === e.item ? { ...x, text } : x))));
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
    const map: Record<string, () => unknown> = {
      ArrowDown: next,
      ArrowUp: prev,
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
      ...(canvasOn ? { i: () => setCanvasOpen(true), o: () => actions.openCanvas() } : {}),
      l: () => actions.startItem(),
      ArrowRight: () => tasks[sel]?.items.length && !isOpen(tasks[sel], sel) && toggleOpen(tasks[sel], sel),
      ArrowLeft: () => tasks[sel]?.items.length && isOpen(tasks[sel], sel) && toggleOpen(tasks[sel], sel),
    };
    handleKeys(e, map);
  };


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
        // (Done is the task's own checkbox, or space.)
        <Toolbar
          className="flex-nowrap gap-0"
          items={[
            [icons.edit, () => actions.edit(), "Edit the selected task (e)", "Edit"],
            [icons.trash, () => actions.remove(), "Delete the selected task (d)", "Delete"],
            [icons.flag, () => actions.cyclePriority(), "Cycle priority: high → normal → low (p)", "Priority"],
            [icons.up, () => actions.move(-1), "Move up (shift+↑, or drag the task)", "Move up"],
            [icons.down, () => actions.move(1), "Move down (shift+↓, or drag the task)", "Move down"],
            [icons.bullets, () => actions.startItem(), "Add a checklist item under the selected task, e.g. a packing list (l)", "Add checklist item"],
            null,
            ...(canvasOn ? [[icons.school, () => setCanvasOpen(true), "Canvas assignments and settings (i)", "Canvas"] as ToolItem] : []),
            [icons.review, actions.weeklyReview, "Write this week's review note with Claude", "Weekly review"],
          ]}
        />
      }
      bodyClass="flex flex-col"
    >
      <form
        className="px-1.5 pt-2"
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
            onClick={() => {
              // Selecting a task again opens its folded checklist (the automatic rule takes over).
              if (i !== sel && folded[t.text] === false) setFolded(({ [t.text]: _, ...rest }) => rest);
              setSel(i);
            }}
            onDoubleClick={() => actions.edit(i)}
            // Drag a task to reorder (the ↑ ↓ buttons and shift+↑/↓ do the same).
            draggable={editing === null && addingItem === null && editingItem === null}
            onDragStart={(e) => {
              e.dataTransfer.setData("application/x-selforg-task", String(i));
              e.dataTransfer.effectAllowed = "move";
              setDragging(i);
            }}
            onDragEnd={() => {
              setDragging(null);
              setDropAt(null);
            }}
            onDragOver={(e) => {
              if (dragging === null) return;
              e.preventDefault();
              e.dataTransfer.dropEffect = "move";
              const r = e.currentTarget.getBoundingClientRect();
              setDropAt(e.clientY < r.top + r.height / 2 ? i : i + 1);
            }}
            onDrop={(e) => {
              e.preventDefault();
              if (dragging !== null && dropAt !== null) actions.moveTo(dragging, dropAt);
              setDragging(null);
              setDropAt(null);
            }}
            className={`group relative flex flex-col rounded-md px-2 py-1.5 ${rowCls(i === sel)} ${dragging === i ? "opacity-40" : ""}`}
          >
            {dragging !== null && (dropAt === i || (dropAt === i + 1 && i === tasks.length - 1)) && dropAt !== dragging && dropAt !== dragging + 1 && (
              <span aria-hidden className={`pointer-events-none absolute right-1 left-1 h-0.5 rounded bg-accent ${dropAt === i ? "-top-px" : "-bottom-px"}`} />
            )}
            <div className="flex items-start gap-2">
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
            {t.items.length > 0 && (
              <button
                aria-label={isOpen(t, i) ? "Collapse checklist" : "Expand checklist"}
                aria-expanded={isOpen(t, i)}
                title={isOpen(t, i) ? "Hide the checklist (←)" : "Show the checklist (→)"}
                onClick={(e) => {
                  e.stopPropagation();
                  setSel(i);
                  toggleOpen(t, i);
                }}
                className="mt-0.5 shrink-0 rounded p-0.5 text-muted hover:bg-bg hover:text-fg"
              >
                <span className={`block transition-transform duration-150 ${isOpen(t, i) ? "rotate-180" : ""}`}>{icons.chevron}</span>
              </button>
            )}
            </div>
            {(addingItem === i || (t.items.length > 0 && isOpen(t, i))) && (
              <ul aria-label={`Checklist for ${t.text}`} className="mt-1 ml-6 space-y-0.5" onClick={(e) => e.stopPropagation()}>
                {t.items.map((item, k) => (
                  <li
                    key={`${k}-${item.text}`}
                    className="group/item flex items-center gap-2 text-[0.85rem]"
                    // Keys on an item stay with the item (not the task list): e edit, Delete remove.
                    onKeyDown={(e) => {
                      if (e.key === "Tab") return;
                      e.stopPropagation();
                      if (editingItem) return;
                      if (e.key === "Escape") focusList();
                      else if (e.key === "e" || e.key === "F2") {
                        e.preventDefault();
                        setEditingItem({ task: i, item: k, text: item.text });
                      } else if (e.key === "Delete" || e.key === "Backspace") {
                        e.preventDefault();
                        actions.removeItem(i, k);
                      }
                    }}
                  >
                    <button
                      role="checkbox"
                      aria-checked={item.done}
                      aria-label={item.text}
                      title="Tick (space) · e edits · Delete removes"
                      onClick={() => actions.toggleItem(i, k)}
                      className={`flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-sm border text-[0.6rem] outline-none focus-visible:ring-1 focus-visible:ring-accent ${
                        item.done ? "border-ok bg-ok text-bg" : "border-muted hover:border-accent"
                      }`}
                    >
                      {item.done ? "✓" : ""}
                    </button>
                    {editingItem?.task === i && editingItem.item === k ? (
                      <input
                        autoFocus
                        aria-label="Edit checklist item"
                        value={editingItem.text}
                        onChange={(e) => setEditingItem({ ...editingItem, text: e.target.value })}
                        onBlur={(e) => actions.commitItemEdit(e.currentTarget.value)}
                        onKeyDown={(e) => {
                          e.stopPropagation();
                          if (e.key === "Enter") e.currentTarget.blur(); // (blur saves)
                          if (e.key === "Escape") {
                            cancelItemEdit.current = true;
                            e.currentTarget.blur();
                          }
                        }}
                        className={`${inputCls} py-0 text-[0.85rem]`}
                      />
                    ) : (
                      <span
                        className={`min-w-0 flex-1 truncate ${item.done || t.done ? "text-muted line-through" : ""}`}
                        onDoubleClick={(e) => {
                          e.stopPropagation();
                          setEditingItem({ task: i, item: k, text: item.text });
                        }}
                      >
                        {item.text}
                      </span>
                    )}
                    <button
                      aria-label={`Remove ${item.text}`}
                      title="Remove (Delete)"
                      onClick={() => actions.removeItem(i, k)}
                      className="shrink-0 rounded p-0.5 text-muted opacity-0 group-hover/item:opacity-100 hover:text-danger focus-visible:opacity-100"
                    >
                      {icons.close}
                    </button>
                  </li>
                ))}
                {addingItem === i ? (
                  <li className="flex items-center gap-2">
                    <span className="h-3.5 w-3.5 shrink-0 rounded-sm border border-dashed border-muted" />
                    <input
                      autoFocus
                      aria-label="New checklist item"
                      placeholder="Add an item… (Enter adds the next one; Esc when done)"
                      value={itemDraft}
                      onChange={(e) => setItemDraft(e.target.value)}
                      onBlur={(e) => {
                        if (e.currentTarget.value.trim()) actions.commitItem(e.currentTarget.value);
                        setAddingItem(null);
                      }}
                      onKeyDown={(e) => {
                        e.stopPropagation();
                        if (e.key === "Enter") {
                          actions.commitItem(e.currentTarget.value);
                          e.currentTarget.value = ""; // (cleared now, so a blur right after can't add it twice)
                        }
                        if (e.key === "Escape") {
                          setAddingItem(null);
                          focusList();
                        }
                      }}
                      className={`${inputCls} py-0.5 text-[0.85rem]`}
                    />
                  </li>
                ) : (
                  <li>
                    <button className="flex items-center gap-1.5 rounded px-0.5 text-[0.78rem] text-muted hover:text-fg" onClick={() => actions.startItem(i)}
                      title="Add another item (l)">
                      {icons.plus} Add item
                    </button>
                  </li>
                )}
              </ul>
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

/** "due Nov 24 · 2 days left" / "due today" / "due Nov 20 · 2 days late", counted from today (not the
 * day being shown), so a carried-over assignment can't be misread. Done tasks show just the date. */
function dueLabel(due: string, done: boolean): string {
  const left = daysBetween(todayIso(), due);
  if (left === 0) return "due today";
  const date = `due ${fmtDay(due, { month: "short", day: "numeric" })}`;
  if (done) return date;
  const n = Math.abs(left);
  return `${date} · ${n} day${n === 1 ? "" : "s"} ${left > 0 ? "left" : "late"}`;
}

function TaskText({ task }: { task: Task }) {
  const left = task.due ? daysBetween(todayIso(), task.due) : null; // (no due, or not known yet while an edit saves)
  const overdue = !task.done && left !== null && left < 0;
  const soon = !task.done && left !== null && left >= 0 && left <= 2;
  return (
    <div className="min-w-0 flex-1 text-[0.9rem] leading-snug">
      <span className={task.done ? "text-muted line-through" : ""}>{task.text}</span>
      <span className="ml-1.5 inline-flex flex-wrap gap-1 align-middle">
        {task.priority === "high" && <Badge className="py-px text-[0.7rem]" tone="bg-danger/15 text-danger">high</Badge>}
        {task.priority === "low" && <Badge className="py-px text-[0.7rem]" tone="bg-raised text-muted">low</Badge>}
        {task.due && (
          <Badge className="py-px text-[0.7rem]" tone={overdue ? "bg-danger/15 text-danger" : soon ? "bg-warn/15 text-warn" : "bg-accent/15 text-accent"}>
            {dueLabel(task.due, task.done)}
          </Badge>
        )}
        {task.source && <Badge className="py-px text-[0.7rem]" tone="bg-warn/15 text-warn">◆ Canvas</Badge>}
        {task.items.length > 0 && (() => {
          const ticked = task.items.filter((x) => x.done).length;
          return <Badge className="py-px text-[0.7rem]" tone={ticked === task.items.length ? "bg-ok/15 text-ok" : "bg-raised text-muted"}>☑ {ticked}/{task.items.length}</Badge>;
        })()}
      </span>
    </div>
  );
}

