const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { existsSync } = require('node:fs');
const path = require('node:path');

const browsers = new Map([
  ['edge', 'Microsoft/Edge/Application/msedge.exe'],
  ['chrome', 'Google/Chrome/Application/chrome.exe'],
]);

function accessSettings({ browser, institution, automaticSignIn }) {
  if (!browsers.has(browser)) throw new Error('请选择 Microsoft Edge 或 Google Chrome。');
  const settings = { browser, institution: institution.trim() };
  if (automaticSignIn === true) settings.automaticSignIn = true;
  return settings;
}

function browserPath(browser) {
  const roots = [process.env.ProgramFiles, process.env['ProgramFiles(x86)'], process.env.LOCALAPPDATA];
  return roots.filter(Boolean).map(root => path.join(root, browsers.get(browser))).find(file => existsSync(file));
}

async function openIeeeXplore(browser) {
  const executable = browserPath(browser);
  if (!executable) throw new Error('未找到所选浏览器，请先安装或改用另一款浏览器。');
  const child = spawn(executable, ['https://ieeexplore.ieee.org/'], { detached: true, stdio: 'ignore' });
  await once(child, 'spawn');
  child.unref();
}

module.exports = { accessSettings, openIeeeXplore };
