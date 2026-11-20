// The Grades tab (core/grades.py): weighted categories, drop-lowest, current grade, and what
// you need on the rest for your target. Every row is focusable: Enter / e edits, d deletes.
// Classes are grouped by term (semester) in folding groups; archived terms fold away at the bottom.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, errorText, runJob } from "../api";
import CanvasGradesDialog from "./CanvasGradesDialog";
import { useToast } from "../components/toast";
import { Button, ChoiceDialog, Empty, type FormField, FormDialog, Panel, Toolbar, rowCls } from "../components/ui";
import { readSyllabus, SyllabusReviewDialog } from "../syllabus/SyllabusDialog";
import { isTyping, keyOf, handleKeys } from "../util";

interface Score { name: string; earned: number; possible: number; date: string }
interface Category { name: string; weight: number; drop_lowest: number; scores: Score[]; average: number | null }
interface CanvasLink { id: number; title: string; current_score: number | null; current_grade: string; synced: string; categories: string[] }
interface Course {
  name: string; target: string; term: string; archived: boolean; categories: Category[];
  current: number | null; letter: string; explain: string[]; canvas?: CanvasLink | null;
}
interface Data { courses: Course[]; scale: { letter: string; min: number }[]; term_now: string; term_next: string }
/** One term's classes (indexes into courses). Archived and current classes of a term are separate groups. */
interface Group { key: string; term: string; archived: boolean; items: number[] }

type Form = { title: string; fields: FormField[]; ok: (v: Record<string, string>) => (c: Course[]) => void };
type Del = { label: string; run: (c: Course[]) => void };

const pct = (n: number | null) => (n === null ? "—" : `${n.toFixed(1)}%`);
const termLabel = (term: string) => term || "No term";

/** Newest term first (the term whose latest class was added last), archived terms after. */
function groupByTerm(courses: Course[]): Group[] {
  const map = new Map<string, Group>();
  courses.forEach((c, i) => {
    const key = `${c.archived ? "a" : "t"}:${c.term}`;
    let g = map.get(key);
    if (!g) map.set(key, (g = { key, term: c.term, archived: c.archived, items: [] }));
    g.items.push(i);
  });
  const all = [...map.values()].sort((a, b) => b.items[b.items.length - 1] - a.items[a.items.length - 1]);
  return [...all.filter((g) => !g.archived), ...all.filter((g) => g.archived)];
}

