// Settings controls: a titled group of rows, a row (label + hint + control), and inputs that save
// as you go (text and numbers when you leave the field or press Enter, ranges and switches at once).
import { type ReactNode, useState } from "react";
import { inputCls } from "../components/ui";

export function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title}>
      <h2 className="mb-2 text-[0.78rem] font-semibold tracking-wide text-muted uppercase">{title}</h2>
      <div className="divide-y divide-line rounded-panel border border-line bg-panel">{children}</div>
    </section>
  );
}

export function Row({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] items-center gap-4 px-4 py-3">
      <div>
        <div className="text-[0.92rem]">{label}</div>
        {hint && <div className="mt-0.5 text-[0.78rem] text-muted">{hint}</div>}
      </div>
      <div className="min-w-0">{children}</div>
    </div>
  );
}

/** A text field that saves when you leave it or press Enter. */
export function TextSetting({ label, value, onCommit, placeholder, suggestions, disabled }: {
  label: string; value: string; onCommit(v: string): void; placeholder?: string; suggestions?: string[]; disabled?: boolean;
}) {
  const [text, setText] = useState(value);
  const [saved, setSaved] = useState(value); // a new value from outside replaces what's typed
  if (saved !== value) {
    setSaved(value);
    setText(value);
  }
  const commit = () => text.trim() !== value && onCommit(text.trim());
  const id = `list-${label.replace(/\W+/g, "-")}`;
  return (
    <>
      <input className={inputCls} aria-label={label} value={text} placeholder={placeholder} disabled={disabled} list={suggestions ? id : undefined}
        onChange={(e) => setText(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && commit()} />
      {suggestions && <datalist id={id}>{suggestions.map((s) => <option key={s} value={s} />)}</datalist>}
    </>
  );
}

export function NumberSetting({ label, value, onCommit, unit, min = 0, disabled }: {
  label: string; value: number; onCommit(v: number): void; unit: string; min?: number; disabled?: boolean;
}) {
  const [text, setText] = useState(String(value));
  const [saved, setSaved] = useState(value); // a new value from outside replaces what's typed
  if (saved !== value) {
    setSaved(value);
    setText(String(value));
  }
  const commit = () => {
    const n = Number(text);
    if (Number.isFinite(n) && n >= min && Math.round(n) !== value) onCommit(Math.round(n));
    else setText(String(value));
  };
  return (
    <span className="flex items-center gap-2">
      <input className={`${inputCls} w-24`} aria-label={label} inputMode="numeric" value={text} disabled={disabled}
        onChange={(e) => setText(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && commit()} />
      <span className="text-[0.85rem] text-muted">{unit}</span>
    </span>
  );
}

export function Range({ label, value, min, max, unit, onChange }: { label: string; value: number; min: number; max: number; unit: string; onChange(v: number): void }) {
  return (
    <span className="flex items-center gap-3">
      <input type="range" aria-label={label} min={min} max={max} value={value} onChange={(e) => onChange(Number(e.target.value))} className="flex-1 accent-[var(--so-accent)]" />
      <span className="w-12 text-right font-mono text-[0.85rem]">{value}{unit}</span>
    </span>
  );
}

export function Toggle({ label, checked, onChange, disabled }: { label: string; checked: boolean; onChange(v: boolean): void; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
      className={`relative h-6 w-11 rounded-full transition-colors disabled:opacity-40 ${checked ? "bg-accent" : "bg-line"}`}>
      <span className={`absolute top-0.5 left-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${checked ? "translate-x-5" : ""}`} />
    </button>
  );
}
