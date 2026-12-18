const fs = require('node:fs/promises');
const path = require('node:path');
const { existsSync } = require('node:fs');

async function main() {
  const { packager } = await import('@electron/packager');
  const root = path.resolve(__dirname, '..');
  const stage = path.join(root, '.build', 'electron-app');
  const source = require('../package.json');
  await fs.mkdir(stage, { recursive: true });
  await fs.cp(path.join(root, 'electron'), path.join(stage, 'electron'), { recursive: true });
  if (existsSync(path.join(root, 'assets'))) {
    await fs.cp(path.join(root, 'assets'), path.join(stage, 'assets'), { recursive: true });
  }
  await fs.writeFile(path.join(stage, 'package.json'), JSON.stringify({
    name: source.name, productName: source.productName, version: source.version,
    description: source.description, author: source.author, main: source.main,
  }, null, 2));
  const outputs = await packager({
    dir: stage, name: 'PaperMaster', platform: 'win32', arch: 'x64',
    icon: existsSync(path.join(root, 'assets', 'icon.ico')) ? path.join(root, 'assets', 'icon.ico') : undefined,
    electronVersion: source.devDependencies.electron,
    electronZipDir: existsSync(path.join(root, '.build', `electron-v${source.devDependencies.electron}-win32-x64.zip`)) ? path.join(root, '.build') : undefined,
    out: path.join(root, 'dist', source.version), overwrite: true, asar: true,
    extraResource: [path.join(root, 'build', 'backend', 'papermaster-agent'), path.join(root, 'dist', 'papermaster.skill')],
    appVersion: source.version,
    win32metadata: { ProductName: 'PaperMaster', FileDescription: 'PaperMaster literature database' },
  });
  console.log(outputs.join('\n'));
}

main().catch(error => { console.error(error); process.exitCode = 1; });
