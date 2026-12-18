const api = window.papermaster;
const $ = id => document.getElementById(id);
const state = { offset: 0, next: null, selected: null, load: 0, sequence: 0, scope: 'all', checked: new Set() };
let shareBusy = false;
let updateBusy = false;
let cachedUpdate = null;
const pageSize = 100;
const versionNames = { published: '正式出版版', accepted: '录用稿', preprint: '预印本', unknown: '未确认' };
let searchTimer;

function formatNumber(value) {
  return Number(value || 0).toLocaleString('zh-CN');
}

function localizeError(error) {
  if (error.message.includes('revision_conflict')) return '本地记录已更新，请重新预览共享包。';
  if (error.message.includes('Restore the original PDF')) return '托管文件已变更或丢失，请恢复对应的原始文件。';
  if (error.message.includes('verify-sources')) return '请运行 papermaster verify-sources 核对原文。';
  if (error.message.includes('Cannot read PDF')) return '文件无法读取，请检查文件或更换副本。';
  if (error.message.includes('unlocked PDF')) return '请导入已解除密码保护的文件。';
  if (error.message.includes('Unknown document:')) return '没有找到这篇文献。';
  if (/connection is closed|process exited/.test(error.message)) return '数据库连接已断开，请重新启动应用。';
  return `操作未完成：${error.message}`;
}

function textSource(value) {
  const source = value.split('+')[0];
  const names = { embedded_text: '原文文字提取', optical_character_recognition: '光学字符识别' };
  return (names[source] || source) + (value.includes('verified_correction') ? '，已核对文字修正' : '');
}

function status(message, error = false) {
  $('status').textContent = message;
  $('status').classList.toggle('error', error);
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

function buildMeta(record) {
  return [(record.authors || []).join('、'), record.year || '', record.venue || ''].filter(Boolean).join('，');
}

function sourceLabel(record) {
  if (record.match_source === 'fulltext') return `原文，第 ${record.page} 页`;
  if (record.match_source === 'analysis') return record.analysis_author ? `分析，${record.analysis_author}` : '分析记录';
  return '书目信息';
}

function renderScope() {
  document.querySelectorAll('[data-scope]').forEach(button => {
    const selected = button.dataset.scope === state.scope;
    button.classList.toggle('selected', selected);
    button.setAttribute('aria-pressed', String(selected));
  });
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
  $('selection-bar').hidden = count === 0;
  $('selection-count').textContent = `已选择 ${formatNumber(count)} 篇文献`;
  $('export-selection').disabled = count === 0;
  if (count > 0 && $('status').textContent === '请先在文献列表中勾选要导出的文献。') {
    status('已选择文献，可导出共享包。');
  }
}

function visibleBoxes() {
  return [...document.querySelectorAll('#documents .select-box')];
}

function syncVisibleSelection() {
  const boxes = visibleBoxes();
  const checked = boxes.filter(box => box.checked).length;
  const toggle = $('select-visible');
  toggle.checked = boxes.length > 0 && checked === boxes.length;
  toggle.indeterminate = checked > 0 && checked < boxes.length;
  toggle.disabled = boxes.length === 0;
}

function setChecked(identifier, checked) {
  if (checked) state.checked.add(identifier);
  else state.checked.delete(identifier);
  renderSelection();
  syncVisibleSelection();
}

function clearSelection() {
  state.checked.clear();
  document.querySelectorAll('#documents .select-box').forEach(box => { box.checked = false; });
  renderSelection();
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
    status(`已导出 ${formatNumber(result.documents)} 篇文献、${formatNumber(result.analyses)} 份分析记录的共享包。`);
  } else {
    status('已取消导出。');
  }
}

function catalogOptions() {
  const query = $('query').value.trim();
  const options = {
    recent: Number($('recent').value) || null,
    without_analysis: $('without-analysis').checked,
  };
  if (query) Object.assign(options, {
    query, scope: state.scope, field: $('search-field').value || null,
    literal: $('query-mode').value === 'literal', phrase: $('query-mode').value === 'phrase',
    rank: $('prefer-evidence').checked ? 'evidence' : 'default',
  });
  return options;
}

async function listIdentifiers(options) {
  const identifiers = [];
  let offset = 0;
  const limit = options.query ? 200 : 2000;
  do {
    const response = await api.database(options.query ? 'search' : 'list', { ...options, limit, offset, ids_only: true });
    identifiers.push(...response.results);
    offset = response.next_offset;
  } while (offset !== null);
  return identifiers;
}

