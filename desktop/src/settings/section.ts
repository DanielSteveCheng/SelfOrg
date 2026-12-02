// What every Settings section gets from the Settings page (SettingsView).
import type { Feature } from "../context";
import type { Theme } from "../theme";
import type { Config } from "../types";

export interface SectionProps {
  config: Config;
  state: Record<string, unknown>;
  theme: Theme;
  readOnlyConfig: boolean; // started without a settings file: only the appearance can change
  setConfig(key: keyof Config, value: unknown): Promise<void>;
  setState(key: string, value: unknown): Promise<void>;
  theme_(patch: Partial<Theme>): void;
  setDialog(dialog: "feeds" | "canvas"): void;
  off: Set<string>; // tabs / features turned off
  setFeature(feature: Feature, on: boolean): void;
  toast: ReturnType<typeof import("../components/toast").useToast>;
}
