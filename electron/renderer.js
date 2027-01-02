const api = window.papermaster;
const $ = id => document.getElementById(id);
const defaultFilters = () => ({
  year_from: '', year_to: '', author: '', venue: '', recent: '', 'query-mode': 'literal', 'search-field': '',
});
const state = {
  batch: false, filters: defaultFilters(), offset: 0, next: null, selected: null, readerClosed: false,
  load: 0, sequence: 0, scope: 'all', submittedQuestion: '', checked: new Set(),
};
let shareBusy = false;
let updateBusy = false;
let cachedUpdate = null;
const pageSize = 100;
const compact = matchMedia('(max-width: 919px)');
const versionNames = { published: '正式出版版', 'published version': '正式出版版', 'early access': '在线优先版', accepted: '录用稿', preprint: '预印本', unknown: '未确认' };
let searchTimer;

function formatNumber(value) {
  return Number(value || 0).toLocaleString('zh-CN');
}

function localizeError(error) {
  if (error.message.includes('export destination')) return '请选择其他导出位置，避免覆盖文献库数据库、索引或论文原件。';
  if (error.message.includes('Unsupported share bundle')) return '请使用当前版本重新导出共享包。';
  if (error.message.includes('revision_conflict')) return '本地记录已更新，请重新预览共享包。';
  if (error.message.includes('Restore the original PDF')) return '托管文件已变更或丢失，请恢复对应的原始文件。';
  if (error.message.includes('Cannot read PDF')) return '文件无法读取，请检查文件或更换副本。';
  if (error.message.includes('unlocked PDF')) return '请导入已解除密码保护的文件。';
  if (error.message.includes('Unknown document:')) return '没有找到这篇文献。';
  if (/connection is closed|process exited/.test(error.message)) return '数据库连接已断开，请重新启动应用。';
  return `操作未完成：${error.message}`;
}

function textSource(value) {
  const source = value.split('+')[0];
  const names = { file_order: '文件内嵌文字', stored_pages: '存储的页面文字', embedded_text: '原文文字提取', optical_character_recognition: '光学字符识别' };
  return (names[source] || source) + (value.includes('verified_correction') ? '，已核对文字修正' : '');
}

let statusTimer;
function status(message, error = false) {
  clearTimeout(statusTimer);
  $('notification').hidden = !message;
  if (!error && message) statusTimer = setTimeout(() => { $('notification').hidden = true; }, 4200);
  $('status').textContent = message;
  $('notification').classList.toggle('error', error);
}

function run(action) {
  Promise.resolve().then(action).catch(error => status(localizeError(error), true));
}

function element(tag, text, className) {
  const result = document.createElement(tag);
  if (text !== undefined) result.textContent = text;
  if (className) result.className = className;
  return result;
}

function sourceLabel(record) {
  if (record.match_source === 'fulltext') return '第 ' + record.page + ' 页';
  return '书目信息';
}

function authorList(record) {
  const authors = record.authors || [];
  return authors.join(authors.some(name => /[\u3400-\u9fff]/.test(name)) ? '、' : ', ');
}

function renderScope() {
  for (const button of document.querySelectorAll('[data-scope]')) {
    const selected = button.dataset.scope === state.scope;
    button.setAttribute('aria-pressed', String(selected));
    if (selected) $('scope-name').textContent = button.textContent;
  }
  const question = state.scope === 'question';
  $('query').placeholder = {
    all: '检索题名、作者、摘要或原文',
    metadata: '检索题名、作者、摘要等书目信息',
    fulltext: '检索原文中的词或短语',
    question: '输入英文科研问题，按回车检索',
  }[state.scope];
  $('ask').hidden = !question;
  $('filter').hidden = $('recent-view').hidden = $('filter-divider').hidden = question;
  $('term-filters').hidden = !$('query').value.trim();
  $('search-field').closest('label').hidden = state.scope === 'fulltext';
  $('recent-view').setAttribute('aria-pressed', String(state.filters.recent === '7'));
  $('clear-query').hidden = !$('query').value;
  $('shortcut').hidden = question || !!$('query').value;
  const chips = $('applied-filters');
  const defaults = defaultFilters();
  chips.replaceChildren();
  function addFilter(label, ...ids) {
    const button = element('button', undefined, 'button quiet');
    button.append(element('span', label), '×');
    button.title = label;
    button.setAttribute('aria-label', '移除筛选条件 ' + label);
    button.onclick = () => {
      for (const id of ids) state.filters[id] = defaults[id];
      searchNow();
    };
    chips.append(button);
  }
  const { year_from: start, year_to: end, author, venue, recent } = state.filters;
  if (start || end) {
    const range = start && end ? (start === end ? start : start + '–' + end) + ' 年'
      : start ? start + ' 年起' : '截至 ' + end + ' 年';
    addFilter(range, 'year_from', 'year_to');
  }
  if (author) addFilter('作者 · ' + author, 'author');
  if (venue) addFilter('出版来源 · ' + venue, 'venue');
  for (const id of ['recent', 'search-field', 'query-mode']) {
    if (state.filters[id] === defaults[id] || (id === 'recent' && recent === '7')) continue;
    if (id !== 'recent' && $('term-filters').hidden) continue;
    const label = $(id).querySelector('option[value="' + state.filters[id] + '"]').textContent;
    addFilter(id === 'search-field' ? '检索范围 · ' + label : id === 'recent' ? label + '入库' : label, id);
  }
  chips.hidden = !chips.childElementCount;
  $('filter').classList.toggle('has-filters', !chips.hidden || !!recent);
}

const fieldNames = {
  title: '题名',
  authors: '作者',
  year: '年份',
  doi: '数字对象标识符',
  venue: '出版载体',
  abstract: '摘要',
  version_type: '版本',
};

function displayField(field, value) {
  if (field === 'authors') return Array.isArray(value) && value.length ? value.join('、') : '空';
  if (field === 'version_type') return value && value !== 'unknown' ? (versionNames[value] || value) : '未确认';
  if (value === null || value === undefined || value === '') return '空';
  return String(value);
}

