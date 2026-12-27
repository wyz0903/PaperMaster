const host = 'org.papermaster.browser';
const storage = chrome.storage.session;
const publisher = 'https://ieeexplore.ieee.org/';
const school = 'https://oauth.zjut.edu.cn/cas/login';
const platforms = fetch(chrome.runtime.getURL('platforms.json')).then(response => response.json());
let schoolRequest;

async function articleTarget(article) {
  const sites = await platforms;
  if (/^\d+$/.test(article)) {
    const site = sites['ieeexplore.ieee.org'];
    return { ...site, origin: new URL(publisher).origin, url: publisher + site.pdf.slice(1).replace('{id}', article) };
  }
  if (typeof article !== 'string' || !article.startsWith('https://')) return;
  const page = new URL(article);
  const site = sites[page.hostname];
  if (!site || page.port || page.username || page.password || page.origin === new URL(publisher).origin) return;
  const path = decodeURIComponent(page.pathname);
  let id;
  if (page.hostname === 'www.sciencedirect.com') {
    id = path.match(/^\/science\/article\/(?:abs\/)?pii\/([a-zA-Z0-9]+)(?:\/pdfft|\/)?$/)?.[1];
  } else if (page.hostname === 'www.nature.com') {
    id = path.match(/^\/articles\/([a-zA-Z0-9._-]+)\/?$/)?.[1]?.replace(/\.pdf$/, '');
  } else {
    id = path.match(/^\/(?:article|content\/pdf|doi(?:\/abs|\/full|\/pdf|\/pdfdirect|\/epdf)?)\/(10\.\d{4,9}\/[-a-zA-Z0-9_.();:/]+)$/)?.[1];
    if (id && !site.prefixes.includes(id.split('/')[0])) return;
    if (path.startsWith('/content/pdf/')) id = id?.replace(/\.pdf$/, '');
  }
  if (!id || id.includes('..')) return;
  return { ...site, origin: page.origin, url: page.origin + site.pdf.replace('{id}', id) };
}

async function status(text, title) {
  await chrome.action.setBadgeBackgroundColor({ color: text === '!' ? '#A23B28' : '#165C53' });
  await chrome.action.setBadgeText({ text });
  await chrome.action.setTitle({ title: 'PaperMaster · ' + title });
}

function arm(tabId) {
  return storage.set({ ['login-' + tabId]: Date.now() + 180000 });
}

async function signIn(request, sender) {
  const automatic = schoolRequest?.tabId === sender.tab.id ? schoolRequest : null;
  if (automatic) {
    if (request.verification) return automatic.finish('school verification');
    if (!request.ready) return automatic.finish('school form unavailable');
    if (automatic.used) return automatic.finish('school login page returned');
    automatic.used = true;
  } else {
    const keys = [sender.tab.id, sender.tab.openerTabId].filter(Number.isInteger).map(id => 'login-' + id);
    const pending = await storage.get(keys);
    if (!keys.some(key => pending[key] > Date.now())) return;
    await storage.remove(keys);
  }
  if (!request.ready) return status('!', 'Check the university verification page.');
  const result = await chrome.runtime.sendNativeMessage(host, { type: 'school', url: sender.url });
  if (automatic && automatic !== schoolRequest) return;
  if (automatic && result.status !== 'ready') return automatic.finish(
    result.status === 'account_not_configured' ? 'school account not configured' : 'school sign-in failed');
  if (result.status !== 'ready') return status('!', 'Check your school and Windows Credential Manager settings.');
  await status('IN', 'Check the sign-in result on the university page.');
  return result;
}

