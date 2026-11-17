// The Grades tab (core/grades.py): weighted categories, drop-lowest, current grade, and what
// you need on the rest for your target. Every row is focusable: Enter / e edits, d deletes.
import { useCallback, useEffect, useState } from "react";
import { api, errorText, runJob } from "../api";
import CanvasGradesDialog from "./CanvasGradesDialog";
import { useToast } from "../components/toast";
import { Button, ChoiceDialog, Empty, type FormField, FormDialog, Panel, Toolbar, rowCls } from "../components/ui";
import { readSyllabus, SyllabusReviewDialog } from "../syllabus/SyllabusDialog";
import { isTyping, keyOf, handleKeys } from "../util";

interface Score { name: string; earned: number; possible: number; date: string }
interface Category { name: string; weight: number; drop_lowest: number; scores: Score[]; average: number | null }
interface CanvasLink { id: number; title: string; current_score: number | null; current_grade: string; synced: string; categories: string[] }
interface Course { name: string; target: string; categories: Category[]; current: number | null; letter: string; explain: string[]; canvas?: CanvasLink | null }
interface Data { courses: Course[]; scale: { letter: string; min: number }[] }

type Form = { title: string; fields: FormField[]; ok: (v: Record<string, string>) => (c: Course[]) => void };
type Del = { label: string; run: (c: Course[]) => void };

const pct = (n: number | null) => (n === null ? "—" : `${n.toFixed(1)}%`);

