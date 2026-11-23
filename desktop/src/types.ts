// Shapes returned by the Python API (selforg/api). Dates are "YYYY-MM-DD", times "HH:MM".

export type Priority = "high" | "normal" | "low";

export interface Task {
  text: string;
  done: boolean;
  priority: Priority;
  due: string | null;
  source: string; // Canvas item key, e.g. "assignment-7"
  body: string; // text plus tokens, for editing ("Essay !high due:2026-11-20")
  items: SubItem[]; // its checklist (indented checkboxes under it in the day's file)
}

export interface SubItem {
  text: string;
  done: boolean;
}

export interface TaskList {
  day: string;
  version: string; // file version for conflict checks (opaque)
  tasks: Task[];
}

type EventKind = "own" | "feed" | "task" | "canvas";

export interface CalEvent {
  day: string;
  title: string;
  start: string | null;
  end: string | null;
  location: string;
  repeat: string;
  until: string | null;
  skips: string[];
  color: string;
  feed: string;
  origin: string | null; // first day of the series, for an occurrence of a repeating event
  time_label: string;
  repeat_label: string;
  kind: EventKind;
  editable: boolean;
  // Subscribed calendars / imported files
  feed_name?: string;
  from_file?: boolean;
  // Canvas pseudo-events
  canvas_key?: string;
  url?: string;
  status?: string;
  done?: boolean;
  task?: string;
}

export interface Feed {
  id: string;
  name: string;
  url: string;
  color: string;
  enabled: boolean;
  synced: string | null;
  events: number;
  file: string; // "" = a subscription; else an imported .ics kept in the vault
  untimed: Untimed[]; // enrolled classes with no set time in the file (not on the calendar)
}

/** A class in an imported schedule with no meeting time (e.g. lessons "to be arranged"). */
export interface Untimed {
  title: string;
  description: string;
  location: string;
  first: string;
  until: string;
  days: string[];
}

export interface CanvasItem {
  key: string;
  kind: string;
  title: string;
  course: string;
  due: string;
  url: string;
  done: boolean;
  status: string;
  points: number | null;
  due_label: string;
  is_task: boolean;
  task_text: string;
}

export interface Quote {
  symbol: string;
  price: number | null;
  prev_close: number | null;
  name: string;
  currency: string;
  closes: number[];
  error: string | null;
  change: number | null;
  change_pct: number | null;
}

export interface Weather {
  place: string;
  temp: number | null;
  feels_like: number | null;
  code: number | null;
  is_day: boolean;
  high: number | null;
  low: number | null;
  rain_chance: number | null;
  unit: string;
  lat: number | null;
  lon: number | null;
  error: string | null;
  symbol: string;
  description: string;
}

export interface Job<T = unknown> {
  id: string;
  kind: string;
  label: string;
  status: "running" | "done" | "error";
  result: T | null;
  error: string | null;
}

export interface Config {
  vault: string;
  name: string;
  claude_model: string;
  stock_refresh_seconds: number;
  weather_location: string;
  temperature_unit: string;
  weather_refresh_minutes: number;
  notifications: boolean;
  remind_minutes_before: number;
  task_reminder_time: string;
  transcribe_model: string;
  config_path: string;
  editable: boolean; // false: started without a settings file (PUT /config refuses)
}

export type CalendarMode = "day" | "week" | "month";

/** The notes folder tree (GET /notes/tree). */
export interface TreeNode {
  name: string;
  path: string;
  type: "folder" | "note" | "file";
  children?: TreeNode[];
}

/** Every folder and note in the tree, depth-first (for pickers: Ask scope, Study sources). */
export function flattenTree(nodes: TreeNode[], skipFolder: (n: TreeNode) => boolean = () => false): TreeNode[] {
  const out: TreeNode[] = [];
  const walk = (ns: TreeNode[]) => {
    for (const n of ns) {
      if (n.type === "folder") {
        if (skipFolder(n)) continue;
        out.push(n);
        walk(n.children ?? []);
      } else if (n.type === "note") out.push(n);
    }
  };
  walk(nodes);
  return out;
}

/** The tree with only folders and notes (minus skipped folders), and, with a query, only items
 * whose name matches plus the folders above them. Keeps the tree shape for pickers. */
export function pruneTree(nodes: TreeNode[], query = "", skipFolder: (n: TreeNode) => boolean = () => false): TreeNode[] {
  const q = query.trim().toLowerCase();
  const out: TreeNode[] = [];
  for (const n of nodes) {
    if (n.type === "folder") {
      if (skipFolder(n)) continue;
      const children = pruneTree(n.children ?? [], q && n.name.toLowerCase().includes(q) ? "" : q, skipFolder);
      if (!q || children.length || n.name.toLowerCase().includes(q)) out.push({ ...n, children });
    } else if (n.type === "note" && (!q || n.name.toLowerCase().includes(q))) out.push(n);
  }
  return out;
}

/** Paths of every folder in a tree (to expand them all, e.g. while filtering). */
export const folderPaths = (nodes: TreeNode[]): string[] =>
  nodes.flatMap((n) => (n.type === "folder" ? [n.path, ...folderPaths(n.children ?? [])] : []));