async function selectAllResults() {
  const options = catalogOptions();
  $('select-all').disabled = true;
  status('正在读取当前视图的全部文献…');
  let identifiers;
  try {
    identifiers = await listIdentifiers(options);
  } finally {
    $('select-all').disabled = visibleBoxes().length === 0;
  }
  if (JSON.stringify(options) !== JSON.stringify(catalogOptions())) {
    status('检索条件已变化，请重新选择。');
    return;
  }
  if (!identifiers.length) {
    status('当前视图没有可选择的文献。');
    return;
  }
  for (const identifier of identifiers) state.checked.add(identifier);
  document.querySelectorAll('#documents tr').forEach(row => {
    const box = row.querySelector('.select-box');
    if (box) box.checked = state.checked.has(row.dataset.id);
  });
  renderSelection();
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
    status(`已导出全部 ${formatNumber(result.documents)} 篇文献、${formatNumber(result.analyses)} 份分析记录的共享包。`);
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
    ? `新文献，将导入 ${formatNumber(item.analysis_count)} 份分析记录`
    : `${shareStatusLabel(item.status)}${item.existing ? `，本地记录 ${item.existing.id}` : ''}，共享 ${formatNumber(item.analysis_count)} 份分析记录`;
  record.append(element('p', meta, 'share-document-meta'));
  if (item.status === 'error') {
    record.append(element('p', item.error || '无法读取共享包中的这篇文献。', 'share-error'));
    return record;
  }
  if (item.status === 'new') {
    if (item.analysis_additions.length) {
      const detail = element('div', undefined, 'share-detail');
      shareList(detail, '将导入的分析记录', item.analysis_additions.map(analysis => `${analysis.author || '未署名'}：${analysis.summary}`));
      record.append(detail);
    }
    return record;
  }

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
  if (item.analysis_additions.length) {
    const detail = element('div', undefined, 'share-detail');
    shareList(detail, '将新增的分析记录', item.analysis_additions.map(analysis => `${analysis.author || '未署名'}：${analysis.summary}`));
    record.append(detail);
  }
  if (item.analysis_conflicts.length) {
    const detail = element('div', undefined, 'share-detail');
    shareList(detail, '同名作者的分析冲突', item.analysis_conflicts.map(conflict =>
      `${conflict.author || '未署名'}：本地「${conflict.local_summary}」，共享「${conflict.summary}」`));
    record.append(detail);
  }

  const select = document.createElement('select');
  select.className = 'share-resolution';
  select.dataset.key = item.key;
  select.dataset.id = item.existing.id;
  select.dataset.revision = item.existing.revision;
  select.setAttribute('aria-label', `处理《${item.title}》`);
  const options = item.status === 'same_file'
    ? [['', '不导入'], ['keep-local', '合并（冲突保留本地）'], ['keep-shared', '合并（冲突采用共享）'], ['keep-both', '合并（冲突双方保留）']]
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

  const published = analysisDate(info.publishedAt);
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
    $('update-message').textContent = result.verified
      ? `已下载 ${result.fileName}（SHA-256 校验通过），已在文件夹中显示。`
      : `已下载 ${result.fileName}，已在文件夹中显示。`;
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

async function refresh() {
  const load = ++state.load;
  const selectionAtStart = state.sequence;
  const options = catalogOptions();
  const query = options.query;
  if (!query) state.scope = 'all';
  renderScope();
  document.querySelectorAll('[data-scope]').forEach(button => { button.disabled = !query; });
  $('prefer-evidence').disabled = !query || state.scope !== 'all';
  $('query-mode').disabled = !query;
  $('search-field').disabled = !query;
  $('query-mode').querySelector('[value="expanded"]').disabled = Boolean(options.field);
  $('clear-query').hidden = !query;
  const counts = await api.database('stats');
  if (load !== state.load) return;
  $('active-count').textContent = formatNumber(counts.active_documents);
  $('analyzed-count').textContent = formatNumber(counts.analyses ?? counts.analyzed_documents);
  $('page-count').textContent = formatNumber(counts.pages);
  $('library-path').textContent = counts.library;
  $('library-path').title = counts.library;

  const filtered = options.recent || options.without_analysis;
  const fields = ['title', 'authors', 'year', 'venue'];
  if (query) fields.push('match_source', 'page', 'analysis_author');
  const response = await api.database(query ? 'search' : 'list', {
    ...options, limit: pageSize, offset: state.offset, fields,
  });
  if (load !== state.load) return;
  $('view-title').textContent = query ? '检索结果' : filtered ? '筛选结果' : '全部文献';
  $('view-description').textContent = query ? '按相关性排序。'
    : options.recent ? '按入库时间从新到旧排列。' : '按文献编号排列。';

  state.next = response.next_offset;
  $('previous').disabled = state.offset === 0;
  $('next').disabled = state.next === null;
  $('page-label').textContent = `第 ${Math.floor(state.offset / pageSize) + 1} 页`;
  $('result-count').textContent = '共 ' + formatNumber(response.total) + ' 篇';
  $('select-all').textContent = query || filtered ? '全选结果' : '全选全部';
  $('select-all').title = '选择当前视图中所有页的文献';
  $('select-all').disabled = response.results.length === 0;
  $('search-note').textContent = response.expanded_terms?.length ? '已扩展检索术语' : '';
  $('search-note').title = (response.expanded_terms || []).join('、');

  $('documents').replaceChildren();
  for (const record of response.results) {
    const row = element('tr');
    row.dataset.id = record.id;
    row.tabIndex = 0;
    row.setAttribute('aria-selected', 'false');

    const selectCell = element('td', undefined, 'select-cell');
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.className = 'select-box';
    checkbox.checked = state.checked.has(record.id);
    checkbox.setAttribute('aria-label', `选择《${record.title}》`);
    checkbox.addEventListener('click', event => event.stopPropagation());
    checkbox.addEventListener('change', () => setChecked(record.id, checkbox.checked));
    selectCell.append(checkbox);

    const identifier = element('td', record.id);
    const work = element('td');
    const title = element('span', record.title, 'document-title');
    title.title = record.title;
    work.append(title);
    const meta = element('span', buildMeta(record), 'document-meta');
    if (meta.textContent) work.append(meta);
    if (record.match_source) work.append(element('span', sourceLabel(record), 'source-marker'));
    const year = element('td', record.year || '', 'document-year');

    row.append(selectCell, identifier, work, year);
    row.addEventListener('click', () => run(() => select(record)));
    row.addEventListener('keydown', event => {
      if (event.key === 'Enter') {
        event.preventDefault();
        run(() => select(record));
      } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        const sibling = event.key === 'ArrowDown' ? row.nextElementSibling : row.previousElementSibling;
        if (sibling) sibling.focus();
      }
    });
    $('documents').append(row);
  }

  $('empty').hidden = response.results.length > 0;
  $('empty').querySelector('p').textContent = query || filtered
    ? '调整检索词或筛选条件后重试。'
    : '文献库当前没有可显示的记录。';
  $('clear-search').hidden = !query && !filtered;
  renderSelection();
  syncVisibleSelection();

  const previous = state.selected?.id;
  const selected = response.results.find(record => record.id === previous) || response.results[0];
  if (selected) {
    if (state.sequence === selectionAtStart || !state.selected) {
      await select(selected);
    } else {
      document.querySelectorAll('#documents tr').forEach(row => {
        const isSelected = row.dataset.id === state.selected.id;
        row.classList.toggle('selected', isSelected);
        row.setAttribute('aria-selected', String(isSelected));
      });
    }
  } else {
    state.selected = null;
    state.sequence++;
    $('selected-record').hidden = true;
    $('no-selection').hidden = false;
  }
  status(`${formatNumber(counts.active_documents)} 篇文献，${formatNumber(counts.analyses ?? counts.analyzed_documents)} 份分析记录`);
}

