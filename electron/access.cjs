const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { existsSync, statSync } = require('node:fs');
const path = require('node:path');
const platforms = require('../browser/extension/platforms.json');
const edgeStore = 'https://microsoftedge.microsoft.com/addons/detail/papermaster/imadcnobafkadobmeccflnndmbhcfann';
const defaultPlatform = 'ieeexplore.ieee.org';
const university = 'Zhejiang University of Technology';
const universityId = 'https://idp.zjut.edu.cn/idp/shibboleth';

const browsers = new Map([
  ['edge', 'Microsoft/Edge/Application/msedge.exe'],
  ['chrome', 'Google/Chrome/Application/chrome.exe'],
]);

function isZjut(institution) {
  return [university.toLowerCase(), '浙江工业大学'].includes(institution.trim().toLowerCase());
}

function accessSettings({ browser, institution, automaticSignIn, platform, entityId }) {
  if (!browsers.has(browser)) throw new Error('请选择 Microsoft Edge 或 Google Chrome。');
  const settings = { browser, institution: institution.trim() };
  if (platform) {
    if (!Object.hasOwn(platforms, platform)) throw new Error('请选择受支持的出版平台。');
    settings.platform = platform;
  }
  if (!isZjut(institution) && entityId?.trim()) {
    if (!/^https:\/\/[a-z0-9.-]+\.[a-z]{2,}(?:\/[a-z0-9_./~-]*)?$/i.test(entityId.trim()))
      throw new Error('请填写学校图书馆提供的机构标识，不要填带参数的登录网址。');
    settings.entityId = entityId.trim();
  }
  if (automaticSignIn === true) {
    if (!settings.entityId && !isZjut(institution)) throw new Error('请先填写机构标识，或选择浙江工业大学。');
    settings.automaticSignIn = true;
  }
  return settings;
}

function browserPath(browser) {
  const roots = [process.env.ProgramFiles, process.env['ProgramFiles(x86)'], process.env.LOCALAPPDATA];
  return roots.filter(Boolean).map(root => path.join(root, browsers.get(browser))).find(file => existsSync(file));
}

function platformAddress({ platform = defaultPlatform, institution, entityId }) {
  if (!Object.hasOwn(platforms, platform)) throw new Error('请选择受支持的出版平台。');
  const entity = isZjut(institution) ? universityId : entityId;
  const login = platforms[platform].login;
  return entity && login ? login.replace('{entity}', encodeURIComponent(entity)) : 'https://' + platform + '/';
}

async function openBrowser(browser, url) {
  const executable = browserPath(browser);
  if (!executable) throw new Error('未找到所选浏览器，请先安装或改用另一款浏览器。');
  const child = spawn(executable, [url], { detached: true, stdio: 'ignore' });
  await once(child, 'spawn');
  child.unref();
}

function openPlatform(settings) {
  return openBrowser(settings.browser, platformAddress(settings));
}

function connectionStatus(browser) {
  const directory = path.join(process.env.LOCALAPPDATA, 'PaperMaster');
  const last = statSync(path.join(directory, browser + '.connected'), { throwIfNoEntry: false });
  if (last && Date.now() - last.mtimeMs < 10000) return '扩展已连接。请在所选浏览器中登录出版平台。';
  if (!existsSync(path.join(directory, 'browser-host', 'host.json')))
    return '尚未安装浏览器组件。仅使用公开全文时可跳过。';
  return '未检测到连接。请在当前浏览器个人资料中启用扩展，等待几秒后重新检测。';
}

async function setupAccess(directory, action, settings) {
  if (action === 'check') return connectionStatus(settings.browser);
  if (action === 'store') {
    if (settings.browser !== 'edge') throw new Error('请先选择 Microsoft Edge。');
    await openBrowser('edge', edgeStore);
    return '请在商店中点击“获取”并添加扩展。已安装时请确认扩展已启用，然后检测连接并保存。';
  }
  const executable = path.join(directory, 'PaperMasterBrowser', 'PaperMasterBrowser.exe');
  if (!existsSync(executable)) throw new Error('未找到浏览器组件，请安装完整版 PaperMaster。');
  const install = action === 'install';
  if (!install && (action !== 'account' || !isZjut(settings.institution)))
    throw new Error('仅浙江工业大学支持保存学校账号。');
  const args = install ? ['--install', settings.browser] : ['--save-school-account'];
  const child = spawn(executable, args, { windowsHide: true, stdio: 'ignore' });
  const [code] = await once(child, 'exit');
  if (!install && code === 2) return '已取消，原有账号未改动。';
  if (code !== 0) throw new Error(install ? '安装失败，请完全退出浏览器后重试。' : '保存失败，请检查 Windows 凭据管理器。');
  if (install && settings.browser === 'edge')
    return '本地组件已安装。请从 Edge 商店添加扩展，再检测连接并保存。已安装本地版时，请只启用商店版。';
  return install ? '本地组件已安装，扩展尚需在浏览器中启用。请在 ' + settings.browser + '://extensions 打开开发人员模式，选择“加载解压缩的扩展”，再选择 ' +
    path.join(process.env.LOCALAPPDATA, 'PaperMaster', 'extension') + '。已有扩展请点“重新加载”。' :
    '账号已存入 Windows 凭据管理器。请勾选自动登录并保存设置。';
}

module.exports = { accessSettings, platforms, openPlatform, platformAddress, setupAccess };
