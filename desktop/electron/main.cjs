// Electron main process: starts the Python API (selforg/api), opens the window, and stops
// the API on quit. The renderer gets the API address and token through preload.cjs.

const { app, BrowserWindow, ipcMain, shell, dialog, Menu, session, protocol, net } = require("electron");
const { pathToFileURL } = require("node:url");
const { spawn } = require("node:child_process");
const { randomBytes } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const DEV = process.argv.includes("--dev");

// UI tests: a fake microphone (a test tone) and no permission prompt.
if (process.env.SELFORG_FAKE_MEDIA) {
  app.commandLine.appendSwitch("use-fake-device-for-media-stream");
  app.commandLine.appendSwitch("use-fake-ui-for-media-stream");
  // A WAV to play as the microphone (end-to-end checks with real speech), instead of a tone.
  if (process.env.SELFORG_FAKE_AUDIO_FILE) app.commandLine.appendSwitch("use-file-for-fake-audio-capture", process.env.SELFORG_FAKE_AUDIO_FILE);
}
const REPO = path.resolve(__dirname, "..", "..");
// Installed: the private Python and the engine's source ship in resources/ (scripts/build-runtime.ps1).
const PACKAGED = app.isPackaged;
const ENGINE_DIR = PACKAGED ? path.join(process.resourcesPath, "engine") : REPO;
const DIST = path.join(__dirname, "..", "dist");

// The built page loads from app://selforg/ (not file://, which sends "Origin: null" and makes every local
// file the same origin). Must be registered before the app is ready.
protocol.registerSchemesAsPrivileged([
  { scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true } },
]);
const PAGE_URL = "app://selforg/index.html";
const ours = (url) => (DEV ? url.startsWith("http://127.0.0.1:5173/") : url.startsWith("app://selforg/"));

// UI tests (SELFORG_HOME): their own Electron profile, so they never share this computer's (or each other's).
if (process.env.SELFORG_HOME) app.setPath("userData", path.join(process.env.SELFORG_HOME, "electron"));
// One copy at a time: a second launch focuses this window (and an update can't fight a running copy).
const FIRST_COPY = app.requestSingleInstanceLock();
if (!FIRST_COPY) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (!win) return;
    if (win.isMinimized()) win.restore();
    win.focus();
  });
}
const TOKEN = randomBytes(24).toString("base64url");
// A second secret only this process and the engine know (the page never sees it): it approves the files
// and folders you pick or drop, the only paths outside the vault the engine will open (Context.granted).
const GRANT = randomBytes(24).toString("base64url");

async function grant(paths) {
  const list = paths.filter((p) => typeof p === "string" && p);
  if (!api || !list.length) return;
  await fetch(api.base + "/grants", {
    method: "POST",
    headers: { "X-SelfOrg-Token": TOKEN, "X-SelfOrg-Grant": GRANT, "Content-Type": "application/json" },
    body: JSON.stringify({ paths: list }),
  });
}

let api = null; // { proc, base }
let win = null;

function pythonPath() {
  if (PACKAGED) return path.join(process.resourcesPath, "runtime", "python.exe");
  if (process.env.SELFORG_PYTHON) return process.env.SELFORG_PYTHON;
  const venv = process.platform === "win32"
    ? path.join(REPO, ".venv", "Scripts", "python.exe")
    : path.join(REPO, ".venv", "bin", "python");
  return fs.existsSync(venv) ? venv : process.platform === "win32" ? "python" : "python3";
}

// Start `python -m selforg.api` and resolve with its base URL once it prints its port.
function startApi() {
  return new Promise((resolve, reject) => {
    const args = ["-m", "selforg.api", "--parent-pid", String(process.pid)];
    const vault = argValue("--vault") || process.env.SELFORG_VAULT;
    if (vault) args.push("--vault", vault);
    // Extra flags, e.g. for UI tests: "--fake-network --no-background"
    args.push(...(process.env.SELFORG_API_ARGS || "").split(" ").filter(Boolean));
    const proc = spawn(pythonPath(), args, {
      cwd: ENGINE_DIR,
      env: { ...process.env, SELFORG_API_TOKEN: TOKEN, SELFORG_GRANT_SECRET: GRANT, PYTHONUNBUFFERED: "1", PYTHONIOENCODING: "utf-8" },
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
    });
    let out = "";
    let errText = "";
    const timer = setTimeout(() => reject(new Error("The SelfOrg engine didn't start within 30 seconds.\n" + errText)), 30000);
    proc.stdout.on("data", (chunk) => {
      out += chunk.toString();
      const m = out.match(/SELFORG_API_READY (\{.*\})/);
      if (m && !api) {
        clearTimeout(timer);
        api = { proc, base: `http://127.0.0.1:${JSON.parse(m[1]).port}` };
        resolve(api);
      }
    });
    proc.stderr.on("data", (chunk) => {
      errText = (errText + chunk.toString()).slice(-4000);
      if (DEV || process.env.SELFORG_API_DEBUG) process.stderr.write(chunk);
    });
    proc.on("error", (err) => { clearTimeout(timer); reject(err); });
    proc.on("exit", (code) => {
      clearTimeout(timer);
      if (!api) reject(new Error(`The SelfOrg engine exited (code ${code}).\n${errText}`));
      else if (!app.isQuitting && api?.proc === proc) dialog.showErrorBox("SelfOrg engine stopped", `Exit code ${code}.\n\n${errText}`);
    });
  });
}