chrome.runtime.onMessage.addListener((request, sender, reply) => {
  if (!sender.tab || sender.frameId !== 0 || sender.tab.incognito) return;
  if (request.type === 'sign-in' && sender.url.startsWith(publisher)) {
    arm(sender.tab.id).then(() => reply(true));
    return true;
  }
  if (sender.url.split(/[?#]/)[0] !== school) return;
  if (request.type === 'school-interrupted' && sender.tab.id === schoolRequest?.tabId) {
    schoolRequest.finish(request.verification ? 'school verification' : 'school form changed');
    reply(null);
  }
  if (request.type === 'school') {
    signIn(request, sender).then(value => reply(value || null)).catch(() => {
      if (sender.tab.id === schoolRequest?.tabId) schoolRequest.finish('school connection failed');
      status('!', 'Check the local PaperMaster connection.');
      reply(null);
    });
    return true;
  }
});

function fullText(url) {
  if (!url?.startsWith(publisher)) return false;
  const path = new URL(url).pathname;
  return path === '/stampPDF/getPDF.jsp' || /\.pdf$/i.test(path);
}

async function savePaper(tab, target) {
  const url = target?.url || (fullText(tab.url) ? tab.url :
    await chrome.tabs.sendMessage(tab.id, { type: 'selected-paper' }));
  if (!target && !fullText(url)) return status('!', 'Open the authorized full text and select PaperMaster again.');
  const filename = 'PaperMaster/Paper-' + crypto.randomUUID() + '.pdf';
  await status('…', 'Saving the selected full text.');
  const id = await chrome.downloads.download({ url, filename, saveAs: false, conflictAction: 'uniquify' });
  await chrome.storage.local.set({ ['file-' + id]: { filename, origin: new URL(url).origin } });
  await finish(id);
}

const importing = new Map();
function finish(id) {
  const previous = importing.get(id) || Promise.resolve();
  const next = previous.then(() => importFile(id)).finally(() => {
    if (importing.get(id) === next) importing.delete(id);
  });
  importing.set(id, next);
  return next;
}

async function importFile(id) {
  const key = 'file-' + id;
  const saved = (await chrome.storage.local.get(key))[key];
  if (!saved) return;
  const [item] = await chrome.downloads.search({ id });
  if (item?.state === 'in_progress') return;
  if (item?.state === 'interrupted' && item.canResume)
    return status('!', 'Resume the file in Downloads to continue importing.');
  const site = (await platforms)[new URL(saved.origin).hostname];
  const final = item?.finalUrl && new URL(item.finalUrl);
  if (item?.state !== 'complete' || item.byExtensionId !== chrome.runtime.id || !site || !final ||
      (final.origin !== saved.origin && (!site.asset || final.origin !== 'https://' + site.asset)) ||
      !item.filename.replaceAll('\\', '/').endsWith('/' + saved.filename)) {
    await chrome.storage.local.remove(key);
    return status('!', 'Download incomplete or redirected. Check the file in Downloads.');
  }
  const result = await chrome.runtime.sendNativeMessage(host, { type: 'import', path: item.filename });
  if (result.status !== 'local_error') await chrome.storage.local.remove(key);
  if (result.status === 'trashed') return status('!', 'Record ' + result.id + ' is in the recycle bin.');
  if (!result.id) return status('!', 'File could not be imported. Check the copy in Downloads.');
  await status('OK', (result.created ? 'Imported ' : 'Already in library ') + result.id);
}

chrome.downloads.onChanged.addListener(change => {
  if (['complete', 'interrupted'].includes(change.state?.current))
    finish(change.id).catch(() => status('!', 'Check the local PaperMaster connection and Downloads.'));
});

async function action(tab) {
  if (tab.incognito) return;
  if (tab.url?.split(/[?#]/)[0] === school) {
    await arm(tab.id);
    return chrome.tabs.sendMessage(tab.id, { type: 'user-sign-in' });
  }
  if (tab.url?.startsWith(publisher)) return savePaper(tab);
  const target = await articleTarget(tab.url);
  if (target) return savePaper(tab, target);
  const result = await chrome.runtime.sendNativeMessage(host, { type: 'check' });
  await status(result.status === 'connected' ? 'OK' : '!', 'Open an article on a supported publisher site.');
}

chrome.action.onClicked.addListener(tab => {
  action(tab).catch(() => status('!', 'Check the PaperMaster connection and the selected full text.'));
});

if (chrome.runtime.getManifest().permissions.includes('nativeMessaging')) {
  importScripts('batches.js');
}