function renderSelection() {
  const count = state.checked.size;
  $('selection-bar').hidden = !state.batch;
  $('selection-count').textContent = '已选 ' + formatNumber(count) + ' 篇';
  $('clear-selection').disabled = $('export-bib').disabled = $('share-selected').disabled = !count;
  $('multi').setAttribute('aria-pressed', String(state.batch));
  $('multi').querySelector('span').textContent = state.batch ? '退出多选' : '多选';
  $('multi').disabled = !state.batch && !state.results?.size;
  document.querySelector('.catalog').classList.toggle('batch', state.batch);
  document.querySelector('.pagination').hidden = !state.batch && !state.offset && state.next === null;
  document.querySelector('.pagination-actions').hidden = !state.offset && state.next === null;
}

function syncVisibleSelection() {
  const boxes = $('documents').querySelectorAll('.select-box');
  let checked = 0;
  for (const box of boxes) {
    const row = box.closest('tr');
    box.checked = state.checked.has(row.dataset.id);
    row.classList.toggle('checked', box.checked);
    if (box.checked) checked++;
  }
  const toggle = $('select-visible');
  toggle.checked = boxes.length > 0 && checked === boxes.length;
  toggle.indeterminate = checked > 0 && checked < boxes.length;
  toggle.disabled = boxes.length === 0;
  renderSelection();
}

function setBatch(enabled) {
  state.batch = enabled;
  state.checked.clear();
  syncVisibleSelection();
}

async function exportSelection() {
  if (!state.checked.size) {
    status('请先在文献列表中勾选要导出的文献。');
    return;
  }
  status('正在生成共享包…');
  const result = await api.exportShared([...state.checked]);
  if (result) {
    status(`已导出 ${formatNumber(result.documents)} 篇文献的共享包。`);
  } else {
    status('已取消导出。');
  }
}

function catalogOptions() {
  if (state.scope === 'question') return { query: state.submittedQuestion };
  const query = $('query').value.trim();
  const options = {
    recent: Number(state.filters.recent) || null,
    year_from: Number(state.filters.year_from) || null,
    year_to: Number(state.filters.year_to) || null,
    author: state.filters.author, venue: state.filters.venue,
  };
  if (query) Object.assign(options, {
    query, scope: state.scope, field: state.filters['search-field'] || null,
    phrase: state.filters['query-mode'] === 'phrase',
  });
  return options;
}

async function listIdentifiers(options) {
  const identifiers = [];
  let offset = 0;
  const limit = 2000;
  do {
    const response = await api.database('search', { ...options, limit, offset, ids_only: true });
    identifiers.push(...response.results);
    offset = response.next_offset;
  } while (offset !== null);
  return identifiers;
}

async function selectAllResults() {
  const options = catalogOptions();
  const mode = state.scope;
  $('select-all').disabled = true;
  status('正在读取当前视图的全部文献…');
  let identifiers;
  try {
    identifiers = mode === 'question' && options.query ? [...state.results.keys()] : await listIdentifiers(options);
  } finally {
    $('select-all').disabled = !state.results.size;
  }
  if (!state.batch) return;
  if (mode !== state.scope || JSON.stringify(options) !== JSON.stringify(catalogOptions())) {
    status('检索条件已变化，请重新选择。');
    return;
  }
  if (!identifiers.length) {
    status('当前视图没有可选择的文献。');
    return;
  }
  for (const identifier of identifiers) state.checked.add(identifier);
  syncVisibleSelection();
  status(`已选择当前视图的 ${formatNumber(identifiers.length)} 篇文献，共 ${formatNumber(state.checked.size)} 篇。`);
}

async function exportAll() {
  status('正在读取全部文献…');
  const identifiers = await listIdentifiers({});
  if (!identifiers.length) {
    status('文献库中没有可导出的文献。');
    return;
  }
  status(`正在生成全部 ${formatNumber(identifiers.length)} 篇文献的共享包…`);
  const result = await api.exportShared(identifiers);
  if (result) {
    status(`已导出全部 ${formatNumber(result.documents)} 篇文献的共享包。`);
  } else {
    status('已取消导出。');
  }
}

function shareStatusLabel(status) {
  if (status === 'same_file') return '已有同一 PDF';
  if (status === 'same_paper') return '书目匹配，文件不同';
  if (status === 'possible') return '题名匹配，年份不同或缺失';
  return '无法读取';
}

function shareList(detail, label, items) {
  if (!items.length) return;
  detail.append(element('strong', label));
  const list = document.createElement('ul');
  for (const item of items) list.append(element('li', item));
  detail.append(list);
}

function shareDocument(item) {
  const record = element('article', undefined, 'share-document');
  record.append(element('h4', item.title, 'share-document-title'));
  const meta = item.status === 'new'
    ? '新文献'
    : `${shareStatusLabel(item.status)}${item.existing ? `，本地记录 ${item.existing.id}` : ''}`;
  record.append(element('p', meta, 'share-document-meta'));
  if (item.status === 'error') {
    record.append(element('p', item.error || '无法读取共享包中的这篇文献。', 'share-error'));
    return record;
  }
  if (item.status === 'new') return record;

  if (item.existing) record.append(element('p', `本地题名：${item.existing.title}`, 'share-detail'));
  const filled = Object.entries(item.metadata_filled || {});
  if (filled.length) {
    const detail = element('div', undefined, 'share-detail');
    shareList(detail, '将补充本地空缺字段', filled.map(([field, value]) => `${fieldNames[field] || field}：${displayField(field, value)}`));
    record.append(detail);
  }
  const differences = Object.entries(item.metadata_differences || {});
  if (differences.length) {
    const detail = element('div', undefined, 'share-detail');
    shareList(detail, '书目字段差异（保留本地值）', differences.map(([field, values]) =>
      `${fieldNames[field] || field}：本地「${displayField(field, values.local)}」，共享「${displayField(field, values.shared)}」`));
    record.append(detail);
  }
  const select = document.createElement('select');
  select.className = 'share-resolution';
  select.dataset.key = item.key;
  select.dataset.id = item.existing.id;
  select.dataset.revision = item.existing.revision;
  select.setAttribute('aria-label', `处理《${item.title}》`);
  const options = item.status === 'same_file'
    ? [['', '不导入'], ['keep-local', '补充空缺书目字段']]
    : [['', '不导入'], ['keep-both', '作为独立记录导入']];
  for (const [value, label] of options) {
    const option = document.createElement('option');
    option.value = value;
    option.textContent = label;
    select.append(option);
  }
  record.append(select);
  return record;
}

