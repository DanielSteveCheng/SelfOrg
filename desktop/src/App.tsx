import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, errorText, initApi, updates, windowControls } from "./api";
import { Button } from "./components/ui";
import { useToast } from "./components/toast";
import { AppContext, type AppInfo, type Feature, featuresOff, type NavTarget, type TabHandle } from "./context";
import FeedView from "./feed/FeedView";
import GradesView from "./grades/GradesView";
import LearnView from "./learn/LearnView";
import MapView from "./map/MapView";
import NotesView from "./notes/NotesView";
import SettingsView from "./settings/SettingsView";
import SetupView from "./SetupView";
import StudyView from "./study/StudyView";
import { applyTheme, saveTheme, type Theme, themeFrom } from "./theme";
import TodayView from "./today/TodayView";
import type { Config, Setup } from "./types";
import { useUpdateReady } from "./updates";
import { isTyping, keyOf, useLatest } from "./util";

const TABS = [
  { id: "today", label: "Today" },
  { id: "notes", label: "Notes" },
  { id: "study", label: "Study" },
  { id: "learn", label: "Learn" },
  { id: "map", label: "Map" },
  { id: "grades", label: "Grades" },
  { id: "feed", label: "Feed" },
] as const;

type TabId = (typeof TABS)[number]["id"];
type Tab = (typeof TABS)[number];

export default function App() {
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [error, setError] = useState("");
  const [setup, setSetup] = useState<Setup | null>(null); // first start: choose the vault folder
  const [theme, setTheme] = useState<Theme | null>(null);
  const [tab, setTab] = useState<TabId>("today");
  const [settings, setSettings] = useState(false);
  const panes = useRef<Partial<Record<TabId, HTMLDivElement | null>>>({});
  // Tabs that can be asked to open something (a note, a deck, a topic): see navigate().
  const handles = useRef<Partial<Record<TabId, TabHandle | null>>>({});
  const toast = useToast();
  // A downloaded update: offer to restart into it (otherwise it installs when you quit).
  const updateReady = useCallback((version: string) => {
    toast(`SelfOrg ${version} is ready.`, {
      kind: "success", title: "Update downloaded", timeout: 60_000,
      action: { label: "Restart now", run: () => void updates()?.install() },
    });
  }, [toast]);
  useUpdateReady(updateReady);
  // Tabs turned off in Settings → General are hidden (their data stays). Today always shows.
  const disabled = info?.config.disabled ?? "";
  const tabs = useMemo(() => {
    const off = featuresOff({ disabled } as AppInfo["config"]);
    return TABS.filter((t) => t.id === "today" || !off.has(t.id as Feature));
  }, [disabled]);
  const tabsRef = useLatest(tabs);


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
  const focusPane = useCallback((id: TabId) => {
    requestAnimationFrame(() => {
      const pane = panes.current[id];
      (pane?.querySelector<HTMLElement>("[data-autofocus]") ?? pane)?.focus();
    });
  }, []);
  const showTab = useCallback((id: TabId) => {
    setTab(id);
    setSettings(false); // picking a tab leaves Settings
    focusPane(id);
  }, [focusPane]);

  // Jump to an item in the tab that owns it: show the tab, then ask it to open the item.
  const navigateRef = useLatest((target: NavTarget) => {
    const tabFor: Record<NavTarget["kind"], TabId> = { note: "notes", tag: "notes", study: "study", learn: "learn" };
    const id = tabFor[target.kind];
    if (!tabsRef.current.some((t) => t.id === id)) {
      toast(`The ${TABS.find((t) => t.id === id)?.label} tab is turned off. Turn it on in Settings → General.`, { kind: "warning" });
      return;
    }
    showTab(id);
    handles.current[id]?.open(target);
  });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "," && !document.querySelector("[role=dialog]")) {
        e.preventDefault();
        setSettings(true);
        return;
      }
      if (isTyping(e) || document.querySelector("[role=dialog]")) return;
      const k = keyOf(e);
      const n = k ? Number(k) : NaN;
      const visible = tabsRef.current;
      if (n >= 1 && n <= visible.length) {
        e.preventDefault();
        showTab(visible[n - 1].id);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [showTab, tabsRef]);

  // Start: connect to the engine, load settings and the theme, then show Today.
  useEffect(() => {
    (async () => {
      try {
        await initApi();
        const first = await api.get<Setup>("/setup");
        if (!first.chosen) {
          applyTheme(themeFrom({}));
          setSetup(first); // a new computer: ask where the vault goes before anything else
          return;
        }
        const [config, state] = await Promise.all([api.get<Config>("/config"), api.get<Record<string, unknown>>("/state")]);
        const t = themeFrom(state);
        applyTheme(t);
        setTheme(t);
        void updates()?.setAuto(state.updates_auto !== false);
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
  }, [navigateRef]);

  const ready = info !== null;
  // Once the app is on screen, focus starts in Today (so its keys work right away).
  useEffect(() => {
    if (ready) focusPane("today");
  }, [ready, focusPane]);
  // A tab that was just turned off can't stay open.
  if (ready && !tabs.some((t) => t.id === tab)) {
    setTab("today");
  }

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
  if (setup) return <SetupView setup={setup} />;
  if (!info || !theme) {
    return <div className="flex h-full items-center justify-center text-muted">Starting SelfOrg…</div>;
  }

  return (
    <AppContext.Provider value={info}>
      <div className="flex h-full flex-col">
        {/* The title bar too (the window has no frame): drag empty space to move the window. */}
        <nav className="so-titlebar flex h-11 shrink-0 items-center gap-1 bg-bg pl-3" aria-label="Tabs">
          <span className="mr-3 font-semibold tracking-wide">SelfOrg</span>
          <TabBar tabs={tabs} tab={tab} onPick={showTab} />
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
            <Button variant="ghost" title="Settings (Ctrl+,)" onClick={() => setSettings(true)}>
              ⚙
            </Button>
            <Button
              variant="ghost"
              title="Light / dark theme"
              onClick={() => changeTheme({ mode: theme.mode === "dark" ? "light" : "dark" })}
            >
              {theme.mode === "dark" ? "☾" : "☀"}
            </Button>
          </div>
          <WindowButtons />
        </nav>
        <main className="min-h-0 flex-1">
          {tabs.map((t) => (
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
                <NotesView ref={(h) => void (handles.current.notes = h)} />
              ) : t.id === "study" ? (
                <StudyView ref={(h) => void (handles.current.study = h)} active={tab === "study"} />
              ) : t.id === "learn" ? (
                <LearnView ref={(h) => void (handles.current.learn = h)} active={tab === "learn"} />
              ) : t.id === "map" ? (
                <MapView active={tab === "map"} />
              ) : t.id === "grades" ? (
                <GradesView active={tab === "grades"} />
              ) : (
                <FeedView active={tab === "feed"} />
              )}
            </div>
          ))}
        </main>
      </div>
      {settings && (
        <SettingsView
          config={info.config}
          state={info.state}
          theme={theme}
          onTheme={changeTheme}
          onConfig={(config) => setInfo((i) => i && { ...i, config })}
          onState={(key, value) => setInfo((i) => i && { ...i, state: { ...i.state, [key]: value } })}
          onClose={() => setSettings(false)}
        />
      )}
    </AppContext.Provider>
  );
}