function stopApi() {
  if (!api) return;
  const { proc, base } = api;
  // Ask it to stop cleanly (it stops running Claude jobs); kill it if it hasn't after 3 s.
  fetch(base + "/shutdown", { method: "POST", headers: { "X-SelfOrg-Token": TOKEN } }).catch(() => {});
  setTimeout(() => { if (proc.exitCode === null) proc.kill(); }, 3000).unref();
  return proc;
}

// After the first-start vault choice (POST /setup/vault): start a new engine on that folder, then reload the page.
let restarting = false;
async function restartApi() {
  if (restarting || !api) return;
  restarting = true;
  try {
    const proc = stopApi();
    api = null;
    if (proc.exitCode === null) await new Promise((resolve) => proc.once("exit", resolve));
    await startApi();
    win?.webContents.reload();
  } finally {
    restarting = false;
  }
}

function argValue(name) {
  const i = process.argv.indexOf(name);
  return i >= 0 ? process.argv[i + 1] : null;
}

// The microphone (for recorded notes) is the only device permission, and only for our page.
function allowMicrophoneOnly(ses) {
  ses.setPermissionRequestHandler((wc, permission, callback, details) => {
    const audioOnly = permission === "media" && (details.mediaTypes || []).every((t) => t === "audio");
    callback(audioOnly && ours(details.requestingUrl || wc.getURL()));
  });
  ses.setPermissionCheckHandler((wc, permission, origin) => permission === "media" && ours(origin || ""));
}

