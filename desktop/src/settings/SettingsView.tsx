// Settings, in one place, grouped by tab. Changes save right away:
//  - this computer's config.toml (PUT /config rewrites only the changed lines),
//  - per-computer app state in ~/.selforg/state.json (theme, defaults),
//  - the vault's watchlist (via the Stocks import).
// Opened with ⚙ in the tab bar or Ctrl+, ; Esc, Done or a tab closes it. It sits under the tab bar
// (the window's title bar), so the window buttons keep working.
import { useEffect, useRef, useState } from "react";
import { api, errorText } from "../api";
import { useToast } from "../components/toast";
import { Button, useEscapeToClose } from "../components/ui";
import { type Feature, featuresOff } from "../context";
import type { Theme } from "../theme";
import CanvasDialog from "../today/CanvasDialog";
import FeedsDialog from "../today/FeedsDialog";
import type { Config } from "../types";
import FeedSettings from "./FeedSettings";
import GeneralSection, { FEATURE_ROWS } from "./general";
import GradesSection from "./grades";
import NotesSection from "./notes";
import type { SectionProps } from "./section";
import StudySection from "./study";
import TodaySection from "./today";

const SECTIONS = [
  { id: "general", label: "General" },
  { id: "today", label: "Today" },
  { id: "notes", label: "Notes" },
  { id: "study", label: "Study & Learn" },
  { id: "grades", label: "Grades" },
  { id: "feed", label: "Feed" },
] as const;
type SectionId = (typeof SECTIONS)[number]["id"];



