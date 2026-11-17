// "Make a study guide / flashcards / cheat sheet" (the TUI's GenerateDialog). Used from Notes
// (g / c / s) and from the Study tab (Regenerate opens it prefilled). Claude runs in the
// background; a toast says when it's done.
import { useEffect, useState } from "react";
import { api, type ApiError, errorText, waitJob } from "../api";
import { Button, Dialog, Field, inputCls } from "../components/ui";
import type { Job } from "../types";

export type StudyKind = "guide" | "cards" | "sheet";

export const KIND_LABEL: Record<StudyKind, string> = { guide: "study guide", cards: "flashcards", sheet: "cheat sheet" };

export interface GenerateRequest {
  kind: StudyKind;
  target: string; // note or folder, vault-relative
  instructions?: string;
  format?: string;
  sides?: number;
  regenerate?: boolean;
}

export default function GenerateDialog({ request, onStarted, onDone, onError, onClose }: {
  request: GenerateRequest;
  onStarted(label: string): void;
  onDone(result: { kind: StudyKind; path: string }): void;
  onError(message: string): void;
  onClose(): void;
}) {
  const [instructions, setInstructions] = useState(request.instructions ?? "");
  const [format, setFormat] = useState(request.format ?? "letter");
  const [sides, setSides] = useState(request.sides ?? 2);
  const [formats, setFormats] = useState<string[]>(["letter"]);
  const label = KIND_LABEL[request.kind];

  useEffect(() => {
    if (request.kind === "sheet") void api.get<{ formats: string[] }>("/study/formats").then((r) => setFormats(r.formats));
  }, [request.kind]);

  const start = async () => {
    onClose();
    try {
      const job = await api.post<Job<{ kind: StudyKind; path: string }>>("/study/generate", {
        kind: request.kind, target: request.target, instructions, format, sides,
      });
      onStarted(`Claude is making ${label} from ${request.target}… (about 20–60 seconds)`);
      onDone(await waitJob(job, 1000));
    } catch (err) {
      onError(errorText(err as ApiError));
    }
  };

  return (
    <Dialog
      title={`${request.regenerate ? "Regenerate" : "Make"} ${label}`}
      onClose={onClose}
      width="max-w-lg"
      onKeyDown={(e) => {
        if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void start();
      }}
      footer={
        <>
          <Button variant="primary" onClick={start} title="Start (ctrl+Enter)">
            {request.regenerate ? "Regenerate" : "Make it"}
          </Button>
          <Button onClick={onClose}>Cancel</Button>
        </>
      }
    >
      <p className="mb-3 text-[0.85rem] text-muted">
        From <span className="text-fg">{request.target}</span>
        {request.kind === "cards" && request.regenerate && ". Review progress is kept for cards whose front doesn't change."}
      </p>
      {request.kind === "sheet" && (
        <div className="grid grid-cols-2 gap-3">
          <Field label="Size">
            <select className={inputCls} value={format} onChange={(e) => setFormat(e.target.value)}>
              {formats.map((f) => <option key={f}>{f}</option>)}
            </select>
          </Field>
          <Field label="Sides">
            <select className={inputCls} value={sides} onChange={(e) => setSides(Number(e.target.value))}>
              <option value={1}>One side</option>
              <option value={2}>Two sides</option>
            </select>
          </Field>
        </div>
      )}
      <Field label="Notes for Claude (optional)" hint="e.g. “focus on chapter 3”, “include the formulas”, “Spanish → English cards”. Remembered for Regenerate.">
        <textarea className={`${inputCls} h-24 resize-none`} value={instructions} onChange={(e) => setInstructions(e.target.value)} data-autofocus />
      </Field>
    </Dialog>
  );
}