function createWindow() {
  win = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 900,
    minHeight: 600,
    backgroundColor: "#16171d",
    title: "SelfOrg",
    autoHideMenuBar: true,
    // No Windows title bar or frame: the app's own tab bar is the title bar (drag it to move the
    // window, double-click to maximize), with its own minimize / maximize / close buttons.
    // The edges still resize and snap (thickFrame stays on).
    frame: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      autoplayPolicy: "no-user-gesture-required", // recording starts after the model loads, not on the click itself
      webviewTag: true, // the Feed shows articles and PDFs in a <webview> (locked down below)
    },
  });
  // A <webview> only ever shows a web page (http/https), with no preload and no Node, in its own
  // session ("feed") that can't ask for the mic, camera, location or notifications.
  win.webContents.on("will-attach-webview", (event, prefs, params) => {
    delete prefs.preload;
    prefs.nodeIntegration = false;
    prefs.contextIsolation = true;
    prefs.sandbox = true;
    if (!/^https?:\/\//.test(params.src || "")) event.preventDefault();
  });
  win.webContents.on("did-attach-webview", (_event, contents) => {
    contents.session.setPermissionRequestHandler((_wc, _permission, callback) => callback(false));
    contents.setWindowOpenHandler(({ url }) => {
      if (/^https?:/.test(url)) shell.openExternal(url); // pop-ups go to the normal browser
      return { action: "deny" };
    });
    // It stays on web pages: no file:, javascript:, custom app links… (links open in the page itself).
    const webOnly = (event, url) => { if (!/^https?:\/\//.test(url)) event.preventDefault(); };
    contents.on("will-navigate", webOnly);
    contents.on("will-redirect", webOnly);
  });
  // A page in the Feed viewer can't download files onto this computer (open it in the browser for that).
  const feedSession = session.fromPartition("feed");
  if (!feedSession.listenerCount("will-download")) feedSession.on("will-download", (event) => event.preventDefault());
  allowMicrophoneOnly(win.webContents.session);
  // Tell the page when the window is maximized, so the button shows "restore".
  const sendState = () => win.webContents.send("window-state", { maximized: win.isMaximized() });
  for (const event of ["maximize", "unmaximize", "enter-full-screen", "leave-full-screen"]) win.on(event, sendState);
  // Links open in the normal browser, never inside the app.
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  win.webContents.on("will-navigate", (event, url) => {
    if (!ours(url)) {
      event.preventDefault();
      if (/^https?:/.test(url)) shell.openExternal(url);
    }
  });
  win.loadURL(DEV ? "http://127.0.0.1:5173" : PAGE_URL);
}

// ---- IPC for the renderer (see preload.cjs) -------------------------------------------
// The custom window buttons (the window has no frame).
const sender = (e) => BrowserWindow.fromWebContents(e.sender);
ipcMain.handle("window-minimize", (e) => sender(e)?.minimize());
ipcMain.handle("window-toggle-maximize", (e) => {
  const w = sender(e);
  if (w?.isMaximized()) w.unmaximize();
  else w?.maximize();
  return w?.isMaximized() ?? false;
});
ipcMain.handle("window-close", (e) => sender(e)?.close());
ipcMain.handle("window-state", (e) => ({ maximized: sender(e)?.isMaximized() ?? false }));
ipcMain.handle("api-info", () => ({ base: api.base, token: TOKEN, dev: DEV }));
ipcMain.handle("restart-engine", () => restartApi());
ipcMain.handle("open-external", (_e, url) => {
  if (typeof url === "string" && /^https?:\/\//.test(url)) return shell.openExternal(url);
});
// Open a file or folder with its normal app. On Windows that would also *run* programs and shortcuts
// (.exe, .bat, .lnk, .url, .js …), so only documents, media and folders open; anything else is shown
// in its folder instead. (The page can only ask for this; it never decides what runs.)
const OPENABLE = new Set([
  ".md", ".txt", ".pdf", ".doc", ".docx", ".rtf", ".odt", ".ppt", ".pptx", ".odp", ".xls", ".xlsx", ".csv", ".ods",
  ".html", ".htm", ".json", ".toml", ".ics", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp",
  ".webm", ".ogg", ".m4a", ".mp3", ".wav", ".mp4", ".mov",
]);
ipcMain.handle("open-path", (_e, p) => {
  if (typeof p !== "string" || !path.isAbsolute(p) || !fs.existsSync(p)) return "bad path";
  if (fs.statSync(p).isDirectory() || OPENABLE.has(path.extname(p).toLowerCase())) return shell.openPath(p);
  shell.showItemInFolder(p);
  return "";
});
ipcMain.handle("show-in-folder", (_e, p) => { if (typeof p === "string") shell.showItemInFolder(p); });
// Print or save a study page as PDF without a browser: load it in a hidden window first.
// Only pages from our own API are allowed.
ipcMain.handle("print-page", async (_e, options) => {
  const { url, pdf, name } = options || {};
  if (typeof url !== "string" || !api || !url.startsWith(api.base + "/")) return { error: "Not a SelfOrg page" };
  let savePath = null;
  if (pdf) {
    const safe = String(name || "study").replace(/[<>:"/\\|?*]+/g, " ").trim() || "study";
    const res = await dialog.showSaveDialog(win, { defaultPath: safe + ".pdf", filters: [{ name: "PDF", extensions: ["pdf"] }] });
    if (res.canceled || !res.filePath) return { canceled: true };
    savePath = res.filePath;
  }
  const page = new BrowserWindow({ show: false, webPreferences: { sandbox: true, contextIsolation: true } });
  try {
    await page.loadURL(url);
    await new Promise((r) => setTimeout(r, 1200)); // web fonts, math rendering and the sheet's auto-fit
    if (savePath) {
      const data = await page.webContents.printToPDF({ printBackground: true, preferCSSPageSize: true });
      fs.writeFileSync(savePath, data);
      return { file: savePath };
    }
    const ok = await new Promise((resolve) => page.webContents.print({ printBackground: true }, (success) => resolve(success)));
    return { printed: ok };
  } catch (err) {
    return { error: String(err.message || err) };
  } finally {
    page.destroy();
  }
});
ipcMain.handle("pick-folder", async (_e, defaultPath) => {
  const result = await dialog.showOpenDialog(win, {
    properties: ["openDirectory", "createDirectory"],
    defaultPath: typeof defaultPath === "string" ? defaultPath : undefined,
  });
  if (result.canceled) return null;
  await grant(result.filePaths);
  return result.filePaths[0];
});
ipcMain.handle("pick-files", async (_e, options) => {
  const result = await dialog.showOpenDialog(win, {
    properties: ["openFile", ...(options?.multiple ? ["multiSelections"] : [])],
    filters: options?.filters,
  });
  if (result.canceled) return [];
  await grant(result.filePaths);
  return result.filePaths;
});
// A file dropped on the window: the preload found its path with webUtils (only real dropped files
// have one, so the page can't name an arbitrary path here).
ipcMain.handle("grant-dropped", async (_e, filePath) => {
  if (typeof filePath === "string" && filePath) await grant([filePath]);
});

// ---- updates (installed copies only) ----------------------------------------------------
// electron-updater reads latest.yml from the GitHub releases (package.json build.publish), downloads in the
// background, checks the SHA-512, and installs on quit or when you click "Restart now". Never a git pull.
const UPDATE_EVERY_MS = 4 * 60 * 60 * 1000;
let updater = null;
let autoUpdate = true; // Settings → General → About & updates (state.json "updates_auto"; the page tells us)
let updateState = { status: PACKAGED && !process.env.SELFORG_HOME ? "idle" : "dev" };

function sendUpdate(patch) {
  updateState = { ...updateState, ...patch };
  win?.webContents.send("update-state", updateState);
}

function setupUpdater() {
  if (updateState.status === "dev") return; // a development copy (or UI tests): nothing to update
  ({ autoUpdater: updater } = require("electron-updater"));
  updater.autoDownload = true;
  updater.autoInstallOnAppQuit = true;
  updater.on("checking-for-update", () => sendUpdate({ status: "checking", error: "" }));
  updater.on("update-available", (info) => sendUpdate({ status: "downloading", version: info.version, percent: 0 }));
  updater.on("update-not-available", () => sendUpdate({ status: "none", checked: new Date().toISOString() }));
  updater.on("download-progress", (p) => sendUpdate({ status: "downloading", percent: Math.round(p.percent) }));
  updater.on("update-downloaded", (info) => sendUpdate({ status: "ready", version: info.version }));
  updater.on("error", (err) => sendUpdate({ status: "error", error: String(err?.message || err).split("\n")[0] }));
  const check = () => { if (autoUpdate) checkForUpdates(); };
  setTimeout(check, 10_000);
  setInterval(check, UPDATE_EVERY_MS).unref();
}

function checkForUpdates() {
  if (updater && !["checking", "downloading", "ready"].includes(updateState.status)) updater.checkForUpdates().catch(() => {});
}

ipcMain.handle("update-info", () => ({ ...updateState, current: app.getVersion() }));
ipcMain.handle("update-check", () => checkForUpdates());
ipcMain.handle("update-auto", (_e, on) => { autoUpdate = on !== false; });
ipcMain.handle("update-install", () => {
  if (updater && updateState.status === "ready") {
    app.isQuitting = true;
    stopApi();
    updater.quitAndInstall();
  }
});

// app://selforg/<file> serves the built page from dist/ (and nothing outside it).
function servePage() {
  protocol.handle("app", (request) => {
    const url = new URL(request.url);
    const file = path.normalize(path.join(DIST, decodeURIComponent(url.pathname)));
    if (url.host !== "selforg" || !file.startsWith(DIST + path.sep)) return new Response("Not found", { status: 404 });
    return net.fetch(pathToFileURL(file).toString());
  });
}

app.whenReady().then(async () => {
  if (!FIRST_COPY) return; // quitting: the open copy was focused instead
  servePage();
  Menu.setApplicationMenu(DEV ? Menu.buildFromTemplate([{
    label: "Dev",
    submenu: [
      { role: "toggleDevTools", accelerator: "F12" },
      { role: "reload", accelerator: "F5" },
    ],
  }]) : null); // Ctrl+R is the editor's Preview toggle, not reload
  try {
    await startApi();
  } catch (err) {
    dialog.showErrorBox("SelfOrg couldn't start", String(err.message || err) +
      (PACKAGED ? "\n\nTry reinstalling SelfOrg (your notes and settings are kept)."
        : "\n\nCheck that the Python environment is set up (see README: Development)."));
    app.quit();
    return;
  }
  createWindow();
  setupUpdater();
});

app.on("before-quit", () => { app.isQuitting = true; stopApi(); });
app.on("window-all-closed", () => app.quit());