/** Minimize, maximize / restore and close, drawn to match the app (the window has no frame). */
function WindowButtons() {
  const [controls] = useState(windowControls); // (read once: the bridge may hand back a new object each time)
  const [maximized, setMaximized] = useState(false);
  useEffect(() => {
    if (!controls) return;
    void controls.state().then((s) => setMaximized(s.maximized));
    const id = controls.onState((s) => setMaximized(s.maximized));
    return () => controls.offState(id);
  }, [controls]);
  if (!controls) return null; // in a plain browser
  const cls = "flex h-full w-12 items-center justify-center text-muted transition-colors hover:text-fg focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-accent";
  const icon = { width: 10, height: 10, viewBox: "0 0 10 10", fill: "none", stroke: "currentColor", strokeWidth: 1.1, "aria-hidden": true } as const;
  return (
    <div className="ml-2 flex h-full self-stretch" role="group" aria-label="Window">
      <button className={`${cls} hover:bg-raised`} title="Minimize" aria-label="Minimize" onClick={() => void controls.minimize()}>
        <svg {...icon}><path d="M0 5.5h10" /></svg>
      </button>
      <button className={`${cls} hover:bg-raised`} title={maximized ? "Restore" : "Maximize"} aria-label={maximized ? "Restore" : "Maximize"}
        onClick={() => void controls.toggleMaximize().then(setMaximized)}>
        {maximized
          ? <svg {...icon}><path d="M2.5 2.5V.5h7v7h-2" /><rect x=".5" y="2.5" width="7" height="7" /></svg>
          : <svg {...icon}><rect x=".5" y=".5" width="9" height="9" /></svg>}
      </button>
      <button className={`${cls} hover:bg-[#e81123] hover:text-white`} title="Close" aria-label="Close" onClick={() => void controls.close()}>
        <svg {...icon}><path d="M.5.5l9 9M9.5.5l-9 9" /></svg>
      </button>
    </div>
  );
}

/** The tab buttons, with one highlight that slides (with a little overshoot) to the active tab. */
function TabBar({ tabs, tab, onPick }: { tabs: readonly Tab[]; tab: TabId; onPick(id: TabId): void }) {
  const bar = useRef<HTMLDivElement>(null);
  const [pill, setPill] = useState<{ x: number; w: number } | null>(null);
  const [animate, setAnimate] = useState(false); // not on first paint (it would slide in from 0)

  useLayoutEffect(() => {
    const measure = () => {
      const el = bar.current?.querySelector<HTMLElement>(`[data-tab="${tab}"]`);
      if (el) setPill({ x: el.offsetLeft, w: el.offsetWidth });
    };
    measure();
    // Re-measure when the text size changes (A− / A+) or fonts finish loading.
    const ro = new ResizeObserver(measure);
    if (bar.current) ro.observe(bar.current);
    return () => ro.disconnect();
  }, [tab]);

  useEffect(() => {
    if (pill && !animate) requestAnimationFrame(() => setAnimate(true));
  }, [pill, animate]);

  return (
    <div ref={bar} role="tablist" className="relative flex gap-0.5">
      {pill && (
        <span
          aria-hidden
          className="absolute top-0 bottom-0 left-0 rounded-md bg-accent"
          style={{
            width: pill.w,
            transform: `translateX(${pill.x}px)`,
            // easeOutBack: fast start, slight overshoot, settles: reads as momentum
            transition: animate && !matchMedia("(prefers-reduced-motion: reduce)").matches ? "transform 380ms cubic-bezier(0.34, 1.4, 0.64, 1), width 380ms cubic-bezier(0.34, 1.4, 0.64, 1)" : "none",
          }}
        />
      )}
      {tabs.map((t, i) => (
        <button
          key={t.id}
          data-tab={t.id}
          role="tab"
          aria-selected={tab === t.id}
          title={`${t.label} (${i + 1})`}
          onClick={() => onPick(t.id)}
          className={`relative z-10 rounded-md px-3 py-1 text-[0.9rem] transition-colors duration-300 ${
            tab === t.id ? "text-on-accent" : "text-muted hover:bg-raised/60 hover:text-fg"
          }`}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}
