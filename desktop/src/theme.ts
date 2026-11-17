// Theme values are CSS variables (index.css maps them into Tailwind), so changing them here
// restyles the whole app live. Saved per computer in ~/.selforg/state.json ("desktop.theme").
// The full settings page comes later (desktop plan, step 5).
import { api } from "./api";

export interface Theme {
  mode: "dark" | "light";
  fontUi: string;
  fontMono: string;
  fontSize: number; // px; every rem-based size scales with it
  radius: number; // px
  accent: string; // "" = the mode's default
}

export const DEFAULT_THEME: Theme = {
  mode: "dark",
  fontUi: '"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif',
  fontMono: '"Cascadia Code", Consolas, ui-monospace, monospace',
  fontSize: 14,
  radius: 8,
  accent: "",
};

export const STATE_KEY = "desktop.theme";

export function applyTheme(theme: Theme): void {
  const root = document.documentElement;
  root.dataset.theme = theme.mode;
  root.style.setProperty("--so-font-ui", theme.fontUi);
  root.style.setProperty("--so-font-mono", theme.fontMono);
  root.style.setProperty("--so-font-size", `${theme.fontSize}px`);
  root.style.setProperty("--so-radius", `${theme.radius}px`);
  if (theme.accent) root.style.setProperty("--so-accent", theme.accent);
  else root.style.removeProperty("--so-accent");
}

export function themeFrom(state: Record<string, unknown>): Theme {
  const saved = state[STATE_KEY];
  return { ...DEFAULT_THEME, ...(saved && typeof saved === "object" ? (saved as Partial<Theme>) : {}) };
}

export async function saveTheme(theme: Theme): Promise<void> {
  await api.put(`/state/${STATE_KEY}`, { value: theme });
}

// Event colors (core/events.py EVENT_COLORS) -> screen colors.
export const EVENT_HEX: Record<string, string> = {
  magenta: "#d16bd6",
  red: "#ef5f6b",
  orange: "#f0954a",
  yellow: "#dcbc3f",
  green: "#4fc38a",
  cyan: "#3fc1d0",
  blue: "#5b9cf0",
  purple: "#9a7cf6",
};