function showShareDialog(report) {
  const dialog = $('share-dialog');
  if (dialog.open) dialog.close();
  const counts = report.counts;
  const duplicateCount = counts.same_file + counts.same_paper + counts.possible;
  const differentCount = counts.same_paper + counts.possible;
  const body = $('share-report');
  body.replaceChildren();
  body.append(element('p',
    `共 ${formatNumber(counts.documents)} 篇文献：新文献 ${formatNumber(counts.new)} 篇，同一 PDF 重复 ${formatNumber(counts.same_file)} 篇，不同文件重复 ${formatNumber(differentCount)} 篇，无法读取 ${formatNumber(counts.errors)} 篇。`,
    'share-summary'));
  const source = element('p', report.bundle, 'share-source');
  source.title = report.bundle;
  body.append(source);
  const groups = [
    ['新文献', report.documents.filter(item => item.status === 'new')],
    ['重复文献', report.documents.filter(item => ['same_file', 'same_paper', 'possible'].includes(item.status))],
    ['无法读取', report.documents.filter(item => item.status === 'error')],
  ];
  for (const [title, items] of groups) {
    if (!items.length) continue;
    const section = element('section', undefined, 'share-section');
    section.append(element('h3', title));
    for (const item of items) section.append(shareDocument(item));
    body.append(section);
  }
  shareBusy = false;
  $('share-message').textContent = '';
  $('share-message').classList.remove('error');
  $('share-cancel').disabled = false;
  $('share-confirm').disabled = counts.new + duplicateCount === 0;
  body.scrollTop = 0;
  dialog.showModal();
}

async function openShareDialog() {
  status('正在检查共享包…');
  const report = await api.inspectShared();
  if (!report) {
    status('已取消导入共享包。');
    return;
  }
  showShareDialog(report);
  const duplicates = report.counts.same_file + report.counts.same_paper + report.counts.possible;
  status(duplicates ? '共享包已读取，请选择重复文献的处理方式。' : '共享包已读取，请确认导入。');
}

async function importShared() {
  const resolutions = {};
  for (const select of document.querySelectorAll('#share-report select.share-resolution')) {
    if (select.value) {
      const { key, id, revision } = select.dataset;
      resolutions[key] = { id, revision: Number(revision), resolution: select.value };
    }
  }
  const controls = [...document.querySelectorAll('#share-report select, #share-cancel, #share-confirm')];
  shareBusy = true;
  for (const control of controls) control.disabled = true;
  $('share-message').textContent = '正在导入…';
  $('share-message').classList.remove('error');
  let result;
  try {
    result = await api.importShared(resolutions);
  } catch (error) {
    $('share-message').textContent = localizeError(error);
    $('share-message').classList.add('error');
    shareBusy = false;
    for (const control of controls) control.disabled = false;
    return;
  }
  shareBusy = false;
  $('share-dialog').close();
  await refresh();
  const parts = [];
  if (result.imported) parts.push(`导入 ${formatNumber(result.imported)} 篇`);
  if (result.merged) parts.push(`合并 ${formatNumber(result.merged)} 篇`);
  if (result.skipped) parts.push(`跳过 ${formatNumber(result.skipped)} 篇`);
  if (result.errors) parts.push(`${formatNumber(result.errors)} 篇未完成`);
  for (const item of result.results.filter(item => item.status === 'error')) {
    parts.push(localizeError(new Error(item.error)));
  }
  status(parts.length ? `共享包处理完成：${parts.join('，')}。` : '共享包没有需要导入的内容。', result.errors > 0);
}

function updateLoginHelp() {
  const university = ['浙江工业大学', 'zhejiang university of technology'].includes($('institution').value.trim().toLowerCase());
  $('account-setup').hidden = !university;
  $('entity-label').hidden = university;
  $('entity-id').disabled = university;
  const configured = university || !!$('entity-id').value.trim();
  $('automatic-login').disabled = !configured;
  if (!configured) $('automatic-login').checked = false;
  const automatic = configured && $('access-platform').selectedOptions[0]?.dataset.login === 'true';
  $('login-help').textContent = automatic
    ? '该平台支持直达学校认证。' + (university ? '保存账号后可自动填写。' : '可复用学校单点登录会话。') + '验证码或多因素验证需本人完成。'
    : '请在平台选择“通过机构登录”并找到学校。登录后可复用此浏览器的访问权限。';
}

async function openAccessDialog() {
  const access = await api.getAccess();
  $('access-browser').value = access.browser;
  $('institution').value = access.institution;
  $('entity-id').value = access.entityId || '';
  $('access-platform').replaceChildren(...Object.entries(access.platforms).map(([host, platform]) => {
    const option = new Option(platform.name, host);
    option.dataset.login = String(!!platform.login);
    return option;
  }));
  $('access-platform').value = access.platform || 'ieeexplore.ieee.org';
  $('automatic-login').checked = access.automaticSignIn === true;
  $('install-result').hidden = true;
  updateLoginHelp();
  $('access-browser').setCustomValidity('');
  $('access-dialog').showModal();
  checkConnection();
}

$('access').onclick = () => run(openAccessDialog);
$('access-cancel').onclick = () => $('access-dialog').close();
$('access-form').oninput = () => {
  $('access-browser').setCustomValidity('');
  updateLoginHelp();
};
async function setupAccess(action, button, result) {
  button.disabled = true;
  result.hidden = false;
  result.textContent = { install: '正在安装浏览器组件…', store: '正在打开 Edge 商店…', account: '请在 Windows 凭据窗口填写学校账号。', check: '正在检测连接…' }[action];
  try {
    const browser = $('access-browser').value;
    const message = await api.setupAccess(action, { browser, institution: $('institution').value });
    if (browser === $('access-browser').value) result.textContent = message;
    if (action === 'install') checkConnection();
  } catch (error) {
    result.textContent = error.message.replace(/^.*Error: /, '');
  } finally {
    button.disabled = false;
  }
}
function checkConnection() {
  $('edge-setup').hidden = $('access-browser').value !== 'edge';
  return setupAccess('check', $('access-check'), $('connection-result'));
}
$('access-check').onclick = checkConnection;
$('access-browser').onchange = () => {
  $('install-result').hidden = true;
  checkConnection();
};
$('first-skill').onclick = () => run(openSkillDialog);
$('first-access').onclick = () => run(openAccessDialog);
$('access-install').onclick = () => setupAccess('install', $('access-install'), $('install-result'));
$('access-store').onclick = () => setupAccess('store', $('access-store'), $('install-result'));
$('access-account').onclick = () => setupAccess('account', $('access-account'), $('account-result'));
$('access-form').onsubmit = async event => {
  event.preventDefault();
  const open = event.submitter === $('access-open');
  const settings = { browser: $('access-browser').value, institution: $('institution').value,
    platform: $('access-platform').value, entityId: $('entity-id').value,
    automaticSignIn: $('automatic-login').checked };
  try {
    await api.saveAccess(settings, open);
    $('access-dialog').close();
    status(open ? '已在所选浏览器中打开 ' + $('access-platform').selectedOptions[0].text + '。' : '学校访问设置已保存。');
  } catch (error) {
    $('access-browser').setCustomValidity(error.message.replace(/^.*Error: /, ''));
    $('access-browser').reportValidity();
  }
};

