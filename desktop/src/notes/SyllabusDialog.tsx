// Import a syllabus: pick the file, Claude reads it (core/syllabus.py), then tick what to add
// (events, class meetings, tasks, grade categories, a summary note). Duplicates are skipped.
import { useState } from "react";
import { api, desktop, errorText, waitJob } from "../api";
import { useToast } from "../components/toast";
import { Button, Dialog, Empty, Field, inputCls } from "../components/ui";
import type { Job } from "../types";

interface Plan {
  course: string;
  summary: string;
  skipped: string[];
  items: { key: string; kind: string; label: string }[];
}

const FILTERS = [{ name: "Syllabus", extensions: ["pdf", "docx", "pptx", "txt", "md"] }];

/** Pick a file and read it. Calls onPlan with the job id and plan, or reports errors. */
export async function readSyllabus(toast: ReturnType<typeof useToast>, file?: string) {
  const [path] = file ? [file] : await desktop.pickFiles({ filters: FILTERS });
  if (!path) return null;
  toast("Claude is reading the syllabus… (about 30–60 seconds)", { title: "Syllabus", timeout: 8000 });
  try {
    const job = await api.post<Job<Plan>>("/syllabus/read", { file: path });
    const plan = await waitJob(job, 1000);
    return { jobId: job.id, plan };
  } catch (err) {
    toast(errorText(err), { kind: "error", title: "Couldn't read the syllabus" });
    return null;
  }
}

export function SyllabusReviewDialog({ jobId, plan, onDone, onClose }: { jobId: string; plan: Plan; onDone(): void; onClose(): void }) {
  const toast = useToast();
  const [chosen, setChosen] = useState(() => new Set(plan.items.map((i) => i.key)));
  const [course, setCourse] = useState(plan.course);
  const [busy, setBusy] = useState(false);

  const apply = async () => {
    setBusy(true);
    try {
      const c = await api.post<Record<string, number>>("/syllabus/apply", { job_id: jobId, chosen: [...chosen], course });
      const parts = [["events", "events"], ["meetings", "class meetings"], ["tasks", "tasks"], ["grades", "grade categories"]]
        .filter(([k]) => c[k]).map(([k, label]) => `${c[k]} ${label}`);
      toast(`Added ${parts.join(", ") || "nothing new"}${c.duplicates ? ` (skipped ${c.duplicates} already there)` : ""}, plus a summary note.`,
        { kind: "success", title: course, timeout: 9000 });
      onDone();
      onClose();
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    } finally {
      setBusy(false);
    }
  };

  const toggle = (key: string) => setChosen((s) => {
    const next = new Set(s);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    return next;
  });

  return (
    <Dialog
      title="Import syllabus"
      onClose={onClose}
      width="max-w-2xl"
      footer={
        <>
          <Button variant="primary" onClick={apply} disabled={busy}>Add {chosen.size} selected</Button>
          <Button onClick={() => setChosen(new Set(plan.items.map((i) => i.key)))}>All</Button>
          <Button onClick={() => setChosen(new Set())}>None</Button>
          <Button className="ml-auto" onClick={onClose}>Cancel</Button>
        </>
      }
    >
      <Field label="Course">
        <input className={inputCls} value={course} onChange={(e) => setCourse(e.target.value)} />
      </Field>
      {plan.items.length === 0 ? (
        <Empty>Claude didn't find any dates or grading in that file.</Empty>
      ) : (
        <ul className="max-h-[45vh] overflow-y-auto rounded-md border border-line">
          {plan.items.map((i) => (
            <li key={i.key} className="border-b border-line last:border-0">
              <label className="flex cursor-pointer items-center gap-2 px-3 py-1.5 text-[0.85rem] hover:bg-raised/50">
                <input type="checkbox" checked={chosen.has(i.key)} onChange={() => toggle(i.key)} />
                {i.label}
              </label>
            </li>
          ))}
        </ul>
      )}
      {plan.skipped.length > 0 && (
        <details className="mt-3 text-[0.8rem] text-muted">
          <summary>Skipped {plan.skipped.length} (no exact date, etc.)</summary>
          <ul className="mt-1 list-disc pl-5">{plan.skipped.map((s) => <li key={s}>{s}</li>)}</ul>
        </details>
      )}
    </Dialog>
  );
}
