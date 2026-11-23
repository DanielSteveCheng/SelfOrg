// Dates are local "YYYY-MM-DD" strings, like the API's.
import { useEffect, useRef } from "react";

const pad = (n: number) => String(n).padStart(2, "0");

export function isoOf(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function parseIso(s: string): Date {
  const [y, m, d] = s.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d);
}

export const todayIso = () => isoOf(new Date());

/** Whole days from `a` to `b` (negative if `b` is earlier). Rounded, so daylight-saving days count as one. */
export function daysBetween(a: string, b: string): number {
  return Math.round((parseIso(b).getTime() - parseIso(a).getTime()) / 86_400_000);
}

export function addDays(s: string, n: number): string {
  const d = parseIso(s);
  d.setDate(d.getDate() + n);
  return isoOf(d);
}

export function addMonths(s: string, n: number): string {
  const d = parseIso(s);
  const day = d.getDate();
  d.setDate(1);
  d.setMonth(d.getMonth() + n);
  const last = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate();
  d.setDate(Math.min(day, last));
  return isoOf(d);
}

export function fmtDay(s: string, opts: Intl.DateTimeFormatOptions = { weekday: "short", month: "short", day: "numeric" }) {
  return parseIso(s).toLocaleDateString(undefined, opts);
}

export function hhmm(d: Date): string {
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** True while the user types in a field, or a dialog is open over this element:
 * plain-letter shortcuts must not fire then. */
export function isTyping(e: { target: EventTarget | null }): boolean {
  const el = e.target as HTMLElement | null;
  if (!el) return false;
  if (document.querySelector("[role=dialog]") && !el.closest("[role=dialog]")) return true;
  return el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName);
}

/** "shift+ArrowUp", "a", "[", "Delete" ... (ctrl/alt combos are left to the browser). */
export function keyOf(e: KeyboardEvent | React.KeyboardEvent): string | null {
  if (e.ctrlKey || e.metaKey || e.altKey) return null;
  const k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  const shifted = e.shiftKey && e.key.length > 1 ? "shift+" : "";
  return shifted + (k === " " ? "space" : k);
}

/** Run the action bound to this key, if any (and stop the key there). Returns whether it ran.
 * Every panel's key bindings go through here, so they behave the same everywhere. */
export function handleKeys(e: React.KeyboardEvent, map: Record<string, () => unknown>): boolean {
  const run = map[keyOf(e) ?? ""];
  if (!run) return false;
  e.preventDefault();
  e.stopPropagation();
  void run();
  return true;
}

/** Run fn every ms (0 = never), always with the latest fn. */
export function useInterval(fn: () => void, ms: number) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    if (!ms) return;
    const id = setInterval(() => ref.current(), ms);
    return () => clearInterval(id);
  }, [ms]);
}

/** Run fn when the window regains focus (other computers may have synced changes). */
export function useOnFocus(fn: () => void) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    const h = () => ref.current();
    window.addEventListener("focus", h);
    return () => window.removeEventListener("focus", h);
  }, []);
}
