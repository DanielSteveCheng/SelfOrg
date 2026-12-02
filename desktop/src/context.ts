import { createContext, useContext } from "react";
import type { Config } from "./types";

/** Somewhere to jump to in another tab (weekly review, Ask citations, Map, Study, ...). */
export type NavTarget =
  | { kind: "note"; path: string; line?: number }
  | { kind: "study"; path: string }
  | { kind: "learn"; name: string }
  | { kind: "tag"; tag: string };

/** What a tab offers other tabs: open one of its items (App's navigate() calls it). */
export interface TabHandle {
  open(target: NavTarget): void;
}

export interface AppInfo {
  config: Config;
  state: Record<string, unknown>; // ~/.selforg/state.json as loaded at start-up
  /** Absolute path of a vault-relative path (for opening files with the OS). */
  vaultPath(rel: string): string;
  navigate(target: NavTarget): void;
}

/** Tabs and features turned off in Settings → General (config.toml `disabled`). Hidden, not deleted. */
export type Feature = "notes" | "study" | "learn" | "map" | "grades" | "feed" | "canvas";
export const featuresOff = (config: Config) =>
  new Set((config.disabled ?? "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean));
export const isOn = (config: Config, feature: Feature) => !featuresOff(config).has(feature);

export const AppContext = createContext<AppInfo>(null as unknown as AppInfo);
export const useApp = () => useContext(AppContext);