async function openSkillDialog() {
  const info = await api.agentSkill();
  $('skill-package').textContent = info.skillPackage;
  $('skill-executable').textContent = info.executable;
  $('skill-instructions').textContent = info.instructions;
  $('skill-message').textContent = info.available ? '' : '技能包尚未生成，请先运行 packaging/build_skill.py。';
  $('skill-message').classList.toggle('error', !info.available);
  $('skill-copy').disabled = !info.available;
  const dialog = $('skill-dialog');
  if (dialog.open) dialog.close();
  dialog.showModal();
}

async function copySkillInstructions() {
  await api.copySkillInstructions();
  $('skill-message').textContent = '安装说明已复制。';
  $('skill-message').classList.remove('error');
}

function cleanIpcMessage(error) {
  return String(error?.message || error || '').replace(/^Error invoking remote method '[^']+':\s*(?:Error:\s*)?/, '');
}

function formatBytes(bytes) {
  const value = Number(bytes || 0);
  if (!value) return '';
  if (value >= 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(1)} MB`;
  if (value >= 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${value} B`;
}

function showUpdateBadge(info) {
  const badge = $('update-badge');
  if (info?.updateAvailable) {
    badge.textContent = `发现新版本 v${info.latestVersion}`;
    badge.title = '点击查看更新说明并下载';
    badge.hidden = false;
  } else {
    badge.hidden = true;
  }
}

function showUpdateDialog(info) {
  cachedUpdate = info;
  showUpdateBadge(info);
  const available = Boolean(info.updateAvailable);
  $('update-title').textContent = available ? '发现新版本' : '已是最新版本';
  $('update-description').textContent = available
    ? `检测到 PaperMaster v${info.latestVersion}。下载安装程序后将在文件夹中显示，运行安装程序即可原地升级并保留本地文献库。`
    : `当前运行的 PaperMaster v${info.currentVersion} 已是最新版本。`;
  $('update-current').textContent = `v${info.currentVersion}`;
  $('update-latest').textContent = `v${info.latestVersion}`;

  const published = publicationDate(info.publishedAt);
  $('update-published-row').hidden = !published;
  $('update-published').textContent = published;

  const packageLabel = info.packageName
    ? `${info.packageName}${info.packageSize ? `（${formatBytes(info.packageSize)}）` : ''}`
    : '';
  $('update-package-row').hidden = !available || !packageLabel;
  $('update-package').textContent = packageLabel;

  const hasNotes = Boolean(info.notesExcerpt);
  $('update-notes-label').hidden = !hasNotes;
  $('update-notes').hidden = !hasNotes;
  $('update-notes').textContent = info.notesExcerpt || '';

  $('update-download').hidden = !available || !info.hasPackage;
  $('update-download').disabled = false;
  $('update-open').hidden = !info.releaseUrl;
  $('update-open').disabled = false;
  $('update-close').disabled = false;
  $('update-message').textContent = '';
  $('update-message').classList.remove('error');

  const dialog = $('update-dialog');
  if (dialog.open) dialog.close();
  dialog.showModal();
}

async function checkUpdateManual() {
  status('正在检查更新…');
  try {
    const info = await api.checkUpdate();
    showUpdateDialog(info);
    status(info.updateAvailable ? `发现新版本 v${info.latestVersion}。` : `当前已是最新版本 v${info.currentVersion}。`);
  } catch (error) {
    status(cleanIpcMessage(error), true);
  }
}

async function downloadUpdatePackage() {
  if (updateBusy || !cachedUpdate?.hasPackage) return;
  updateBusy = true;
  $('update-download').disabled = true;
  $('update-close').disabled = true;
  $('update-message').textContent = '正在下载安装程序…';
  $('update-message').classList.remove('error');
  try {
    const result = await api.downloadUpdate();
    $('update-message').textContent = `已下载 ${result.fileName}（SHA-256 校验通过），已在文件夹中显示。`;
    status(`安装程序已下载：${result.fileName}`);
  } catch (error) {
    $('update-message').textContent = cleanIpcMessage(error);
    $('update-message').classList.add('error');
  } finally {
    updateBusy = false;
    $('update-download').disabled = false;
    $('update-close').disabled = false;
  }
}

function renderCounts(counts) {
  state.counts = counts;
  $('active-count').textContent = formatNumber(counts.active_documents);
  $('page-count').textContent = formatNumber(counts.pages);
  $('library-path').textContent = counts.library;
  $('library-path').title = counts.library;
}

function termPattern(words) {
  return words.length ? new RegExp(words.slice(0, 32).sort((a, b) => b.length - a.length).map(RegExp.escape).join('|'), 'giu') : null;
}

function highlight(container, key) {
  CSS.highlights.delete(key);
  if (!state.terms) return;
  const matches = new Highlight();
  const pattern = state.terms;
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
  for (let node; (node = walker.nextNode());) {
    for (const match of node.data.matchAll(pattern)) {
      const range = new Range();
      range.setStart(node, match.index);
      range.setEnd(node, match.index + match[0].length);
      matches.add(range);
      if (matches.size === 400) break;
    }
    if (matches.size === 400) break;
  }
  CSS.highlights.set(key, matches);
  return matches.values().next().value;
}

async function researchResults(query) {
  const result = await api.database('retrieve', { query, evidence: 1 });
  const results = result.results.map(item => {
    const excerpt = item.evidence[0];
    return { ...item, match_source: excerpt ? 'fulltext' : 'metadata', page: excerpt?.page, snippet: excerpt?.quote };
  });
  return { results, total: results.length, next_offset: null };
}

