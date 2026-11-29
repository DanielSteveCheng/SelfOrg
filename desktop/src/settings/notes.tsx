// Settings → Notes.
import { Group, Row, Toggle } from "./controls";
import { inputCls } from "../components/ui";
import { ASK_SCOPE_KEY } from "../notes/AskPanel";
import type { SectionProps } from "./section";

const WHISPER = [["", "Automatic (GPU: large-v3-turbo, CPU: small)"], ["tiny", "tiny"], ["base", "base"], ["small", "small"],
  ["medium", "medium"], ["large-v3-turbo", "large-v3-turbo"], ["large-v3", "large-v3"]];

export default function NotesSection({ config, state, readOnlyConfig, setConfig, setState }: SectionProps) {
  return (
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
  );
}
