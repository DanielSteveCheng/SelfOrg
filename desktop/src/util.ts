// Dates are local "YYYY-MM-DD" strings, like the API's.
import { useEffect, useLayoutEffect, useRef, useState } from "react";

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

/** A ref that always holds the latest value (updated after each render), for callbacks that
 * outlive the render that made them (timers, listeners, toasts' Undo). */
export function useLatest<T>(value: T) {
  const ref = useRef(value);
  useLayoutEffect(() => {
    ref.current = value;
  });
  return ref;
}

/** Run fn every ms (0 = never), always with the latest fn. */
export function useInterval(fn: () => void, ms: number) {
  const latest = useLatest(fn);
  useEffect(() => {
    if (!ms) return;
    const id = setInterval(() => latest.current(), ms);
    return () => clearInterval(id);
  }, [ms, latest]);
}

/** Run fn when the window regains focus (other computers may have synced changes). */
export function useOnFocus(fn: () => void) {
  const latest = useLatest(fn);
  useEffect(() => {
    const h = () => latest.current();
    window.addEventListener("focus", h);
    return () => window.removeEventListener("focus", h);
  }, [latest]);
}

/** Load data from the API: when `fetch` changes (memoize it with useCallback; pass null to skip,
 * e.g. while a tab is hidden), and again on `reload()`. Only the newest request's answer is kept,
 * so a slow, older response can never overwrite a newer one. Errors go to `onError`.
 *
 *   const fetchTree = useCallback(() => api.get<Tree>("/notes/tree"), []);
 *   const { data: tree, reload } = useLoad(fetchTree, (e) => toast(errorText(e)));
 */
export function useLoad<T>(fetch: (() => Promise<T>) | null, onError?: (err: unknown) => void) {
  const [data, setData] = useState<T | null>(null);
  const seq = useRef(0); // numbers each request; only the newest one may set the data
  const onErr = useLatest(onError);
  useEffect(() => {
    if (fetch) void fetchNewest(fetch, seq, setData, onErr);
  }, [fetch, onErr]);
  const latestFetch = useLatest(fetch);
  // One function for the component's whole life (safe in other hooks' dependency lists).
  const [reload] = useState(() => () =>
    latestFetch.current ? fetchNewest(latestFetch.current, seq, setData, onErr) : Promise.resolve(null));
  return { data, setData, reload };
}

function fetchNewest<T>(fetch: () => Promise<T>, seq: { current: number }, set: (d: T) => void,
  onError: { current: ((err: unknown) => void) | undefined }): Promise<T | null> {
  const n = ++seq.current;
  return fetch().then(
    (d) => {
      if (n === seq.current) set(d);
      return d;
    },
    (err: unknown) => {
      if (n === seq.current) onError.current?.(err);
      return null;
    },
  );
}

/** The selected row of a list of `count` rows: it stays inside the list (when the list gets shorter),
 * moves with next() / prev(), and scrolls into view. Put `listRef` on the list and `data-index={i}`
 * on each row. */
export function useListSelection<E extends HTMLElement = HTMLElement>(count: number) {
  const [picked, setSel] = useState(0);
  const sel = Math.max(0, Math.min(picked, count - 1));
  const listRef = useRef<E>(null);
  useEffect(() => {
    listRef.current?.querySelector(`[data-index="${sel}"]`)?.scrollIntoView({ block: "nearest" });
  }, [sel]);
  const next = () => setSel(Math.min(sel + 1, count - 1));
  const prev = () => setSel(Math.max(sel - 1, 0));
  return { sel, setSel, next, prev, listRef };
}
