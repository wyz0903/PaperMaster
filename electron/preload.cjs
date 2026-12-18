const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('papermaster', {
  database: (operation, arguments_) => ipcRenderer.invoke('database', operation, arguments_),
  importDocuments: () => ipcRenderer.invoke('import'),
  exportReferences: identifiers => ipcRenderer.invoke('export', identifiers),
  exportShared: identifiers => ipcRenderer.invoke('share-export', identifiers),
  inspectShared: () => ipcRenderer.invoke('share-inspect'),
  importShared: resolutions => ipcRenderer.invoke('share-import', resolutions),
  agentSkill: () => ipcRenderer.invoke('agent-skill'),
  copySkillInstructions: () => ipcRenderer.invoke('copy-skill'),
  openDocument: identifier => ipcRenderer.invoke('open-document', identifier),
  revealDocument: identifier => ipcRenderer.invoke('reveal', identifier),
  checkUpdate: () => ipcRenderer.invoke('check-update'),
  downloadUpdate: () => ipcRenderer.invoke('download-update'),
  openReleasePage: () => ipcRenderer.invoke('open-release'),
  getTheme: () => ipcRenderer.invoke('get-theme'),
  setTheme: preference => ipcRenderer.invoke('set-theme', preference),
  onThemeChanged: callback => ipcRenderer.on('theme-changed', (_event, theme) => callback(theme)),
  onImportProgress: callback => ipcRenderer.on('import-progress', (_event, progress) => callback(progress)),
  onShortcut: callback => ipcRenderer.on('shortcut', (_event, action) => callback(action)),
  onUpdateAvailable: callback => ipcRenderer.on('update-available', (_event, info) => callback(info)),
  onUpdateDownloadProgress: callback => ipcRenderer.on('update-download-progress', (_event, progress) => callback(progress)),
});
