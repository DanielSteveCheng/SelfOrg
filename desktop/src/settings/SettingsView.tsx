// Settings, in one place, grouped by tab. Changes save right away:
//  - this computer's config.toml (PUT /config rewrites only the changed lines),
//  - per-computer app state in ~/.selforg/state.json (theme, defaults),
//  - the vault's watchlist (via the Stocks import).
// Opened with ⚙ in the tab bar or Ctrl+, ; Esc, Done or a tab closes it. It sits under the tab bar
// (the window's title bar), so the window buttons keep working.
import { type ReactNode, useEffect, useRef, useState } from "react";
import { api, desktop, errorText } from "../api";
import { useToast } from "../components/toast";
import { Button, inputCls } from "../components/ui";
import { ASK_SCOPE_KEY } from "../notes/AskPanel";
import type { Theme } from "../theme";
import CanvasDialog from "../today/CanvasDialog";
import FeedsDialog from "../today/FeedsDialog";
import { importPositions } from "../today/importPositions";
import type { Config } from "../types";

const SECTIONS = [
  { id: "general", label: "General" },
  { id: "today", label: "Today" },
  { id: "notes", label: "Notes" },
  { id: "study", label: "Study & Learn" },
  { id: "grades", label: "Grades" },
  { id: "feed", label: "Feed" },
] as const;
type SectionId = (typeof SECTIONS)[number]["id"];

const MODELS = [["sonnet", "Sonnet (balanced, the default)"], ["opus", "Opus (most capable, slower)"], ["haiku", "Haiku (fastest)"]];
const WHISPER = [["", "Automatic (GPU: large-v3-turbo, CPU: small)"], ["tiny", "tiny"], ["base", "base"], ["small", "small"],
  ["medium", "medium"], ["large-v3-turbo", "large-v3-turbo"], ["large-v3", "large-v3"]];
