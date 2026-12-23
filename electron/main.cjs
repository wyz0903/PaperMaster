const { app, BrowserWindow, clipboard, dialog, ipcMain, Menu, nativeTheme, net, shell } = require('electron');
const { existsSync, readFileSync, writeFileSync, mkdirSync } = require('node:fs');
const fs = require('node:fs/promises');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { Backend } = require('./backend.cjs');
const { DEFAULT_REPOSITORY, checkForUpdates, downloadAndVerifyAsset, isAllowedGitHubUrl } = require('./updates.cjs');

app.commandLine.appendSwitch('lang', 'zh-CN');
if (process.platform === 'win32') app.setAppUserModelId('io.papermaster.app');

const VALID_THEMES = new Set(['system', 'light', 'dark']);
let themePref = 'system';

function prefsPath() {
  return path.join(app.getPath('userData'), 'preferences.json');
}

function loadThemePref() {
  try {
    const raw = JSON.parse(readFileSync(prefsPath(), 'utf8'));
    if (raw && VALID_THEMES.has(raw.theme)) return raw.theme;
  } catch {}
  return 'system';
}

function saveThemePref(next) {
  try {
    const file = prefsPath();
    mkdirSync(path.dirname(file), { recursive: true });
    let data = {};
    try { data = JSON.parse(readFileSync(file, 'utf8')) || {}; } catch {}
    data.theme = next;
    writeFileSync(file, JSON.stringify(data, null, 2), 'utf8');
  } catch {}
}

function resolveTheme(pref = themePref) {
  if (pref === 'dark') return 'dark';
  if (pref === 'light') return 'light';
  return nativeTheme.shouldUseDarkColors ? 'dark' : 'light';
}

function currentThemeState() {
  return { preference: themePref, resolved: resolveTheme(themePref) };
}

function broadcastTheme() {
  const state = currentThemeState();
  if (window && !window.isDestroyed()) {
    window.setBackgroundColor(state.resolved === 'dark' ? '#141923' : '#ffffff');
    window.webContents.send('theme-changed', state);
  }
}

function setThemePreference(next) {
  const pref = VALID_THEMES.has(next) ? next : 'system';
  themePref = pref;
  nativeTheme.themeSource = pref;
  saveThemePref(pref);
  broadcastTheme();
  return currentThemeState();
}

let backend;
let window;
let busy = false;
let sharedBundle = null;
let analysisBatch = null;
let latestUpdate = null;
let startupUpdateTimer = null;

function serializeUpdate(info) {
  return {
    repo: info.repo,
    currentVersion: info.currentVersion,
    latestVersion: info.latestVersion,
    updateAvailable: info.updateAvailable,
    releaseUrl: info.releaseUrl,
    publishedAt: info.publishedAt,
    notesExcerpt: info.notesExcerpt,
    hasPackage: Boolean(info.packageAsset),
    packageName: info.packageAsset?.name || '',
    packageSize: info.packageAsset?.size || 0,
    hasChecksum: Boolean(info.checksumAsset),
  };
}

const root = path.resolve(__dirname, '..');
const page = pathToFileURL(path.join(__dirname, 'index.html')).href;
const operations = new Set(['stats', 'search', 'retrieve', 'get', 'read']);

function agentExecutable() {
  return path.join(process.resourcesPath, 'papermaster-agent', 'papermaster-agent.exe');
}

