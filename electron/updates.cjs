const crypto = require('node:crypto');
const fs = require('node:fs');
const fsp = require('node:fs/promises');
const path = require('node:path');
const { Readable } = require('node:stream');

const DEFAULT_REPOSITORY = 'wyz0903/PaperMaster';
const VERSION_PATTERN = /^[vV]?(\d+(?:\.\d+)*)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$/;
const CHECKSUM_LINE = /^([0-9a-fA-F]{64})\s+\*?(.+)$/;

function parseVersion(value) {
  if (typeof value !== 'string') throw new Error(`Invalid version: ${value}`);
  const match = VERSION_PATTERN.exec(value.trim());
  if (!match) throw new Error(`Invalid Semantic Versioning string: ${value}`);
  const core = match[1].split('.').map(part => Number.parseInt(part, 10));
  const prerelease = match[2]
    ? match[2].split('.').map(part => {
        if (!part) throw new Error(`Invalid pre-release identifier: ${value}`);
        return /^\d+$/.test(part) ? [0, Number.parseInt(part, 10)] : [1, part];
      })
    : [];
  return { core, prerelease };
}

function compareVersions(left, right) {
  const a = parseVersion(left);
  const b = parseVersion(right);
  const length = Math.max(a.core.length, b.core.length);
  for (let index = 0; index < length; index++) {
    const leftPart = a.core[index] || 0;
    const rightPart = b.core[index] || 0;
    if (leftPart !== rightPart) return leftPart < rightPart ? -1 : 1;
  }
  if (!a.prerelease.length && !b.prerelease.length) return 0;
  if (!a.prerelease.length) return 1;
  if (!b.prerelease.length) return -1;
  const preLength = Math.min(a.prerelease.length, b.prerelease.length);
  for (let index = 0; index < preLength; index++) {
    const [leftType, leftValue] = a.prerelease[index];
    const [rightType, rightValue] = b.prerelease[index];
    if (leftType !== rightType) return leftType < rightType ? -1 : 1;
    if (leftValue !== rightValue) return leftValue < rightValue ? -1 : 1;
  }
  if (a.prerelease.length !== b.prerelease.length) {
    return a.prerelease.length < b.prerelease.length ? -1 : 1;
  }
  return 0;
}

function isNewerVersion(current, candidate) {
  return compareVersions(candidate, current) > 0;
}

function normalizeVersion(value) {
  const text = String(value || '').trim();
  return /^[vV]\d/.test(text) ? text.slice(1) : text;
}

function isAllowedGitHubUrl(rawUrl) {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== 'https:') return false;
    const host = parsed.hostname.toLowerCase();
    return host === 'github.com' || host === 'api.github.com' || host.endsWith('.githubusercontent.com');
  } catch {
    return false;
  }
}

function selectReleaseAssets(rawAssets) {
  const assets = (Array.isArray(rawAssets) ? rawAssets : [])
    .filter(item => item && typeof item === 'object' && typeof item.name === 'string' && typeof item.browser_download_url === 'string')
    .map(item => ({
      name: item.name,
      downloadUrl: item.browser_download_url,
      size: Number(item.size || 0),
    }));
  const packageAsset = assets.find(asset => /setup.*\.exe$/i.test(asset.name))
    || assets.find(asset => /win.*x64.*\.exe$/i.test(asset.name))
    || assets.find(asset => /\.exe$/i.test(asset.name))
    || assets.find(asset => /win32.*x64.*\.zip$/i.test(asset.name))
    || assets.find(asset => /\.zip$/i.test(asset.name))
    || null;
  const checksumAsset = assets.find(asset => asset.name.toLowerCase() === 'sha256sums.txt') || null;
  return { packageAsset, checksumAsset };
}

function excerptNotes(notes, maxLength = 1200) {
  const cleaned = String(notes || '').replace(/\r\n/g, '\n').trim();
  if (cleaned.length <= maxLength) return cleaned;
  return cleaned.slice(0, maxLength).trimEnd() + '\n…';
}

function parseChecksumFile(text, targetFileName) {
  const expectedName = path.basename(targetFileName).toLowerCase();
  for (const rawLine of String(text || '').split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line) continue;
    const match = CHECKSUM_LINE.exec(line);
    if (!match) continue;
    const fileName = path.basename(match[2].trim()).toLowerCase();
    if (fileName === expectedName) return match[1].toLowerCase();
  }
  return null;
}