const UI_FONTS = ['"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif', "Inter, system-ui, sans-serif", "Georgia, serif", "system-ui, sans-serif"];
const MONO_FONTS = ['"Cascadia Code", Consolas, ui-monospace, monospace', "Consolas, monospace", '"JetBrains Mono", monospace', "ui-monospace, monospace"];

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
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const dialogs = document.querySelectorAll("[role=dialog]");
      if (e.key === "Escape" && dialogs[dialogs.length - 1] === root.current) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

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

  const tabKeys = (e: React.KeyboardEvent) => {
    const i = SECTIONS.findIndex((s) => s.id === section);
    const next = e.key === "ArrowDown" ? i + 1 : e.key === "ArrowUp" ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? SECTIONS.length - 1 : null;
    if (next === null) return;
    e.preventDefault();
    const id = SECTIONS[(next + SECTIONS.length) % SECTIONS.length].id;
    setSection(id);
    requestAnimationFrame(() => tabs.current?.querySelector<HTMLElement>(`#settings-tab-${id}`)?.focus());
  };

  const readOnlyConfig = !config.editable;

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
          {SECTIONS.map((s) => (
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

            {section === "general" && (
              <>
                <Group title="Appearance">
                  <Row label="Theme">
                    <select className={inputCls} value={theme.mode} onChange={(e) => theme_({ mode: e.target.value as Theme["mode"] })}>
                      <option value="dark">Dark</option>
                      <option value="light">Light</option>
                    </select>
                  </Row>
                  <Row label="Accent color" hint="Buttons, highlights and links.">
                    <div className="flex items-center gap-2">
                      <input type="color" aria-label="Accent color" className="h-8 w-14 cursor-pointer rounded border border-line bg-transparent"
                        value={theme.accent || getComputedStyle(document.documentElement).getPropertyValue("--so-accent").trim() || "#5b9cf0"}
                        onChange={(e) => theme_({ accent: e.target.value })} />
                      {theme.accent && <Button variant="ghost" onClick={() => theme_({ accent: "" })}>Default</Button>}
                    </div>
                  </Row>
                  <Row label="Text size" hint="Also A− / A+ in the tab bar.">
                    <Range label="Text size" value={theme.fontSize} min={10} max={24} unit="px" onChange={(v) => theme_({ fontSize: v })} />
                  </Row>
                  <Row label="Corner roundness">
                    <Range label="Corner roundness" value={theme.radius} min={0} max={16} unit="px" onChange={(v) => theme_({ radius: v })} />
                  </Row>
                  <Row label="Font" hint="Any font installed on this computer.">
                    <TextSetting label="Font" value={theme.fontUi} suggestions={UI_FONTS} onCommit={(v) => theme_({ fontUi: v || UI_FONTS[0] })} />
                  </Row>
                  <Row label="Code font" hint="Code blocks, the weather scene, tables of numbers.">
                    <TextSetting label="Code font" value={theme.fontMono} suggestions={MONO_FONTS} onCommit={(v) => theme_({ fontMono: v || MONO_FONTS[0] })} />
                  </Row>
                </Group>
                <Group title="Claude">
                  <Row label="Model" hint="Used by study guides, flashcards, cheat sheets, Learn, Ask, Organize and the weekly review.">
                    <select className={inputCls} value={config.claude_model} disabled={readOnlyConfig} onChange={(e) => void setConfig("claude_model", e.target.value)}>
                      {MODELS.some(([v]) => v === config.claude_model) ? null : <option value={config.claude_model}>{config.claude_model}</option>}
                      {MODELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                  </Row>
                </Group>
                <Group title="Notifications">
                  <Row label="Desktop notifications" hint="Events, tasks due today, and the Sunday weekly-review nudge.">
                    <Toggle label="Desktop notifications" checked={config.notifications} disabled={readOnlyConfig} onChange={(v) => void setConfig("notifications", v)} />
                  </Row>
                  <Row label="Remind me before events">
                    <NumberSetting label="Minutes before events" value={config.remind_minutes_before} unit="minutes" disabled={readOnlyConfig || !config.notifications}
                      onCommit={(v) => void setConfig("remind_minutes_before", v)} />
                  </Row>
                  <Row label="Daily “due today” summary at">
                    <input type="time" aria-label="Daily summary time" className={`${inputCls} w-32`} value={config.task_reminder_time}
                      disabled={readOnlyConfig || !config.notifications} onChange={(e) => e.target.value && void setConfig("task_reminder_time", e.target.value)} />
                  </Row>
                </Group>
                <Group title="This computer">
                  <Row label="Vault folder" hint="Where your notes, tasks and everything else live (synced). To move it, change “vault” in the settings file and restart.">
                    <div className="flex items-center gap-2">
                      <code className="min-w-0 flex-1 truncate rounded bg-panel px-2 py-1 text-[0.82rem]" title={config.vault}>{config.vault}</code>
                      <Button variant="ghost" onClick={() => void desktop.openPath(config.vault)}>Open</Button>
                    </div>
                  </Row>
                  <Row label="Settings file" hint="These settings, for this computer only (not synced).">
                    <div className="flex items-center gap-2">
                      <code className="min-w-0 flex-1 truncate rounded bg-panel px-2 py-1 text-[0.82rem]" title={config.config_path}>{config.config_path}</code>
                      <Button variant="ghost" onClick={() => void desktop.showInFolder(config.config_path)}>Show</Button>
                    </div>
                  </Row>
                </Group>
              </>
            )}

            {section === "today" && (
              <>
                <Group title="Greeting">
                  <Row label="Your name" hint="“Good evening, …”">
                    <TextSetting label="Your name" value={config.name} disabled={readOnlyConfig} onCommit={(v) => void setConfig("name", v)} />
                  </Row>
                </Group>
                <Group title="Weather">
                  <Row label="Location" hint="A city (“Raleigh, NC”) or “lat,lon”. Empty: found from your internet connection.">
                    <TextSetting label="Weather location" value={config.weather_location} placeholder="Automatic" disabled={readOnlyConfig}
                      onCommit={(v) => void setConfig("weather_location", v)} />
                  </Row>
                  <Row label="Units">
                    <select className={inputCls} value={config.temperature_unit} disabled={readOnlyConfig} onChange={(e) => void setConfig("temperature_unit", e.target.value)}>
                      <option value="fahrenheit">°F (Fahrenheit)</option>
                      <option value="celsius">°C (Celsius)</option>
                    </select>
                  </Row>
                  <Row label="Refresh every">
                    <NumberSetting label="Weather refresh minutes" value={config.weather_refresh_minutes} unit="minutes" min={5} disabled={readOnlyConfig}
                      onCommit={(v) => void setConfig("weather_refresh_minutes", v)} />
                  </Row>
                </Group>
                <Group title="Stocks">
                  <Row label="Import from Fidelity" hint="In Fidelity: Accounts → Positions → Download. Pick that .csv to add every ticker you hold. Also “Import” in the Stocks panel.">
                    <Button onClick={() => void importPositions(toast)}>Import positions file…</Button>
                  </Row>
                  <Row label="Refresh quotes every" hint="0 = only when you press ↻.">
                    <NumberSetting label="Stock refresh seconds" value={config.stock_refresh_seconds} unit="seconds" disabled={readOnlyConfig}
                      onCommit={(v) => void setConfig("stock_refresh_seconds", v)} />
                  </Row>
                </Group>
                <Group title="Calendar">
                  <Row label="Calendars" hint="Google / Outlook subscriptions and .ics files (e.g. your class schedule). Read-only.">
                    <Button onClick={() => setDialog("feeds")}>Manage calendars…</Button>
                  </Row>
                  <Row label="Canvas" hint="Your school's Canvas address and access token, for assignments and grades.">
                    <Button onClick={() => setDialog("canvas")}>Canvas settings…</Button>
                  </Row>
                </Group>
              </>
            )}

            {section === "notes" && (
              <>
                <Group title="Editor">
                  <Row label="Live preview" hint="Hide Markdown symbols except on the line you're editing. Also the Live button above a note.">
                    <Toggle label="Live preview" checked={state.live_preview !== false} onChange={(v) => void setState("live_preview", v)} />
                  </Row>
                </Group>
                <Group title="Ask your notes">
                  <Row label="Search by default" hint="Where the chat bubble's questions look first. You can change it in the chat, or just ask Claude to look elsewhere.">
                    <select className={inputCls} value={state[ASK_SCOPE_KEY] === "all" ? "all" : "note"} onChange={(e) => void setState(ASK_SCOPE_KEY, e.target.value)}>
                      <option value="note">The open note's folder</option>
                      <option value="all">All notes</option>
                    </select>
                  </Row>
                </Group>
                <Group title="Recording">
                  <Row label="Speech-to-text model" hint="Bigger is more accurate but slower. Takes effect for the next recording after a restart.">
                    <select className={inputCls} value={config.transcribe_model} disabled={readOnlyConfig} onChange={(e) => void setConfig("transcribe_model", e.target.value)}>
                      {WHISPER.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                  </Row>
                </Group>
              </>
            )}

            {section === "study" && (
              <>
                <Group title="Claude">
                  <Row label="Model" hint="Shared with everything else that uses Claude (General → Claude).">
                    <select className={inputCls} value={config.claude_model} disabled={readOnlyConfig} onChange={(e) => void setConfig("claude_model", e.target.value)}>
                      {MODELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                  </Row>
                </Group>
                <Group title="Claude Code skills">
                  <Row label="Flashcards and cheat sheets in Claude Code" hint="Copies SelfOrg's skills to ~/.claude/skills, so Claude Code makes the same decks and sheets. Run again after updating SelfOrg.">
                    <Button onClick={async () => {
                      try {
                        const r = await api.post<{ installed: string[] }>("/skills/install");
                        toast(`Installed: ${r.installed.join(", ")}`, { kind: "success" });
                      } catch (err) {
                        toast(errorText(err), { kind: "error" });
                      }
                    }}>Install / update skills</Button>
                  </Row>
                </Group>
              </>
            )}

            {section === "grades" && (
              <Group title="Canvas">
                <Row label="Grades from Canvas" hint="Linked classes update with every Canvas sync (every 30 minutes). Pick classes with Canvas on the Grades toolbar.">
                  <Button onClick={() => setDialog("canvas")}>Canvas settings…</Button>
                </Row>
              </Group>
            )}

            {section === "feed" && <FeedSettings />}
          </div>
        </div>
      </div>
      {dialog === "feeds" && <FeedsDialog onClose={() => setDialog(null)} onChanged={() => {}} />}
      {dialog === "canvas" && <CanvasDialog onClose={() => setDialog(null)} onSynced={() => {}} />}
    </div>
  );
}

type FeedConfig = { keywords: string[]; news: boolean; daily: boolean; news_sources: string[]; has_key: boolean };

/** The Feed tab's settings: synced ones in <vault>/_feed/feed.json, the OpenAlex key on this computer. */
function FeedSettings() {
  const toast = useToast();
  const [cfg, setCfg] = useState<FeedConfig | null>(null);
  const [key, setKey] = useState("");
  const [sources, setSources] = useState("");
  useEffect(() => {
    void api.get<{ config: FeedConfig }>("/feed").then((d) => {
      setCfg(d.config);
      setSources(d.config.news_sources.join("\n"));
    });
  }, []);
  const save = async (patch: Partial<FeedConfig>) => {
    try {
      const r = await api.put<{ config: FeedConfig }>("/feed/config", patch);
      setCfg(r.config);
      setSources(r.config.news_sources.join("\n"));
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  };
  if (!cfg) return null;
  return (
    <>
      <Group title="Searching">
        <Row label="Look for new articles every day" hint="In the background, once a day. ↻ on the Feed tab searches right away.">
          <Toggle label="Look for new articles every day" checked={cfg.daily} onChange={(v) => void save({ daily: v })} />
        </Row>
        <Row label="OpenAlex key (optional)" hint="Adds OpenAlex's 250 million papers to arXiv and Semantic Scholar. The key is free at openalex.org/settings/api. It stays on this computer.">
          <span className="flex gap-2">
            <input className={inputCls} type="password" aria-label="OpenAlex key" value={key} onChange={(e) => setKey(e.target.value)}
              placeholder={cfg.has_key ? "Saved (type to replace)" : "Paste your key"} />
            <Button onClick={async () => {
              const r = await api.put<{ has_key: boolean }>("/feed/key", { openalex_key: key });
              setCfg({ ...cfg, has_key: r.has_key });
              setKey("");
              toast(r.has_key ? "OpenAlex key saved." : "OpenAlex key removed.", { kind: "success" });
            }}>{key ? "Save" : cfg.has_key ? "Remove" : "Save"}</Button>
          </span>
        </Row>
      </Group>
      <Group title="News">
        <Row label="Include news articles" hint="Headlines from Google News, only from the sites below.">
          <Toggle label="Include news articles" checked={cfg.news} onChange={(v) => void save({ news: v })} />
        </Row>
        <Row label="Reputable news sites" hint="One site per line (e.g. nature.com). Subdomains count. Saved when you click away.">
          <textarea className={`${inputCls} h-40 font-mono text-[0.8rem]`} aria-label="Reputable news sites" value={sources}
            disabled={!cfg.news} onChange={(e) => setSources(e.target.value)}
            onBlur={() => void save({ news_sources: sources.split(/[\n,]+/).map((s) => s.trim()).filter(Boolean) })} />
        </Row>
      </Group>
    </>
  );
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title}>
      <h2 className="mb-2 text-[0.78rem] font-semibold tracking-wide text-muted uppercase">{title}</h2>
      <div className="divide-y divide-line rounded-panel border border-line bg-panel">{children}</div>
    </section>
  );
}

function Row({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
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
function TextSetting({ label, value, onCommit, placeholder, suggestions, disabled }: {
  label: string; value: string; onCommit(v: string): void; placeholder?: string; suggestions?: string[]; disabled?: boolean;
}) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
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

function NumberSetting({ label, value, onCommit, unit, min = 0, disabled }: {
  label: string; value: number; onCommit(v: number): void; unit: string; min?: number; disabled?: boolean;
}) {
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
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

function Range({ label, value, min, max, unit, onChange }: { label: string; value: number; min: number; max: number; unit: string; onChange(v: number): void }) {
  return (
    <span className="flex items-center gap-3">
      <input type="range" aria-label={label} min={min} max={max} value={value} onChange={(e) => onChange(Number(e.target.value))} className="flex-1 accent-[var(--so-accent)]" />
      <span className="w-12 text-right font-mono text-[0.85rem]">{value}{unit}</span>
    </span>
  );
}

function Toggle({ label, checked, onChange, disabled }: { label: string; checked: boolean; onChange(v: boolean): void; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
      className={`relative h-6 w-11 rounded-full transition-colors disabled:opacity-40 ${checked ? "bg-accent" : "bg-line"}`}>
      <span className={`absolute top-0.5 left-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${checked ? "translate-x-5" : ""}`} />
    </button>
  );
}
