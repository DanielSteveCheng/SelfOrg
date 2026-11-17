import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorText, initApi } from "./api";
import { Button } from "./components/ui";
import { AppContext, type AppInfo, type NavTarget } from "./context";
import AskView from "./ask/AskView";
import GradesView from "./grades/GradesView";
import LearnView from "./learn/LearnView";
import MapView from "./map/MapView";
import NotesView from "./notes/NotesView";
import StudyView from "./study/StudyView";
import { applyTheme, saveTheme, type Theme, themeFrom } from "./theme";
import TodayView from "./today/TodayView";
import type { Config } from "./types";
import { isTyping, keyOf } from "./util";

const TABS = [
  { id: "today", label: "Today" },
  { id: "notes", label: "Notes" },
  { id: "study", label: "Study" },
  { id: "learn", label: "Learn" },
  { id: "map", label: "Map" },
  { id: "ask", label: "Ask" },
  { id: "grades", label: "Grades" },
] as const;

type TabId = (typeof TABS)[number]["id"];

export default function App() {
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [error, setError] = useState("");
  const [theme, setTheme] = useState<Theme | null>(null);
  const [tab, setTab] = useState<TabId>("today");
  const panes = useRef<Partial<Record<TabId, HTMLDivElement | null>>>({});
  // Jump requests for each tab (n makes a repeated request to the same place still fire).
  const [requests, setRequests] = useState<Partial<Record<TabId, NavTarget & { n: number }>>>({});

  useEffect(() => {
    (async () => {
      try {
        await initApi();
        const [config, state] = await Promise.all([api.get<Config>("/config"), api.get<Record<string, unknown>>("/state")]);
        const t = themeFrom(state);
        applyTheme(t);
        setTheme(t);
        const sep = config.vault.includes("\\") ? "\\" : "/";
        setInfo({
          config,
          state,
          vaultPath: (rel) => config.vault + sep + rel.split("/").join(sep),
          navigate: (target) => navigateRef.current(target),
        });
      } catch (err) {
        setError(errorText(err));
      }
    })();
  }, []);

  const changeTheme = useCallback((patch: Partial<Theme>) => {
    setTheme((t) => {
      if (!t) return t;
      const next = { ...t, ...patch };
      applyTheme(next);
      void saveTheme(next);
      return next;
    });
  }, []);

  // Switching tabs moves focus into the new pane right away (its [data-autofocus] element),
  // so its keys work without an extra click.
  const showTab = useCallback((id: TabId) => {
    setTab(id);
    requestAnimationFrame(() => {
      const pane = panes.current[id];
      (pane?.querySelector<HTMLElement>("[data-autofocus]") ?? pane)?.focus();
    });
  }, []);

  // Jump to an item in the tab that owns it (the TUI's app.navigate_to).
  const navigateRef = useRef<(t: NavTarget) => void>(() => {});
  navigateRef.current = (target: NavTarget) => {
    const tabFor: Record<NavTarget["kind"], TabId> = { note: "notes", tag: "notes", study: "study", learn: "learn" };
    const id = tabFor[target.kind];
    setRequests((r) => ({ ...r, [id]: { ...target, n: (r[id]?.n ?? 0) + 1 } }));
    showTab(id);
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e) || document.querySelector("[role=dialog]")) return;
      const k = keyOf(e);
      const n = k ? Number(k) : NaN;
      if (n >= 1 && n <= TABS.length) {
        e.preventDefault();
        showTab(TABS[n - 1].id);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [showTab]);

  useEffect(() => {
    if (info) showTab("today");
  }, [info, showTab]);

  if (error) {
    return (
      <div className="flex h-full items-center justify-center p-8">
        <div className="max-w-lg rounded-panel border border-danger/60 bg-panel p-5">
          <h1 className="mb-2 font-semibold text-danger">SelfOrg couldn't start</h1>
          <pre className="whitespace-pre-wrap text-[0.85rem] text-muted">{error}</pre>
        </div>
      </div>
    );
  }
  if (!info || !theme) {
    return <div className="flex h-full items-center justify-center text-muted">Starting SelfOrg…</div>;
  }

  return (
    <AppContext.Provider value={info}>
      <div className="flex h-full flex-col">
        <nav className="flex items-center gap-1 border-b border-line bg-panel px-3 py-1.5" aria-label="Tabs">
          <span className="mr-3 font-semibold tracking-wide">SelfOrg</span>
          <div role="tablist" className="flex gap-0.5">
            {TABS.map((t, i) => (
              <button
                key={t.id}
                role="tab"
                aria-selected={tab === t.id}
                title={`${t.label} (${i + 1})`}
                onClick={() => showTab(t.id)}
                className={`rounded-md px-3 py-1 text-[0.9rem] ${
                  tab === t.id ? "bg-accent text-on-accent" : "text-muted hover:bg-raised hover:text-fg"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
          <div className="ml-auto flex items-center gap-1">
            <span className="mr-2 max-w-80 truncate text-[0.75rem] text-muted" title={info.config.vault}>
              {info.config.vault}
            </span>
            <Button variant="ghost" title="Smaller text" onClick={() => changeTheme({ fontSize: Math.max(10, theme.fontSize - 1) })}>
              A−
            </Button>
            <Button variant="ghost" title="Larger text" onClick={() => changeTheme({ fontSize: Math.min(24, theme.fontSize + 1) })}>
              A+
            </Button>
            <Button
              variant="ghost"
              title="Light / dark theme"
              onClick={() => changeTheme({ mode: theme.mode === "dark" ? "light" : "dark" })}
            >
              {theme.mode === "dark" ? "☾" : "☀"}
            </Button>
          </div>
        </nav>
        <main className="min-h-0 flex-1">
          {TABS.map((t) => (
            <div
              key={t.id}
              ref={(el) => void (panes.current[t.id] = el)}
              role="tabpanel"
              tabIndex={-1}
              hidden={tab !== t.id}
              className="h-full outline-none"
            >
              {t.id === "today" ? (
                <TodayView active={tab === "today"} />
              ) : t.id === "notes" ? (
                <NotesView request={requests.notes ?? null} />
              ) : t.id === "study" ? (
                <StudyView request={requests.study ?? null} active={tab === "study"} />
              ) : t.id === "learn" ? (
                <LearnView request={requests.learn ?? null} active={tab === "learn"} />
              ) : t.id === "map" ? (
                <MapView active={tab === "map"} />
              ) : t.id === "ask" ? (
                <AskView active={tab === "ask"} />
              ) : (
                <GradesView active={tab === "grades"} />
              )}
            </div>
          ))}
        </main>
      </div>
    </AppContext.Provider>
  );
}
