// Settings → General.
import type { Feature } from "../context";
import { Group, NumberSetting, Range, Row, TextSetting, Toggle } from "./controls";
import { Button, inputCls } from "../components/ui";
import { desktop, updates } from "../api";
import { updateText, useUpdateState } from "../updates";
import type { Theme } from "../theme";
import type { SectionProps } from "./section";

/** Settings → General → Tabs and features: what can be turned off (Today always stays). */
export const FEATURE_ROWS: [Feature, string, string][] = [
  ["notes", "Notes tab", "Your notes, recordings and Ask."],
  ["study", "Study tab", "Study guides, flashcards and cheat sheets (you can still make them from Notes)."],
  ["learn", "Learn tab", "Learning paths and the tutor."],
  ["map", "Map tab", "The knowledge web of your notes."],
  ["grades", "Grades tab", "Classes, weighted categories and scores."],
  ["feed", "Feed tab", "Research papers and news about your keywords (stops the daily search too)."],
  ["canvas", "Canvas", "Assignments as tasks, Canvas items on the calendar and grades from Canvas (stops syncing)."],
];

const RELEASES = "https://github.com/DanielSteveCheng/SelfOrg/releases";

const MODELS = [["sonnet", "Sonnet (balanced, the default)"], ["opus", "Opus (most capable, slower)"], ["haiku", "Haiku (fastest)"]];

const UI_FONTS = ['"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif', "Inter, system-ui, sans-serif", "Georgia, serif", "system-ui, sans-serif"];

const MONO_FONTS = ['"Cascadia Code", Consolas, ui-monospace, monospace', "Consolas, monospace", '"JetBrains Mono", monospace', "ui-monospace, monospace"];

export default function GeneralSection({ config, state, setState, theme, readOnlyConfig, setConfig, theme_, off, setFeature }: SectionProps) {
  const update = useUpdateState();
  return (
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
          <Group title="Tabs and features">
            {FEATURE_ROWS.map(([feature, label, hint]) => (
              <Row key={feature} label={label} hint={hint}>
                <Toggle label={label} checked={!off.has(feature)} disabled={readOnlyConfig}
                  onChange={(v) => setFeature(feature, v)} />
              </Row>
            ))}
            <p className="px-4 py-2.5 text-[0.78rem] text-muted">
              Turning something off only hides it on this computer. Nothing is deleted: turn it back on any time.
            </p>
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
          <Group title="About & updates">
            <Row label={`SelfOrg ${update?.current ?? ""}`} hint={update ? updateText(update) : "Updates work in the installed app."}>
              <div className="flex flex-wrap items-center gap-2">
                {update?.status === "ready" ? (
                  <Button variant="primary" onClick={() => void updates()?.install()} title="Restart SelfOrg into the new version">Restart now</Button>
                ) : (
                  <Button variant="ghost" disabled={!update || update.status === "dev" || update.status === "checking" || update.status === "downloading"}
                    onClick={() => void updates()?.check()} title="Look for a new version now">Check now</Button>
                )}
                <Button variant="ghost" onClick={() => desktop.openExternal(RELEASES)} title="Every version and what changed">What's new</Button>
              </div>
            </Row>
            <Row label="Update automatically" hint="Download new versions in the background (installed when you restart or quit).">
              <Toggle label="Update automatically" checked={state.updates_auto !== false} onChange={(on) => {
                void setState("updates_auto", on);
                void updates()?.setAuto(on);
              }} />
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
  );
}
