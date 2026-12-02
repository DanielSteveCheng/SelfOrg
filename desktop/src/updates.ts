// Automatic updates (installed copies): the state from the main process (electron-updater), kept current.
import { useEffect, useRef, useState } from "react";
import { updates } from "./api";
import type { UpdateState } from "./types";

/** The latest update state; null outside the desktop app. */
export function useUpdateState(): UpdateState | null {
  const [state, setState] = useState<UpdateState | null>(null);
  useEffect(() => {
    const u = updates();
    if (!u) return;
    let alive = true;
    void u.info().then((s) => { if (alive) setState(s); });
    const id = u.onState((s) => setState((old) => ({ ...old, ...s })));
    return () => {
      alive = false;
      u.offState(id);
    };
  }, []);
  return state;
}

/** Calls onReady(version) once when a downloaded update is ready to install. */
export function useUpdateReady(onReady: (version: string) => void) {
  const state = useUpdateState();
  const told = useRef("");
  const ready = state?.status === "ready" ? state.version ?? "" : "";
  useEffect(() => {
    if (ready && told.current !== ready) {
      told.current = ready;
      onReady(ready);
    }
  }, [ready, onReady]);
}

/** One line for Settings: what the updater is doing. */
export function updateText(s: UpdateState): string {
  switch (s.status) {
    case "dev": return "Updates are off in a development copy (run the installed app).";
    case "checking": return "Checking for updates…";
    case "downloading": return `Downloading ${s.version ?? "an update"}… ${s.percent ?? 0}%`;
    case "ready": return `SelfOrg ${s.version} is ready: restart to install it (or it installs when you quit).`;
    case "none": return `Up to date${s.checked ? ` (checked ${new Date(s.checked).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })})` : ""}.`;
    case "error": return `Couldn't check for updates: ${s.error || "unknown error"}`;
    default: return "Checks for updates every 4 hours.";
  }
}
