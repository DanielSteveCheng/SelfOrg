// Settings → Study.
import { Group, Row } from "./controls";
import { Button, inputCls } from "../components/ui";
import { api, errorText } from "../api";
import type { SectionProps } from "./section";

const MODELS = [["sonnet", "Sonnet (balanced, the default)"], ["opus", "Opus (most capable, slower)"], ["haiku", "Haiku (fastest)"]];

export default function StudySection({ config, readOnlyConfig, setConfig, toast }: SectionProps) {
  return (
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
  );
}
