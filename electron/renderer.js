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
  if (record.match_source === 'analysis') return record.analysis_author ? `分析 · ${record.analysis_author}` : '分析记录';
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
    rank: state.scope === 'all' && $('prefer-evidence').checked ? 'evidence' : 'default',
  });
  return options;
}

async function listIdentifiers(options) {
  const identifiers = [];
  let offset = 0;
  const limit = 2000;
  do {
    const response = await api.database(options.query ? 'search' : 'list', { ...options, limit, offset, ids_only: true });
    identifiers.push(...response.results);
    offset = response.next_offset;
  } while (offset !== null);
  return identifiers;
}

async function selectAllResults() {
  const options = catalogOptions();
  const mode = state.explore;
  $('select-all').disabled = true;
  status('正在读取当前视图的全部文献…');
  let identifiers;
  try {
    identifiers = mode ? [...state.results.keys()] : await listIdentifiers(options);
  } finally {
    $('select-all').disabled = visibleBoxes().length === 0;
  }
  if (mode !== state.explore || JSON.stringify(options) !== JSON.stringify(catalogOptions())) {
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
  $('pending-count').textContent = formatNumber(counts.active_documents - counts.analyzed_documents);
  $('analyzed-count').textContent = formatNumber(counts.analyses);
  $('page-count').textContent = formatNumber(counts.pages);
  $('library-path').textContent = counts.library.split(/[\\/]/).pop() || counts.library;
  $('library-path').title = counts.library;
}

function termPattern(words) {
  return words.length ? new RegExp(words.slice(0, 32).sort((a, b) => b.length - a.length).map(RegExp.escape).join('|'), 'giu') : null;
}

function highlight(container, key) {
  CSS.highlights.delete(key);
  const perPaper = key === 'catalog' && state.explore;
  if (!perPaper && !state.terms) return;
  const matches = new Highlight();
  let row, pattern = state.terms;
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
  for (let node; (node = walker.nextNode());) {
    if (perPaper) {
      if (!node.parentElement.matches('.lead-text, .document-title')) continue;
      const current = node.parentElement.closest('tr');
      if (current !== row) {
        row = current;
        pattern = termPattern(state.results.get(row.dataset.id).terms);
      }
    }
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

function explore(seed = null) {
  const query = seed ? '' : $('query').value.trim();
  if (!query && !seed) {
    $('query').focus();
    status('输入研究问题，例如“通信延迟下如何保持稳定”，或从右侧的论文出发。');
    return;
  }
  if (query.length > 500) return status('请将问题缩短到 500 字以内。', true);
  if (!state.explore) state.before = { offset: state.offset, selected: state.selected?.id };
  state.explore = { query, seed: seed?.id, title: seed?.title };
  state.offset = 0;
  run(() => refresh(true));
}

function leaveExplore() {
  state.explore = null;
  $('explore-context').hidden = true;
  $('text-options').hidden = false;
  $('discover').hidden = false;
}

$('discover').addEventListener('click', () => explore());
$('related').addEventListener('click', () => { if (state.selected) explore(state.selected); });
$('return-search').addEventListener('click', () => {
  leaveExplore();
  state.offset = state.before.offset;
  run(() => refresh(false, state.before.selected));
});

for (const id of ['all-leads', 'indirect']) {
  $(id).addEventListener('click', () => {
    if (!state.explore) return;
    state.explore.indirect = id === 'indirect';
    run(() => refresh(true));
  });
}

function reason(record) {
  const concept = record.concepts[0];
  const link = record.via;
  const path = link ? '经 ' + link.id + ' · ' + link.from + ' → ' + link.to : concept || '共同用词';
  return path + ' · ' + record.terms.slice(0, 3).join(' / ');
}

async function leads(options) {
  const {query, seed, title} = state.explore;
  $('explore-context').hidden = false;
  $('text-options').hidden = true;
  $('filters').hidden = true;
  $('filter').setAttribute('aria-expanded', 'false');
  $('discover').hidden = true;
  $('explore-topic').textContent = seed ? '从 ' + seed + ' 出发 · ' + title : query;
  $('explore-topic').title = $('explore-topic').textContent;
  $('select-all').disabled = true;
  $('next').disabled = $('previous').disabled = true;
  $('lead-filter').hidden = true;
  $('explore-note').textContent = '正在比较题名、摘要、前两页和分析记录…';
  try {
    return await api.database('discover', { query, seed, limit: 60,
      recent: options.recent, without_analysis: options.without_analysis });
  } catch (error) {
    $('explore-note').textContent = '无法查找关联，请返回目录重试。';
    throw error;
  }
}

function catalogRow(record) {
  const row = element('tr');
  row.dataset.id = record.id;
  row.tabIndex = -1;
  row.setAttribute('aria-selected', 'false');
  const selectCell = element('td', undefined, 'select-cell');
  const checkbox = element('input', undefined, 'select-box');
  checkbox.type = 'checkbox';
  checkbox.tabIndex = -1;
  checkbox.checked = state.checked.has(record.id);
  checkbox.setAttribute('aria-label', `选择《${record.title}》`);
  selectCell.append(checkbox);
  const work = element('td');
  const title = element('span', record.title, 'document-title');
  title.title = record.title;
  work.append(title);
  const meta = [(record.authors || []).join('、'), record.venue].filter(Boolean).join(' · ');
  if (meta) work.append(element('span', meta, 'document-meta'));
  if (record.terms) {
    const label = element('span', reason(record), 'lead-reason');
    label.title = record.via ? '中间文献：' + record.via.title + '\n' + label.textContent : label.textContent;
    work.append(label);
    const snippet = element('span', record.snippet.replace(/\s+/g, ' '), 'lead-text');
    snippet.title = record.snippet;
    work.append(snippet);
  }
  if (record.match_source) work.append(element('span', sourceLabel(record), 'source-marker'));
  row.append(selectCell, element('td', record.id), work, element('td', record.year || '', 'document-year'));
  return row;
}

async function refresh(catalogOnly = false, restoreId) {
  clearTimeout(searchTimer);
  const load = ++state.load;
  const options = catalogOptions();
  const { query, recent, without_analysis: pending, field } = options;
  renderScope();
  $('prefer-evidence').disabled = state.scope !== 'all';
  $('query-mode').querySelector('[value="expanded"]').disabled = Boolean($('search-field').value);
  $('clear-query').hidden = !query;
  const filters = [recent, pending, field].filter(Boolean).length;
  $('filter').querySelector('span').textContent = filters || '';
  const view = query || (recent && pending) ? '' : pending ? 'pending' : recent === 7 ? 'recent' : recent ? '' : 'all';
  document.querySelectorAll('[data-view]').forEach(button => {
    button.setAttribute('aria-pressed', String(button.dataset.view === view));
  });
  const fields = ['title', 'authors', 'year', 'venue'];
  if (query) fields.push('match_source', 'page', 'analysis_author', 'analysis_id');
  const [counts, response] = await Promise.all([
    catalogOnly && state.counts ? null : api.database('stats'),
    state.explore ? leads(options) : api.database(query ? 'search' : 'list', { ...options, limit: pageSize, offset: state.offset, fields }),
  ]);
  if (counts) renderCounts(counts);
  if (load !== state.load) return;
  if (state.offset && !response.results.length) {
    state.offset = 0;
    return refresh(true);
  }
  $('view-title').textContent = query ? '检索结果' : pending ? '待分析' : recent ? '最近入库' : '全部文献';
  const details = [query ? '按相关性排序' : recent ? '按入库时间排序' : '按文献编号排序'];
  if (recent) details.push(recent === 1 ? '近 24 小时' : `近 ${recent} 天`);
  if (pending && query) details.push('仅待分析');
  if (field) details.push(fieldNames[field]);
  $('view-description').textContent = details.join(' · ');

  if (state.explore) {
    $('view-title').textContent = '相关线索';
    $('view-description').textContent = ['按关联和多样性选取，最多 60 篇', ...details.slice(1, field ? -1 : undefined)].join(' · ');
    const indirect = response.results.filter(r => r.via);
    const only = !!indirect.length && !!state.explore.indirect;
    $('lead-filter').hidden = !indirect.length;
    $('indirect').textContent = '间接关联 ' + indirect.length;
    $('all-leads').textContent = '全部线索 ' + response.total;
    for (const id of ['all-leads', 'indirect']) {
      const pressed = (id === 'indirect') === only;
      $(id).classList.toggle('selected', pressed);
      $(id).setAttribute('aria-pressed', String(pressed));
    }
    if (only) {
      response.results = indirect;
      response.total = indirect.length;
    }
    $('explore-note').textContent = indirect.length ? '选择间接关联，在右侧打开中间文献核对。' : '依据题名、摘要、前两页和分析记录推荐，请核对原文。';
  }
  state.next = response.next_offset;
  $('previous').disabled = state.offset === 0;
  $('next').disabled = state.next === null;
  $('page-label').textContent = `第 ${state.offset / pageSize + 1} / ${Math.max(1, Math.ceil(response.total / pageSize))} 页`;
  $('result-count').textContent = `共 ${formatNumber(response.total)} 篇`;
  $('select-all').textContent = query || filters ? '全选结果' : '全部选择';
  $('select-all').disabled = !response.results.length;
  const expanded = response.expanded_terms || [];
  $('search-note').textContent = expanded.length ? '已扩展术语' : '';
  $('search-note').title = expanded.join('、');
  const words = query ? [...new Set([...query.split(/\s+/), ...expanded])].filter(Boolean) : [];
  state.terms = termPattern(words);

  state.results = new Map(response.results.map(record => [record.id, record]));
  $('documents').replaceChildren(...response.results.map(catalogRow));
  highlight($('documents'), 'catalog');
  const emptyLibrary = !state.explore && !query && !filters;
  $('empty').hidden = !!response.results.length;
  $('empty').querySelector('h3').textContent = emptyLibrary ? '导入第一篇文献' : '没有匹配的文献';
  $('empty').querySelector('p').textContent = emptyLibrary ? '将 PDF 拖到这里，即可建立可检索的本地文献库。' : '换个关键词或调整筛选条件后再试。';
  $('clear-search').hidden = emptyLibrary;
  $('first-import').hidden = !emptyLibrary;
  renderSelection();
  syncVisibleSelection();

  const selected = (!catalogOnly && state.results.get(restoreId ?? state.selected?.id)) || response.results[0];
  if (selected) {
    await select(selected);
  } else {
    state.selected = null;
    state.sequence++;
    $('selected-record').hidden = true;
    $('no-selection').hidden = false;
  }
  if (load === state.load) status(`本地文献库　${formatNumber(state.counts.active_documents)} 篇文献 · ${formatNumber(state.counts.pages)} 页原文`);
}

$('documents').addEventListener('change', event => {
  const row = event.target.closest('tr');
  if (row) setChecked(row.dataset.id, event.target.checked);
});
$('documents').addEventListener('click', event => {
  const row = event.target.closest('tr');
  if (!row || event.target.matches('input')) return;
  if (event.target.closest('.select-cell')) row.querySelector('input').click();
  else run(() => select(state.results.get(row.dataset.id)));
});
$('documents').addEventListener('keydown', event => {
  const row = event.target.closest('tr');
  if (!row || ![' ', 'ArrowDown', 'ArrowUp', 'Enter'].includes(event.key)) return;
  event.preventDefault();
  if (event.key === ' ') return row.querySelector('input').click();
  const next = event.key === 'Enter' ? row : event.key === 'ArrowDown' ? row.nextElementSibling : row.previousElementSibling;
  if (next) {
    next.focus();
    run(() => select(state.results.get(next.dataset.id)));
  }
});

function renderBibliographic(record) {
  const fields = [
    ['作者', (record.authors || []).length ? record.authors.join('、') : '未记录'],
    ['年份', record.year ? String(record.year) : '未记录'],
    ['来源', record.venue || '未记录'],
    ['DOI', record.doi || '未记录'],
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
    if (analysis.id === state.selected.analysisId) record.classList.add('matched');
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
          button.addEventListener('click', () => tab('evidence', page));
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
  container.replaceChildren(
    element('div', source.evidence_id, 'evidence-label'),
    element('div', textSource(source.text_source), 'evidence-source'),
  );
  if (source.low_text) {
    container.append(element('p', '本页提取的文字较少，请打开 PDF 核对原文。', 'low-text'));
  }
  const text = element('pre', source.text, 'page-text');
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
  if (name === 'knowledge' && !record.analyses) run(async () => {
    const result = await api.database('get', { identifier: record.id, fields: ['id'] });
    if (state.selected !== record) return;
    record.analyses = result.analyses;
    renderKnowledge(record.analyses);
    highlight($('knowledge-content'), 'analysis');
    $('knowledge').querySelector('.matched')?.scrollIntoView({ block: 'start' });
  });
}

document.querySelector('.metadata-disclosure').addEventListener('toggle', event => {
  const record = state.selected;
  if (!record || !event.target.open || record.metadata) return;
  run(async () => {
    const result = await api.database('get', { identifier: record.id, fields: ['metadata'], include_analysis: false });
    if (record !== state.selected) return;
    record.metadata = result.metadata;
    $('metadata').textContent = JSON.stringify(record.metadata, null, 2);
  });
});

async function select(hit, returnTo = null) {
  const sequence = ++state.sequence;
  for (const row of $('documents').rows) {
    const active = row.dataset.id === (returnTo || hit).id;
    row.tabIndex = active ? 0 : -1;
    row.classList.toggle('selected', active);
    row.setAttribute('aria-selected', String(active));
    if (active) row.scrollIntoView({ block: 'nearest' });
  }
  const record = await api.database('get', {
    identifier: hit.id, include_analysis: false,
    fields: ['title', 'authors', 'year', 'venue', 'doi', 'version_type', 'page_count', 'analysis_count', 'revision', 'file_path', 'abstract'],
  });
  if (sequence !== state.sequence) return;
  state.selected = record;
  record.analysisId = hit.analysis_id;
  if (hit.terms) state.terms = termPattern(hit.terms);
  const bridge = $('bridge-paper');
  bridge.hidden = !(returnTo || hit.via);
  if (!bridge.hidden) {
    bridge.textContent = bridge.title = returnTo ? '← 返回线索 · ' + returnTo.title : '查看中间文献 · ' + hit.via.title;
    bridge.onclick = () => run(() => returnTo ? select(returnTo) :
      select({ id: hit.via.id, terms: [hit.via.from, hit.via.to] }, hit));
  }
  $('selected-record').hidden = false;
  $('no-selection').hidden = true;
  $('detail-title').textContent = record.title;
  $('detail-title').title = record.title;
  $('document-id').textContent = record.id;
  $('record-meta').textContent = buildMeta(record);
  $('record-meta').title = $('record-meta').textContent;
  $('coverage').textContent = `${record.page_count} 页原文 · ${record.analysis_count ? `${record.analysis_count} 份分析` : '待分析'} · 修订 ${record.revision}`;
  $('open-pdf').disabled = !record.file_path;
  $('open-pdf').title = record.file_path ? '使用系统默认程序打开 PDF' : '没有可打开的 PDF 文件';
  $('reveal').disabled = !record.file_path;
  $('reveal').title = record.file_path ? '在文件管理器中显示 PDF' : '没有可显示的 PDF 文件';
  $('page-nav').hidden = !record.page_count;
  $('page-total').textContent = record.page_count;
  $('page-number').max = record.page_count;
  $('evidence-content').replaceChildren(element('p', '这篇文献没有可阅读的原文页。', 'panel-note'));
  $('knowledge-content').replaceChildren(element('p', '正在读取分析…', 'panel-note'));
  document.querySelector('.metadata-disclosure').open = false;
  $('metadata').textContent = '';
  for (const panel of document.querySelectorAll('.tab-panel')) panel.scrollTop = 0;
  CSS.highlights.delete('analysis');
  CSS.highlights.delete('page');
  renderBibliographic(record);
  highlight($('information'), 'info');
  tab(hit.page ? 'evidence' : hit.match_source === 'analysis' ? 'knowledge' : 'information', hit.page);
}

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
  if (!$('query').value.trim()) {
    renderScope();
    $('prefer-evidence').disabled = scope !== 'all';
    $('query').focus();
    return;
  }
  state.offset = 0;
  run(() => refresh(true));
}

function clearSearch() {
  leaveExplore();
  $('query').value = '';
  $('clear-query').hidden = true;
  state.offset = 0;
  run(() => refresh(true));
  $('query').focus();
}

async function importDocuments(files) {
  const result = await api.importDocuments(files);
  if (!result) return;
  await refresh();
  const parts = ['新增 ' + result.imported + ' 篇'];
  for (const item of result.reused) parts.push((item.status === 'trashed' ? '已在回收站 ' : '已入库 ') + item.id);
  for (const item of result.versions) parts.push('同一来源的文件已更改，新编号 ' + item.id + '，原编号 ' + item.previous);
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
  run(() => refresh(true));
});
$('next').addEventListener('click', () => {
  if (state.next === null) return;
  state.offset = state.next;
  run(() => refresh(true));
});
function searchNow() {
  leaveExplore();
  state.offset = 0;
  run(() => refresh(true));
}
function scheduleSearch(event) {
  leaveExplore();
  clearTimeout(searchTimer);
  state.load++;
  $('clear-query').hidden = !$('query').value.trim();
  if (!event.isComposing) searchTimer = setTimeout(searchNow, 160);
}
$('query').addEventListener('input', scheduleSearch);
$('query').addEventListener('compositionend', scheduleSearch);
$('query').addEventListener('keydown', event => {
  if (event.isComposing) return;
  if (event.key === 'Enter') searchNow();
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    $('documents').querySelector('.selected')?.focus();
  }
  if (event.key !== 'Escape') return;
  event.preventDefault();
  if ($('query').value) clearSearch();
  else $('query').blur();
});
$('filter').addEventListener('click', () => {
  $('filters').hidden = !$('filters').hidden;
  $('filter').setAttribute('aria-expanded', String(!$('filters').hidden));
});
$('clear-query').addEventListener('click', clearSearch);
function switchView(view) {
  state.scope = 'all';
  $('recent').value = view === 'recent' ? '7' : '';
  $('without-analysis').checked = view === 'pending';
  $('search-field').value = '';
  $('query-mode').value = 'expanded';
  $('prefer-evidence').checked = false;
  clearSearch();
}
$('clear-search').addEventListener('click', () => switchView('all'));
document.querySelectorAll('[data-view]').forEach(button => {
  button.addEventListener('click', () => switchView(button.dataset.view));
});
for (const id of ['query-mode', 'search-field', 'prefer-evidence', 'recent', 'without-analysis']) {
  $(id).addEventListener('change', () => {
    if ($('search-field').value && $('query-mode').value === 'expanded') $('query-mode').value = 'literal';
    searchNow();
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
  if (!event.ctrlKey || !['f', 'k'].includes(event.key.toLowerCase()) || document.querySelector('dialog[open]')) return;
  event.preventDefault();
  $('query').focus();
  $('query').select();
});

tab('information');
run(refresh);
