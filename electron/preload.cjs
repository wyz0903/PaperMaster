const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('papermaster', {
  database: (operation, arguments_) => ipcRenderer.invoke('database', operation, arguments_),
  importDocuments: () => ipcRenderer.invoke('import'),
  importReplacement: () => ipcRenderer.invoke('replacement-file'),
  exportReferences: identifiers => ipcRenderer.invoke('export', identifiers),
  connection: () => ipcRenderer.invoke('connection'),
  revealDocument: identifier => ipcRenderer.invoke('reveal', identifier),
  onImportProgress: callback => ipcRenderer.on('import-progress', (_event, progress) => callback(progress)),
  onShortcut: callback => ipcRenderer.on('shortcut', (_event, action) => callback(action)),
});
