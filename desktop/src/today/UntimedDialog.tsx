// Classes in an imported schedule that have no set time (lessons "to be arranged"). They're left off
// the calendar; this asks whether to add their times by hand, one weekly event each.
import { useState } from "react";
import { Button, Dialog } from "../components/ui";
import type { CalEvent, Untimed } from "../types";
import { fmtDay } from "../util";
import EventDialog from "./EventDialog";

const NO_PLACE = /arrang|^tba$|^tbd$|^none$/i; // "TO BE ARRANGED" isn't a place

function untimedLabel(u: Untimed): string {
  return u.description ? `${u.title} · ${u.description}` : u.title;
}

export default function UntimedDialog({ calendar, classes, onClose, onAdded }: {
  calendar: string;
  classes: Untimed[];
  onClose(): void;
  onAdded(): void;
}) {
  const [adding, setAdding] = useState<Untimed | null>(null);
  const [added, setAdded] = useState<Set<string>>(new Set());

  return (
    <>
      <Dialog
        title="Classes without set times"
        onClose={onClose}
        footer={<Button variant="primary" onClick={onClose}>Done</Button>}
      >
        <p className="mb-3 text-[0.9rem]">
          “{calendar}” lists {classes.length === 1 ? "a class" : `${classes.length} classes`} you're enrolled in with no meeting
          time, so {classes.length === 1 ? "it isn't" : "they aren't"} on your calendar. Add the times if you have them
          (skip any you've already put on the calendar yourself).
        </p>
        <ul aria-label="Classes without set times" className="divide-y divide-line rounded-md border border-line">
          {classes.map((u) => {
            const key = `${u.title}|${u.first}`;
            return (
              <li key={key} className="flex items-center gap-3 px-3 py-2">
                <div className="min-w-0 flex-1">
                  <div className="truncate">{untimedLabel(u)}</div>
                  <div className="text-[0.78rem] text-muted">
                    {fmtDay(u.first, { month: "short", day: "numeric" })}
                    {u.until ? ` – ${fmtDay(u.until, { month: "short", day: "numeric", year: "numeric" })}` : ""}
                    {u.location && !NO_PLACE.test(u.location) ? ` · ${u.location}` : ""}
                  </div>
                </div>
                {added.has(key) ? (
                  <span className="text-[0.85rem] text-ok">✓ Added</span>
                ) : (
                  <Button onClick={() => setAdding(u)} title={`Add ${u.title} as a weekly event`}>Add times…</Button>
                )}
              </li>
            );
          })}
        </ul>
      </Dialog>
      {adding && (
        <EventDialog
          defaults={{
            day: adding.first, title: untimedLabel(adding), repeat: "weekly", until: adding.until,
            location: NO_PLACE.test(adding.location) ? "" : adding.location,
          }}
          onClose={() => setAdding(null)}
          onSaved={() => {
            setAdded((s) => new Set(s).add(`${adding.title}|${adding.first}`));
            onAdded();
          }}
          onDelete={(_: CalEvent) => {}}
        />
      )}
    </>
  );
}
