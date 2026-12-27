function publisherHome(url) {
  return url?.startsWith(publisher) && ['/', '/Xplore/home.jsp'].includes(new URL(url).pathname);
}

let loginTab;
let userActive = false;
async function checkFocus(id) {
  if (id === chrome.windows.WINDOW_ID_NONE) return;
  // Edge can report focus for a sign-in window that is still minimized.
  const window = await chrome.windows.get(id).catch(() => null);
  if (window?.state !== 'minimized' || window.focused) userActive = true;
}
chrome.windows.onFocusChanged.addListener(checkFocus);

async function minimizedTab() {
  const window = await chrome.windows.create({ state: 'minimized', url: 'about:blank' });
  return window.tabs[0];
}

async function finishDownloads(closeEdge) {
  if (!closeEdge || userActive || schoolRequest || importing.size) return;
  let tab = loginTab;
  loginTab = null;
  if ((await chrome.downloads.search({ state: 'in_progress', limit: 1 })).length) return;
  if (!tab) {
    if ((await chrome.windows.getAll()).length || userActive) return;
    // Give a windowless Edge launch a normal last-window close without terminating a process.
    tab = await minimizedTab();
  }
  const window = await chrome.windows.get(tab.windowId, { populate: true });
  if (userActive || window.focused || window.state !== 'minimized' || window.tabs.length !== 1) return;
  const current = window.tabs[0];
  if (current.id !== tab.id || (current.url && current.url !== 'about:blank' && !publisherHome(current.url))) return;
  await chrome.tabs.remove(tab.id);
}

async function restoreSchoolAccess() {
  const url = new URL('servlet/wayf.jsp', publisher);
  url.searchParams.set('entityId', 'https://idp.zjut.edu.cn/idp/shibboleth');
  url.searchParams.set('url', publisher + 'Xplore/home.jsp');
  const windows = await chrome.windows.getAll({ windowTypes: ['normal'] });
  const existing = windows.find(item => !item.incognito);
  const tab = existing
    ? await chrome.tabs.create({ windowId: existing.id, active: false, url: 'about:blank' })
    : await minimizedTab();
  if (!existing) loginTab = tab;
  return new Promise(resolve => {
    function finish(error) {
      if (schoolRequest?.tabId !== tab.id) return;
      clearTimeout(timer);
      chrome.tabs.onUpdated.removeListener(updated);
      chrome.tabs.onRemoved.removeListener(removed);
      schoolRequest = null;
      if (error === 'school verification') userActive = true;
      resolve(error);
    }
    function updated(id, change, current) {
      if (id !== tab.id || change.status !== 'complete' || !publisherHome(current.url)) return;
      finish();
      if (existing && !current.active) chrome.tabs.remove(id).catch(() => {});
    }
    function removed(id) {
      if (id === tab.id) finish('school sign-in failed');
    }
    const timer = setTimeout(() => finish(schoolRequest.used
      ? 'school return timed out' : 'school page timed out'), 90000);
    schoolRequest = { tabId: tab.id, finish, used: false };
    chrome.tabs.onUpdated.addListener(updated);
    chrome.tabs.onRemoved.addListener(removed);
    chrome.tabs.update(tab.id, { url: url.href }).catch(() => finish('school sign-in failed'));
  });
}

// Only the local host can request an article from a confirmed list.
async function transferArticle(port, article, batch) {
  if (!/^[0-9]+$/.test(article)) throw new Error('Invalid article number.');
  const send = message => port.postMessage({ article, ...message });
  const limit = 64 * 1024 * 1024;
  try {
    if (batch.institutionalSignIn === 'restore') {
      batch.attempted = true;
      const error = await restoreSchoolAccess();
      if (error) return send({ error });
    }
    // The extension policy limits redirects to the publisher's secure origin.
    const response = await fetch(publisher + 'stampPDF/getPDF.jsp?tp=&arnumber=' + article + '&ref=', {
      credentials: 'include', redirect: 'follow', signal: AbortSignal.timeout(180000),
    });
    if (response.redirected) {
      const target = new URL(response.url);
      if (target.origin !== new URL(publisher).origin) return send({ error: 'redirect' });
      if (target.searchParams.getAll('arnumber').some(number => number !== article))
        return send({ error: 'The file belongs to a different article.' });
    }
    if (!response.ok && response.status !== 401) return send({ error: 'HTTP ' + response.status });
    if (response.status === 401 || /html|json/i.test(response.headers.get('content-type'))) {
      if (/not a robot|verify you are human|captcha challenge|awswaf/i.test(await response.text()))
        return send({ error: 'publisher verification' });
      if (batch.institutionalSignIn === 'if_needed' && !batch.attempted) {
        batch.institutionalSignIn = 'restore';
        return transferArticle(port, article, batch);
      }
      return send({ error: 'access' });
    }
    if (Number(response.headers.get('content-length')) > limit) return send({ error: 'File exceeds 64 MiB.' });
    let size = 0;
    const reader = response.body.getReader();
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      size += value.length;
      if (size > limit) {
        await reader.cancel();
        return send({ error: 'File exceeds 64 MiB.' });
      }
      for (let i = 0; i < value.length; i += 384 * 1024) {
        const chunk = value.subarray(i, i + 384 * 1024);
        send({ data: chunk.toBase64() });
      }
    }
    send({ complete: true });
  } catch (error) {
    send({ error: 'Transfer failed (' + error.name + ').' });
  }
}

function displayBatch(batch) {
  if (batch.state === 'running')
    return status('…', 'Importing paper ' + (batch.completed + 1) + ' of ' + batch.total);
  return status(batch.attention ? '!' : 'OK', (batch.total - batch.attention) + ' of ' + batch.total +
    ' in the library. ' + batch.attention + ' need attention.');
}

async function watchBatches() {
  let { owner } = await chrome.storage.local.get('owner');
  if (!owner) {
    owner = crypto.randomUUID();
    await chrome.storage.local.set({ owner });
  }
  const port = chrome.runtime.connectNative(host);
  let running;
  let timer;
  port.onDisconnect.addListener(() => {
    clearTimeout(timer);
    schoolRequest?.finish('school sign-in failed');
    if (chrome.runtime.lastError) status('!', 'Reconnecting to the local PaperMaster service.');
    setTimeout(watchBatches, 5000);
  });
  port.onMessage.addListener(message => {
    if (message.type === 'idle') {
      finishDownloads(message.closeEdge).catch(() => {}).finally(() => {
        timer = setTimeout(() => port.postMessage({ type: 'poll' }), 2000);
      });
    }
    if (message.type === 'batch') {
      if (message.state === 'running') {
        if (running?.batch !== message.batch) running = { batch: message.batch };
        running.institutionalSignIn = message.institutionalSignIn;
      } else {
        running = null;
      }
      displayBatch(message);
    }
    if (message.type === 'article' && running)
      transferArticle(port, message.article, running).catch(() => port.disconnect());
  });
  port.postMessage({ type: 'watch', owner, institutionalSignIn: true });
  for (const key of Object.keys(await chrome.storage.local.get(null))) {
    if (key.startsWith('file-')) await finish(Number(key.slice(5))).catch(() => status('!', 'Check Downloads.'));
  }
}

chrome.runtime.onStartup.addListener(() => {});
watchBatches();
