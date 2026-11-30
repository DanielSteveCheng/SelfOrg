// The only bridge between the web page and the computer: a few named functions.
const { contextBridge, ipcRenderer, webUtils } = require("electron");

const stateListeners = new Map();
let lastListener = 0;

contextBridge.exposeInMainWorld("selforg", {
  apiInfo: () => ipcRenderer.invoke("api-info"),
  openExternal: (url) => ipcRenderer.invoke("open-external", url),
  openPath: (path) => ipcRenderer.invoke("open-path", path),
  showInFolder: (path) => ipcRenderer.invoke("show-in-folder", path),
  pickFiles: (options) => ipcRenderer.invoke("pick-files", options),
  pickFolder: (defaultPath) => ipcRenderer.invoke("pick-folder", defaultPath),
  printPage: (options) => ipcRenderer.invoke("print-page", options),
  restartEngine: () => ipcRenderer.invoke("restart-engine"), // after choosing the vault folder on first start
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
    // Returns an id for offState(id). (Functions returned across the context bridge can't be
    // relied on as callbacks, so the listener stays here and the page holds a number.)
    onState: (callback) => {
      const id = ++lastListener;
      const listener = (_e, state) => callback(state);
      stateListeners.set(id, listener);
      ipcRenderer.on("window-state", listener);
      return id;
    },
    offState: (id) => {
      const listener = stateListeners.get(id);
      if (listener) ipcRenderer.removeListener("window-state", listener);
      stateListeners.delete(id);
    },
  },
});
