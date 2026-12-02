const api = window.papermaster;
const $ = id => document.getElementById(id);
const state = { offset: 0, next: null, selected: null, load: 0, selection: 0, scope: 'all' };
const pageSize = 100;
const versionNames = { published: '正式出版版', accepted: '录用稿', preprint: '预印本', unknown: '未确认' };
let searchTimer;

function formatNumber(value) {
  return Number(value || 0).toLocaleString('zh-CN');
}

function localizeError(error) {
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
  if (record.match_source === 'analysis') return '分析记录';
  return '书目信息';
}

function renderScope() {
  document.querySelectorAll('[data-scope]').forEach(button => {
    const selected = button.dataset.scope === state.scope;
    button.classList.toggle('selected', selected);
    button.setAttribute('aria-pressed', String(selected));
  });
}

async function refresh() {
  const load = ++state.load;
  const selectionAtStart = state.selection;
  const query = $('query').value.trim();
  if (!query) state.scope = 'all';
  renderScope();
  document.querySelectorAll('[data-scope]').forEach(button => { button.disabled = !query; });
  $('literal').disabled = !query;
  $('clear-query').hidden = !query;
  const counts = await api.database('stats');
  if (load !== state.load) return;
  $('active-count').textContent = formatNumber(counts.active_documents);
  $('analyzed-count').textContent = formatNumber(counts.analyzed_documents);
  $('page-count').textContent = formatNumber(counts.pages);
  $('library-path').textContent = counts.library;
  $('library-path').title = counts.library;

  let response;
  if (query) {
    response = await api.database('search', {
      query,
      scope: state.scope,
      limit: pageSize,
      offset: state.offset,
      literal: $('literal').checked,
    });
    $('view-title').textContent = '检索结果';
    $('view-description').textContent = '按当前检索词与范围筛选文献。';
  } else {
    response = await api.database('list', { status: 'active', limit: pageSize, offset: state.offset });
    $('view-title').textContent = '全部文献';
    $('view-description').textContent = '按题名、作者、摘要与原文检索。';
  }
  if (load !== state.load) return;

  state.next = response.next_offset;
  $('previous').disabled = state.offset === 0;
  $('next').disabled = state.next === null;
  $('page-label').textContent = `第 ${Math.floor(state.offset / pageSize) + 1} 页`;
  $('result-count').textContent = response.total === undefined
    ? `本页 ${response.results.length} 篇`
    : `共 ${formatNumber(response.total)} 篇`;
  $('search-note').textContent = response.expanded_terms?.length ? '已扩展检索术语' : '';
  $('search-note').title = (response.expanded_terms || []).join('、');

  $('documents').replaceChildren();
  for (const record of response.results) {
    const row = element('tr');
    row.dataset.id = record.id;
    row.tabIndex = 0;
    row.setAttribute('aria-selected', 'false');

    const identifier = element('td', record.id);
    const work = element('td');
    const title = element('span', record.title, 'document-title');
    title.title = record.title;
    work.append(title);
    const meta = element('span', buildMeta(record), 'document-meta');
    if (meta.textContent) work.append(meta);
    if (record.match_source) work.append(element('span', sourceLabel(record), 'source-marker'));
    const year = element('td', record.year || '', 'document-year');

    row.append(identifier, work, year);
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
  $('empty').querySelector('p').textContent = query
    ? '调整检索词或检索范围后重试。'
    : '文献库当前没有可显示的记录。';
  $('clear-search').hidden = !query;

  const previous = state.selected?.id;
  const selected = response.results.find(record => record.id === previous) || response.results[0];
  if (selected) {
    if (state.selection === selectionAtStart || !state.selected) {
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
    state.selection++;
    $('selected-record').hidden = true;
    $('no-selection').hidden = false;
  }
  status(`${formatNumber(counts.active_documents)} 篇文献，${formatNumber(counts.analyzed_documents)} 份分析记录`);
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

function renderKnowledge(analysis) {
  const container = $('knowledge-content');
  container.replaceChildren();
  if (!Object.keys(analysis).length) {
    container.append(element('p', '尚未保存分析记录。', 'panel-note'));
    return;
  }

  const summary = analysis.summary || analysis.content;
  if (summary) {
    const section = element('section');
    const text = typeof summary === 'string' ? summary : JSON.stringify(summary, null, 2);
    section.append(element('p', text, 'analysis-lead'));
    container.append(section);
  }

  const items = [
    ...(Array.isArray(analysis.sections) ? analysis.sections : []),
    ...(Array.isArray(analysis.details) ? analysis.details : []),
  ];
  for (const item of items) {
    if (!item || typeof item !== 'object') continue;
    const section = element('article', undefined, 'analysis-item');
    section.append(element('h3', item.heading || item.title || '分析条目'));
    const body = item.text || item.claim;
    if (body) section.append(element('p', body));
    const noteFields = [
      ['条件', item.conditions],
      ['术语', Array.isArray(item.terms) ? item.terms.join('、') : item.terms],
      ['迁移', item.transfer],
    ];
    for (const [label, value] of noteFields) {
      if (value) section.append(element('p', `${label}：${value}`, 'analysis-note'));
    }
    const pages = [...new Set((Array.isArray(item.evidence) ? item.evidence : []).map(source => source && source.page).filter(Boolean))];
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
    container.append(section);
  }
}

async function evidence(page) {
  const selected = state.selected;
  const sequence = state.selection;
  if (!selected) return false;
  const result = await api.database('read', { identifier: selected.id, first: page });
  if (selected !== state.selected || sequence !== state.selection) return false;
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
  const sequence = ++state.selection;
  const record = await api.database('get', { identifier: hit.id });
  if (sequence !== state.selection) return;
  state.selected = record;

  $('selected-record').hidden = false;
  $('no-selection').hidden = true;
  $('detail-title').textContent = record.title;
  $('detail-title').title = record.title;
  $('document-id').textContent = record.id;
  $('record-meta').textContent = buildMeta(record);
  $('coverage').textContent = `${record.page_count} 页原文，记录版本 ${record.revision}，${record.analysis && Object.keys(record.analysis).length ? '已有分析记录' : '暂无分析记录'}`;
  $('open-pdf').disabled = !record.file_path;
  $('open-pdf').title = record.file_path ? '使用系统默认程序打开 PDF' : '没有可打开的 PDF 文件';
  $('reveal').disabled = !record.file_path;
  $('reveal').title = record.file_path ? '在文件管理器中显示 PDF' : '没有可显示的 PDF 文件';

  renderBibliographic(record);
  renderKnowledge(record.analysis || {});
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
    if (sequence === state.selection) tab('evidence');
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
  await refresh();
  if (result.errors.length) {
    status(result.errors.map(item => `${item.name}：${localizeError(new Error(item.error))}`).join('；'), true);
  } else if (result.imported) {
    status(`已导入 ${result.imported} 篇新文献。`);
  } else {
    status('没有导入新文献。');
  }
}

$('import').addEventListener('click', () => run(importDocuments));
$('refresh').addEventListener('click', () => run(refresh));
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
$('clear-search').addEventListener('click', clearSearch);
$('literal').addEventListener('change', () => {
  state.offset = 0;
  run(refresh);
});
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
api.onShortcut(action => run(action === 'import' ? importDocuments : refresh));
document.addEventListener('keydown', event => {
  if (!event.ctrlKey || event.key.toLowerCase() !== 'f') return;
  event.preventDefault();
  $('query').focus();
  $('query').select();
});

tab('information');
run(refresh);