function renderBibliographic(record) {
  const fields = [
    ['题名', record.title],
    ['作者', (record.authors || []).length ? record.authors.join('、') : '未记录'],
    ['年份', record.year ? String(record.year) : '未记录'],
    ['出版载体', record.venue || '未记录'],
    ['数字对象标识符', record.doi || '未记录'],
    ['版本', versionNames[record.version_type] || record.version_type || '未确认'],
  ];
  const list = $('bibliographic');
  list.replaceChildren();
  for (const [label, value] of fields) {
    const group = element('div');
    group.append(element('dt', label), element('dd', value));
    list.append(group);
  }
  $('abstract').textContent = record.abstract || '未记录摘要。';
  $('abstract').classList.toggle('is-empty', !record.abstract);
  $('metadata').textContent = JSON.stringify(record.metadata, null, 2);
}

function analysisDate(value) {
  if (!value) return '';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString('zh-CN');
}

function renderKnowledge(analyses) {
  const container = $('knowledge-content');
  container.replaceChildren();
  if (!Array.isArray(analyses) || !analyses.length) {
    container.append(element('p', '尚未保存分析记录。', 'panel-note'));
    return;
  }

  for (const analysis of analyses) {
    const content = analysis.content && typeof analysis.content === 'object' ? analysis.content : {};
    const record = element('article', undefined, 'analysis-record');
    const byline = element('div', undefined, 'analysis-byline');
    byline.append(element('span', analysis.author || content.author || '未署名', 'analysis-author'));
    const date = analysisDate(analysis.created_at || content.generated_at_utc);
    if (date) byline.append(element('span', date, 'analysis-date'));
    if (analysis.origin === 'shared') byline.append(element('span', '共享', 'analysis-badge'));
    else if (analysis.origin === 'legacy') byline.append(element('span', '历史', 'analysis-badge'));
    record.append(byline);

    const summary = content.summary || content.content;
    if (summary) {
      const text = typeof summary === 'string' ? summary : JSON.stringify(summary, null, 2);
      record.append(element('p', text, 'analysis-lead'));
    }

    const items = [
      ...(Array.isArray(content.sections) ? content.sections : []),
      ...(Array.isArray(content.details) ? content.details : []),
      ...(Array.isArray(content.details?.key_results) ? content.details.key_results : []),
    ];
    for (const item of items) {
      if (!item || typeof item !== 'object') continue;
      const section = element('article', undefined, 'analysis-item');
      section.append(element('h3', item.heading || item.title || item.finding || '分析条目'));
      const body = item.text || item.claim || (item.finding && item.value);
      if (body) section.append(element('p', body));
      const noteFields = [
        ['条件', item.conditions || item.setting],
        ['比较', item.comparison],
        ['样本量', item.sample_size],
        ['术语', Array.isArray(item.terms) ? item.terms.join('、') : item.terms],
        ['迁移', item.transfer],
      ];
      for (const [label, value] of noteFields) {
        if (value) section.append(element('p', `${label}：${value}`, 'analysis-note'));
      }
      const references = Array.isArray(item.evidence) ? item.evidence : [];
      const numbers = references.flatMap(source => source?.pages ?? [source?.page]);
      if (Array.isArray(item.pages)) numbers.push(...item.pages);
      const pages = [...new Set(numbers.filter(number => Number.isInteger(number) && number > 0))];
      if (pages.length) {
        const links = element('div', undefined, 'evidence-links');
        for (const page of pages) {
          const button = element('button', `原文，第 ${page} 页`, 'evidence-link');
          button.type = 'button';
          button.addEventListener('click', () => run(async () => {
            if (await evidence(page)) tab('evidence');
          }));
          links.append(button);
        }
        section.append(links);
      }
      record.append(section);
    }
    container.append(record);
  }
}