export default function GradesView({ active }: { active: boolean }) {
  const toast = useToast();
  const [data, setData] = useState<Data | null>(null);
  const [sel, setSel] = useState(0);
  const [form, setForm] = useState<Form | null>(null);
  const [del, setDel] = useState<Del | null>(null);
  const [syllabus, setSyllabus] = useState<Parameters<typeof SyllabusReviewDialog>[0] | null>(null);
  const [canvasOpen, setCanvasOpen] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [toggled, setToggled] = useState<Set<string>>(new Set()); // groups folded/unfolded by hand

  const load = useCallback(async () => setData(await api.get<Data>("/grades")), []);
  useEffect(() => {
    if (active) void load();
  }, [active, load]);

  const courses = useMemo(() => data?.courses ?? [], [data]);
  const latest = useRef(courses); // save() edits the latest list, even from an old Undo toast
  latest.current = courses;
  const course = courses[sel];
  const groups = useMemo(() => groupByTerm(courses), [courses]);
  const folded = (g: Group) => g.archived !== toggled.has(g.key); // archived terms start folded
  const visible = groups.flatMap((g) => (folded(g) ? [] : g.items));
  const terms = [...new Set(courses.map((c) => c.term).filter(Boolean))];
  const currentTerm = () => {
    if (course && !course.archived) return course.term;
    return [...courses].reverse().find((c) => !c.archived)?.term ?? "";
  };
  const toggle = (key: string) => setToggled((t) => {
    const next = new Set(t);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    return next;
  });

  // The first time classes load, start on the newest term's first class (not an archived one).
  const picked = useRef(false);
  useEffect(() => {
    if (!data || picked.current) return;
    picked.current = true;
    if (visible.length && !visible.includes(sel)) setSel(visible[0]);
  }, [data, visible, sel]);
  // Canvas owns a synced class's name and the categories that came from Canvas: read-only here.
  const lockedCat = (k: Category) => !!course?.canvas?.categories.some((n) => n.toLowerCase() === k.name.toLowerCase());
  const readOnly = (what: string) =>
    toast(`${what} comes from Canvas and is read-only here. Change it in Canvas; it syncs every 30 minutes.`, { kind: "warning" });
  const linkedClass = () => {
    if (!course?.canvas) return false;
    toast(`${course.name} is synced from Canvas. Use “Stop syncing” first to rename or delete it.`, { kind: "warning" });
    return true;
  };
  // (Renaming a Canvas class is refused by the API with an explanation; its term can change.)
  const renameClass = () => course && setForm(courseForm(course));
  const deleteClass = () => course && !linkedClass() && setDel({ label: `the class ${course.name} and all its scores`, run: (cs) => cs.splice(sel, 1) });

  /** Apply an edit to a copy of every course and save it all (the API recomputes the grades). */
  const save = async (edit: (c: Course[]) => void): Promise<string | void> => {
    const copy: Course[] = JSON.parse(JSON.stringify(latest.current));
    edit(copy);
    try {
      setData(await api.put<Data>("/grades", { courses: copy }));
    } catch (err) {
      return errorText(err);
    }
  };

  const courseForm = (c?: Course): Form => ({
    title: c ? "Edit class" : "New class",
    fields: [
      { key: "name", label: "Class name", value: c?.name ?? "", placeholder: "CS 201" },
      { key: "term", label: "Term", value: c ? c.term : currentTerm(), placeholder: data?.term_now, suggestions: terms,
        hint: "Pick one of your terms, or type a new one to move the class there." },
    ],
    ok: (v) => (cs) => {
      if (c) Object.assign(cs[sel], { name: v.name, term: v.term.trim() });
      else {
        cs.push({ name: v.name, term: v.term.trim(), archived: false, target: "A", categories: [], current: null, letter: "", explain: [] });
        setSel(cs.length - 1);
      }
    },
  });

  // ---- terms --------------------------------------------------------------------------

  /** Save, and show what went wrong as a toast (for edits made without a form). */
  const saveOrSay = async (edit: (c: Course[]) => void) => {
    const err = await save(edit);
    if (err) toast(err, { kind: "error" });
    return !err;
  };

  const newTerm = () => setForm({
    title: "New term",
    fields: [
      { key: "term", label: "Term", value: data?.term_next ?? "", placeholder: "Spring 2027" },
      { key: "name", label: "First class", value: "", placeholder: "CS 301", hint: "New classes join this term. Archive the old one when it's over." },
    ],
    ok: (v) => (cs) => {
      const term = v.term.trim();
      if (!term) throw new Error("Give the term a name, e.g. Spring 2027.");
      cs.push({ name: v.name, term, archived: false, target: "A", categories: [], current: null, letter: "", explain: [] });
      setSel(cs.length - 1);
      setToggled((t) => new Set([...t].filter((k) => k !== `t:${term}`)));
    },
  });

  const groupOf = (i: number) => groups.find((g) => g.items.includes(i));

  /** Archive a term (it folds away at the bottom; Canvas stops syncing it), or bring it back. */
  const archiveTerm = (g: Group | undefined) => {
    if (!g) return;
    const edit = (term: string, archived: boolean) => (cs: Course[]) => {
      g.items.forEach((i) => Object.assign(cs[i], { term, archived }));
      if (archived && g.items.includes(sel)) {
        const next = cs.findIndex((c) => !c.archived);
        if (next >= 0) setSel(next);
      }
    };
    const done = (term: string, archived: boolean) => {
      const n = g.items.length;
      toast(`${archived ? "Archived" : "Restored"} ${termLabel(term)} (${n} class${n === 1 ? "" : "es"}).`, {
        action: { label: "Undo", run: () => void saveOrSay(edit(g.term, g.archived)) },
      });
    };
    if (g.term || g.archived) {
      void saveOrSay(edit(g.term, !g.archived)).then((ok) => ok && done(g.term, !g.archived));
      return;
    }
    setForm({ // classes without a term get one as they're archived
      title: "Archive these classes",
      fields: [{ key: "term", label: "Which term were they?", value: data?.term_now ?? "", suggestions: terms }],
      ok: (v) => {
        const term = v.term.trim();
        if (!term) throw new Error("Give the term a name, e.g. Fall 2026.");
        return (cs) => {
          edit(term, true)(cs);
          setTimeout(() => done(term, true)); // after the form closes
        };
      },
    });
  };

  const renameTerm = (g: Group) => setForm({
    title: g.term ? `Rename ${g.term}` : "Name this term",
    fields: [{ key: "term", label: "Term", value: g.term || (data?.term_now ?? ""), suggestions: terms,
      hint: "Use another term's name to merge them." }],
    ok: (v) => (cs) => g.items.forEach((i) => (cs[i].term = v.term.trim())),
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
    const at = visible.indexOf(sel);
    const map: Record<string, () => unknown> = {
      ArrowDown: () => visible.length && setSel(visible[Math.min(at + 1, visible.length - 1)]),
      ArrowUp: () => visible.length && setSel(visible[Math.max(at - 1, 0)]),
      n: () => setForm(courseForm()),
      e: renameClass,
      d: deleteClass,
      c: () => course && setForm(categoryForm()),
      t: newTerm,
      a: () => archiveTerm(groupOf(sel)),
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
              ["＋ Class", () => setForm(courseForm()), "New class in the current term (n)"],
              ["＋ Term", newTerm, "Start a new term (semester) with its first class (t)"],
              ["Edit", renameClass, "Rename the class or move it to another term (e)"],
              ["Delete", deleteClass, "Delete the class (d)"],
              [course?.archived ? "Restore term" : "Archive term", () => archiveTerm(groupOf(sel)),
                "Archive the selected class's term when it's over: it folds away at the bottom, and Canvas stops syncing it (a)"],
              ["Canvas", () => setCanvasOpen(true), "Import classes, weights and scores from Canvas (they stay in sync)"],
              ["Syllabus", () => void importSyllabus(), "Import a syllabus: grading categories, dates and tasks"],
            ]}
          />
        }
      >
        <ul role="listbox" aria-label="Classes" tabIndex={0} data-autofocus className="h-full overflow-y-auto p-1.5 outline-none">
          {data && courses.length === 0 && <Empty>No classes yet. Press n, or import a syllabus.</Empty>}
          {groups.map((g, gi) => {
            const isFolded = folded(g);
            return [
              g.archived && !groups[gi - 1]?.archived && (
                <li key="archived" role="presentation" className="mx-2 mt-3 border-t border-line pt-1 text-[0.7rem] text-muted">Archived</li>
              ),
              <li key={g.key} role="presentation" className="group/term mt-1 flex items-center gap-1 px-1 pt-1 pb-1.5">
                <button
                  aria-expanded={!isFolded}
                  onClick={() => toggle(g.key)}
                  title={isFolded ? "Show this term's classes" : "Fold this term away"}
                  className={`flex min-w-0 flex-1 items-center gap-1.5 rounded px-1 py-0.5 text-left text-[0.78rem] font-semibold tracking-wide uppercase hover:text-text ${g.archived ? "text-muted/70" : "text-muted"}`}
                >
                  <span className="w-3 text-center">{isFolded ? "▸" : "▾"}</span>
                  <span className="truncate">{termLabel(g.term)}</span>
                  <span className="font-normal normal-case">· {g.items.length}</span>
                </button>
                <span className="flex gap-0.5 opacity-60 group-hover/term:opacity-100 focus-within:opacity-100">
                  <button className="rounded px-1.5 py-0.5 text-[0.72rem] text-muted hover:bg-raised hover:text-text" onClick={() => renameTerm(g)}
                    title={g.term ? "Rename this term (or merge it into another)" : "Name this term"}>{g.term ? "Rename" : "Name"}</button>
                  <button className="rounded px-1.5 py-0.5 text-[0.72rem] text-muted hover:bg-raised hover:text-text" onClick={() => archiveTerm(g)}
                    title={g.archived ? "Bring this term back" : "Archive this term: it folds away at the bottom, and Canvas stops syncing it"}>
                    {g.archived ? "Restore" : "Archive"}
                  </button>
                </span>
              </li>,
              ...(isFolded ? [] : g.items.map((i) => {
                const c = courses[i];
                return (
                  <li key={c.name + i} role="option" aria-selected={i === sel} onClick={() => setSel(i)}
                    className={`ml-2 flex items-center rounded-md px-3 py-2 text-[0.9rem] ${rowCls(i === sel)} ${c.archived ? "opacity-70" : ""}`}>
                    <span className="flex-1 truncate font-medium">{c.name}</span>
                    {c.canvas && <span className="mr-2 text-[0.7rem] text-warn" title={c.archived ? "Linked to Canvas (not syncing while archived)" : "Synced from Canvas"}>◆</span>}
                    <span className="text-muted">{c.current === null ? "" : `${c.letter} · ${c.current.toFixed(1)}%`}</span>
                  </li>
                );
              })),
            ];
          })}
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
              {course.term && <span className="ml-auto text-[0.85rem] text-muted">{course.term}</span>}
            </div>
            {course.archived && (
              <div className="mb-4 flex items-center gap-3 rounded-panel border border-line bg-raised px-3 py-2 text-[0.85rem]">
                <span>{termLabel(course.term)} is archived{course.canvas ? ": this class isn't syncing from Canvas" : ""}.</span>
                <Button variant="ghost" className="ml-auto" onClick={() => archiveTerm(groupOf(sel))} title="Bring the term back (a)">Restore term</Button>
              </div>
            )}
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
