// Small notices in the corner (the TUI's app.notify), optionally with one action (e.g. Undo).
import { createContext, type ReactNode, useCallback, useContext, useState } from "react";

type Kind = "info" | "error" | "warning" | "success";

interface Toast {
  id: number;
  message: string;
  title?: string;
  kind: Kind;
  action?: { label: string; run: () => void };
}

type Notify = (message: string, opts?: { title?: string; kind?: Kind; timeout?: number; action?: Toast["action"] }) => void;

const ToastContext = createContext<Notify>(() => {});

export const useToast = () => useContext(ToastContext);

let nextId = 1;

const kindCls: Record<Kind, string> = {
  info: "border-line",
  success: "border-ok/70",
  warning: "border-warn/70",
  error: "border-danger/80",
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const notify = useCallback<Notify>(
    (message, opts = {}) => {
      const toast: Toast = { id: nextId++, message, title: opts.title, kind: opts.kind ?? "info", action: opts.action };
      setToasts((t) => [...t.slice(-4), toast]);
      setTimeout(() => dismiss(toast.id), opts.timeout ?? (toast.kind === "error" ? 9000 : 5000));
    },
    [dismiss],
  );
  return (
    <ToastContext.Provider value={notify}>
      {children}
      <div className="pointer-events-none fixed right-4 bottom-4 z-50 flex w-96 flex-col gap-2" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`pointer-events-auto rounded-panel border-l-4 border border-line bg-raised px-3 py-2 text-[0.85rem] shadow-lg ${kindCls[t.kind]}`}
          >
            {t.title && <div className="font-semibold">{t.title}</div>}
            <div className="flex items-start gap-2">
              <span className="flex-1 break-words">{t.message}</span>
              {t.action && (
                <button
                  className="font-semibold text-accent hover:underline"
                  onClick={() => {
                    t.action!.run();
                    dismiss(t.id);
                  }}
                >
                  {t.action.label}
                </button>
              )}
              <button className="text-muted hover:text-fg" onClick={() => dismiss(t.id)} aria-label="Dismiss">
                ✕
              </button>
            </div>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