function catalogRow(record) {
  const row = element('tr');
  row.dataset.id = record.id;
  row.tabIndex = -1;
  row.setAttribute('aria-selected', 'false');
  const selectCell = element('td', undefined, 'select-column');
  const checkbox = element('input', undefined, 'select-box');
  checkbox.type = 'checkbox';
  checkbox.tabIndex = -1;
  checkbox.setAttribute('aria-label', '选择《' + record.title + '》');
  selectCell.append(checkbox);
  const work = element('td');
  const title = element('span', record.title, 'document-title');
  title.title = record.title;
  work.append(title);
  const authors = authorList(record);
  const meta = element('span', authors, 'document-meta');
  if (record.venue) meta.append(element('span', (authors ? ' · ' : '') + record.venue, 'inline-venue'));
  meta.title = meta.textContent;
  work.append(meta);
  if (record.match_source) {
    const match = element('span', undefined, 'lead-text');
    match.append(element('span', sourceLabel(record), 'source-marker'));
    const text = record.snippet?.replace(/\s+/g, ' ').trim();
    if (record.match_source === 'fulltext' && text && text !== record.title) {
      const start = state.scope === 'question' ? 0 : text.search(state.terms) - 24;
      match.append(start > 0 ? '…' + text.slice(start).replace(/^\S{1,16}\s+/, '') : text);
      match.title = record.snippet;
    }
    work.append(match);
  }
  const venue = element('td', record.venue || '', 'venue-column');
  venue.title = venue.textContent;
  row.append(selectCell, element('td', record.id, 'number'), work, venue, element('td', record.year || '', 'document-year'));
  return row;
}

async function refresh(mode = 'reload') {
  clearTimeout(searchTimer);
  const load = ++state.load;
  const catalogOnly = mode !== 'reload';
  const options = catalogOptions();
  const { query, recent } = options;
  const question = state.scope === 'question';
  renderScope();
  $('result-count').textContent = '正在读取…';
  $('select-all').disabled = true;
  const fields = ['title', 'authors', 'year', 'venue'];
  if (query) fields.push('match_source', 'page');
  if (query && state.scope !== 'metadata') fields.push('snippet');
  let counts, response;
  try {
    [counts, response] = await Promise.all([
      catalogOnly && state.counts ? null : api.database('stats'),
      question && query ? researchResults(query) : api.database('search', { ...options, limit: pageSize, offset: state.offset, fields }),
    ]);
  } catch (error) {
    if (load !== state.load) return;
    $('result-count').textContent = '读取失败，请刷新重试';
    throw error;
  }
  if (counts) renderCounts(counts);
  if (load !== state.load) return;
  if (state.offset && !response.results.length) {
    state.offset = 0;
    return refresh('search');
  }
  $('view-title').textContent = query ? (question ? '科研问题检索' : '检索结果')
    : !$('applied-filters').hidden ? '筛选结果' : recent ? '最近入库' : '全部文献';
  $('result-count').textContent = formatNumber(response.total) + ' 篇';
  $('result-count').title = query ? '按相关性排序' : recent ? '按入库时间排序' : '按文献编号排序';
  $('ascending').hidden = !!(query || recent);
  state.next = response.next_offset;
  $('previous').disabled = state.offset === 0;
  $('next').disabled = state.next === null;
  $('page-label').textContent = '第 ' + (state.offset / pageSize + 1) + ' / ' + Math.max(1, Math.ceil(response.total / pageSize)) + ' 页';
  $('select-total').textContent = '（' + formatNumber(response.total) + ' 篇）';
  $('select-all').disabled = !response.results.length;
  state.terms = termPattern(query ? [...new Set(query.split(/\s+/))] : []);
  state.results = new Map(response.results.map(record => [record.id, record]));
  $('documents').replaceChildren(...response.results.map(catalogRow));
  if ($('documents').rows.length) $('documents').rows[0].tabIndex = 0;
  if (catalogOnly) document.querySelector('.table-container').scrollTop = 0;
  highlight($('documents'), 'catalog');
  const emptyLibrary = !state.counts.active_documents && !query && !recent && $('applied-filters').hidden;
  $('empty').hidden = !!response.results.length;
  $('documents').closest('table').hidden = !response.results.length;
  $('empty').querySelector('h3').textContent = emptyLibrary ? '导入第一篇文献' : '没有匹配的文献';
  $('empty').querySelector('p').textContent = emptyLibrary ? '将 PDF 拖到这里，即可建立可检索的本地文献库。' : '换个关键词，或清除当前筛选条件。';
  $('clear-search').hidden = emptyLibrary;
  $('first-import').hidden = $('first-skill').hidden = $('first-access').hidden = !emptyLibrary;
  syncVisibleSelection();
  state.sequence++;
  const current = state.results.get(state.selected?.id);
  if (mode === 'page' && state.selected) {
    if (current) markSelection(current.id);
  } else if (!state.results.size || compact.matches) {
    closeReader(false);
  } else if (!state.readerClosed) {
    await select((!catalogOnly && current) || response.results[0]);
  }
}

function closeReader(dismiss = true) {
  state.sequence++;
  if (dismiss) state.readerClosed = true;
  state.selected = null;
  $('reader').hidden = true;
  $('document-actions').hidePopover();
  const row = $('documents').querySelector('.selected');
  if (row) {
    row.classList.remove('selected');
    row.setAttribute('aria-selected', 'false');
  }
  if (dismiss) (row || $('documents').rows[0])?.focus({ preventScroll: true });
}

