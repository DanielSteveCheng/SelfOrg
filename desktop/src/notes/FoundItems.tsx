// "Found …" prompts: things to schedule that Claude heard in a recording (the schedule-finder skill,
// POST /transcribe/find). Nothing is added until you press Add: a task (with its due date) or a
// calendar event. Every control is a plain input or button, so Tab / Enter work as well as the mouse.
import { useState } from "react";
import { api, errorText } from "../api";
import { Button, inputCls } from "../components/ui";
import { fmtDay, todayIso } from "../util";

export type Found = {
  title: string;
  kind: string; // assignment | exam | quiz | reading | office_hours | class_change | other
  date: string; // "" when no day was said
  start: string;
  end: string;
  location: string;
  detail: string;
  quote: string;
  time: string; // "[12:34]"
  target: "task" | "event"; // Claude's suggestion
  matches: Existing[]; // similar things already scheduled: ask before adding
};

/** Something already on a to-do list, the calendar or Canvas. */
export type Existing = { where: "task" | "event" | "canvas"; title: string; date: string; start: string };

function describe(m: Existing): string {
  const when = m.date ? `${fmtDay(m.date)}${m.start ? ` ${m.start}` : ""}` : "";
  if (m.where === "task") return when ? `a task due ${when}` : "an open task";
  if (m.where === "canvas") return when ? `on Canvas, due ${when}` : "on Canvas";
  return when ? `on the calendar ${when}` : "on the calendar";
}

const KIND_LABEL: Record<string, string> = {
  assignment: "assignment", exam: "exam", quiz: "quiz", reading: "reading",
  office_hours: "office hours", class_change: "class change", other: "event",
};

const labelCls = "flex min-w-0 flex-col gap-0.5 text-[0.75rem] text-muted";
const fieldCls = `${inputCls} py-1 text-[0.85rem]`;

type Row = Found & { state: "open" | "adding" | "added" | "dismissed"; addedAs?: string };

/** onDone: every prompt was dismissed (the panel can close). */
export function FoundItems({ items, onPlay, onDone }: { items: Found[]; onPlay?: (time: string) => void; onDone?: () => void }) {
  const [rows, setRows] = useState<Row[]>(() => items.map((i) => ({ ...i, state: "open" })));
  const set = (n: number, patch: Partial<Row>) =>
    setRows((rs) => {
      const next = rs.map((r, i) => (i === n ? { ...r, ...patch } : r));
      if (next.every((r) => r.state === "dismissed")) queueMicrotask(() => onDone?.());
      return next;
    });

  return (
    <div className="flex flex-col gap-2 px-3 pt-1 pb-3">
      {rows.map((r, n) => (r.state === "dismissed" ? null : <FoundCard key={n} row={r} set={(p) => set(n, p)} onPlay={onPlay} />))}
    </div>
  );
}

