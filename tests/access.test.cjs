const assert = require('node:assert/strict');
const test = require('node:test');
const { accessSettings } = require('../electron/access.cjs');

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

test('manual sign-in opens only the publisher address in the normal browser profile', async t => {
  const { EventEmitter } = require('node:events');
  const child = Object.assign(new EventEmitter(), { unref() {} });
  const spawn = t.mock.method(require('node:child_process'), 'spawn', () => {
    process.nextTick(() => child.emit('spawn'));
    return child;
  });
  t.mock.method(require('node:fs'), 'existsSync', () => true);
  t.mock.property(process, 'env', { ...process.env, ProgramFiles: 'Programs' });
  delete require.cache[require.resolve('../electron/access.cjs')];
  const { openIeeeXplore } = require('../electron/access.cjs');
  for (const browser of ['chrome', 'edge']) await openIeeeXplore(browser);
  for (const call of spawn.mock.calls) assert.deepEqual(call.arguments[1], ['https://ieeexplore.ieee.org/']);
});
