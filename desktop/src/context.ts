import { createContext, useContext } from "react";
import type { Config } from "./types";

/** Somewhere to jump to in another tab (weekly review, Ask citations, Map, Study, ...). */
export type NavTarget =
  | { kind: "note"; path: string; line?: number }
  | { kind: "study"; path: string }
  | { kind: "learn"; name: string }
  | { kind: "tag"; tag: string };

export interface AppInfo {
  config: Config;
  state: Record<string, unknown>; // ~/.selforg/state.json as loaded at start-up
  /** Absolute path of a vault-relative path (for opening files with the OS). */
  vaultPath(rel: string): string;
  navigate(target: NavTarget): void;
}

export const AppContext = createContext<AppInfo>(null as unknown as AppInfo);
export const useApp = () => useContext(AppContext);