export default function GradesView({ active }: { active: boolean }) {
  const toast = useToast();
  const [data, setData] = useState<Data | null>(null);
  const [sel, setSel] = useState(0);
  const [form, setForm] = useState<Form | null>(null);
  const [del, setDel] = useState<Del | null>(null);
  const [syllabus, setSyllabus] = useState<Parameters<typeof SyllabusReviewDialog>[0] | null>(null);
  const [canvasOpen, setCanvasOpen] = useState(false);
  const [syncing, setSyncing] = useState(false);

  const load = useCallback(async () => setData(await api.get<Data>("/grades")), []);
  useEffect(() => {
    if (active) void load();
  }, [active, load]);

  const courses = data?.courses ?? [];
  const course = courses[sel];
  // Canvas owns a synced class's name and the categories that came from Canvas: read-only here.
  const lockedCat = (k: Category) => !!course?.canvas?.categories.some((n) => n.toLowerCase() === k.name.toLowerCase());
  const readOnly = (what: string) =>
    toast(`${what} comes from Canvas and is read-only here. Change it in Canvas; it syncs every 30 minutes.`, { kind: "warning" });
  const linkedClass = () => {
    if (!course?.canvas) return false;
    toast(`${course.name} is synced from Canvas. Use “Stop syncing” first to rename or delete it.`, { kind: "warning" });
    return true;
  };
  const renameClass = () => course && !linkedClass() && setForm(courseForm(course));
  const deleteClass = () => course && !linkedClass() && setDel({ label: `the class ${course.name} and all its scores`, run: (cs) => cs.splice(sel, 1) });

  /** Apply an edit to a copy of every course and save it all (the API recomputes the grades). */
  const save = async (edit: (c: Course[]) => void): Promise<string | void> => {
    const copy: Course[] = JSON.parse(JSON.stringify(courses));
    edit(copy);
    try {
      setData(await api.put<Data>("/grades", { courses: copy }));
    } catch (err) {
      return errorText(err);
    }
  };

  const courseForm = (c?: Course): Form => ({
    title: c ? "Edit class" : "New class",
    fields: [{ key: "name", label: "Class name", value: c?.name ?? "", placeholder: "CS 201" }],
    ok: (v) => (cs) => {
      if (c) cs[sel].name = v.name;
      else {
        cs.push({ name: v.name, target: "A", categories: [], current: null, letter: "", explain: [] });
        setSel(cs.length - 1);
      }
    },
  });
  const categoryForm = (ci?: number): Form => {
    const k = ci !== undefined ? course.categories[ci] : undefined;
    return {
      title: k ? "Edit category" : "New category",
      fields: [
        { key: "name", label: "Category", value: k?.name ?? "", placeholder: "Exams" },
        { key: "weight", label: "Weight (% of the final grade)", value: k ? String(k.weight) : "", type: "number" },
        { key: "drop", label: "Drop the lowest … scores", value: String(k?.drop_lowest ?? 0), type: "number" },
      ],
      ok: (v) => (cs) => {
        const next = { name: v.name, weight: v.weight as unknown as number, drop_lowest: Number(v.drop) || 0, scores: k?.scores ?? [], average: null };
        if (ci !== undefined) cs[sel].categories[ci] = next;
        else cs[sel].categories.push(next);
      },
    };
  };
  const scoreForm = (ci: number, si?: number): Form => {
    const s = si !== undefined ? course.categories[ci].scores[si] : undefined;
    return {
      title: s ? "Edit score" : `New score in ${course.categories[ci].name}`,
      fields: [
        { key: "name", label: "Name", value: s?.name ?? "", placeholder: "Midterm" },
        { key: "earned", label: "Points earned", value: s ? String(s.earned) : "", type: "number" },
        { key: "possible", label: "Points possible", value: s ? String(s.possible) : "100", type: "number" },
        { key: "date", label: "Date (optional)", value: s?.date ?? "", type: "date" },
      ],
      ok: (v) => (cs) => {
        const next = { name: v.name, earned: v.earned as unknown as number, possible: v.possible as unknown as number, date: v.date };
        const list = cs[sel].categories[ci].scores;
        if (si !== undefined) list[si] = next;
        else list.push(next);
      },
    };
  };

  const rowKeys = (edit: () => void, remove: () => void, add?: () => void) => (e: React.KeyboardEvent) => {
    const k = keyOf(e);
    const run = k === "Enter" || k === "e" ? edit : k === "d" || k === "Delete" ? remove : k === "a" && add ? add : null;
    if (run) {
      e.preventDefault();
      e.stopPropagation();
      run();
    }
  };

  const listKeys = (e: React.KeyboardEvent) => {
    if (isTyping(e)) return;
    const map: Record<string, () => unknown> = {
      ArrowDown: () => setSel((s) => Math.min(s + 1, courses.length - 1)),
      ArrowUp: () => setSel((s) => Math.max(s - 1, 0)),
      n: () => setForm(courseForm()),
      e: renameClass,
      d: deleteClass,
      c: () => course && setForm(categoryForm()),
    };
    handleKeys(e, map);
  };

  const syncCanvas = async () => {
    setSyncing(true);
    try {
      const r = await runJob<{ grades?: { courses: number; scores: number }; grades_error?: string }>("/canvas/sync");
      if (r.grades_error) toast(r.grades_error, { kind: "error", title: "Canvas grades" });
      else toast(`Synced ${r.grades?.scores ?? 0} scores from Canvas.`, { kind: "success" });
      await load();
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Canvas sync failed" });
    } finally {
      setSyncing(false);
    }
  };

  const unlink = async (link: CanvasLink) => {
    await api.post("/canvas/grades/unlink", { course_id: link.id });
    toast("Stopped syncing from Canvas. The class and its scores stay.");
    await load();
  };

  const importSyllabus = async () => {
    const r = await readSyllabus(toast);
    if (r) setSyllabus({ ...r, onDone: () => void load(), onClose: () => setSyllabus(null) });
  };

  return (
    <div className="grid h-full grid-cols-[minmax(220px,18rem)_minmax(0,1fr)] gap-3 p-3">
      <Panel
        label="Classes"
        title="Grades"
        onKeyDown={listKeys}
        toolbar={
          <Toolbar
            items={[
              ["＋ Class", () => setForm(courseForm()), "New class (n)"],
              ["Rename", renameClass, "Rename the class (e)"],
              ["Delete", deleteClass, "Delete the class (d)"],
              ["Canvas", () => setCanvasOpen(true), "Import classes, weights and scores from Canvas (they stay in sync)"],
              ["Syllabus", () => void importSyllabus(), "Import a syllabus: grading categories, dates and tasks"],
            ]}
          />
        }
      >
        <ul role="listbox" aria-label="Classes" tabIndex={0} data-autofocus className="h-full overflow-y-auto p-1.5 outline-none">
          {data && courses.length === 0 && <Empty>No classes yet. Press n, or import a syllabus.</Empty>}
          {courses.map((c, i) => (
            <li key={c.name + i} role="option" aria-selected={i === sel} onClick={() => setSel(i)}
              className={`flex items-center rounded-md px-3 py-2 text-[0.9rem] ${rowCls(i === sel)}`}>
              <span className="flex-1 truncate font-medium">{c.name}</span>
              {c.canvas && <span className="mr-2 text-[0.7rem] text-warn" title="Synced from Canvas">◆</span>}
              <span className="text-muted">{c.current === null ? "" : `${c.letter} · ${c.current.toFixed(1)}%`}</span>
            </li>
          ))}
        </ul>
      </Panel>

      <Panel
        label="Class"
        title={course?.name ?? "Class"}
        right={course && (
          <div className="flex items-center gap-2">
            <label className="text-[0.85rem] text-muted" htmlFor="target">Target</label>
            <select id="target" className="rounded-md border border-line bg-bg px-2 py-1 text-[0.85rem]" value={course.target}
              onChange={(e) => void save((cs) => (cs[sel].target = e.target.value))}>
              {data?.scale.map((s) => <option key={s.letter} value={s.letter}>{s.letter} ({s.min}%)</option>)}
            </select>
            <Button variant="ghost" onClick={() => setForm(categoryForm())} title="New category (c, in the class list)">＋ Category</Button>
          </div>
        )}
        bodyClass="overflow-y-auto px-4 py-3"
      >
        {!course ? <Empty>Pick or add a class.</Empty> : (
          <>
            <div className="mb-4 flex items-baseline gap-4">
              <span className="text-4xl font-semibold">{course.current === null ? "—" : course.letter}</span>
              <span className="text-xl text-muted">{pct(course.current)}</span>
            </div>
            {course.canvas && (
              <div className="mb-4 flex flex-wrap items-center gap-3 rounded-panel border border-warn/40 bg-warn/5 px-3 py-2 text-[0.85rem]">
                <span className="text-warn">◆ Canvas</span>
                <span>
                  {course.canvas.current_score !== null
                    ? <>Canvas says <b>{course.canvas.current_score.toFixed(1)}%</b>{course.canvas.current_grade ? ` (${course.canvas.current_grade})` : ""}</>
                    : "Canvas hides its total for this class"}
                </span>
                <span className="text-muted">synced {new Date(course.canvas.synced).toLocaleString([], { dateStyle: "short", timeStyle: "short" })}</span>
                <span className="ml-auto flex gap-1">
                  <Button variant="ghost" onClick={() => void syncCanvas()} disabled={syncing} title="Sync Canvas now (also runs every 30 minutes)">
                    {syncing ? "Syncing…" : "Sync now"}
                  </Button>
                  <Button variant="ghost" onClick={() => void unlink(course.canvas!)} title="Stop updating this class from Canvas (it stays)">Stop syncing</Button>
                </span>
              </div>
            )}
            <ul className="mb-5 space-y-1 text-[0.9rem]">
              {course.explain.map((l) => <li key={l} className={l.startsWith("⚠") ? "text-warn" : ""}>{l}</li>)}
            </ul>
            {course.categories.length === 0 && <Empty>Add categories like Exams 50%, Homework 30%, Quizzes 20%.</Empty>}
            {course.categories.map((k, ci) => {
              const locked = lockedCat(k);
              const guard = (fn: () => void) => () => (locked ? readOnly(`“${k.name}”`) : fn());
              return (
              <section key={k.name + ci} className="mb-4 rounded-panel border border-line">
                <div
                  tabIndex={0}
                  onKeyDown={rowKeys(guard(() => setForm(categoryForm(ci))), guard(() => setDel({ label: `the category ${k.name}`, run: (cs) => cs[sel].categories.splice(ci, 1) })), guard(() => setForm(scoreForm(ci))))}
                  title={locked ? "From Canvas: read-only" : "Enter: edit · a: add score · d: delete"}
                  className="flex items-center gap-3 rounded-t-panel bg-raised px-3 py-2 outline-none focus:ring-1 focus:ring-accent"
                >
                  <span className="font-semibold">{k.name}</span>
                  {locked && <span className="text-[0.7rem] text-warn" title="Synced from Canvas: read-only">🔒 Canvas</span>}
                  <span className="text-[0.85rem] text-muted">{k.weight}%{k.drop_lowest ? ` · drop lowest ${k.drop_lowest}` : ""}</span>
                  <span className="ml-auto text-[0.9rem]">{pct(k.average)}</span>
                  {!locked && (
                    <Toolbar items={[
                      ["＋ Score", () => setForm(scoreForm(ci)), "Add a score (a)"],
                      ["Edit", () => setForm(categoryForm(ci)), "Edit the category (Enter)"],
                      ["Delete", () => setDel({ label: `the category ${k.name}`, run: (cs) => cs[sel].categories.splice(ci, 1) }), "Delete the category (d)"],
                    ]} />
                  )}
                </div>
                {k.scores.map((s, si) => (
                  <div
                    key={si}
                    tabIndex={0}
                    onKeyDown={rowKeys(guard(() => setForm(scoreForm(ci, si))), guard(() => setDel({ label: `the score ${s.name}`, run: (cs) => cs[sel].categories[ci].scores.splice(si, 1) })))}
                    onDoubleClick={guard(() => setForm(scoreForm(ci, si)))}
                    title={locked ? "From Canvas: read-only" : "Enter or double-click: edit · d: delete"}
                    className="group grid grid-cols-[1fr_7rem_5rem_6rem_auto] items-center gap-3 border-t border-line px-3 py-1.5 text-[0.88rem] outline-none focus:bg-raised/60"
                  >
                    <span className="truncate">{s.name}</span>
                    <span className="text-muted">{s.date}</span>
                    <span className="text-right font-mono">{s.earned}/{s.possible}</span>
                    <span className="text-right font-mono">{pct(s.possible ? (100 * s.earned) / s.possible : null)}</span>
                    {locked ? <span /> : (
                      <button className="text-[0.75rem] text-muted opacity-0 group-hover:opacity-100 hover:text-danger"
                        onClick={() => setDel({ label: `the score ${s.name}`, run: (cs) => cs[sel].categories[ci].scores.splice(si, 1) })}>
                        Delete
                      </button>
                    )}
                  </div>
                ))}
              </section>
              );
            })}
          </>
        )}
      </Panel>

      {form && <FormDialog title={form.title} fields={form.fields} onOk={(v) => save(form.ok(v))} onClose={() => setForm(null)} />}
      {del && (
        <ChoiceDialog title="Delete" message={<>Delete {del.label}?</>}
          choices={[{ label: "Delete", key: "d", variant: "danger", run: () => void save(del.run) }]} onClose={() => setDel(null)} />
      )}
      {syllabus && <SyllabusReviewDialog {...syllabus} />}
      {canvasOpen && <CanvasGradesDialog onDone={() => void load()} onClose={() => setCanvasOpen(false)} />}
    </div>
  );
}
