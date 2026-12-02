// Settings → Grades.
import { Group, Row } from "./controls";
import { Button } from "../components/ui";
import type { SectionProps } from "./section";

export default function GradesSection({ setDialog }: SectionProps) {
  return (
        <Group title="Canvas">
          <Row label="Grades from Canvas" hint="Linked classes update with every Canvas sync (every 30 minutes). Pick classes with Canvas on the Grades toolbar.">
            <Button onClick={() => setDialog("canvas")}>Canvas settings…</Button>
          </Row>
        </Group>
  );
}