async function evidence(page) {
  const selected = state.selected;
  const sequence = state.sequence;
  if (!selected) return false;
  const result = await api.database('read', { identifier: selected.id, first: page });
  if (selected !== state.selected || sequence !== state.sequence) return false;
  const source = result.pages[0];
  const container = $('evidence-content');
  container.replaceChildren(
    element('div', source.evidence_id, 'evidence-label'),
    element('div', `物理页 ${source.number}，${textSource(source.text_source)}`, 'evidence-source'),
  );
  if (source.low_text) {
    container.append(element('p', '本页可提取文字较少。使用关键结论前，请打开 PDF 核对原始页面。', 'low-text'));
  }
  container.append(element('pre', source.text, 'page-text'));
  return true;
}

function tab(name) {
  document.querySelectorAll('.tab').forEach(button => {
    const selected = button.dataset.tab === name;
    button.classList.toggle('selected', selected);
    button.setAttribute('aria-selected', String(selected));
    button.tabIndex = selected ? 0 : -1;
  });
  document.querySelectorAll('.tab-panel').forEach(panel => { panel.hidden = panel.id !== name; });
}

async function select(hit) {
  const sequence = ++state.sequence;
  const record = await api.database('get', { identifier: hit.id });
  if (sequence !== state.sequence) return;
  state.selected = record;

  $('selected-record').hidden = false;
  $('no-selection').hidden = true;
  $('detail-title').textContent = record.title;
  $('detail-title').title = record.title;
  $('document-id').textContent = record.id;
  $('record-meta').textContent = buildMeta(record);
  const analysisCount = record.analysis_count ?? (record.analyses || []).length;
  $('coverage').textContent = `${record.page_count} 页原文，记录版本 ${record.revision}，${analysisCount ? `${analysisCount} 份分析记录` : '暂无分析记录'}`;
  $('open-pdf').disabled = !record.file_path;
  $('open-pdf').title = record.file_path ? '使用系统默认程序打开 PDF' : '没有可打开的 PDF 文件';
  $('reveal').disabled = !record.file_path;
  $('reveal').title = record.file_path ? '在文件管理器中显示 PDF' : '没有可显示的 PDF 文件';

  renderBibliographic(record);
  renderKnowledge(record.analyses || []);
  document.querySelectorAll('#documents tr').forEach(row => {
    const selected = row.dataset.id === record.id;
    row.classList.toggle('selected', selected);
    row.setAttribute('aria-selected', String(selected));
  });
  const selectedRow = [...document.querySelectorAll('#documents tr')].find(row => row.dataset.id === record.id);
  selectedRow?.scrollIntoView({ block: 'nearest' });

  const recordView = $('selected-record');
  recordView.classList.remove('is-changing');
  void recordView.offsetWidth;
  recordView.classList.add('is-changing');

  $('evidence-content').replaceChildren(element('p', '选择分析记录中的原文出处，或在检索结果中查看命中的原文页。', 'panel-note'));
  if (hit.page) {
    await evidence(hit.page);
    if (sequence === state.sequence) tab('evidence');
  } else {
    tab('information');
  }
}

