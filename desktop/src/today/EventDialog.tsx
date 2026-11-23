// New / edit event form. Validation happens in core/events.py (make_event); its message is shown here.
import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import { Button, Dialog, Field, inputCls } from "../components/ui";
import { EVENT_HEX } from "../theme";
import type { CalEvent } from "../types";

export interface EventDefaults {
  day: string;
  start?: string;
  end?: string;
  title?: string;
  location?: string;
  repeat?: string;
  until?: string;
}

interface Options {
  colors: Record<string, string>;
  repeats: Record<string, string>;
}

let options: Promise<Options> | null = null;
const getOptions = () => (options ??= api.get<Options>("/calendar/options"));

export default function EventDialog({ event, defaults, onClose, onSaved, onDelete }: {
  event?: CalEvent;
  defaults?: EventDefaults;
  onClose(): void;
  onSaved(): void;
  onDelete(ev: CalEvent): void;
}) {
  const [opts, setOpts] = useState<Options | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState(() => ({
    // Editing a repeating event edits the series, which starts on its first day.
    day: event ? (event.origin ?? event.day) : (defaults?.day ?? ""),
    title: event?.title ?? defaults?.title ?? "",
    start: event?.start ?? defaults?.start ?? "",
    end: event?.end ?? defaults?.end ?? "",
    location: event?.location ?? defaults?.location ?? "",
    repeat: event?.repeat ?? defaults?.repeat ?? "",
    until: event?.until ?? defaults?.until ?? "",
    color: event?.color ?? "magenta",
  }));
  const set = (patch: Partial<typeof form>) => setForm((f) => ({ ...f, ...patch }));

  useEffect(() => {
    void getOptions().then(setOpts);
  }, []);

  const save = async () => {
    setSaving(true);
    setError("");
    try {
      if (event) await api.put("/calendar/events", { old: event, new: form });
      else await api.post("/calendar/events", form);
      onSaved();
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      title={event ? (event.repeat ? "Edit repeating event" : "Edit event") : "New event"}
      onClose={onClose}
      footer={
        <>
          <Button variant="primary" type="submit" onClick={save} disabled={saving}>
            Save
          </Button>
          <Button onClick={onClose}>Cancel</Button>
          {event && (
            <Button variant="danger" className="ml-auto" onClick={() => onDelete(event)}>
              Delete…
            </Button>
          )}
        </>
      }
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <Field label="Title">
          <input className={inputCls} value={form.title} onChange={(e) => set({ title: e.target.value })} data-autofocus />
        </Field>
        <div className="grid grid-cols-3 gap-3">
          <Field label={form.repeat ? "First day" : "Date"}>
            <input type="date" className={inputCls} value={form.day} onChange={(e) => set({ day: e.target.value })} />
          </Field>
          <Field label="Start" hint="Empty = all day">
            <input type="time" className={inputCls} value={form.start} onChange={(e) => set({ start: e.target.value })} />
          </Field>
          <Field label="End">
            <input type="time" className={inputCls} value={form.end} onChange={(e) => set({ end: e.target.value })} />
          </Field>
        </div>
        <Field label="Location">
          <input className={inputCls} value={form.location} onChange={(e) => set({ location: e.target.value })} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Repeat">
            <select className={inputCls} value={form.repeat} onChange={(e) => set({ repeat: e.target.value, until: e.target.value ? form.until : "" })}>
              {Object.entries(opts?.repeats ?? { "": "Does not repeat" }).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Until (optional)">
            <input
              type="date"
              className={inputCls}
              value={form.until}
              disabled={!form.repeat}
              onChange={(e) => set({ until: e.target.value })}
            />
          </Field>
        </div>
        <Field label="Color">
          <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Color">
            {Object.entries(opts?.colors ?? {}).map(([name, label]) => (
              <button
                key={name}
                type="button"
                role="radio"
                aria-checked={form.color === name}
                title={label}
                onClick={() => set({ color: name })}
                className={`h-6 w-6 rounded-full border-2 ${form.color === name ? "border-fg" : "border-transparent"}`}
                style={{ background: EVENT_HEX[name] }}
              />
            ))}
          </div>
        </Field>
        {error && <p className="text-[0.85rem] text-danger">{error}</p>}
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
