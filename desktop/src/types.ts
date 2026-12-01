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
  needs_url: boolean; // a subscription whose secret address isn't in this computer's keychain yet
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
  disabled: string; // tabs / features turned off, e.g. "grades, canvas"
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

export type StudyKind = "guide" | "cards" | "sheet";

// ---- API shapes used by one tab (kept here so this file is the one picture of what the API returns) ----

export type FeedItem = {
  id: string;
  kind: "paper" | "news";
  title: string;
  url: string;
  source: string; // the API it came from
  venue: string;
  authors: string[];
  date: string;
  abstract: string;
  pdf: string;
  doi: string;
  arxiv: string;
  cited_by: number | null;
  query: string;
  tags: string[];
  summary: string;
  summary_from: string; // "pdf" | "page" | "abstract"
  found: string;
  read: boolean;
  explore: string;
};

export type FeedExplore = { id: string; topic: string; source_id: string; source_title: string; date: string; queries: string[] };

export type FeedConfig = { keywords: string[]; news: boolean; daily: boolean; news_sources: string[]; has_key: boolean };

export type FeedData = {
  config: FeedConfig;
  items: FeedItem[];
  saved: FeedItem[]; // kept in the vault (synced)
  explores: FeedExplore[];
  refreshed: string | null;
  problems: string[];
  refreshing: string | null;
};

export type Found = {
  title: string;
  kind: string; // assignment | exam | quiz | reading | office_hours | class_change | other
  date: string; // "" when no day was said
  start: string;
  end: string;
  location: string;
  detail: string;
  quote: string;
  time: string; // "[12:34]"
  target: "task" | "event"; // Claude's suggestion
  matches: Existing[]; // similar things already scheduled: ask before adding
};

/** Something already on a to-do list, the calendar or Canvas. */
export type Existing = { where: "task" | "event" | "canvas"; title: string; date: string; start: string };

export interface GradeScore { name: string; earned: number; possible: number; date: string }

export interface GradeCategory { name: string; weight: number; drop_lowest: number; scores: GradeScore[]; average: number | null }

export interface CanvasLink { id: number; title: string; current_score: number | null; current_grade: string; synced: string; categories: string[] }

export interface Course {
  name: string; target: string; term: string; archived: boolean; categories: GradeCategory[];
  current: number | null; letter: string; explain: string[]; canvas?: CanvasLink | null;
}

export interface GradesData { courses: Course[]; scale: { letter: string; min: number }[]; term_now: string; term_next: string }

export interface StudyItem {
  kind: StudyKind;
  path: string;
  page: string; // its own signed page address (no API token: the page runs its own scripts)
  abs: string;
  title: string;
  source: string;
  total: number;
  due: number;
  new: number;
  html: string | null;
  html_abs: string | null;
  extra: { instructions?: string; format?: string; sides?: string };
}

export interface DeckCard {
  id: string;
  front: string;
  back: string;
  hint?: string;
}

export interface Deck {
  deck: { title: string; cards: DeckCard[] };
  queue: string[];
  previews: Record<string, Record<string, string>>;
}

export interface CanvasSettings {
  url: string;
  has_token: boolean;
  ready: boolean;
}

export interface LearnSummary {
  name: string;
  done: number;
  total: number;
  materials: number;
}

export interface LearnTopic extends LearnSummary {
  path: string;
  text: string;
  version: string;
  chat: { role: "you" | "tutor"; text: string }[];
  files: { name: string; path: string; abs: string; size: number }[];
}

export interface GraphNode { id: string; kind: string; label: string; group: string; degree: number; x: number; y: number; path: string }

export interface GraphLink { source: string; target: string; kind: string }

export interface Graph { nodes: GraphNode[]; links: GraphLink[] }

export interface SearchHit {
  path: string;
  line: number;
  text: string;
}

export type TagIndex = Record<string, { path: string; line: number }[]>;

export interface TrashItem {
  id: string;
  name: string;
  original: string | null;
  deleted: string | null;
  is_dir: boolean;
  size: number;
}

/** A note as GET /notes/file returns it (version: for 409 conflict checks when saving). */
export interface NoteFile {
  path: string;
  name: string;
  text: string;
  version: string;
  abs: string;
}

/** GET /setup: on a new computer, where the vault folder should go (SetupView). */
export interface Setup {
  chosen: boolean;
  suggested: string;
  choices: { label: string; path: string; exists: boolean; synced: boolean }[];
}

/** The app's update state (electron-updater, desktop/electron/main.cjs). "dev" = not an installed copy. */
export interface UpdateState {
  current?: string; // this copy's version (update-info)
  version?: string; // the new version, once one is found
  status: "dev" | "idle" | "checking" | "none" | "downloading" | "ready" | "error";
  percent?: number;
  checked?: string;
  error?: string;
}
