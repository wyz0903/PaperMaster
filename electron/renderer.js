const api = window.papermaster;
const $ = id => document.getElementById(id);
const state = { view: 'active', offset: 0, next: null, selected: null, rows: [], load: 0, selection: 0 };
const pageSize = 100;
let searchTimer;

function localizeError(error) {
  if (error.message.includes('revision_conflict')) return '记录已被其他操作修改，请刷新后重新编辑。';
  if (error.message.includes('Unknown document:')) return '没有找到这篇文献，请刷新列表。';
  if (error.message.includes('A document title is required.')) return '请填写文献题名。';
  if (error.message.includes('Metadata must be an object')) return '扩展元数据必须为 JSON 对象，且不能包含分类、标签或项目集合字段。';
  if (error.message.includes('Document identity and file paths')) return '文献编号和文件路径由程序维护，请保持这些字段不变。';
  if (error.message.includes('Both versions must be active')) return '请确认旧版和新版的编号均存在，且都在全部文献中。';
  if (error.message.includes('Choose a different replacement')) return '新版与旧版不能是同一条记录，请选择其他版本。';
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

async function refresh() {
  const load = ++state.load;
  const query = $('query').value.trim();
  const counts = await api.database('stats');
  if (load !== state.load) return;
  $('active-count').textContent = counts.active_documents.toLocaleString();
  $('trash-count').textContent = counts.trashed_documents;
  $('empty-trash').hidden = state.view !== 'trashed';
  $('empty-trash').disabled = counts.trashed_documents === 0;
  $('library-path').textContent = counts.library;
  $('query').disabled = state.view !== 'active';
  $('scope').disabled = state.view !== 'active';
  $('literal').disabled = state.view !== 'active';
  let response;
  if (state.view === 'duplicates') {
    const groups = await api.database('duplicates');
    const records = [...new Map(groups.flatMap(group => group.documents).map(record => [record.id, record])).values()];
    response = { results: records.slice(state.offset, state.offset + pageSize), total: records.length,
      next_offset: state.offset + pageSize < records.length ? state.offset + pageSize : null };
    $('view-title').textContent = '重复候选';
    $('view-description').textContent = '清理前请核对原文来源与版本信息。';
  } else if (query && state.view === 'active') {
    response = await api.database('search', { query, scope: $('scope').value, limit: pageSize,
      offset: state.offset, literal: $('literal').checked });
    $('view-title').textContent = '检索结果';
    $('view-description').textContent = '汇总书目信息、原文全文与智能体知识记录的匹配结果。';
  } else {
    response = await api.database('list', { status: state.view, limit: pageSize, offset: state.offset });
    $('view-title').textContent = state.view === 'trashed' ? '回收站' : '全部文献';
    $('view-description').textContent = state.view === 'trashed' ? '可恢复记录，或永久删除记录及其文件、证据和分析。' : '按当前研究问题检索文献与证据。';
  }
  if (load !== state.load) return;
  state.rows = response.results;
  state.next = response.next_offset;
  $('previous').disabled = state.offset === 0;
  $('next').disabled = state.next === null;
  $('page-label').textContent = `第 ${Math.floor(state.offset / pageSize) + 1} 页`;
  $('result-count').textContent = response.total === undefined ? `本页 ${response.results.length} 条结果` : `共 ${response.total.toLocaleString()} 篇文献`;
  $('search-note').textContent = response.expanded_terms?.length ? '已扩展检索术语' : '';
  $('search-note').title = (response.expanded_terms || []).join(' · ');
  $('documents').replaceChildren();
  for (const record of response.results) {
    const row = element('tr');
    row.dataset.id = record.id;
    row.tabIndex = 0;
    row.append(element('td', record.id));
    const title = element('td');
    const titleText = element('span', record.title, 'document-title');
    titleText.title = record.title;
    title.append(titleText);
    if (record.match_source) title.append(element('span', record.page ? `原文 · 物理页 ${record.page}` : record.match_source === 'analysis' ? '知识记录' : '书目信息', 'source-marker'));
    row.append(title);
    for (const [column, value] of [record.authors.join('; '), record.year || '', record.venue || ''].entries()) {
      const cell = element('td', value, column === 2 ? 'publication-cell' : undefined);
      cell.title = String(value);
      row.append(cell);
    }
    row.addEventListener('click', () => run(() => select(record)));
    row.addEventListener('keydown', event => { if (event.key === 'Enter') run(() => select(record)); });
    $('documents').append(row);
  }
  $('empty').hidden = response.results.length > 0;
  const previous = state.selected?.id;
  const selected = response.results.find(record => record.id === previous) || response.results[0];
  if (selected) await select(selected);
  else {
    state.selected = null;
    state.selection++;
    $('selected-record').hidden = true;
    $('no-selection').hidden = false;
  }
  status(`${counts.active_documents.toLocaleString()} 篇文献 · ${counts.analyzed_documents.toLocaleString()} 份知识记录 · 本地数据库`);
}

function tab(name) {
  $('save').hidden = name !== 'information';
  document.querySelectorAll('.tab').forEach(button => button.classList.toggle('selected', button.dataset.tab === name));
  document.querySelectorAll('.tab-panel').forEach(panel => { panel.hidden = panel.id !== name; });
}

async function select(hit) {
  const sequence = ++state.selection;
  const record = await api.database('get', { identifier: hit.id });
  if (sequence !== state.selection) return;
  state.selected = record;
  $('selected-record').hidden = false;
  $('no-selection').hidden = true;
  $('detail-title').textContent = record.title;
  $('detail-title').title = record.title;
  $('document-id').textContent = record.id;
  const form = $('metadata-form');
  for (const key of ['title', 'year', 'venue', 'doi', 'abstract', 'version_type']) form.elements[key].value = record[key] ?? '';
  form.elements.authors.value = record.authors.join('; ');
  form.elements.metadata.value = JSON.stringify(record.metadata, null, 2);
  $('coverage').textContent = `${record.page_count} 页原文 · 记录版本 ${record.revision} · ${record.analysis && Object.keys(record.analysis).length ? '已有知识记录' : '暂无知识记录'}`;
  $('trash').textContent = record.status === 'trashed' ? '恢复文献' : '移入回收站';
  $('delete').hidden = record.status !== 'trashed';
  $('replace').hidden = record.status !== 'active';
  document.querySelectorAll('#documents tr').forEach(row => row.classList.toggle('selected', row.dataset.id === record.id));
  renderKnowledge(record.analysis || {});
  $('evidence-content').replaceChildren(element('p', '选择知识记录中的出处，或检索原文后查看命中页面。', 'panel-note'));
  if (hit.page) {
    await evidence(hit.page);
    if (sequence === state.selection) tab('evidence');
  } else tab('information');
}

function renderKnowledge(analysis) {
  const container = $('knowledge-content');
  container.replaceChildren();
  if (!Object.keys(analysis).length) {
    container.append(element('p', '这篇文献尚未保存智能体知识记录。', 'panel-note'));
    return;
  }
  const summary = analysis.summary || analysis.content;
  if (summary) {
    const section = element('article', undefined, 'knowledge-section');
    section.append(element('h3', '分析概述'), element('p', typeof summary === 'string' ? summary : JSON.stringify(summary, null, 2)));
    container.append(section);
  }
  for (const item of [...(analysis.sections || []), ...(analysis.details || [])]) {
    const section = element('article', undefined, 'knowledge-section');
    section.append(element('h3', item.heading || item.title || '知识条目'), element('p', item.text || item.claim || ''));
    const pages = [...new Set((item.evidence || []).map(source => source.page).filter(Boolean))];
    for (const page of pages) {
      const button = element('button', `原文出处 · 第 ${page} 页`, 'evidence-link');
      button.addEventListener('click', () => run(async () => { if (await evidence(page)) tab('evidence'); }));
      section.append(button);
    }
    container.append(section);
  }
}

async function evidence(page) {
  const selected = state.selected;
  const sequence = state.selection;
  const result = await api.database('read', { identifier: selected.id, first: page });
  if (selected !== state.selected || sequence !== state.selection) return false;
  const source = result.pages[0];
  const container = $('evidence-content');
  container.replaceChildren(element('div', source.evidence_id, 'evidence-label'), element('div', `物理页 ${source.number} · ${textSource(source.text_source)}`, 'panel-note'));
  if (source.low_text) container.append(element('p', '本页可提取文字较少，使用关键结论前应由智能体检查原始页面。', 'panel-note'));
  container.append(element('pre', source.text));
  return true;
}

$('metadata-form').addEventListener('submit', event => {
  event.preventDefault();
  const form = event.currentTarget;
  run(async () => {
    const fields = Object.fromEntries(new FormData(form));
    fields.authors = fields.authors.split(/[;；]/).map(name => name.trim()).filter(Boolean);
    fields.year = fields.year ? Number(fields.year) : null;
    try { fields.metadata = JSON.parse(fields.metadata); }
    catch { throw new Error('扩展元数据的 JSON 格式不正确，请检查引号和逗号。'); }
    await api.database('update', { identifier: state.selected.id, changes: fields, expected_revision: state.selected.revision });
    await refresh();
    status('书目信息已保存。');
  });
});
$('trash').addEventListener('click', () => run(async () => {
  if (state.selected.status === 'trashed') await api.database('restore', { identifier: state.selected.id });
  else {
    if (!confirm('将这条记录移入回收站？原文件和证据仍会保留，可以恢复。')) return;
    await api.database('trash', { identifier: state.selected.id, reason: 'Moved to recoverable trash from the Electron database manager' });
  }
  await refresh();
}));
$('reveal').addEventListener('click', () => run(() => api.revealDocument(state.selected.id)));
const deletionWarning = '永久删除将移除记录、托管 PDF、原文页、分析及修改历史，相关证据引用将失效，无法撤销。原始导入文件和已有备份保留。';
$('delete').addEventListener('click', () => run(async () => {
  const record = state.selected;
  if (!confirm(`永久删除文献 ${record.id}？\n${deletionWarning}`)) return;
  await api.database('delete_documents', { identifiers: [record.id], confirm_permanent: true });
  state.offset = 0;
  await refresh();
  status('文献已永久删除。');
}));
$('empty-trash').addEventListener('click', () => run(async () => {
  if (!confirm(`清空整个回收站？\n${deletionWarning}`)) return;
  const result = await api.database('empty_trash', { confirm_permanent: true });
  state.offset = 0;
  await refresh();
  status(`已永久删除 ${result.deleted} 篇文献。`);
}));
let versionToReplace;
$('replace').addEventListener('click', () => {
  versionToReplace = state.selected;
  $('replacement-id').value = '';
  $('replace-dialog').showModal();
});
$('close-replace').addEventListener('click', () => $('replace-dialog').close());
async function replaceVersion(fromFile) {
  const record = versionToReplace;
  const replacement = fromFile ? await api.importReplacement() : { id: $('replacement-id').value.trim() };
  if (!replacement) return;
  if (!replacement.id) throw new Error('请输入新版文献编号。');
  await api.database('replace_document', { identifier: record.id, replacement_id: replacement.id, expected_revision: record.revision });
  $('replace-dialog').close();
  state.selected = { id: replacement.id };
  $('query').value = replacement.id;
  state.view = 'active';
  state.offset = 0;
  document.querySelectorAll('[data-view]').forEach(item => item.classList.toggle('selected', item.dataset.view === 'active'));
  await refresh();
  status(`已使用文献 ${replacement.id} 替换 ${record.id}；旧版已移入回收站。`);
}
$('replace-existing').addEventListener('click', () => run(() => replaceVersion(false)));
$('replace-file').addEventListener('click', () => run(() => replaceVersion(true)));
$('export').addEventListener('click', () => run(async () => { if (state.selected && await api.exportReferences([state.selected.id])) status('引用已导出。'); }));
async function importDocuments() {
  const result = await api.importDocuments();
  await refresh();
  status(result.errors.length ? result.errors.map(item => `${item.name}：${localizeError(new Error(item.error))}`).join('；') : `已导入 ${result.imported} 篇新文献。`, result.errors.length > 0);
}
$('import').addEventListener('click', () => run(importDocuments));
$('refresh').addEventListener('click', () => run(refresh));
api.onImportProgress(progress => status(`正在导入 ${progress.current}/${progress.total}：${progress.name}`));
api.onShortcut(action => run(action === 'import' ? importDocuments : refresh));
document.querySelectorAll('[data-view]').forEach(button => button.addEventListener('click', () => {
  state.view = button.dataset.view;
  state.offset = 0;
  document.querySelectorAll('[data-view]').forEach(item => item.classList.toggle('selected', item === button));
  run(refresh);
}));
document.querySelectorAll('[data-tab]').forEach(button => button.addEventListener('click', () => tab(button.dataset.tab)));
$('query').addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { state.offset = 0; run(refresh); }, 250); });
for (const id of ['scope', 'literal']) $(id).addEventListener('change', () => { state.offset = 0; run(refresh); });
$('previous').addEventListener('click', () => { state.offset = Math.max(0, state.offset - pageSize); run(refresh); });
$('next').addEventListener('click', () => { if (state.next !== null) { state.offset = state.next; run(refresh); } });
$('connection').addEventListener('click', () => run(async () => { $('connection-config').value = await api.connection(); $('connection-dialog').showModal(); }));
$('close-dialog').addEventListener('click', () => $('connection-dialog').close());
$('select-config').addEventListener('click', () => { $('connection-config').focus(); $('connection-config').select(); });
document.addEventListener('keydown', event => { if (event.ctrlKey && event.key.toLowerCase() === 'f') { event.preventDefault(); $('query').focus(); } });
$('resize-handle').addEventListener('pointerdown', event => {
  event.target.setPointerCapture(event.pointerId);
  const resize = move => document.documentElement.style.setProperty('--details-width', `${Math.max(360, Math.min(620, window.innerWidth - 590, window.innerWidth - move.clientX))}px`);
  event.target.addEventListener('pointermove', resize);
  event.target.addEventListener('pointerup', () => event.target.removeEventListener('pointermove', resize), { once: true });
});
run(refresh);
