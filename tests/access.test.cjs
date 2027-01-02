const assert = require('node:assert/strict');
const test = require('node:test');
const { accessSettings, platformAddress, platforms, setupAccess } = require('../electron/access.cjs');

test('school preferences keep the institution and browser only', () => {
  for (const browser of ['edge', 'chrome']) {
    const settings = { browser, institution: ' University ', portal: 'https://library.example.edu', extra: 'ignored' };
    assert.deepEqual(accessSettings(settings), { browser, institution: 'University' });
  }
});

test('arbitrary executables cannot open through school access', () => {
  assert.throws(() => accessSettings({ browser: 'other.exe', institution: '' }), /Chrome/);
});

test('automatic sign-in requires an explicit choice', () => {
  const settings = { browser: 'edge', institution: 'Zhejiang University of Technology' };
  assert.deepEqual(accessSettings({ ...settings, automaticSignIn: 'false' }), settings);
  assert.equal(accessSettings({ ...settings, automaticSignIn: true }).automaticSignIn, true);
});

test('institution addresses are encoded only into fixed publisher login links', async () => {
  const entityId = 'https://id.example.edu/idp/shibboleth';
  const settings = { browser: 'edge', institution: 'Example University', entityId, automaticSignIn: true };
  const expected = {
    'ieeexplore.ieee.org': ['ieeexplore.ieee.org', 'entityId'],
    'link.springer.com': ['fsso.springer.com', 'idp'],
    'www.nature.com': ['sp.nature.com', 'idp'],
    'onlinelibrary.wiley.com': ['onlinelibrary.wiley.com', 'idp'],
    'www.sciencedirect.com': ['auth.elsevier.com', 'entityID'],
  };
  for (const platform of Object.keys(platforms)) {
    const url = new URL(platformAddress(accessSettings({ ...settings, platform })));
    if (expected[platform]) {
      assert.equal(url.hostname, expected[platform][0]);
      assert.equal(url.searchParams.get(expected[platform][1]), entityId);
    } else assert.equal(url.href, 'https://' + platform + '/');
  }
  assert.throws(() => accessSettings({ ...settings, platform: 'unrelated.example' }));
  assert.throws(() => accessSettings({ ...settings, entityId: 'https://a.edu/login?token=secret' }));
  assert.throws(() => accessSettings({ ...settings, entityId: '' }));
  const direct = new URL(platformAddress({ ...settings, institution: '浙江工业大学' }));
  assert.equal(direct.searchParams.get('entityId'), 'https://idp.zjut.edu.cn/idp/shibboleth');
  await assert.rejects(setupAccess('missing-folder', 'account', settings));
});

