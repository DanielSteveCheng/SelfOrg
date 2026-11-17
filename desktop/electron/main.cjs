// Electron main process: starts the Python API (selforg/api), opens the window, and stops
// the API on quit. The renderer gets the API address and token through preload.cjs.

const { app, BrowserWindow, ipcMain, shell, dialog, Menu } = require("electron");
const { spawn } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const DEV = process.argv.includes("--dev");
const REPO = path.resolve(__dirname, "..", "..");
const TOKEN = crypto.randomBytes(24).toString("base64url");

let api = null; // { proc, base }
let win = null;

function pythonPath() {
  if (process.env.SELFORG_PYTHON) return process.env.SELFORG_PYTHON;
  const venv = process.platform === "win32"
    ? path.join(REPO, ".venv", "Scripts", "python.exe")
    : path.join(REPO, ".venv", "bin", "python");
  return fs.existsSync(venv) ? venv : process.platform === "win32" ? "python" : "python3";
}

// Start `python -m selforg.api` and resolve with its base URL once it prints its port.
function startApi() {
  return new Promise((resolve, reject) => {
    const args = ["-m", "selforg.api", "--watch-stdin"];
    const vault = argValue("--vault") || process.env.SELFORG_VAULT;
    if (vault) args.push("--vault", vault);
    // Extra flags, e.g. for UI tests: "--fake-network --no-background"
    args.push(...(process.env.SELFORG_API_ARGS || "").split(" ").filter(Boolean));
    const proc = spawn(pythonPath(), args, {
      cwd: REPO,
      env: { ...process.env, SELFORG_API_TOKEN: TOKEN, PYTHONUNBUFFERED: "1", PYTHONIOENCODING: "utf-8" },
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
      if (DEV) process.stderr.write(chunk);
    });
    proc.on("error", (err) => { clearTimeout(timer); reject(err); });
    proc.on("exit", (code) => {
      clearTimeout(timer);
      if (!api) reject(new Error(`The SelfOrg engine exited (code ${code}).\n${errText}`));
      else if (!app.isQuitting) dialog.showErrorBox("SelfOrg engine stopped", `Exit code ${code}.\n\n${errText}`);
    });
  });
}

function stopApi() {
  if (!api) return;
  const { proc } = api;
  try { proc.stdin.end(); } catch { /* already closed */ } // --watch-stdin: exits cleanly
  setTimeout(() => { if (proc.exitCode === null) proc.kill(); }, 3000).unref();
}

function argValue(name) {
  const i = process.argv.indexOf(name);
  return i >= 0 ? process.argv[i + 1] : null;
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
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  // Links open in the normal browser, never inside the app.
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  win.webContents.on("will-navigate", (event, url) => {
    if (!url.startsWith("http://127.0.0.1:5173") && !url.startsWith("file:")) {
      event.preventDefault();
      if (/^https?:/.test(url)) shell.openExternal(url);
    }
  });
  if (DEV) win.loadURL("http://127.0.0.1:5173");
  else win.loadFile(path.join(__dirname, "..", "dist", "index.html"));
}

// ---- IPC for the renderer (see preload.cjs) -------------------------------------------
ipcMain.handle("api-info", () => ({ base: api.base, token: TOKEN, dev: DEV }));
ipcMain.handle("open-external", (_e, url) => {
  if (typeof url === "string" && /^https?:\/\//.test(url)) return shell.openExternal(url);
});
ipcMain.handle("open-path", (_e, p) => (typeof p === "string" ? shell.openPath(p) : "bad path"));
ipcMain.handle("show-in-folder", (_e, p) => { if (typeof p === "string") shell.showItemInFolder(p); });
ipcMain.handle("pick-folder", async (_e, defaultPath) => {
  const result = await dialog.showOpenDialog(win, {
    properties: ["openDirectory", "createDirectory"],
    defaultPath: typeof defaultPath === "string" ? defaultPath : undefined,
  });
  return result.canceled ? null : result.filePaths[0];
});
ipcMain.handle("pick-files", async (_e, options) => {
  const result = await dialog.showOpenDialog(win, {
    properties: ["openFile", ...(options?.multiple ? ["multiSelections"] : [])],
    filters: options?.filters,
  });
  return result.canceled ? [] : result.filePaths;
});

app.whenReady().then(async () => {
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
      "\n\nCheck that the Python environment is set up (see README: Desktop app).");
    app.quit();
    return;
  }
  createWindow();
});

app.on("before-quit", () => { app.isQuitting = true; stopApi(); });
app.on("window-all-closed", () => app.quit());
