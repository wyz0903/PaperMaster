const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');

const {
  checkForUpdates,
  compareVersions,
  downloadAndVerifyAsset,
  excerptNotes,
  isAllowedGitHubUrl,
  isNewerVersion,
  parseChecksumFile,
  selectReleaseAssets,
} = require('../electron/updates.cjs');

test('compares Semantic Versioning strings accurately', () => {
  assert.equal(compareVersions('0.9.2', 'v0.9.2'), 0);
  assert.equal(compareVersions('0.9.2', '0.9.3'), -1);
  assert.equal(compareVersions('0.10.0', '0.9.9'), 1);
  assert.equal(compareVersions('0.9.3-rc.1', '0.9.3'), -1);
  assert.equal(compareVersions('0.9.3-rc.2', '0.9.3-rc.10'), -1);
  assert.equal(isNewerVersion('0.9.2', '0.9.3'), true);
  assert.equal(isNewerVersion('0.9.2', '0.9.2'), false);
  assert.equal(isNewerVersion('0.9.2', '0.9.1'), false);
});

test('selects Windows installer or archive and SHA256SUMS.txt assets and parses checksums', () => {
  const { packageAsset: setupAsset, checksumAsset: setupChecksum } = selectReleaseAssets([
    { name: 'papermaster.skill', browser_download_url: 'https://github.com/wyz0903/PaperMaster/releases/download/v0.10.0/papermaster.skill', size: 5100 },
    { name: 'PaperMaster-0.10.0-win-x64.zip', browser_download_url: 'https://github.com/wyz0903/PaperMaster/releases/download/v0.10.0/PaperMaster-0.10.0-win-x64.zip', size: 199000000 },
    { name: 'PaperMaster-0.10.0-win-x64-setup.exe', browser_download_url: 'https://github.com/wyz0903/PaperMaster/releases/download/v0.10.0/PaperMaster-0.10.0-win-x64-setup.exe', size: 185000000 },
    { name: 'SHA256SUMS.txt', browser_download_url: 'https://github.com/wyz0903/PaperMaster/releases/download/v0.10.0/SHA256SUMS.txt', size: 160 },
  ]);
  assert.equal(setupAsset.name, 'PaperMaster-0.10.0-win-x64-setup.exe');
  assert.equal(setupChecksum.name, 'SHA256SUMS.txt');

  const { packageAsset, checksumAsset } = selectReleaseAssets([
    { name: 'papermaster.skill', browser_download_url: 'https://github.com/wyz0903/PaperMaster/releases/download/v0.9.3/papermaster.skill', size: 5100 },
    { name: 'PaperMaster-0.9.3-win32-x64.zip', browser_download_url: 'https://github.com/wyz0903/PaperMaster/releases/download/v0.9.3/PaperMaster-0.9.3-win32-x64.zip', size: 199000000 },
    { name: 'SHA256SUMS.txt', browser_download_url: 'https://github.com/wyz0903/PaperMaster/releases/download/v0.9.3/SHA256SUMS.txt', size: 160 },
  ]);
  assert.equal(packageAsset.name, 'PaperMaster-0.9.3-win32-x64.zip');
  assert.equal(checksumAsset.name, 'SHA256SUMS.txt');

  const digest = 'a'.repeat(64);
  const parsed = parseChecksumFile(`${'b'.repeat(64)}  papermaster.skill\n${digest} *PaperMaster-0.9.3-win32-x64.zip\n`, 'PaperMaster-0.9.3-win32-x64.zip');
  assert.equal(parsed, digest);
  assert.equal(isAllowedGitHubUrl('https://github.com/wyz0903/PaperMaster/releases'), true);
  assert.equal(isAllowedGitHubUrl('http://github.com/wyz0903/PaperMaster/releases'), false);
  assert.equal(isAllowedGitHubUrl('https://example.com/file.zip'), false);
  assert.equal(excerptNotes('a'.repeat(50), 20), `${'a'.repeat(20)}\n…`);
});

test('checks updates and handles offline or rate-limited responses', async () => {
  const payload = {
    tag_name: 'v0.9.3',
    html_url: 'https://github.com/wyz0903/PaperMaster/releases/tag/v0.9.3',
    published_at: '2026-12-20T00:00:00Z',
    body: 'Bug fixes and speed improvements.',
    assets: [
      {
        name: 'PaperMaster-0.9.3-win32-x64.zip',
        browser_download_url: 'https://github.com/wyz0903/PaperMaster/releases/download/v0.9.3/PaperMaster-0.9.3-win32-x64.zip',
        size: 12345,
      },
    ],
  };

  let capturedHeaders;
  const result = await checkForUpdates({
    currentVersion: '0.9.2',
    fetchImpl: async (_url, options) => {
      capturedHeaders = options.headers;
      return { ok: true, status: 200, json: async () => payload };
    },
  });
  assert.equal(capturedHeaders['User-Agent'], 'PaperMaster/0.9.2');
  assert.equal(result.updateAvailable, true);
  assert.equal(result.latestVersion, '0.9.3');
  assert.equal(result.packageAsset.name, 'PaperMaster-0.9.3-win32-x64.zip');

  await assert.rejects(
    checkForUpdates({ currentVersion: '0.9.2', fetchImpl: async () => { throw new Error('ECONNREFUSED'); } }),
    /无法连接 GitHub/
  );
  await assert.rejects(
    checkForUpdates({ currentVersion: '0.9.2', fetchImpl: async () => ({ ok: false, status: 403 }) }),
    /受限/
  );
});

