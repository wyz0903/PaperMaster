function publisherHome(url, origin) {
  return url?.startsWith(origin + '/') && ['/', '/Xplore/home.jsp'].includes(new URL(url).pathname);
}

const launchPage = chrome.runtime.getURL('batch.html#');

async function finishDownloads(batch) {
  if (!batch || schoolRequest || importing.size) return;
  if ((await chrome.downloads.search({ state: 'in_progress', limit: 1 })).length) return;
  const windows = await chrome.windows.getAll({ populate: true });
  if (windows.length !== 1 || windows[0].tabs.length !== 1) return;
  const [tab] = windows[0].tabs;
  // The host echoes the identifier inherited by this browser, even for a mixed queue.
  if ((tab.pendingUrl || tab.url) === launchPage + batch) await chrome.tabs.remove(tab.id);
}

async function restoreSchoolAccess(target, batch) {
  const url = target.login.replace('{entity}', encodeURIComponent(batch.entityId));
  batch.attempted.add(target.origin);
  const windows = await chrome.windows.getAll({ windowTypes: ['normal'], populate: true });
  const existing = windows.find(item => !item.incognito);
  const hidden = existing?.tabs.some(tab => (tab.pendingUrl || tab.url)?.startsWith(launchPage));
  const tab = existing
    ? await chrome.tabs.create({ windowId: existing.id, active: false, url: 'about:blank' })
    : (await chrome.windows.create({ state: 'minimized', url: 'about:blank' })).tabs[0];
  return new Promise(resolve => {
    async function finish(error) {
      if (schoolRequest?.tabId !== tab.id) return;
      clearTimeout(timer);
      chrome.tabs.onUpdated.removeListener(updated);
      chrome.tabs.onRemoved.removeListener(removed);
      schoolRequest = null;
      if (error === 'school verification' || error === 'school login page returned') batch.schoolBlocked = error;
      if (!error || hidden) {
        const current = await chrome.tabs.get(tab.id).catch(() => null);
        if (current && existing && !current.active && (hidden || publisherHome(current.url, target.origin)))
          await chrome.tabs.remove(tab.id).catch(() => {});
        if (current && !existing && publisherHome(current.url, target.origin)) {
          const window = await chrome.windows.get(tab.windowId, { populate: true }).catch(() => null);
          if (window?.state === 'minimized' && !window.focused && window.tabs.length === 1)
            await chrome.tabs.remove(tab.id).catch(() => {});
        }
      }
      resolve(error);
    }
    function updated(id, change, current) {
      if (id !== tab.id || change.status !== 'complete' || !publisherHome(current.url, target.origin)) return;
      finish();
    }
    function removed(id) {
      if (id === tab.id) finish('school sign-in failed');
    }
    const timer = setTimeout(() => finish(schoolRequest.used
      ? 'school return timed out' : 'school page timed out'), 90000);
    schoolRequest = { tabId: tab.id, finish, used: false };
    chrome.tabs.onUpdated.addListener(updated);
    chrome.tabs.onRemoved.addListener(removed);
    chrome.tabs.update(tab.id, { url }).catch(() => finish('school sign-in failed'));
  });
}

// Only the local host can request an article from a confirmed list.
async function transferArticle(port, article, batch, restore = false) {
  let institutionalSignIn;
  const send = message => port.postMessage({ article, institutionalSignIn, ...message });
  const limit = 64 * 1024 * 1024;
  try {
    const target = await articleTarget(article);
    if (!target) return send({ error: 'Unsupported publisher article address.' });
    const canSignIn = target.login && batch.entityId && batch.institutionalSignIn && !batch.attempted.has(target.origin);
    // The four additional platforms can refuse an anonymous file request before offering sign-in.
    if (canSignIn && (restore || batch.institutionalSignIn === 'restore' || target.origin + '/' !== publisher)) {
      if (batch.schoolBlocked) return send({ error: batch.schoolBlocked });
      institutionalSignIn = 'started';
      const error = await restoreSchoolAccess(target, batch);
      if (error) return send({ error });
      institutionalSignIn = 'returned';
    }
    const response = await fetch(target.url, {
      credentials: 'include', redirect: 'follow', signal: AbortSignal.timeout(180000),
    });
    if (response.redirected) {
      const final = new URL(response.url);
      if (final.origin !== target.origin && (!target.asset || final.origin !== 'https://' + target.asset))
        return send({ error: 'redirect' });
      if (final.searchParams.getAll('arnumber').some(number => number !== article))
        return send({ error: 'The file belongs to a different article.' });
    }
    if (!response.ok && response.status !== 401) return send({ error: 'HTTP ' + response.status });
    if (response.status === 401 || /html|json/i.test(response.headers.get('content-type'))) {
      if (/not a robot|verify you are human|captcha challenge|awswaf/i.test(await response.text()))
        return send({ error: 'publisher verification' });
      if (canSignIn && !institutionalSignIn && batch.institutionalSignIn === 'if_needed')
        return transferArticle(port, article, batch, true);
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
        if (running?.batch !== message.batch) running = { batch: message.batch, attempted: new Set() };
        running.institutionalSignIn = message.institutionalSignIn;
        running.entityId = message.entityId;
      } else {
        running = null;
      }
      displayBatch(message);
    }
    if (message.type === 'article' && running)
      transferArticle(port, message.article, running).catch(() => port.disconnect());
  });
  port.postMessage({ type: 'watch', owner, institutionalSignIn: true,
    browser: navigator.userAgent.includes('Edg/') ? 'edge' : 'chrome' });
  for (const key of Object.keys(await chrome.storage.local.get(null))) {
    if (key.startsWith('file-')) await finish(Number(key.slice(5))).catch(() => status('!', 'Check Downloads.'));
  }
}

chrome.runtime.onStartup.addListener(() => {});
watchBatches();
