const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('papermaster', {
  database: (operation, arguments_) => ipcRenderer.invoke('database', operation, arguments_),
  importDocuments: () => ipcRenderer.invoke('import'),
  exportReferences: identifiers => ipcRenderer.invoke('export', identifiers),
  openDocument: identifier => ipcRenderer.invoke('open-document', identifier),
  revealDocument: identifier => ipcRenderer.invoke('reveal', identifier),
  onImportProgress: callback => ipcRenderer.on('import-progress', (_event, progress) => callback(progress)),
  onShortcut: callback => ipcRenderer.on('shortcut', (_event, action) => callback(action)),
});
