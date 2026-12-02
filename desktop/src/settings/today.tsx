// Settings → Today.
import { Group, NumberSetting, Row, TextSetting } from "./controls";
import { Button, inputCls } from "../components/ui";
import { importPositions } from "../today/importPositions";
import type { SectionProps } from "./section";

export default function TodaySection({ config, readOnlyConfig, setConfig, setDialog, off, toast }: SectionProps) {
  return (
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
            {!off.has("canvas") && (
              <Row label="Canvas" hint="Your school's Canvas address and access token, for assignments and grades.">
                <Button onClick={() => setDialog("canvas")}>Canvas settings…</Button>
              </Row>
            )}
          </Group>
        </>
  );
}