function FoundCard({ row, set, onPlay }: { row: Row; set: (p: Partial<Row>) => void; onPlay?: (time: string) => void }) {
  const [error, setError] = useState("");
  const isTask = row.target === "task";

  /** force: you saw the "already scheduled?" question and chose Add anyway. */
  const add = async (force = false) => {
    setError("");
    if (!row.title.trim()) return setError("Give it a name first.");
    if (!isTask && !row.date) return setError("Pick a date for the calendar (or add it as a task).");
    set({ state: "adding" });
    try {
      if (!force) { // checked again: the name or date may have changed since Claude found it
        const matches = await api.post<Existing[]>("/transcribe/similar", { title: row.title.trim(), date: row.date });
        if (matches.length) return set({ state: "open", matches });
      }
      if (isTask) {
        const due = row.date ? ` due:${row.date}` : "";
        await api.post(`/tasks/${todayIso()}`, { text: `${row.title.trim()}${due}` });
        set({ state: "added", addedAs: row.date ? `today's tasks, due ${fmtDay(row.date)}` : "today's tasks" });
      } else {
        await api.post("/calendar/events", { day: row.date, title: row.title.trim(), start: row.start, end: row.start ? row.end : "",
          location: row.location, color: "magenta" });
        set({ state: "added", addedAs: `the calendar on ${fmtDay(row.date)}${row.start ? ` at ${row.start}` : ""}` });
      }
    } catch (err) {
      set({ state: "open" });
      setError(errorText(err));
    }
  };

  if (row.state === "added")
    return (
      <div role="group" aria-label={`Found ${row.title}`} className="rounded-lg border border-line bg-raised/40 px-3 py-2 text-[0.85rem] text-muted">
        ✓ Added “{row.title}” to {row.addedAs}.
      </div>
    );

  return (
    <div role="group" aria-label={`Found ${row.title}`} className="flex flex-col gap-2 rounded-lg border border-accent/40 bg-raised/40 px-3 py-2.5">
      <div className="flex items-baseline gap-2">
        <span className="min-w-0 flex-1 text-[0.9rem]">
          Found <b>“{row.title}”</b>.{" "}
          <span className="rounded bg-accent/15 px-1.5 py-0.5 text-[0.75rem] text-accent">{KIND_LABEL[row.kind] ?? row.kind}</span>
          {!row.date && <span className="ml-1.5 text-[0.8rem] text-warn">no date said</span>}
        </span>
        {row.time && (
          <button className="shrink-0 font-mono text-[0.75rem] text-accent hover:underline" title="Play the recording here" onClick={() => onPlay?.(row.time)}>
            {row.time}
          </button>
        )}
      </div>
      {(row.quote || row.detail) && (
        <p className="text-[0.8rem] text-muted">
          {row.quote && <i>“{row.quote}”</i>}
          {row.quote && row.detail ? " · " : ""}
          {row.detail}
        </p>
      )}
      <label className={labelCls}>
        Name
        <input className={fieldCls} value={row.title} onChange={(e) => set({ title: e.target.value, matches: [] })} />
      </label>
      <div className="grid grid-cols-[auto_minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1fr)] items-end gap-2">
        <div className={labelCls}>
          Add as
          <div role="radiogroup" aria-label="Add as" className="flex overflow-hidden rounded-md border border-line text-[0.85rem]">
            {(["task", "event"] as const).map((t) => (
              <button
                key={t}
                role="radio"
                aria-checked={row.target === t}
                onClick={() => set({ target: t })}
                className={`px-2.5 py-1 ${row.target === t ? "bg-accent text-on-accent" : "text-fg hover:bg-raised"}`}
                title={t === "task" ? "A task in today's list, due on the date" : "An event on the calendar"}
              >
                {t === "task" ? "Task" : "Event"}
              </button>
            ))}
          </div>
        </div>
        <label className={labelCls}>
          {isTask ? "Due (optional)" : "Date"}
          <input type="date" className={fieldCls} value={row.date} onChange={(e) => set({ date: e.target.value, matches: [] })} />
        </label>
        {!isTask && (
          <>
            <label className={labelCls}>
              Start
              <input type="time" className={fieldCls} value={row.start} onChange={(e) => set({ start: e.target.value })} />
            </label>
            <label className={labelCls}>
              End
              <input type="time" className={fieldCls} value={row.end} onChange={(e) => set({ end: e.target.value })} />
            </label>
          </>
        )}
      </div>
      {error && <p className="text-[0.8rem] text-danger">{error}</p>}
      {row.matches.length > 0 && (
        <div role="note" aria-label="Maybe already scheduled" className="rounded-md border border-warn/50 bg-warn/10 px-2.5 py-1.5 text-[0.8rem]">
          <span className="text-warn">Is this already scheduled?</span> Found something similar:
          <ul className="mt-0.5">
            {row.matches.map((m, i) => (
              <li key={i}>
                “{m.title}”, <span className="text-muted">{describe(m)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="flex gap-1.5">
        {row.matches.length > 0 ? (
          <>
            <Button variant="primary" onClick={() => set({ state: "dismissed" })} title="Don't add it again">
              It's already there
            </Button>
            <Button onClick={() => void add(true)} disabled={row.state === "adding"} title="It's something different: add it">
              {isTask ? "Add to tasks anyway" : "Add to calendar anyway"}
            </Button>
          </>
        ) : (
          <>
            <Button variant="primary" onClick={() => void add()} disabled={row.state === "adding"}>
              {isTask ? "Add to tasks" : "Add to calendar"}
            </Button>
            <Button variant="ghost" onClick={() => set({ state: "dismissed" })} title="Don't add this one">
              Dismiss
            </Button>
          </>
        )}
      </div>
    </div>
  );
}
