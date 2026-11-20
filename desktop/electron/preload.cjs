// The only bridge between the web page and the computer: a few named functions.
const { contextBridge, ipcRenderer, webUtils } = require("electron");

contextBridge.exposeInMainWorld("selforg", {
  apiInfo: () => ipcRenderer.invoke("api-info"),
  openExternal: (url) => ipcRenderer.invoke("open-external", url),
  openPath: (path) => ipcRenderer.invoke("open-path", path),
  showInFolder: (path) => ipcRenderer.invoke("show-in-folder", path),
  pickFiles: (options) => ipcRenderer.invoke("pick-files", options),
  pickFolder: (defaultPath) => ipcRenderer.invoke("pick-folder", defaultPath),
  printPage: (options) => ipcRenderer.invoke("print-page", options),
  // Dropped files: Electron no longer exposes File.path, so ask for it here.
  pathForFile: (file) => webUtils.getPathForFile(file),
  // The custom title bar's buttons.
  windowControls: {
    minimize: () => ipcRenderer.invoke("window-minimize"),
    toggleMaximize: () => ipcRenderer.invoke("window-toggle-maximize"),
    close: () => ipcRenderer.invoke("window-close"),
    state: () => ipcRenderer.invoke("window-state"),
    onState: (callback) => {
      const listener = (_e, state) => callback(state);
      ipcRenderer.on("window-state", listener);
      return () => ipcRenderer.removeListener("window-state", listener);
    },
  },
});
