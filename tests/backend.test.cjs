const assert = require('node:assert/strict');
const { once } = require('node:events');
const test = require('node:test');
const { Backend } = require('../electron/backend.cjs');

const echoServer = `
  const readline = require('node:readline');
  readline.createInterface({ input: process.stdin }).on('line', line => {
    const request = JSON.parse(line);
    const response = request.operation === 'fail'
      ? { id: request.id, error: 'Rejected operation' }
      : { id: request.id, result: request.arguments.value };
    setTimeout(() => process.stdout.write(JSON.stringify(response) + '\\n'), request.arguments.delay || 0);
  });
`;

function createBackend(t, program = echoServer) {
  const backend = new Backend(process.execPath, ['-e', program]);
  t.after(() => {
    if (!backend.process.stdin.destroyed && !backend.process.stdin.writableEnded) backend.close();
  });
  return backend;
}

test('correlates concurrent requests whose responses arrive in a different order', { timeout: 5000 }, async t => {
  const backend = createBackend(t);
  const responses = await Promise.all([
    backend.request('echo', { value: 'First request', delay: 60 }),
    backend.request('echo', { value: 'Second request', delay: 5 }),
    backend.request('echo', { value: 'Third request', delay: 30 }),
  ]);
  assert.deepEqual(responses, ['First request', 'Second request', 'Third request']);
  assert.equal(backend.pending.size, 0);
});

test('preserves Unicode when a response is split inside a multibyte character', { timeout: 5000 }, async t => {
  const backend = createBackend(t, `
    const readline = require('node:readline');
    readline.createInterface({ input: process.stdin }).on('line', line => {
      const request = JSON.parse(line);
      const data = Buffer.from(JSON.stringify({ id: request.id, result: request.arguments.value }) + '\\n');
      const split = data.indexOf(Buffer.from('接触')) + 1;
      process.stdout.write(data.subarray(0, split));
      setTimeout(() => process.stdout.write(data.subarray(split)), 15);
    });
  `);
  const text = 'Source: 接触控制\nOriginal evidence';
  assert.equal(await backend.request('echo', { value: text }), text);
});

test('a rejected operation does not reject unrelated requests or close the connection', { timeout: 5000 }, async t => {
  const backend = createBackend(t);
  const failure = assert.rejects(backend.request('fail', { delay: 5 }), /Rejected operation/);
  const value = backend.request('echo', { value: 'Still available', delay: 10 });
  await failure;
  assert.equal(await value, 'Still available');
  assert.equal(backend.closed, false);
});

test('rejects every pending request when the database subprocess exits unexpectedly', { timeout: 5000 }, async t => {
  const backend = createBackend(t, `
    const readline = require('node:readline');
    readline.createInterface({ input: process.stdin }).once('line', () => setTimeout(() => process.exit(17), 15));
  `);
  const outcomes = await Promise.allSettled([backend.request('first'), backend.request('second')]);
  assert.ok(outcomes.every(outcome => outcome.status === 'rejected' && /17/.test(outcome.reason.message)));
  assert.equal(backend.pending.size, 0);
  await assert.rejects(backend.request('later'), /closed/);
});

test('consumes a final response buffered before subprocess exit', { timeout: 5000 }, async t => {
  const backend = createBackend(t, `
    const readline = require('node:readline');
    readline.createInterface({ input: process.stdin }).once('line', line => {
      const request = JSON.parse(line);
      process.stdout.write(JSON.stringify({ id: request.id, result: 'Final response' }) + '\\n', () => process.exit(0));
    });
  `);
  backend.process.stdout.pause();
  const outcome = backend.request('final').then(value => ({ value }), error => ({ error }));
  await once(backend.process, 'exit');
  backend.process.stdout.resume();
  const result = await outcome;
  assert.equal(result.value, 'Final response', result.error?.message);
});
