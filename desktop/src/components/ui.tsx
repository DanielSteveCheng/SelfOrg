// Shared building blocks. Every action is a button (mouse) that calls the same function
// as its key binding (keyboard), like the TUI's Toolbar.
import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { keyOf, useLatest } from "../util";
import { icons } from "./icons";

/** A selected / hoverable row in any list (tasks, tree, decks, classes, ...). */
export const rowCls = (selected: boolean) => (selected ? "bg-raised ring-1 ring-accent/50" : "hover:bg-raised/50");

export const inputCls =
  "w-full rounded-md border border-line bg-bg px-2.5 py-1.5 text-fg placeholder:text-muted " +
  "focus:border-accent focus:outline-none";

type Variant = "default" | "primary" | "danger" | "ghost";

const variants: Record<Variant, string> = {
  default: "border border-line bg-raised hover:border-accent",
  primary: "bg-accent text-on-accent hover:opacity-90",
  danger: "border border-danger/60 text-danger hover:bg-danger/10",
  ghost: "text-muted hover:text-fg hover:bg-raised",
};

export function Button({ children, onClick, title, variant = "default", disabled, className = "", type = "button", label }: {
  children: ReactNode;
  onClick?: () => void;
  title?: string;
  label?: string; // accessible name, for icon-only buttons
  variant?: Variant;
  disabled?: boolean;
  className?: string;
  type?: "button" | "submit";
}) {
  return (
    <button
      type={type}
      title={title}
      aria-label={label}
      disabled={disabled}
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 py-1 text-[0.85rem] transition-colors disabled:cursor-default disabled:opacity-40 ${variants[variant]} ${className}`}
    >
      {children}
    </button>
  );
}

/** [label, action, tooltip, name?]: tooltips name the key, e.g. "Mark done (space)". Give icon-only
 * buttons a short name (what screen readers say). */
export type ToolItem = [ReactNode, () => void, string, string?] | null;

export function Toolbar({ items, className = "" }: { items: ToolItem[]; className?: string }) {
  return (
    <div className={`flex flex-wrap items-center gap-1 ${className}`}>
      {items.map((item, i) =>
        item === null ? (
          <span key={i} className="mx-1 h-4 w-px bg-line" />
        ) : (
          <Button key={i} variant="ghost" title={item[2]} label={item[3]} onClick={item[1]} className={item[3] ? "px-2" : ""}>
            {item[0]}
          </Button>
        ),
      )}
    </div>
  );
}

export function Panel({ title, right, toolbar, children, className = "", bodyClass = "", onKeyDown, panelRef, label }: {
  title?: ReactNode;
  right?: ReactNode;
  toolbar?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClass?: string;
  onKeyDown?: (e: React.KeyboardEvent) => void;
  panelRef?: React.Ref<HTMLElement>;
  label?: string;
}) {
  return (
    <section
      ref={panelRef}
      aria-label={label}
      onKeyDown={onKeyDown}
      className={`flex min-h-0 flex-col rounded-panel border border-line bg-panel focus-within:border-accent/60 ${className}`}
    >
      {(title || right) && (
        <header className="flex items-center gap-2 px-3 pt-2.5 pb-1">
          <h2 className="truncate text-[0.95rem] font-semibold">{title}</h2>
          <div className="ml-auto flex items-center gap-1">{right}</div>
        </header>
      )}
      {toolbar && <div className="border-b border-line px-2 pb-1.5">{toolbar}</div>}
      <div className={`min-h-0 flex-1 ${bodyClass}`}>{children}</div>
    </section>
  );
}

/** Esc closes this dialog when it's the topmost one (dialogs open on top of each other: Settings →
 * Calendars → an event), wherever focus is. */
export function useEscapeToClose(ref: { current: HTMLElement | null }, onClose: () => void) {
  const close = useLatest(onClose);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const dialogs = document.querySelectorAll("[role=dialog]");
      if (e.key === "Escape" && dialogs[dialogs.length - 1] === ref.current) close.current();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ref, close]);
}

/** A modal. Esc or a click outside closes it; focus starts on the first field. */
export function Dialog({ title, onClose, children, footer, width = "max-w-lg", onKeyDown }: {
  title: ReactNode;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  width?: string;
  onKeyDown?: (e: React.KeyboardEvent) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const back = useRef<Element | null>(document.activeElement);
  // Layout effect: focus moves in before the next keystroke can reach the panel behind.
  useLayoutEffect(() => {
    // Prefer a marked field, then any field; buttons (like ✕) only as a last resort, since a
    // space typed on ✕ would close the dialog.
    const root = ref.current;
    const first = ["[data-autofocus]", "input:not([disabled]), select, textarea", "footer button, button"]
      .map((sel) => root?.querySelector<HTMLElement>(sel))
      .find(Boolean);
    first?.focus();
    const previous = back.current;
    const dialog = root;
    return () => {
      // Give focus back to where it was, unless the action already moved it somewhere
      // (e.g. "New note" focuses the editor).
      const now = document.activeElement;
      if (!now || now === document.body || dialog?.contains(now)) (previous as HTMLElement | null)?.focus?.();
    };
  }, []);
  // Esc also works when focus fell outside (e.g. a button that got disabled); only the
  // topmost dialog closes.
  useEscapeToClose(ref, onClose);
  return (
    <div
      className="fixed inset-0 z-40 flex items-center justify-center bg-black/50 p-4"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-label={typeof title === "string" ? title : undefined}
        onKeyDown={(e) => {
          e.stopPropagation(); // keys inside a dialog never reach the panels behind it
          if (e.key === "Escape") return onClose();
          if (e.key === "Tab") trapTab(e, ref.current);
          onKeyDown?.(e);
        }}
        className={`flex max-h-[90vh] w-full ${width} flex-col rounded-panel border border-line bg-panel shadow-2xl`}
      >
        <header className="flex items-center border-b border-line px-4 py-3">
          <h2 className="font-semibold">{title}</h2>
          <button className="ml-auto px-1 text-muted hover:text-fg" onClick={onClose} title="Close (Esc)">
            ✕
          </button>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">{children}</div>
        {footer && <footer className="flex items-center gap-2 border-t border-line px-4 py-3">{footer}</footer>}
      </div>
    </div>
  );
}

function trapTab(e: React.KeyboardEvent, root: HTMLElement | null) {
  if (!root) return;
  const items = [...root.querySelectorAll<HTMLElement>("input, select, textarea, button, [tabindex='0'], a[href]")].filter(
    (el) => !el.hasAttribute("disabled"),
  );
  if (!items.length) return;
  const first = items[0], last = items[items.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
}

/** A question with a few answers, each with a key (like the TUI's "o / a / Esc" prompts). */
export function ChoiceDialog({ title, message, choices, onClose }: {
  title: string;
  message: ReactNode;
  choices: { label: string; key: string; run: () => void; variant?: Variant }[];
  onClose: () => void;
}) {
  return (
    <Dialog
      title={title}
      onClose={onClose}
      width="max-w-md"
      onKeyDown={(e) => {
        const c = choices.find((c) => c.key === keyOf(e));
        if (c) {
          e.preventDefault();
          onClose();
          c.run();
        }
      }}
      footer={
        <>
          {choices.map((c, i) => (
            <Button key={c.key} variant={c.variant ?? (i === 0 ? "primary" : "default")} onClick={() => { onClose(); c.run(); }}>
              {c.label} <kbd className="text-[0.7rem] opacity-70">{c.key}</kbd>
            </Button>
          ))}
          <Button variant="ghost" className="ml-auto" onClick={onClose}>
            Cancel <kbd className="text-[0.7rem] opacity-70">Esc</kbd>
          </Button>
        </>
      }
    >
      <div className="text-[0.9rem]">{message}</div>
    </Dialog>
  );
}

/** A labeled field. group: several controls (radio buttons) -> a fieldset with a legend, so each
 * control keeps its own name. */
export function Field({ label, children, hint, group }: { label: string; children: ReactNode; hint?: string; group?: boolean }) {
  if (group) {
    return (
      <fieldset className="mb-3">
        <legend className="mb-1 text-[0.8rem] text-muted">{label}</legend>
        {children}
        {hint && <span className="mt-1 block text-[0.75rem] text-muted">{hint}</span>}
      </fieldset>
    );
  }
  return (
    <label className="mb-3 block">
      <span className="mb-1 block text-[0.8rem] text-muted">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[0.75rem] text-muted">{hint}</span>}
    </label>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="px-3 py-6 text-center text-[0.85rem] text-muted">{children}</div>;
}

/** Ask for one line of text (new note, rename, ...). Enter = OK, Esc = cancel. */
export function PromptDialog({ title, label, initial = "", hint, okLabel = "OK", onOk, onClose }: {
  title: string;
  label: string;
  initial?: string;
  hint?: string;
  okLabel?: string;
  onOk(value: string): Promise<string | void> | string | void; // return an error message to stay open
  onClose(): void;
}) {
  const [value, setValue] = useState(initial);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    if (!value.trim()) return;
    setBusy(true);
    try {
      const err = await onOk(value.trim());
      if (err) setError(err);
      else onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      title={title}
      onClose={onClose}
      width="max-w-md"
      footer={
        <>
          <Button variant="primary" onClick={submit} disabled={busy || !value.trim()}>
            {okLabel}
          </Button>
          <Button onClick={onClose}>Cancel</Button>
        </>
      }
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <Field label={label} hint={hint}>
          <input
            className={inputCls}
            value={value}
            onChange={(e) => {
              setValue(e.target.value);
              setError("");
            }}
            onFocus={(e) => {
              // Select the name part, not the folder or the extension.
              const v = e.target.value;
              const start = v.lastIndexOf("/") + 1;
              const dot = v.lastIndexOf(".");
              e.target.setSelectionRange(start, dot > start ? dot : v.length);
            }}
            data-autofocus
          />
        </Field>
        {error && <p className="text-[0.85rem] text-danger">{error}</p>}
      </form>
    </Dialog>
  );
}

export interface FormField {
  key: string;
  label: string;
  value: string;
  type?: "text" | "number" | "date";
  hint?: string;
  placeholder?: string;
  suggestions?: string[]; // offered as you type (a text field you can still type anything into)
}

/** A small form (the TUI's FormDialog). onOk returns an error message to stay open. */
export function FormDialog({ title, fields, okLabel = "Save", onOk, onClose }: {
  title: string;
  fields: FormField[];
  okLabel?: string;
  onOk(values: Record<string, string>): Promise<string | void> | string | void;
  onClose(): void;
}) {
  const [values, setValues] = useState(() => Object.fromEntries(fields.map((f) => [f.key, f.value])));
  const [error, setError] = useState("");
  const submit = async () => {
    try {
      const err = await onOk(values);
      if (err) setError(err);
      else onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <Dialog
      title={title}
      onClose={onClose}
      width="max-w-md"
      footer={
        <>
          <Button variant="primary" onClick={submit}>{okLabel}</Button>
          <Button onClick={onClose}>Cancel</Button>
        </>
      }
    >
      <form onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        {fields.map((f, i) => (
          <Field key={f.key} label={f.label} hint={f.hint}>
            <input
              className={inputCls}
              type={f.type === "date" ? "date" : "text"}
              inputMode={f.type === "number" ? "decimal" : undefined}
              value={values[f.key]}
              placeholder={f.placeholder}
              list={f.suggestions?.length ? `form-${f.key}-list` : undefined}
              onChange={(e) => { setValues((v) => ({ ...v, [f.key]: e.target.value })); setError(""); }}
              data-autofocus={i === 0 ? true : undefined}
            />
            {!!f.suggestions?.length && (
              <datalist id={`form-${f.key}-list`}>{f.suggestions.map((o) => <option key={o} value={o} />)}</datalist>
            )}
          </Field>
        ))}
        {error && <p className="text-[0.85rem] text-danger">{error}</p>}
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

/** A segmented toggle (radio buttons that look like one control): Overview / Full text, Task / Event,
 * day / week / month. `options`: [value, label, tooltip?]. "inset": the calendar's lighter look. */
export function Segmented<T extends string>({ label, options, value, onChange, title, inset = false, className = "" }: {
  label: string;
  options: readonly (readonly [T, ReactNode, string?])[];
  value: T;
  onChange(value: T): void;
  title?: string;
  inset?: boolean;
  className?: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} title={title}
      className={`flex rounded-md border border-line ${inset ? "p-0.5" : "overflow-hidden"} ${className}`}>
      {options.map(([v, text, tip]) => (
        <button key={v} type="button" role="radio" aria-checked={value === v} title={tip} onClick={() => onChange(v)}
          className={`${inset ? "rounded px-2.5 py-0.5" : "px-2.5 py-1"} ${value === v ? "bg-accent text-on-accent"
            : inset ? "text-muted hover:text-fg" : "text-fg hover:bg-raised"}`}>
          {text}
        </button>
      ))}
    </div>
  );
}

/** A small label: a tag, a priority, "due Dec 4". `tone`: its colors; `className`: its size. */
export function Badge({ children, tone = "bg-accent/15 text-accent", className = "py-0.5 text-[0.75rem]" }: {
  children: ReactNode; tone?: string; className?: string;
}) {
  return <span className={`rounded px-1.5 ${tone} ${className}`}>{children}</span>;
}

/** A filter chip (a toggle button), optionally with ✕ to remove it. "explore": a dashed outline. */
export function Chip({ children, on, onClick, title, onRemove, removeLabel, explore }: {
  children: ReactNode; on: boolean; onClick: () => void; title: string;
  onRemove?: () => void; removeLabel?: string; explore?: boolean;
}) {
  return (
    <span className={`group inline-flex items-center rounded-full border text-[0.8rem] ${on ? "border-accent bg-accent text-on-accent"
      : explore ? "border-dashed border-accent/60 hover:bg-raised" : "border-line hover:bg-raised"}`}>
      <button className="inline-flex items-center gap-1 py-0.5 pl-2.5 pr-1.5" aria-pressed={on} onClick={onClick} title={title}>
        {children}
      </button>
      {onRemove && (
        <button className="mr-1 rounded-full p-0.5 opacity-50 hover:opacity-100" onClick={onRemove} title={removeLabel} aria-label={removeLabel}>
          {icons.close}
        </button>
      )}
    </span>
  );
}