export default function SettingsView({ config, state, theme, onConfig, onState, onTheme, onClose }: {
  config: Config;
  state: Record<string, unknown>;
  theme: Theme;
  onConfig(config: Config): void;
  onState(key: string, value: unknown): void;
  onTheme(patch: Partial<Theme>): void;
  onClose(): void;
}) {
  const toast = useToast();
  const [section, setSection] = useState<SectionId>("general");
  const [dialog, setDialog] = useState<null | "feeds" | "canvas">(null);
  const [saved, setSaved] = useState(0); // bumps on every save, for the "Saved" note
  const tabs = useRef<HTMLDivElement>(null);
  const root = useRef<HTMLDivElement>(null);
  const back = useRef<Element | null>(document.activeElement);

  useEffect(() => {
    tabs.current?.querySelector<HTMLElement>("[aria-selected=true]")?.focus();
    const previous = back.current;
    return () => (previous as HTMLElement | null)?.focus?.();
  }, []);
  useEscapeToClose(root, onClose);

  const setConfig = async (key: keyof Config, value: unknown) => {
    if (config[key] === value) return;
    try {
      onConfig(await api.put<Config>("/config", { values: { [key]: value } }));
      setSaved((n) => n + 1);
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Not saved" });
    }
  };
  const setState = async (key: string, value: unknown) => {
    try {
      await api.put(`/state/${key}`, { value });
      onState(key, value);
      setSaved((n) => n + 1);
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Not saved" });
    }
  };
  const theme_ = (patch: Partial<Theme>) => {
    onTheme(patch);
    setSaved((n) => n + 1);
  };

  // Sections for tabs / features that are turned off are hidden too.
  const off = featuresOff(config);
  const sections = SECTIONS.filter((s) =>
    s.id === "notes" ? !off.has("notes")
      : s.id === "study" ? !(off.has("study") && off.has("learn"))
      : s.id === "grades" ? !off.has("grades") && !off.has("canvas") // (its only setting is Canvas)
      : s.id === "feed" ? !off.has("feed") : true);
  if (!sections.some((s) => s.id === section)) setSection("general");
  // Feature switches save one at a time, each starting from what the previous save left: two quick
  // clicks would otherwise both start from the same old list, and the first change would be lost.
  const featureSaves = useRef<Promise<string>>(Promise.resolve(config.disabled ?? ""));
  const setFeature = (feature: Feature, on: boolean) => {
    featureSaves.current = featureSaves.current.then(async (disabled) => {
      const next = featuresOff({ ...config, disabled });
      if (on) next.delete(feature);
      else next.add(feature);
      const value = FEATURE_ROWS.map(([f]) => f).filter((f) => next.has(f)).join(", ");
      try {
        const saved = await api.put<Config>("/config", { values: { disabled: value } });
        onConfig(saved);
        setSaved((n) => n + 1);
        return saved.disabled ?? "";
      } catch (err) {
        toast(errorText(err), { kind: "error", title: "Not saved" });
        return disabled;
      }
    });
  };

  const tabKeys = (e: React.KeyboardEvent) => {
    const i = sections.findIndex((s) => s.id === section);
    const next = e.key === "ArrowDown" ? i + 1 : e.key === "ArrowUp" ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? sections.length - 1 : null;
    if (next === null) return;
    e.preventDefault();
    const id = sections[(next + sections.length) % sections.length].id;
    setSection(id);
    requestAnimationFrame(() => tabs.current?.querySelector<HTMLElement>(`#settings-tab-${id}`)?.focus());
  };

  const readOnlyConfig = !config.editable;

  const sectionProps: SectionProps = { config, state, theme, readOnlyConfig, setConfig, setState, theme_, setDialog, off, setFeature, toast };
  return (
    <div ref={root} role="dialog" aria-modal="true" aria-label="Settings" className="fixed inset-x-0 top-11 bottom-0 z-30 flex flex-col border-t border-line bg-bg">
      <header className="flex items-center gap-3 border-b border-line bg-panel px-4 py-2">
        <h1 className="text-[1.05rem] font-semibold">Settings</h1>
        <span className="text-[0.78rem] text-muted" aria-live="polite">{saved ? "Saved" : "Changes save as you make them"}</span>
        <Button variant="primary" className="ml-auto" onClick={onClose} title="Close settings (Esc)">Done</Button>
      </header>
      <div className="flex min-h-0 flex-1">
        <div ref={tabs} role="tablist" aria-label="Settings sections" aria-orientation="vertical" onKeyDown={tabKeys}
          className="flex w-52 shrink-0 flex-col gap-0.5 border-r border-line bg-panel p-2">
          {sections.map((s) => (
            <button key={s.id} id={`settings-tab-${s.id}`} role="tab" aria-selected={section === s.id} aria-controls="settings-panel"
              tabIndex={section === s.id ? 0 : -1} onClick={() => setSection(s.id)}
              className={`rounded-md px-3 py-2 text-left text-[0.92rem] outline-none focus-visible:ring-1 focus-visible:ring-accent ${section === s.id ? "bg-raised font-medium text-fg" : "text-muted hover:bg-raised/60 hover:text-fg"}`}>
              {s.label}
            </button>
          ))}
        </div>
        <div id="settings-panel" role="tabpanel" aria-labelledby={`settings-tab-${section}`} className="min-w-0 flex-1 overflow-y-auto px-8 py-6">
          <div className="mx-auto max-w-2xl space-y-8">
            {readOnlyConfig && (
              <p className="rounded-panel border border-warn/40 bg-warn/5 px-3 py-2 text-[0.85rem]">
                This window was started without a settings file, so only the appearance can change.
              </p>
            )}

            {section === "general" && <GeneralSection {...sectionProps} />}

            {section === "today" && <TodaySection {...sectionProps} />}

            {section === "notes" && <NotesSection {...sectionProps} />}

            {section === "study" && <StudySection {...sectionProps} />}

            {section === "grades" && <GradesSection {...sectionProps} />}

            {section === "feed" && <FeedSettings />}
          </div>
        </div>
      </div>
      {dialog === "feeds" && <FeedsDialog onClose={() => setDialog(null)} onChanged={() => {}} />}
      {dialog === "canvas" && <CanvasDialog onClose={() => setDialog(null)} onSynced={() => {}} />}
    </div>
  );
}
