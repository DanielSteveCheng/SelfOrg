// A small drop-down menu (the ⋯ options button): click or Enter opens it, ↑/↓ move, Enter picks,
// Esc or a click elsewhere closes it.
import { type ReactNode, useEffect, useRef, useState } from "react";

export type MenuItem = { label: ReactNode; run: () => void; hint?: string; disabled?: boolean } | null; // null = divider

export function Menu({ label, title, items, className = "" }: { label: ReactNode; title: string; items: MenuItem[]; className?: string }) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const entries = () => [...(list.current?.querySelectorAll<HTMLButtonElement>("[role=menuitem]:not([disabled])") ?? [])];

  useEffect(() => {
    if (!open) return;
    entries()[0]?.focus();
    const away = (e: MouseEvent) => {
      if (!list.current?.contains(e.target as Node) && !button.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("mousedown", away);
    return () => window.removeEventListener("mousedown", away);
  }, [open]);

  const close = () => {
    setOpen(false);
    button.current?.focus();
  };
  const onKey = (e: React.KeyboardEvent) => {
    const all = entries();
    const at = all.indexOf(document.activeElement as HTMLButtonElement);
    const go = (i: number) => all[(i + all.length) % all.length]?.focus();
    if (e.key === "ArrowDown") go(at + 1);
    else if (e.key === "ArrowUp") go(at - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(all.length - 1);
    else if (e.key === "Escape" || e.key === "Tab") close();
    else return;
    e.preventDefault();
    e.stopPropagation();
  };

  return (
    <div className={`relative ${className}`}>
      <button
        ref={button}
        type="button"
        title={title}
        aria-label={title}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" && !open) {
            e.preventDefault();
            setOpen(true);
          }
        }}
        className="rounded-md px-2 py-0.5 text-muted hover:bg-raised hover:text-fg"
      >
        {label}
      </button>
      {open && (
        <div ref={list} role="menu" aria-label={title} onKeyDown={onKey}
          className="absolute right-0 z-30 mt-1 min-w-64 rounded-panel border border-line bg-panel p-1 shadow-xl">
          {items.map((item, i) =>
            item === null ? <div key={i} role="separator" className="my-1 border-t border-line" /> : (
              <button
                key={i}
                role="menuitem"
                type="button"
                disabled={item.disabled}
                onClick={() => {
                  close();
                  item.run();
                }}
                className="flex w-full items-center gap-3 rounded-md px-2.5 py-1.5 text-left text-[0.88rem] outline-none hover:bg-raised focus:bg-raised disabled:opacity-40"
              >
                <span className="flex-1">{item.label}</span>
                {item.hint && <span className="text-[0.75rem] text-muted">{item.hint}</span>}
              </button>
            ))}
        </div>
      )}
    </div>
  );
}