test('all publisher targets have explicit permissions and verified full-text addresses', async () => {
  const fs = require('node:fs');
  const vm = require('node:vm');
  const manifest = require('../browser/extension/manifest.json');
  const expected = Object.keys(platforms).concat('pdf.sciencedirectassets.com');
  assert.deepEqual(manifest.host_permissions.sort(), expected.map(host => 'https://' + host + '/*').sort());
  const context = {
    URL, AbortSignal, Response, setTimeout, clearTimeout,
    chrome: { storage: { session: {} }, runtime: { getURL: path => path } },
    fetch: async url => {
      assert.equal(url, 'platforms.json');
      return Response.json(platforms);
    },
  };
  const worker = fs.readFileSync(require.resolve('../browser/extension/worker.js'), 'utf8');
  const batches = fs.readFileSync(require.resolve('../browser/extension/batches.js'), 'utf8');
  vm.runInNewContext(worker.slice(0, worker.indexOf('async function status')) +
    batches.slice(batches.indexOf('async function transferArticle'), batches.indexOf('function displayBatch')), context);
  const received = [];
  const port = { postMessage: item => received.push(item) };
  const cases = {
    'https://www.sciencedirect.com/science/article/pii/S123456': '/science/article/pii/S123456/pdfft',
    'https://link.springer.com/article/10.1007/test-01': '/content/pdf/10.1007/test-01.pdf',
    'https://www.nature.com/articles/s12345': '/articles/s12345.pdf',
    'https://onlinelibrary.wiley.com/doi/10.1111/abc': '/doi/pdfdirect/10.1111/abc',
    'https://dl.acm.org/doi/10.1145/123': '/doi/pdf/10.1145/123',
    'https://pubs.acs.org/doi/10.1021/a': '/doi/pdf/10.1021/a',
    'https://www.tandfonline.com/doi/full/10.1080/123': '/doi/pdf/10.1080/123',
    'https://journals.sagepub.com/doi/10.1177/456': '/doi/pdf/10.1177/456',
  };
  for (const [article, path] of Object.entries(cases)) {
    context.fetch = async (url, options) => {
      assert.equal(options.credentials, 'include');
      assert.equal(new URL(url).origin, new URL(article).origin);
      assert.equal(new URL(url).pathname, path);
      const chunk = { length: 4, subarray: () => ({ toBase64: () => 'JVBERg==' }) };
      const pieces = [{ value: chunk }, { done: true }];
      return { ok: true, headers: new Headers(), body: { getReader: () => ({ read: () => pieces.shift() }) } };
    };
    await context.transferArticle(port, article, {});
    assert.equal(received.at(-1).complete, true, article + ' ' + received.at(-1).error);
  }
  for (const url of ['https://example.org/doi/10.1177/1', 'https://www.nature.com@evil.example/articles/abc',
    'https://dl.acm.org/doi/10.1007/123', 'https://link.springer.com/login', 'http://pubs.acs.org/doi/10.1021/x'])
    assert.equal(await context.articleTarget(url), undefined);
  context.fetch = async () => ({ redirected: true, url: 'https://dl.acm.org/other.pdf' });
  await context.transferArticle(port, 'https://www.nature.com/articles/test', {});
  assert.equal(received.at(-1).error, 'redirect');
});

test('school access opens only the publisher or the fixed Edge Add-ons listing', async t => {
  const { EventEmitter } = require('node:events');
  const child = Object.assign(new EventEmitter(), { unref() {} });
  const spawn = t.mock.method(require('node:child_process'), 'spawn', () => {
    process.nextTick(() => child.emit('spawn'));
    return child;
  });
  t.mock.method(require('node:fs'), 'existsSync', () => true);
  t.mock.property(process, 'env', { ...process.env, ProgramFiles: 'Programs' });
  delete require.cache[require.resolve('../electron/access.cjs')];
  const { openPlatform, setupAccess } = require('../electron/access.cjs');
  for (const browser of ['chrome', 'edge']) await openPlatform({ browser, institution: '' });
  for (const call of spawn.mock.calls) assert.deepEqual(call.arguments[1], ['https://ieeexplore.ieee.org/']);
  await assert.rejects(setupAccess('', 'store', { browser: 'chrome' }), /Edge/);
  await setupAccess('', 'store', { browser: 'edge', url: 'https://example.org' });
  assert.equal(spawn.mock.callCount(), 3);
  const [executable, args] = spawn.mock.calls[2].arguments;
  assert.equal(require('node:path').basename(executable), 'msedge.exe');
  assert.deepEqual(args, ['https://microsoftedge.microsoft.com/addons/detail/papermaster/imadcnobafkadobmeccflnndmbhcfann']);
});

test('school access distinguishes a recent connection from missing or stale components', async () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const previous = process.env.LOCALAPPDATA;
  const temp = fs.mkdtempSync(path.join(require('node:os').tmpdir(), 'paper-access-'));
  const check = browser => setupAccess('', 'check', { browser });
  try {
    process.env.LOCALAPPDATA = temp;
    assert.match(await check('edge'), /尚未安装/);
    const directory = path.join(temp, 'PaperMaster');
    fs.mkdirSync(path.join(directory, 'browser-host'), { recursive: true });
    fs.writeFileSync(path.join(directory, 'browser-host', 'host.json'), '{}');
    const marker = path.join(directory, 'edge.connected');
    fs.writeFileSync(marker, '');
    assert.match(await check('edge'), /已连接/);
    assert.match(await check('chrome'), /未检测到/);
    fs.utimesSync(marker, 1, 1);
    assert.match(await check('edge'), /未检测到/);
  } finally {
    if (previous === undefined) delete process.env.LOCALAPPDATA;
    else process.env.LOCALAPPDATA = previous;
    fs.rmSync(temp, { recursive: true });
  }
});