function parseReleasePayload(payload, currentVersion, repo = DEFAULT_REPOSITORY) {
  if (!payload || typeof payload !== 'object') {
    throw new Error('GitHub 返回的发布信息格式无效。');
  }
  const latestVersion = normalizeVersion(payload.tag_name || payload.name || '');
  if (!latestVersion) {
    throw new Error('最新 GitHub 发布缺少版本号。');
  }
  const releaseUrl = typeof payload.html_url === 'string' && isAllowedGitHubUrl(payload.html_url)
    ? payload.html_url
    : `https://github.com/${repo}/releases`;
  const { packageAsset, checksumAsset } = selectReleaseAssets(payload.assets);
  return {
    repo,
    currentVersion,
    latestVersion,
    updateAvailable: isNewerVersion(currentVersion, latestVersion),
    releaseUrl,
    publishedAt: typeof payload.published_at === 'string' ? payload.published_at : '',
    notesExcerpt: excerptNotes(payload.body),
    packageAsset,
    checksumAsset,
  };
}

async function fetchWithTimeout(fetchImpl, url, options, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetchImpl(url, { ...options, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function checkForUpdates({ currentVersion, repo = DEFAULT_REPOSITORY, timeoutMs = 8000, fetchImpl = fetch }) {
  const url = `https://api.github.com/repos/${repo}/releases/latest`;
  let response;
  try {
    response = await fetchWithTimeout(fetchImpl, url, {
      headers: {
        'User-Agent': `PaperMaster/${currentVersion}`,
        Accept: 'application/vnd.github+json',
      },
    }, timeoutMs);
  } catch (error) {
    if (error && error.name === 'AbortError') {
      throw new Error('检查更新超时，请检查网络连接或代理设置。');
    }
    throw new Error('无法连接 GitHub 检查更新，请检查网络连接或代理设置。');
  }
  if (response.status === 404) {
    throw new Error('仓库尚未发布可用版本。');
  }
  if (response.status === 403 || response.status === 429) {
    throw new Error('GitHub 接口请求受限，请稍后再试。');
  }
  if (!response.ok) {
    throw new Error(`检查更新失败（状态码 ${response.status}）。`);
  }
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error('无法解析 GitHub 返回的发布信息。');
  }
  return parseReleasePayload(payload, currentVersion, repo);
}

function safeAssetName(name) {
  const base = path.basename(String(name || ''));
  if (!base || base !== name || base === '.' || base === '..') {
    throw new Error('更新包文件名无效。');
  }
  return base;
}

async function downloadAndVerifyAsset({
  packageAsset,
  checksumAsset = null,
  downloadsDir,
  currentVersion,
  fetchImpl = fetch,
  onProgress,
}) {
  if (!packageAsset || !isAllowedGitHubUrl(packageAsset.downloadUrl)) {
    throw new Error('未找到有效的更新包下载地址。');
  }
  const fileName = safeAssetName(packageAsset.name);
  await fsp.mkdir(downloadsDir, { recursive: true });
  const finalPath = path.join(downloadsDir, fileName);
  const partPath = path.join(downloadsDir, `${fileName}.${process.pid}.${Date.now()}.part`);
  const headers = { 'User-Agent': `PaperMaster/${currentVersion}` };

  let response;
  try {
    response = await fetchImpl(packageAsset.downloadUrl, { headers });
  } catch {
    throw new Error('下载更新包失败，请检查网络连接或代理设置。');
  }
  if (!response.ok || !response.body) {
    throw new Error(`下载更新包失败（状态码 ${response.status}）。`);
  }

  const total = Number(response.headers?.get?.('content-length') || packageAsset.size || 0);
  const hash = crypto.createHash('sha256');
  let received = 0;

  try {
    const writer = fs.createWriteStream(partPath);
    const reader = Readable.fromWeb(response.body);
    await new Promise((resolve, reject) => {
      reader.on('data', chunk => {
        const buffer = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
        hash.update(buffer);
        received += buffer.length;
        if (onProgress) onProgress({ received, total });
      });
      reader.on('error', reject);
      writer.on('error', reject);
      writer.on('finish', resolve);
      reader.pipe(writer);
    });

    const sha256 = hash.digest('hex');
    let verified = false;
    if (checksumAsset && isAllowedGitHubUrl(checksumAsset.downloadUrl)) {
      const checksumResponse = await fetchWithTimeout(fetchImpl, checksumAsset.downloadUrl, { headers }, 15000);
      if (checksumResponse.ok) {
        const expected = parseChecksumFile(await checksumResponse.text(), fileName);
        if (expected) {
          if (expected !== sha256) {
            throw new Error('更新包 SHA-256 校验失败，已删除损坏文件。');
          }
          verified = true;
        }
      }
    }

    await fsp.rm(finalPath, { force: true }).catch(() => {});
    await fsp.rename(partPath, finalPath);
    return { filePath: finalPath, fileName, sha256, verified };
  } catch (error) {
    await fsp.rm(partPath, { force: true }).catch(() => {});
    throw error;
  }
}

module.exports = {
  DEFAULT_REPOSITORY,
  checkForUpdates,
  compareVersions,
  downloadAndVerifyAsset,
  excerptNotes,
  isAllowedGitHubUrl,
  isNewerVersion,
  normalizeVersion,
  parseChecksumFile,
  parseReleasePayload,
  parseVersion,
  selectReleaseAssets,
};