$('documents').addEventListener('change', event => {
  const row = event.target.closest('tr');
  if (!row || !state.batch) return;
  if (event.target.checked) state.checked.add(row.dataset.id);
  else state.checked.delete(row.dataset.id);
  syncVisibleSelection();
});
$('documents').addEventListener('click', event => {
  const row = event.target.closest('tr');
  if (!row || event.target.matches('input')) return;
  if (state.batch) row.querySelector('input').click();
  else run(() => select(state.results.get(row.dataset.id)));
});
$('documents').addEventListener('keydown', event => {
  const row = event.target.closest('tr');
  if (!row || ![' ', 'ArrowDown', 'ArrowUp', 'Enter', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  if (event.key === ' ' || event.key === 'Enter') {
    if (state.batch) row.querySelector('input').click();
    else run(() => select(state.results.get(row.dataset.id)));
    return;
  }
  const next = { ArrowDown: row.nextElementSibling, ArrowUp: row.previousElementSibling,
    Home: $('documents').firstElementChild, End: $('documents').lastElementChild }[event.key];
  if (!next) return;
  row.tabIndex = -1;
  next.tabIndex = 0;
  next.focus();
  if (!state.batch && !$('reader').hidden) run(() => select(state.results.get(next.dataset.id)));
});

function renderBibliographic(record) {
  $('authors').textContent = authorList(record);
  $('publication').replaceChildren();
  if (record.venue) $('publication').append(element('i', record.venue));
  if (record.year) $('publication').append((record.venue ? ' · ' : '') + record.year);
  const source = record.source_abstract;
  const catalog = record.abstract?.trim();
  const abstract = source?.text || catalog;
  const fields = [
    ['数字对象标识符', record.doi],
    ['出版版本', record.version_type !== 'unknown' && versionNames[record.version_type]],
    ['原文页数', record.page_count && record.page_count + ' 页'],
    ['文献编号', record.id],
    ['书目摘要', source && catalog !== abstract && catalog],
  ];
  const list = $('bibliographic');
  list.replaceChildren();
  for (const [label, value] of fields) {
    if (value) list.append(element('dt', label), element('dd', value));
  }
  $('abstract-origin').hidden = !abstract;
  $('abstract-label').textContent = source ? '原文摘要' : '书目摘要';
  $('abstract-page').hidden = !source;
  if (source) {
    $('abstract-page').textContent = `查看原文第 ${source.page} 页`;
    $('abstract-page').title = textSource(source.text_source);
  }
  $('abstract').textContent = abstract || '这篇文献未收录摘要。';
  $('abstract').lang = /[\u3400-\u9fff]/.test(abstract) ? 'zh-CN' : 'en';
  $('read-original').hidden = !!abstract || !record.page_count;
  $('no-abstract').hidden = !!abstract || !record.page_count;
}

function publicationDate(value) {
  if (!value) return '';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString('zh-CN');
}

async function evidence(page) {
  const record = state.selected;
  if (!record?.page_count || page < 1 || page > record.page_count || !Number.isInteger(page)) return;
  record.page = page;
  $('page-prev').disabled = page === 1;
  $('page-next').disabled = page === record.page_count;
  $('page-number').value = page;
  const container = $('evidence-content');
  container.replaceChildren(element('p', '正在读取原文…', 'panel-note'));
  let result;
  try {
    result = await api.database('read', { identifier: record.id, first: page });
  } catch (error) {
    if (state.selected === record && record.page === page) {
      record.page = null;
      container.replaceChildren(element('p', localizeError(error), 'panel-note'));
    }
    return;
  }
  if (state.selected !== record || record.page !== page) return;
  const source = result.pages[0];
  $('page-nav').title = textSource(source.text_source) + ' · ' + source.evidence_id;
  container.replaceChildren();
  if (source.low_text) {
    container.append(element('p', '本页提取的文字较少，请打开 PDF 核对原文。', 'low-text'));
  }
  const text = element('div', undefined, 'page-text prose');
  text.lang = /[\u3400-\u9fff]/.test(source.text) ? 'zh-CN' : 'en';
  for (const paragraph of source.text.split(/\n\s*\n/)) {
    if (paragraph.trim()) text.append(element('p', paragraph));
  }
  container.append(text);
  const first = highlight(text, 'page');
  const panel = $('evidence');
  panel.scrollTop = 0;
  if (first && !panel.hidden) {
    const top = first.getBoundingClientRect().top - panel.getBoundingClientRect().top;
    if (top > panel.clientHeight - 40) panel.scrollTop = top - panel.clientHeight / 2;
  }
}

function tab(name, page) {
  document.querySelectorAll('.tab').forEach(button => {
    const selected = button.dataset.tab === name;
    button.classList.toggle('selected', selected);
    button.setAttribute('aria-selected', String(selected));
    button.tabIndex = selected ? 0 : -1;
  });
  document.querySelectorAll('.tab-panel').forEach(panel => { panel.hidden = panel.id !== name; });
  const record = state.selected;
  if (!record) return;
  if (name === 'evidence' && (page || !record.page)) run(() => evidence(page || 1));
}

function markSelection(identifier, scroll = false) {
  for (const row of $('documents').rows) {
    const active = row.dataset.id === identifier;
    row.tabIndex = active ? 0 : -1;
    row.classList.toggle('selected', active);
    row.setAttribute('aria-selected', String(active));
    if (active && scroll) row.scrollIntoView({ block: 'nearest' });
  }
}

async function select(hit) {
  const sequence = ++state.sequence;
  const record = await api.database('get', {
    identifier: hit.id,
    include_source_abstract: true,
    fields: ['title', 'authors', 'year', 'venue', 'doi', 'version_type', 'page_count', 'file_path', 'abstract'],
  });
  if (sequence !== state.sequence) return;
  state.selected = record;
  state.readerClosed = false;
  $('reader').hidden = false;
  markSelection(hit.id, !compact.matches);
  if (compact.matches) $('back').focus();
  $('detail-title').textContent = $('record-title').textContent = record.title;
  $('detail-title').lang = /[\u3400-\u9fff]/.test(record.title) ? 'zh-CN' : 'en';
  $('record-title').title = record.title;
  $('document-id').textContent = record.id;
  $('open-pdf').disabled = $('reveal').disabled = !record.file_path;
  $('open-pdf').title = record.file_path ? '使用系统默认程序打开 PDF' : '没有可打开的 PDF 文件';
  $('page-nav').hidden = !record.page_count;
  $('page-total').textContent = record.page_count;
  $('page-number').max = record.page_count;
  $('evidence-content').replaceChildren(element('p', '这篇文献没有可阅读的原文页。', 'panel-note'));
  $('details').open = false;
  CSS.highlights.delete('page');
  renderBibliographic(record);
  highlight($('information'), 'info');
  const readPage = record.page_count && (hit.page || (!record.source_abstract && !record.abstract?.trim()));
  tab(readPage ? 'evidence' : 'information', hit.page);
  for (const panel of document.querySelectorAll('.tab-panel')) panel.scrollTop = 0;
}

const splitter = $('reader-resize');
function sizeReader(width = localStorage.getItem('readerWidth')) {
  const minimum = Number(splitter.ariaValueMin);
  const maximum = Math.max(minimum, innerWidth - 552);
  const preferred = width ?? Math.min(530, Math.max(380, innerWidth / 3));
  const pixels = Math.round(Math.min(maximum, Math.max(minimum, preferred)));
  $('reader').style.setProperty('--reader-width', pixels + 'px');
  splitter.ariaValueMax = String(maximum);
  splitter.ariaValueNow = String(pixels);
  splitter.ariaValueText = pixels + ' 像素';
}

let dragOrigin;
splitter.onpointerdown = event => {
  if (!event.isPrimary || event.button !== 0) return;
  dragOrigin = event.clientX + $('reader').offsetWidth;
  splitter.setPointerCapture(event.pointerId);
};
splitter.onpointermove = event => {
  if (splitter.hasPointerCapture(event.pointerId)) sizeReader(dragOrigin - event.clientX);
};
splitter.onpointerup = event => {
  if (splitter.hasPointerCapture(event.pointerId)) localStorage.setItem('readerWidth', splitter.ariaValueNow);
};
splitter.ondblclick = () => {
  localStorage.removeItem('readerWidth');
  sizeReader();
};
splitter.onkeydown = event => {
  const width = $('reader').offsetWidth;
  const next = { ArrowLeft: width + 16, ArrowRight: width - 16, Home: splitter.ariaValueMin, End: splitter.ariaValueMax }[event.key];
  if (next === undefined) return;
  event.preventDefault();
  sizeReader(next);
  localStorage.setItem('readerWidth', splitter.ariaValueNow);
};
window.addEventListener('resize', () => sizeReader());
sizeReader();

$('back').onclick = $('close-reader').onclick = () => closeReader();
$('read-original').onclick = () => { tab('evidence'); $('tab-evidence').focus(); };
$('abstract-page').onclick = () => { tab('evidence', state.selected.source_abstract.page); $('tab-evidence').focus(); };
$('multi').onclick = () => setBatch(!state.batch);
$('share-import').onclick = () => run(openShareDialog);
$('share-selected').onclick = () => run(exportSelection);
$('share-all').onclick = () => run(exportAll);
$('check-update').onclick = () => run(checkUpdateManual);
$('library-info').onclick = () => $('library-dialog').showModal();
$('dismiss').onclick = () => { $('notification').hidden = true; };
document.addEventListener('click', event => {
  event.target.closest('.menu button')?.closest('[popover]').hidePopover();
});
document.addEventListener('keydown', event => {
  if (document.querySelector('dialog[open]') || event.isComposing) return;
  const menu = document.querySelector('.menu:popover-open');
  if (menu && ['ArrowDown', 'ArrowUp'].includes(event.key)) {
    event.preventDefault();
    const buttons = [...menu.querySelectorAll('button:enabled')];
    const index = buttons.indexOf(document.activeElement);
    const step = event.key === 'ArrowDown' ? 1 : -1;
    buttons[(index + step + buttons.length) % buttons.length].focus();
    return;
  }
  if (event.key !== 'Escape' || event.defaultPrevented || document.querySelector(':popover-open')) return;
  if (state.batch) setBatch(false);
  else if (state.selected) closeReader();
});

$('page-prev').addEventListener('click', () => run(() => evidence(Number($('page-number').value) - 1)));
$('page-next').addEventListener('click', () => run(() => evidence(Number($('page-number').value) + 1)));
$('page-nav').addEventListener('submit', event => {
  event.preventDefault();
  run(() => evidence(Number($('page-number').value)));
});
$('copy-bib').addEventListener('click', () => run(async () => {
  if (!state.selected) return;
  await api.copyReference(state.selected.id);
  status('已复制 BibTeX 引用。');
}));
$('export-bib').addEventListener('click', () => run(async () => {
  const identifiers = [...state.checked];
  if (identifiers.length && await api.exportReferences(identifiers)) status(`已导出 ${identifiers.length} 条 BibTeX 引用。`);
}));

function setScope(scope) {
  state.scope = scope;
  state.submittedQuestion = '';
  if (scope === 'question') state.filters = defaultFilters();
  if (scope === 'fulltext') state.filters['search-field'] = '';
  $('query').focus();
  state.offset = 0;
  run(() => refresh('search'));
}

function clearSearch() {
  $('query').value = '';
  state.submittedQuestion = '';
  $('clear-query').hidden = true;
  state.offset = 0;
  run(() => refresh('search'));
  $('query').focus();
}

async function importDocuments(files) {
  const result = await api.importDocuments(files);
  if (!result) return;
  await refresh();
  const parts = ['新增 ' + result.imported + ' 篇'];
  for (const item of result.reused) parts.push((item.status === 'trashed' ? '已在回收站 ' : '已入库 ') + item.id);
  for (const item of result.errors) parts.push(item.name + '：' + localizeError(new Error(item.error)));
  status(parts.join('；'), result.errors.length > 0);
}

for (const id of ['import', 'first-import']) $(id).addEventListener('click', () => run(importDocuments));
document.addEventListener('dragover', event => {
  event.preventDefault();
  if (!document.querySelector('dialog[open]') && event.dataTransfer.types.includes('Files')) {
    document.body.classList.add('dropping');
  }
});
document.addEventListener('dragleave', event => {
  if (!event.relatedTarget) document.body.classList.remove('dropping');
});
document.addEventListener('drop', event => {
  event.preventDefault();
  document.body.classList.remove('dropping');
  if (document.querySelector('dialog[open]')) return;
  const files = [...event.dataTransfer.files];
  if (!files.length || files.some(file => !/\.pdf$/i.test(file.name))) return status('请只拖入 PDF 文件。', true);
  run(() => importDocuments(files));
});
$('ask').addEventListener('click', searchNow);
$('select-all').addEventListener('click', () => run(selectAllResults));
$('refresh').addEventListener('click', () => run(refresh));
$('clear-selection').onclick = () => { state.checked.clear(); syncVisibleSelection(); };
$('select-visible').addEventListener('change', () => {
  const checked = $('select-visible').checked;
  for (const identifier of state.results.keys()) {
    if (checked) state.checked.add(identifier);
    else state.checked.delete(identifier);
  }
  syncVisibleSelection();
});
$('share-cancel').addEventListener('click', () => {
  $('share-dialog').close();
  status('已取消导入共享包。');
});
$('share-confirm').addEventListener('click', () => run(importShared));
$('share-dialog').addEventListener('cancel', event => {
  if (shareBusy) event.preventDefault();
});
$('agent-skill').addEventListener('click', () => run(openSkillDialog));
$('skill-cancel').addEventListener('click', () => $('skill-dialog').close());
$('skill-copy').addEventListener('click', () => run(copySkillInstructions));
$('update-badge').addEventListener('click', () => {
  if (cachedUpdate) showUpdateDialog(cachedUpdate);
  else run(checkUpdateManual);
});
$('update-close').addEventListener('click', () => $('update-dialog').close());
$('update-dialog').addEventListener('cancel', event => {
  if (updateBusy) event.preventDefault();
});
$('update-open').addEventListener('click', () => run(async () => {
  await api.openReleasePage();
  status('已在浏览器中打开发布页。');
}));
$('update-download').addEventListener('click', () => run(downloadUpdatePackage));
$('previous').addEventListener('click', () => {
  if (state.offset === 0) return;
  state.offset = Math.max(0, state.offset - pageSize);
  run(() => refresh('page'));
});
$('next').addEventListener('click', () => {
  if (state.next === null) return;
  state.offset = state.next;
  run(() => refresh('page'));
});
function searchNow() {
  if (state.scope === 'question') {
    state.submittedQuestion = $('query').value.trim();
    status('');
  }
  state.offset = 0;
  run(() => refresh('search'));
}
function scheduleSearch(event) {
  clearTimeout(searchTimer);
  $('clear-query').hidden = !$('query').value;
  $('shortcut').hidden = !!$('query').value || state.scope === 'question';
  if (state.scope === 'question' && $('query').value.trim()) {
    $('select-all').disabled = true;
    return;
  }
  state.load++;
  if (!event.isComposing) searchTimer = setTimeout(searchNow, 160);
}
$('query').addEventListener('input', scheduleSearch);
$('query').addEventListener('compositionend', scheduleSearch);
$('query').addEventListener('keydown', event => {
  if (event.isComposing) return;
  if (event.key === 'Enter') searchNow();
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    if (compact.matches) closeReader(false);
    $('documents').querySelector('tr[tabindex="0"]')?.focus();
  }
  if (event.key !== 'Escape') return;
  event.preventDefault();
  if ($('query').value) clearSearch();
  else $('query').blur();
});
$('filters').addEventListener('beforetoggle', event => {
  if (event.newState === 'open') {
    $('year_to').setCustomValidity('');
    $('term-filters').hidden = !$('query').value.trim();
    for (const [id, value] of Object.entries(state.filters)) $(id).value = value;
  }
});
$('filters').oninput = () => $('year_to').setCustomValidity('');
$('filters').onsubmit = event => {
  event.preventDefault();
  if ($('year_from').valueAsNumber > $('year_to').valueAsNumber) {
    $('year_to').setCustomValidity('结束年份不能早于起始年份。');
    $('year_to').reportValidity();
    return;
  }
  for (const id of Object.keys(state.filters)) state.filters[id] = $(id).value.trim();
  $('filters').hidePopover();
  searchNow();
};
$('reset-filters').onclick = () => {
  state.filters = defaultFilters();
  $('filters').hidePopover();
  searchNow();
};
$('recent-view').onclick = () => {
  state.filters.recent = state.filters.recent === '7' ? '' : '7';
  searchNow();
};
$('clear-query').addEventListener('click', clearSearch);
$('clear-search').onclick = () => {
  state.filters = defaultFilters();
  state.scope = 'all';
  clearSearch();
};
document.querySelectorAll('[data-scope]').forEach(button => {
  button.addEventListener('click', () => setScope(button.dataset.scope));
});
$('open-pdf').addEventListener('click', () => run(async () => {
  if (!state.selected) return;
  await api.openDocument(state.selected.id);
  status('已打开 PDF。');
}));
$('reveal').addEventListener('click', () => run(async () => {
  if (!state.selected) return;
  await api.revealDocument(state.selected.id);
  status('已在文件管理器中显示。');
}));
$('export').addEventListener('click', () => run(async () => {
  if (!state.selected) return;
  if (await api.exportReferences([state.selected.id])) status('引用已导出。');
}));

const tabs = [...document.querySelectorAll('.tab')];
tabs.forEach((button, index) => {
  button.addEventListener('click', () => tab(button.dataset.tab));
  button.addEventListener('keydown', event => {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
    event.preventDefault();
    const next = tabs[(index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length];
    next.focus();
    tab(next.dataset.tab);
  });
});

api.onImportProgress(progress => status(`正在导入 ${progress.current}/${progress.total}：${progress.name}`));
api.onUpdateAvailable(info => {
  cachedUpdate = info;
  showUpdateBadge(info);
});
api.onUpdateDownloadProgress(progress => {
  if (!updateBusy) return;
  if (progress.total > 0) {
    const percent = Math.min(100, Math.round((progress.received / progress.total) * 100));
    $('update-message').textContent = `正在下载安装程序… ${percent}%（${formatBytes(progress.received)} / ${formatBytes(progress.total)}）`;
  } else {
    $('update-message').textContent = `正在下载安装程序… ${formatBytes(progress.received)}`;
  }
});
function applyTheme(themeState) {
  if (!themeState) return;
  const resolved = themeState.resolved === 'dark' ? 'dark' : 'light';
  document.documentElement.dataset.theme = resolved;
  const pref = themeState.preference || 'system';
  document.querySelectorAll('#theme-group [data-theme]').forEach(button => {
    button.setAttribute('aria-pressed', String(button.dataset.theme === pref));
  });
}
document.querySelectorAll('#theme-group [data-theme]').forEach(button => {
  button.addEventListener('click', () => {
    api.setTheme(button.dataset.theme).then(applyTheme).catch(() => {});
  });
});
api.onThemeChanged(applyTheme);
api.getTheme().then(applyTheme).catch(() => {});
api.onShortcut(action => {
  if (action === 'import') run(importDocuments);
  else if (action === 'share') run(openShareDialog);
  else if (action === 'export-share') run(exportSelection);
  else if (action === 'export-all') run(exportAll);
  else if (action === 'agent-skill') run(openSkillDialog);
  else if (action === 'access') run(openAccessDialog);
  else if (action === 'check-update') run(checkUpdateManual);
  else run(refresh);
});
document.addEventListener('keydown', event => {
  if (!event.ctrlKey || !['f', 'k'].includes(event.key.toLowerCase()) || document.querySelector('dialog[open]')) return;
  event.preventDefault();
  document.querySelector(':popover-open')?.hidePopover();
  $('query').focus();
  $('query').select();
});

tab('information');
run(refresh);