function setScope(scope) {
  state.scope = scope;
  renderScope();
  state.offset = 0;
  run(refresh);
}

function clearSearch() {
  $('query').value = '';
  $('clear-query').hidden = true;
  state.offset = 0;
  run(refresh);
  $('query').focus();
}

async function importDocuments() {
  const result = await api.importDocuments();
  if (!result) return;
  await refresh();
  const parts = ['新增 ' + result.imported + ' 篇'];
  for (const item of result.reused) parts.push((item.status === 'trashed' ? '已在回收站 ' : '已入库 ') + item.id);
  for (const item of result.versions) parts.push('同一来源的文件已更改，新编号 ' + item.id + '，原编号 ' + item.previous);
  for (const item of result.errors) parts.push(item.name + '：' + localizeError(new Error(item.error)));
  status(parts.join('；'), result.errors.length > 0);
}

$('import').addEventListener('click', () => run(importDocuments));
$('share').addEventListener('click', () => run(openShareDialog));
$('export-all').addEventListener('click', () => run(exportAll));
$('select-all').addEventListener('click', () => run(selectAllResults));
$('refresh').addEventListener('click', () => run(refresh));
$('clear-selection').addEventListener('click', clearSelection);
$('export-selection').addEventListener('click', () => run(exportSelection));
$('select-visible').addEventListener('change', () => {
  const checked = $('select-visible').checked;
  document.querySelectorAll('#documents tr').forEach(row => {
    const box = row.querySelector('.select-box');
    if (!box) return;
    box.checked = checked;
    if (checked) state.checked.add(row.dataset.id);
    else state.checked.delete(row.dataset.id);
  });
  renderSelection();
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
  run(refresh);
});
$('next').addEventListener('click', () => {
  if (state.next === null) return;
  state.offset = state.next;
  run(refresh);
});
$('query').addEventListener('input', () => {
  clearTimeout(searchTimer);
  $('clear-query').hidden = !$('query').value.trim();
  searchTimer = setTimeout(() => {
    state.offset = 0;
    run(refresh);
  }, 250);
});
$('query').addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  if ($('query').value) clearSearch();
  else $('query').blur();
});
$('clear-query').addEventListener('click', clearSearch);
$('clear-search').addEventListener('click', () => {
  $('recent').value = '';
  $('without-analysis').checked = false;
  $('search-field').value = '';
  $('query-mode').value = 'expanded';
  $('prefer-evidence').checked = false;
  clearSearch();
});
for (const id of ['query-mode', 'search-field', 'prefer-evidence', 'recent', 'without-analysis']) {
  $(id).addEventListener('change', () => {
    if ($('search-field').value && $('query-mode').value === 'expanded') $('query-mode').value = 'literal';
    state.offset = 0;
    run(refresh);
  });
}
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
  else if (action === 'check-update') run(checkUpdateManual);
  else run(refresh);
});
document.addEventListener('keydown', event => {
  if (!event.ctrlKey || event.key.toLowerCase() !== 'f') return;
  event.preventDefault();
  $('query').focus();
  $('query').select();
});

tab('information');
run(refresh);