function agentSkillInfo() {
  const skillPackage = app.isPackaged
    ? path.join(process.resourcesPath, 'papermaster.skill')
    : path.join(root, 'dist', 'papermaster.skill');
  const executable = app.isPackaged
    ? agentExecutable()
    : path.join(root, '.venv', 'Scripts', 'papermaster.exe');
  const quote = value => "'" + value.replaceAll("'", "''") + "'";
  const instructions = [
    '为当前客户端安装或更新 PaperMaster。已有安装时沿用原目录，每个客户端保留一份。',
    '以下 PowerShell 命令用于 Codex。Claude Code 请将 .agents 改为 .claude，Antigravity 请沿用已配置的技能目录。',
    "$skills = Join-Path $HOME '.agents\\skills'  # Codex",
    '',
    'New-Item -ItemType Directory -Force -Path $skills | Out-Null',
    'tar.exe -xf ' + quote(skillPackage) + ' -C $skills',
    '$env:PAPERMASTER_EXE = ' + quote(executable),
    "[Environment]::SetEnvironmentVariable('PAPERMASTER_EXE', $env:PAPERMASTER_EXE, 'User')",
    '& $env:PAPERMASTER_EXE --version',
    '& $env:PAPERMASTER_EXE library status',
    '',
    '核对版本和文献库目录。若已有 papermaster 命令，确认它指向上述程序。',
    '',
    '如用户希望调研时同时检索学术网站和本机文献库，在 Codex 的 ~/.codex/AGENTS.md 或 Claude Code 的 ~/.claude/CLAUDE.md 中添加或更新以下 PaperMaster 规则，保留其他指令。',
    'Respect source restrictions. For literature reviews, related work, novelty checks, and finding research evidence or citations, use the papermaster skill for local evidence and independently search scholarly sources online. Start online for new papers.',
    '',
    '重新启动客户端，在新会话中用“变阻抗控制最近有哪些研究进展？”检查智能体是否检索了学术网站和本机文献库。',
  ].join('\n');
  return { skillPackage, executable, instructions, available: existsSync(skillPackage) };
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
  const arguments_ = app.isPackaged ? [...libraryArguments, '--desktop'] : ['-m', 'papermaster', ...libraryArguments, '--desktop'];
  backend = new Backend(command, arguments_, { cwd: app.isPackaged ? path.dirname(command) : root });

  ipcMain.handle('database', (event, operation, arguments_) => {
    validateSender(event);
    if (!operations.has(operation)) throw new Error('Unknown database operation.');
    return backend.request(operation, arguments_);
  });
  ipcMain.handle('import', async (event, files) => {
    validateSender(event);
    if (busy) throw new Error('已有操作正在进行。');
    busy = true;
    let imported = 0;
    const reused = [];
    const versions = [];
    const errors = [];
    try {
      if (files && (!Array.isArray(files) || !files.length ||
          files.some(file => !path.isAbsolute(file) || path.extname(file).toLowerCase() !== '.pdf'))) {
        throw new Error('只支持拖入本机 PDF 文件。');
      }
      const selected = files ? { filePaths: files } : await dialog.showOpenDialog(window, { title: '导入文献', properties: ['openFile', 'multiSelections'], filters: [{ name: 'PDF 文献', extensions: ['pdf'] }] });
      if (selected.canceled) return null;
      for (const [index, file] of selected.filePaths.entries()) {
        window.webContents.send('import-progress', { current: index + 1, total: selected.filePaths.length, name: path.basename(file) });
        try {
          const result = await backend.request('import_pdf', { path: file });
          if (result.created) imported++;
          else reused.push({ id: result.id, status: result.status });
          if (result.previous_id) versions.push({ id: result.id, previous: result.previous_id });
        } catch (error) { errors.push({ name: path.basename(file), error: error.message }); }
      }
      return { imported, reused, versions, errors };
    } finally { busy = false; }
  });
  ipcMain.handle('export', async (event, identifiers, copy) => {
    validateSender(event);
    const text = await backend.request('export_bibtex', { identifiers });
    if (copy) {
      clipboard.writeText(text);
      return true;
    }
    const target = await dialog.showSaveDialog(window, { title: '导出引用', defaultPath: 'references.bib', filters: [{ name: 'BibTeX 参考文献', extensions: ['bib'] }] });
    if (target.canceled) return false;
    await fs.writeFile(target.filePath, text, 'utf8');
    return true;
  });
  ipcMain.handle('analysis-batch', async (event, action, limit, identifiers) => {
    validateSender(event);
    if (busy) throw new Error('已有操作正在进行。');
    busy = true;
    try {
      if (action === 'apply') {
        if (!analysisBatch) throw new Error('请先打开批次并预览结果。');
        const approved = analysisBatch;
        analysisBatch = null;
        return await backend.request('import_analyses', { ...approved, apply: true });
      }
      if (!['create', 'preview'].includes(action)) throw new Error('请选择批次操作。');
      const create = action === 'create';
      if (create && identifiers && (!Array.isArray(identifiers) || identifiers.some(id => typeof id !== 'string'))) {
        throw new Error('请选择文献。');
      }
      if (create && (!Number.isSafeInteger(limit) || limit < 1)) throw new Error('请填写每批篇数。');
      const selected = await dialog.showOpenDialog(window, {
        title: create ? '选择空文件夹保存分析任务' : '选择含有 plan.json 的批次文件夹',
        properties: ['openDirectory', 'createDirectory'],
      });
      if (selected.canceled) return null;
      analysisBatch = null;
      const folder = selected.filePaths[0];
      if (create) return await backend.request('analysis_plan', { limit, output: folder, identifiers });
      const report = await backend.request('import_analyses', { folder });
      if (report.ready.length) analysisBatch = { folder, identifiers: report.ready };
      return { ...report, folder };
    } finally { busy = false; }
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
  ipcMain.handle('agent-skill', event => {
    validateSender(event);
    return agentSkillInfo();
  });
  ipcMain.handle('copy-skill', event => {
    validateSender(event);
    const info = agentSkillInfo();
    if (!info.available) throw new Error('技能包尚未生成。');
    clipboard.writeText(info.instructions);
    return true;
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
  ipcMain.handle('check-update', async event => {
    validateSender(event);
    const info = await checkForUpdates({
      currentVersion: app.getVersion(),
      repo: DEFAULT_REPOSITORY,
      timeoutMs: 8000,
      fetchImpl: net.fetch.bind(net),
    });
    latestUpdate = info;
    return serializeUpdate(info);
  });
  ipcMain.handle('download-update', async event => {
    validateSender(event);
    if (busy) throw new Error('已有操作正在进行。');
    if (!latestUpdate?.packageAsset) throw new Error('当前发布没有可下载的更新包。');
    busy = true;
    let lastReport = 0;
    try {
      const result = await downloadAndVerifyAsset({
        packageAsset: latestUpdate.packageAsset,
        checksumAsset: latestUpdate.checksumAsset,
        downloadsDir: app.getPath('downloads'),
        currentVersion: app.getVersion(),
        fetchImpl: net.fetch.bind(net),
        onProgress: progress => {
          const now = Date.now();
          if (now - lastReport >= 100 || (progress.total > 0 && progress.received >= progress.total)) {
            lastReport = now;
            if (window && !window.isDestroyed()) {
              window.webContents.send('update-download-progress', progress);
            }
          }
        },
      });
      shell.showItemInFolder(result.filePath);
      return { filePath: result.filePath, fileName: result.fileName, verified: result.verified };
    } finally {
      busy = false;
    }
  });
  ipcMain.handle('open-release', async event => {
    validateSender(event);
    const url = latestUpdate?.releaseUrl || `https://github.com/${DEFAULT_REPOSITORY}/releases`;
    if (!isAllowedGitHubUrl(url)) throw new Error('无效的发布页地址。');
    await shell.openExternal(url);
    return true;
  });
  ipcMain.handle('get-theme', event => {
    validateSender(event);
    return currentThemeState();
  });
  ipcMain.handle('set-theme', (event, preference) => {
    validateSender(event);
    return setThemePreference(preference);
  });

  themePref = loadThemePref();
  nativeTheme.themeSource = themePref;
  nativeTheme.on('updated', broadcastTheme);
  const initialTheme = resolveTheme(themePref);

  window = new BrowserWindow({ title: 'PaperMaster 文献索引', width: 1480, height: 920, minWidth: 960, minHeight: 620,
    icon: path.join(__dirname, '..', 'assets', 'icon.ico'),
    backgroundColor: initialTheme === 'dark' ? '#141923' : '#ffffff', show: true,
    webPreferences: { preload: path.join(__dirname, 'preload.cjs'), contextIsolation: true, nodeIntegration: false, sandbox: true } });
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  window.webContents.on('will-navigate', (event, url) => { if (url !== page) event.preventDefault(); });
  window.webContents.session.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  let closing = false;
  window.on('close', event => {
    if (busy) {
      event.preventDefault();
      dialog.showMessageBox(window, { type: 'info', message: '请等待当前操作完成后再关闭应用。', buttons: ['知道了'] });
      return;
    }
    closing = true;
    clearTimeout(startupUpdateTimer);
  });
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: '文件', submenu: [
      { label: '导入文献…', accelerator: 'CmdOrCtrl+O', click: () => window.webContents.send('shortcut', 'import') },
      { label: '共享包', submenu: [
        { label: '导入共享包…', accelerator: 'CmdOrCtrl+Shift+O', click: () => window.webContents.send('shortcut', 'share') },
        { label: '导出所选共享包…', accelerator: 'CmdOrCtrl+Shift+E', click: () => window.webContents.send('shortcut', 'export-share') },
        { label: '导出全部共享包…', click: () => window.webContents.send('shortcut', 'export-all') },
      ] },
      { type: 'separator' },
      { role: 'quit', label: '退出' },
    ] },
    { label: '编辑', submenu: [{ role: 'undo', label: '撤销' }, { role: 'redo', label: '重做' }, { type: 'separator' }, { role: 'cut', label: '剪切' }, { role: 'copy', label: '复制' }, { role: 'paste', label: '粘贴' }, { role: 'selectAll', label: '全选' }] },
    { label: '视图', submenu: [
      { label: '刷新数据库', accelerator: 'F5', click: () => window.webContents.send('shortcut', 'refresh') },
      { type: 'separator' },
      { label: '外观主题', submenu: [
        { label: '跟随系统', type: 'radio', checked: themePref === 'system', click: () => setThemePreference('system') },
        { label: '浅色模式', type: 'radio', checked: themePref === 'light', click: () => setThemePreference('light') },
        { label: '深色模式', type: 'radio', checked: themePref === 'dark', click: () => setThemePreference('dark') },
      ] },
      { type: 'separator' },
      { role: 'togglefullscreen', label: '全屏' },
      { role: 'toggleDevTools', label: '开发者工具' },
    ] },
    { label: '帮助', submenu: [
      { label: 'Agent 技能…', click: () => window.webContents.send('shortcut', 'agent-skill') },
      { type: 'separator' },
      { label: '检查更新…', click: () => window.webContents.send('shortcut', 'check-update') },
    ] },
  ]));
  try {
    await window.loadFile(path.join(__dirname, 'index.html'));
  } catch (error) {
    if (!closing) throw error;
    return;
  }
  startupUpdateTimer = setTimeout(async () => {
    if (closing || !window || window.isDestroyed()) return;
    try {
      const info = await checkForUpdates({
        currentVersion: app.getVersion(),
        repo: DEFAULT_REPOSITORY,
        timeoutMs: 8000,
        fetchImpl: net.fetch.bind(net),
      });
      if (!closing && window && !window.isDestroyed() && info.updateAvailable) {
        latestUpdate = info;
        window.webContents.send('update-available', serializeUpdate(info));
      }
    } catch {
      // Ignore silent startup update check failures when offline or rate-limited.
    }
  }, 5000);
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => { if (window) { if (window.isMinimized()) window.restore(); window.show(); window.focus(); } });
  app.whenReady().then(initialize).catch(error => { dialog.showErrorBox('PaperMaster', `应用启动失败：${error.message}`); app.quit(); });
  app.on('before-quit', event => { if (busy) event.preventDefault(); else backend?.close(); });
  app.on('window-all-closed', () => app.quit());
}
