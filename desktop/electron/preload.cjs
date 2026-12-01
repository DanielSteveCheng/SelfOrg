// The only bridge between the web page and the computer: a few named functions.
const { contextBridge, ipcRenderer, webUtils } = require("electron");

// Messages from the main process: listen() returns an id for unlisten(id). (Functions returned across the
// context bridge can't be relied on as callbacks, so the listener stays here and the page holds a number.)
const listeners = new Map();
let lastListener = 0;
function listen(channel, callback) {
  const id = ++lastListener;
  const listener = (_e, value) => callback(value);
  listeners.set(id, listener);
  ipcRenderer.on(channel, listener);
  return id;
}
function unlisten(channel, id) {
  const listener = listeners.get(id);
  if (listener) ipcRenderer.removeListener(channel, listener);
  listeners.delete(id);
}

contextBridge.exposeInMainWorld("selforg", {
  apiInfo: () => ipcRenderer.invoke("api-info"),
  openExternal: (url) => ipcRenderer.invoke("open-external", url),
  openPath: (path) => ipcRenderer.invoke("open-path", path),
  showInFolder: (path) => ipcRenderer.invoke("show-in-folder", path),
  pickFiles: (options) => ipcRenderer.invoke("pick-files", options),
  pickFolder: (defaultPath) => ipcRenderer.invoke("pick-folder", defaultPath),
  printPage: (options) => ipcRenderer.invoke("print-page", options),
  restartEngine: () => ipcRenderer.invoke("restart-engine"), // after choosing the vault folder on first start
  // Automatic updates (installed copies): the state, Check now, Restart now, the on/off switch.
  updates: {
    info: () => ipcRenderer.invoke("update-info"),
    check: () => ipcRenderer.invoke("update-check"),
    install: () => ipcRenderer.invoke("update-install"),
    setAuto: (on) => ipcRenderer.invoke("update-auto", on === true),
    onState: (callback) => listen("update-state", callback), // an id for offState
    offState: (id) => unlisten("update-state", id),
  },
  // Electron no longer exposes File.path: find it here (only real dropped files have one), and have
  // the main process approve it before the page sends it to the engine.
  pathForFile: async (file) => {
    const filePath = webUtils.getPathForFile(file);
    if (filePath) await ipcRenderer.invoke("grant-dropped", filePath);
    return filePath;
  },
  // The custom title bar's buttons.
  windowControls: {
    minimize: () => ipcRenderer.invoke("window-minimize"),
    toggleMaximize: () => ipcRenderer.invoke("window-toggle-maximize"),
    close: () => ipcRenderer.invoke("window-close"),
    state: () => ipcRenderer.invoke("window-state"),
    onState: (callback) => listen("window-state", callback), // an id for offState
    offState: (id) => unlisten("window-state", id),
  },
});
