const host = 'org.papermaster.browser';
const storage = chrome.storage.session;
const publisher = 'https://ieeexplore.ieee.org/';
const school = 'https://oauth.zjut.edu.cn/cas/login';
let schoolRequest;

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

async function savePaper(tab) {
  const url = fullText(tab.url) ? tab.url :
    await chrome.tabs.sendMessage(tab.id, { type: 'selected-paper' });
  if (!fullText(url)) return status('!', 'Open the authorized full text and select PaperMaster again.');
  const filename = 'PaperMaster/IEEE-' + crypto.randomUUID() + '.pdf';
  await status('…', 'Saving the selected full text.');
  const id = await chrome.downloads.download({ url, filename, saveAs: false, conflictAction: 'uniquify' });
  await chrome.storage.local.set({ ['file-' + id]: filename });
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
  const filename = (await chrome.storage.local.get(key))[key];
  if (!filename) return;
  const [item] = await chrome.downloads.search({ id });
  if (item?.state === 'in_progress') return;
  if (item?.state === 'interrupted' && item.canResume)
    return status('!', 'Resume the file in Downloads to continue importing.');
  if (item?.state !== 'complete' || item.byExtensionId !== chrome.runtime.id ||
      !item.finalUrl.startsWith(publisher) || !item.filename.replaceAll('\\', '/').endsWith('/' + filename)) {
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
  const result = await chrome.runtime.sendNativeMessage(host, { type: 'check' });
  await status(result.status === 'connected' ? 'OK' : '!', 'Open a paper on IEEE Xplore.');
}

chrome.action.onClicked.addListener(tab => {
  action(tab).catch(() => status('!', 'Check the PaperMaster connection and the selected full text.'));
});

if (chrome.runtime.getManifest().permissions.includes('nativeMessaging')) {
  importScripts('batches.js');
}
