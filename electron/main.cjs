const { app, BrowserWindow, dialog, ipcMain, Menu, shell } = require('electron');
const fs = require('node:fs/promises');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { Backend } = require('./backend.cjs');

app.commandLine.appendSwitch('lang', 'zh-CN');

let backend;
let window;
let busy = false;
let sharedBundle = null;

const root = path.resolve(__dirname, '..');
const page = pathToFileURL(path.join(__dirname, 'index.html')).href;
const operations = new Set(['stats', 'list', 'search', 'get', 'read']);

function agentExecutable() {
  return path.join(process.resourcesPath, 'papermaster-agent', 'papermaster-agent.exe');
}

function validateSender(event) {
  if (event.sender !== window.webContents || event.senderFrame !== window.webContents.mainFrame || event.senderFrame.url !== page) {
    throw new Error('Unknown application frame.');
  }
}

async function initialize() {
  const libraryIndex = process.argv.indexOf('--library');
  const libraryArguments = libraryIndex >= 0 ? ['--library', process.argv[libraryIndex + 1]] : [];
  const command = app.isPackaged ? agentExecutable() : path.join(root, '.venv', 'Scripts', 'python.exe');
  const arguments_ = app.isPackaged ? [...libraryArguments, 'bridge'] : ['-m', 'papermaster', ...libraryArguments, 'bridge'];
  backend = new Backend(command, arguments_, { cwd: app.isPackaged ? path.dirname(command) : root });

  ipcMain.handle('database', (event, operation, arguments_) => {
    validateSender(event);
    if (!operations.has(operation)) throw new Error('Unknown database operation.');
    return backend.request(operation, arguments_);
  });
  ipcMain.handle('import', async event => {
    validateSender(event);
    if (busy) throw new Error('已有操作正在进行。');
    busy = true;
    let imported = 0;
    const errors = [];
    try {
      const selected = await dialog.showOpenDialog(window, { title: '导入文献', properties: ['openFile', 'multiSelections'], filters: [{ name: 'PDF 文献', extensions: ['pdf'] }] });
      if (selected.canceled) return { imported: 0, errors: [] };
      for (const [index, file] of selected.filePaths.entries()) {
        window.webContents.send('import-progress', { current: index + 1, total: selected.filePaths.length, name: path.basename(file) });
        try {
          const result = await backend.request('import_pdf', { path: file });
          if (result.created) imported++;
        } catch (error) { errors.push({ name: path.basename(file), error: error.message }); }
      }
      return { imported, errors };
    } finally { busy = false; }
  });
  ipcMain.handle('export', async (event, identifiers) => {
    validateSender(event);
    const text = await backend.request('export_bibtex', { identifiers });
    const target = await dialog.showSaveDialog(window, { title: '导出引用', defaultPath: 'references.bib', filters: [{ name: 'BibTeX 参考文献', extensions: ['bib'] }] });
    if (target.canceled) return false;
    await fs.writeFile(target.filePath, text, 'utf8');
    return true;
  });
  ipcMain.handle('share-export', async (event, identifiers) => {
    validateSender(event);
    if (busy) throw new Error('已有操作正在进行。');
    if (!Array.isArray(identifiers) || !identifiers.length || identifiers.some(identifier => typeof identifier !== 'string')) {
      throw new Error('请选择要导出的文献。');
    }
    busy = true;
    try {
      const date = new Date().toISOString().slice(0, 10);
      const target = await dialog.showSaveDialog(window, {
        title: '导出共享包',
        defaultPath: `papermaster-share-${date}.papermaster`,
        filters: [{ name: 'PaperMaster 共享包', extensions: ['papermaster'] }],
      });
      if (target.canceled) return null;
      return await backend.request('export_bundle', { identifiers, output: target.filePath });
    } finally { busy = false; }
  });
  ipcMain.handle('share-inspect', async event => {
    validateSender(event);
    if (busy) throw new Error('已有操作正在进行。');
    busy = true;
    sharedBundle = null;
    try {
      const selected = await dialog.showOpenDialog(window, {
        title: '导入共享包',
        properties: ['openFile'],
        filters: [{ name: 'PaperMaster 共享包', extensions: ['papermaster'] }],
      });
      if (selected.canceled) return null;
      const report = await backend.request('inspect_bundle', { path: selected.filePaths[0] });
      sharedBundle = selected.filePaths[0];
      return report;
    } finally { busy = false; }
  });
  ipcMain.handle('share-import', async (event, resolutions) => {
    validateSender(event);
    if (busy) throw new Error('已有操作正在进行。');
    if (!sharedBundle) throw new Error('请先选择共享包。');
    busy = true;
    try {
      const result = await backend.request('import_bundle', { path: sharedBundle, resolutions: resolutions || {} });
      sharedBundle = null;
      return result;
    } finally { busy = false; }
  });
  ipcMain.handle('reveal', async (event, identifier) => {
    validateSender(event);
    const record = await backend.request('get', { identifier, include_analysis: false });
    if (!record.file_path) throw new Error('这篇文献没有可显示的 PDF 文件。');
    shell.showItemInFolder(record.file_path);
  });
  ipcMain.handle('open-document', async (event, identifier) => {
    validateSender(event);
    const record = await backend.request('get', { identifier, include_analysis: false });
    if (!record.file_path) throw new Error('这篇文献没有可打开的 PDF 文件。');
    const error = await shell.openPath(record.file_path);
    if (error) throw new Error(`无法打开 PDF：${error}`);
  });

  window = new BrowserWindow({ title: 'PaperMaster 文献索引', width: 1480, height: 920, minWidth: 1100, minHeight: 720,
    backgroundColor: '#e6e8e1', show: true,
    webPreferences: { preload: path.join(__dirname, 'preload.cjs'), contextIsolation: true, nodeIntegration: false, sandbox: true } });
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  window.webContents.on('will-navigate', (event, url) => { if (url !== page) event.preventDefault(); });
  window.webContents.session.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  window.on('close', event => {
    if (busy) {
      event.preventDefault();
      dialog.showMessageBox(window, { type: 'info', message: '请等待当前操作完成后再关闭应用。', buttons: ['知道了'] });
    }
  });
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: '文件', submenu: [
      { label: '导入文献…', accelerator: 'CmdOrCtrl+O', click: () => window.webContents.send('shortcut', 'import') },
      { label: '导入共享包…', accelerator: 'CmdOrCtrl+Shift+O', click: () => window.webContents.send('shortcut', 'share') },
      { label: '导出所选共享包…', accelerator: 'CmdOrCtrl+Shift+E', click: () => window.webContents.send('shortcut', 'export-share') },
      { label: '导出全部共享包…', click: () => window.webContents.send('shortcut', 'export-all') },
      { type: 'separator' },
      { role: 'quit', label: '退出' },
    ] },
    { label: '编辑', submenu: [{ role: 'undo', label: '撤销' }, { role: 'redo', label: '重做' }, { type: 'separator' }, { role: 'cut', label: '剪切' }, { role: 'copy', label: '复制' }, { role: 'paste', label: '粘贴' }, { role: 'selectAll', label: '全选' }] },
    { label: '视图', submenu: [{ label: '刷新数据库', accelerator: 'F5', click: () => window.webContents.send('shortcut', 'refresh') }, { role: 'togglefullscreen', label: '全屏' }, { role: 'toggleDevTools', label: '开发者工具' }] },
  ]));
  await window.loadFile(path.join(__dirname, 'index.html'));
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => { if (window) { if (window.isMinimized()) window.restore(); window.show(); window.focus(); } });
  app.whenReady().then(initialize).catch(error => { dialog.showErrorBox('PaperMaster', `应用启动失败：${error.message}`); app.quit(); });
  app.on('before-quit', event => { if (busy) event.preventDefault(); else backend?.close(); });
  app.on('window-all-closed', () => app.quit());
}
