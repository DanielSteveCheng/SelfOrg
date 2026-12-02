// Client for the local Python API. Electron hands us its address and token (preload.cjs);
// in a plain browser (tests, debugging) they come from the URL: ?api=http://127.0.0.1:1234&t=TOKEN
import type { Job, UpdateState } from "./types";

interface Bridge {
  apiInfo(): Promise<{ base: string; token: string; dev: boolean }>;
  openExternal(url: string): Promise<void>;
  openPath(path: string): Promise<string>;
  showInFolder(path: string): Promise<void>;
  pickFiles(options?: { multiple?: boolean; filters?: { name: string; extensions: string[] }[] }): Promise<string[]>;
  pickFolder(defaultPath?: string): Promise<string | null>;
  printPage(options: { url: string; pdf?: boolean; name?: string }): Promise<{ file?: string; printed?: boolean; canceled?: boolean; error?: string }>;
  pathForFile(file: File): Promise<string>; // approved for the engine (a file grant)
  restartEngine(): Promise<void>; // start the engine again (on the vault chosen at first start) and reload
  updates?: {
    info(): Promise<UpdateState>;
    check(): Promise<void>;
    install(): Promise<void>; // restart into the downloaded version
    setAuto(on: boolean): Promise<void>;
    onState(callback: (state: UpdateState) => void): number; // an id for offState
    offState(id: number): void;
  };
  windowControls?: {
    minimize(): Promise<void>;
    toggleMaximize(): Promise<boolean>;
    close(): Promise<void>;
    state(): Promise<{ maximized: boolean }>;
    onState(callback: (state: { maximized: boolean }) => void): number; // an id for offState
    offState(id: number): void;
  };
}

declare global {
  interface Window {
    selforg?: Bridge;
  }
}

let base = "";
let token = "";
/** Started with --dev: extra testing tools (e.g. previewing every weather animation). */
export let devMode = false;

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function initApi(): Promise<void> {
  if (window.selforg) {
    const info = await window.selforg.apiInfo();
    ({ base, token } = info);
    devMode = info.dev;
    return;
  }
  const params = new URLSearchParams(location.search);
  base = params.get("api") ?? "";
  token = params.get("t") ?? "";
  if (!base) throw new Error("Start SelfOrg from the desktop app (npm run dev in desktop/).");
}

async function request<T>(method: string, path: string, body?: unknown, keepalive = false): Promise<T> {
  let res: Response;
  try {
    res = await fetch(base + path, {
      method,
      headers: { "X-SelfOrg-Token": token, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      body: body === undefined ? undefined : JSON.stringify(body),
      keepalive, // lets a save finish while the window closes
    });
  } catch {
    throw new ApiError(0, "Can't reach the SelfOrg engine. Restart the app.");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") detail = data.detail;
      else if (Array.isArray(data.detail)) detail = data.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

/** POST raw bytes (audio) and get JSON back. */
async function postBytes<T>(path: string, data: ArrayBuffer | Blob): Promise<T> {
  let res: Response;
  try {
    res = await fetch(base + path, {
      method: "POST",
      headers: { "X-SelfOrg-Token": token, "Content-Type": "application/octet-stream" },
      body: data,
    });
  } catch {
    throw new ApiError(0, "Can't reach the SelfOrg engine. Restart the app.");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, String(detail));
  }
  return res.json() as Promise<T>;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body: unknown = {}) => request<T>("POST", path, body),
  put: <T>(path: string, body: unknown, keepalive = false) => request<T>("PUT", path, body, keepalive),
  del: <T>(path: string) => request<T>("DELETE", path),
  postBytes,
};

/** An image (or other file) from the API as an object URL (the token stays in a header). */
export async function blobUrl(path: string): Promise<{ url: string; headers: Headers }> {
  const res = await fetch(base + path, { headers: { "X-SelfOrg-Token": token } });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  return { url: URL.createObjectURL(await res.blob()), headers: res.headers };
}

/** An API address with no token in it: for study pages, whose signed address is all they need. */
export function apiUrl(path: string): string {
  return base + path;
}

/** A page served by the API, for an <iframe> or printing. Frames can't send headers, so the
 * token goes in the URL; the server only listens on this computer. */
export function pageUrl(path: string): string {
  return `${base}${path}${path.includes("?") ? "&" : "?"}t=${encodeURIComponent(token)}`;
}

/** Wait for a background job (Claude, syncs) and return its result, or throw its error. */
export async function waitJob<T>(job: Job<T>, everyMs = 600): Promise<T> {
  let current = job;
  while (current.status === "running") {
    await new Promise((r) => setTimeout(r, everyMs));
    current = await api.get<Job<T>>(`/jobs/${current.id}`);
  }
  if (current.status === "error") throw new ApiError(400, current.error ?? "The job failed");
  return current.result as T;
}

/** Start a job with POST and wait for its result. */
export async function runJob<T>(path: string, body: unknown = {}): Promise<T> {
  return waitJob(await api.post<Job<T>>(path, body));
}

export function errorText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

/** The window's own buttons (the window has no Windows frame). Missing in a plain browser. */
export const windowControls = () => window.selforg?.windowControls;
/** Automatic updates; undefined outside the desktop app. */
export const updates = () => window.selforg?.updates;

export const desktop = {
  openExternal(url: string) {
    if (window.selforg) void window.selforg.openExternal(url);
    else window.open(url, "_blank", "noopener");
  },
  async restartEngine() {
    if (window.selforg) await window.selforg.restartEngine();
    else window.location.reload();
  },
  async pickFolder(defaultPath?: string): Promise<string | null> {
    return window.selforg ? window.selforg.pickFolder(defaultPath) : null;
  },
  async pickFiles(options?: { multiple?: boolean; filters?: { name: string; extensions: string[] }[] }): Promise<string[]> {
    return window.selforg ? window.selforg.pickFiles(options) : [];
  },
  /** Print (system dialog) or save as PDF (asks where), inside the app. */
  async printPage(url: string, pdf = false, name = "") {
    if (!window.selforg) return { error: "Printing needs the desktop app" };
    return window.selforg.printPage({ url, pdf, name });
  },
  showInFolder(path: string) {
    if (window.selforg) void window.selforg.showInFolder(path);
  },
  pathForFile(file: File): Promise<string> {
    return window.selforg ? window.selforg.pathForFile(file) : Promise.resolve("");
  },
  async openPath(path: string) {
    if (window.selforg) {
      const err = await window.selforg.openPath(path);
      if (err) throw new Error(err);
    }
  },
};
