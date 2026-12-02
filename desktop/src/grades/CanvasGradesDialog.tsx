// Import grades from Canvas: read your courses (a background job), tick which become classes
// in Grades, then they stay in sync with every Canvas sync. Nothing changes until "Import".
import { useEffect, useState } from "react";
import { api, errorText, waitJob } from "../api";
import { useToast } from "../components/toast";
import { Button, Dialog, Empty, inputCls } from "../components/ui";
import type { Job } from "../types";

interface CanvasCourse {
  id: number;
  name: string;
  title: string;
  weighted: boolean;
  current_score: number | null;
  current_grade: string;
  graded: number;
  ungraded: number;
  linked: boolean;
  exists: boolean;
  categories: { name: string; weight: number; drop_lowest: number; scores: number }[];
}

export default function CanvasGradesDialog({ onDone, onClose }: { onDone(): void; onClose(): void }) {
  const toast = useToast();
  const [jobId, setJobId] = useState("");
  const [courses, setCourses] = useState<CanvasCourse[] | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [chosen, setChosen] = useState<Set<number>>(new Set());
  const [names, setNames] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const job = await api.post<Job<{ courses: CanvasCourse[]; errors: Record<string, string> }>>("/canvas/grades/preview");
        const r = await waitJob(job, 700);
        setJobId(job.id);
        setCourses(r.courses);
        setErrors(r.errors);
        // Pre-tick what's already linked, or anything with grades.
        setChosen(new Set(r.courses.filter((c) => c.linked || c.graded > 0).map((c) => c.id)));
        setNames(Object.fromEntries(r.courses.map((c) => [c.id, c.name])));
      } catch (err) {
        setError(errorText(err));
      }
    })();
  }, []);

  const toggle = (id: number) => setChosen((s) => {
    const next = new Set(s);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    return next;
  });

  const apply = async () => {
    setBusy(true);
    try {
      const r = await api.post<{ courses: number; new: number; scores: number }>("/canvas/grades/apply", {
        job_id: jobId, course_ids: [...chosen], names,
      });
      toast(`Imported ${r.scores} scores into ${r.courses} class${r.courses === 1 ? "" : "es"}${r.new ? ` (${r.new} new)` : ""}. They update with every Canvas sync.`,
        { kind: "success", timeout: 9000 });
      onDone();
      onClose();
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      title="Grades from Canvas"
      onClose={onClose}
      width="max-w-3xl"
      footer={
        <>
          <Button variant="primary" onClick={apply} disabled={!courses || busy || chosen.size === 0}>
            Import {chosen.size} class{chosen.size === 1 ? "" : "es"}
          </Button>
          <Button onClick={onClose}>Cancel</Button>
          <span className="ml-auto text-[0.75rem] text-muted">Read-only: nothing is sent to Canvas. Your own categories are kept.</span>
        </>
      }
    >
      {error ? (
        <p className="text-[0.9rem] text-danger">{error}</p>
      ) : !courses ? (
        <Empty>Reading your courses and grades from Canvas…</Empty>
      ) : courses.length === 0 ? (
        <Empty>Canvas didn't list any active courses.</Empty>
      ) : (
        <ul className="space-y-2">
          {courses.map((c) => (
            <li key={c.id} className={`rounded-panel border px-3 py-2 ${chosen.has(c.id) ? "border-accent/60" : "border-line"}`}>
              <div className="flex items-center gap-3">
                <input type="checkbox" checked={chosen.has(c.id)} onChange={() => toggle(c.id)} aria-label={`Import ${c.title || c.name}`} />
                <input
                  className={`${inputCls} w-40 py-0.5`}
                  value={names[c.id] ?? ""}
                  onChange={(e) => setNames((n) => ({ ...n, [c.id]: e.target.value }))}
                  aria-label="Class name in SelfOrg"
                  title="The class name in Grades. Use an existing class's name to update it."
                />
                <span className="min-w-0 flex-1 truncate text-[0.85rem] text-muted" title={c.title}>{c.title}</span>
                <span className="text-[0.85rem]">
                  {c.current_score !== null ? `Canvas: ${c.current_score.toFixed(1)}%${c.current_grade ? ` (${c.current_grade})` : ""}` : "Canvas total hidden"}
                </span>
              </div>
              <div className="mt-1 pl-7 text-[0.78rem] text-muted">
                {c.linked ? "Linked: updates your class" : c.exists ? "Updates your existing class with this name" : "New class"}
                {" · "}{c.graded} graded{c.ungraded ? `, ${c.ungraded} not graded yet` : ""}
                {" · "}{c.weighted ? "weighted groups" : "graded by total points"}
                {c.categories.length > 0 && (
                  <> · {c.categories.map((k) => `${k.name} ${Math.round(k.weight * 10) / 10}%${k.drop_lowest ? ` (drop ${k.drop_lowest})` : ""}`).join(", ")}</>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {Object.keys(errors).length > 0 && (
        <p className="mt-3 text-[0.8rem] text-warn">
          Canvas wouldn't share grades for: {Object.keys(errors).join(", ")}. (Some teachers hide grades.)
        </p>
      )}
    </Dialog>
  );
}