test('downloads archive and verifies SHA-256 against SHA256SUMS.txt', async t => {
  const tempDir = await fs.mkdtemp(path.join(os.tmpdir(), 'papermaster-update-test-'));
  t.after(() => fs.rm(tempDir, { recursive: true, force: true }));

  const archiveData = Buffer.from('PK\x03\x04mock-zip-content-0.9.3');
  const expectedSha = crypto.createHash('sha256').update(archiveData).digest('hex');

  const packageAsset = {
    name: 'PaperMaster-0.9.3-win32-x64.zip',
    downloadUrl: 'https://github.com/wyz0903/PaperMaster/releases/download/v0.9.3/PaperMaster-0.9.3-win32-x64.zip',
    size: archiveData.length,
  };
  const checksumAsset = {
    name: 'SHA256SUMS.txt',
    downloadUrl: 'https://github.com/wyz0903/PaperMaster/releases/download/v0.9.3/SHA256SUMS.txt',
    size: 100,
  };

  const progressUpdates = [];
  const fetchGood = async url => {
    if (url.endsWith('SHA256SUMS.txt')) {
      return { ok: true, status: 200, text: async () => `${expectedSha}  PaperMaster-0.9.3-win32-x64.zip\n` };
    }
    return new Response(archiveData, { status: 200, headers: { 'content-length': String(archiveData.length) } });
  };

  const downloaded = await downloadAndVerifyAsset({
    packageAsset,
    checksumAsset,
    downloadsDir: tempDir,
    currentVersion: '0.9.2',
    fetchImpl: fetchGood,
    onProgress: p => progressUpdates.push(p),
  });
  assert.equal(downloaded.verified, true);
  assert.equal(downloaded.sha256, expectedSha);
  assert.equal(downloaded.filePath, path.join(tempDir, 'PaperMaster-0.9.3-win32-x64.zip'));
  assert.deepEqual(await fs.readFile(downloaded.filePath), archiveData);
  assert.ok(progressUpdates.length >= 1);

  const fetchBadChecksum = async url => {
    if (url.endsWith('SHA256SUMS.txt')) {
      return { ok: true, status: 200, text: async () => `${'0'.repeat(64)}  PaperMaster-0.9.3-win32-x64.zip\n` };
    }
    return new Response(archiveData, { status: 200, headers: { 'content-length': String(archiveData.length) } });
  };

  const failDir = path.join(tempDir, 'mismatch');
  await assert.rejects(
    downloadAndVerifyAsset({
      packageAsset,
      checksumAsset,
      downloadsDir: failDir,
      currentVersion: '0.9.2',
      fetchImpl: fetchBadChecksum,
    }),
    /SHA-256 校验失败/
  );
  const retry = overrides => downloadAndVerifyAsset({
    packageAsset, checksumAsset, downloadsDir: tempDir, currentVersion: '0.9.2', fetchImpl: fetchGood, ...overrides,
  });
  await assert.rejects(retry({ checksumAsset: null }), /缺少 SHA-256/);
  await assert.rejects(retry({ fetchImpl: async () => new Response('unavailable', { status: 503 }) }), /核对/);
  await assert.rejects(retry({ packageAsset: { ...packageAsset, size: archiveData.length + 1 } }), /校验失败/);
  await assert.rejects(retry({ packageAsset: { ...packageAsset, size: archiveData.length - 1 } }), /大小/);
  await assert.rejects(retry({ fetchImpl: async url => url.endsWith('.txt') ? fetchGood(url) :
    new Response(new ReadableStream({ start(controller) { controller.error(new Error('disconnected')); } })) }), /disconnected/);
  await assert.rejects(retry({ packageAsset: { ...packageAsset, name: '../PaperMaster-unsafe.exe' } }), /文件名/);
  await assert.rejects(retry({ packageAsset: { ...packageAsset, sha256: '0'.repeat(64) } }), /核对/);
  assert.deepEqual(await fs.readFile(downloaded.filePath), archiveData);
  assert.deepEqual((await fs.readdir(tempDir)).filter(name => name.endsWith('.part')), []);
  assert.equal((await retry({ packageAsset: { ...packageAsset, sha256: expectedSha }, checksumAsset: null })).verified, true);
  const leftovers = await fs.readdir(failDir);
  assert.deepEqual(leftovers, []);
});
