const { app, BrowserWindow, dialog, ipcMain, Menu, shell } = require('electron');
const fs = require('node:fs/promises');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { Backend } = require('./backend.cjs');

app.commandLine.appendSwitch('lang', 'zh-CN');

let backend;
let window;
let importing = false;
const root = path.resolve(__dirname, '..');
const page = pathToFileURL(path.join(__dirname, 'index.html')).href;
const operations = new Set(['stats', 'list', 'search', 'get', 'read', 'update', 'save_analysis', 'duplicates', 'trash', 'restore', 'history', 'replace_document', 'delete_documents', 'empty_trash']);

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
    if (importing) throw new Error('已有文献导入任务正在进行。');
    importing = true;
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
    } finally { importing = false; }
  });
  ipcMain.handle('export', async (event, identifiers) => {
    validateSender(event);
    const text = await backend.request('export_bibtex', { identifiers });
    const target = await dialog.showSaveDialog(window, { title: '导出引用', defaultPath: 'references.bib', filters: [{ name: 'BibTeX 参考文献', extensions: ['bib'] }] });
    if (target.canceled) return false;
    await fs.writeFile(target.filePath, text, 'utf8');
    return true;
  });
  ipcMain.handle('replacement-file', async event => {
    validateSender(event);
    if (importing) throw new Error('已有文献导入任务正在进行。');
    importing = true;
    try {
      const selected = await dialog.showOpenDialog(window, { title: '选择新版文献', properties: ['openFile'], filters: [{ name: 'PDF 文献', extensions: ['pdf'] }] });
      if (selected.canceled) return null;
      return await backend.request('import_pdf', { path: selected.filePaths[0] });
    } finally { importing = false; }
  });
  ipcMain.handle('connection', async event => {
    validateSender(event);
    const status = await backend.request('stats');
    return [
      'PaperMaster 通过命令行接口供智能体调用。',
      '',
      `文献库位置：${status.library}`,
      '命令行可执行文件：papermaster-agent.exe',
      '将可执行文件所在目录加入 PATH，并创建名为 papermaster 的包装脚本，或按技能说明使用 PAPERMASTER_EXE。',
      '',
      'Claude Code：安装用户级技能 papermaster 后，新会话中直接提出文献任务即可。',
      'Codex：安装技能 papermaster 后，新会话中直接提出文献任务即可。',
      '技能内的 references/agent-usage.md 是完整用法。',
      '',
      '命令行示例：',
      'papermaster stats',
      'papermaster search "energy tank" --scope all',
      'papermaster read 0029 --first 4',
    ].join('\n');
  });
  ipcMain.handle('reveal', async (event, identifier) => {
    validateSender(event);
    const record = await backend.request('get', { identifier, include_analysis: false });
    if (record.file_path) shell.showItemInFolder(record.file_path);
  });

  window = new BrowserWindow({ title: 'PaperMaster · 文献数据库', width: 1500, height: 960, minWidth: 1080, minHeight: 700,
    backgroundColor: '#f4f5f7', show: true,
    webPreferences: { preload: path.join(__dirname, 'preload.cjs'), contextIsolation: true, nodeIntegration: false, sandbox: true } });
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  window.webContents.on('will-navigate', (event, url) => { if (url !== page) event.preventDefault(); });
  window.webContents.session.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  window.on('close', event => {
    if (importing) {
      event.preventDefault();
      dialog.showMessageBox(window, { type: 'info', message: '请等待当前文献导入完成后再关闭应用。', buttons: ['知道了'] });
    }
  });
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: '文件', submenu: [{ label: '导入文献…', accelerator: 'CmdOrCtrl+O', click: () => window.webContents.send('shortcut', 'import') }, { type: 'separator' }, { role: 'quit', label: '退出' }] },
    { label: '编辑', submenu: [{ role: 'undo', label: '撤销' }, { role: 'redo', label: '重做' }, { type: 'separator' }, { role: 'cut', label: '剪切' }, { role: 'copy', label: '复制' }, { role: 'paste', label: '粘贴' }, { role: 'selectAll', label: '全选' }] },
    { label: '视图', submenu: [{ label: '刷新数据库', accelerator: 'F5', click: () => window.webContents.send('shortcut', 'refresh') }, { role: 'togglefullscreen', label: '全屏' }, { role: 'toggleDevTools', label: '开发者工具' }] },
  ]));
  await window.loadFile(path.join(__dirname, 'index.html'));
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => { if (window) { if (window.isMinimized()) window.restore(); window.show(); window.focus(); } });
  app.whenReady().then(initialize).catch(error => { dialog.showErrorBox('PaperMaster', `应用启动失败：${error.message}`); app.quit(); });
  app.on('before-quit', event => { if (importing) event.preventDefault(); else backend?.close(); });
  app.on('window-all-closed', () => app.quit());
}
