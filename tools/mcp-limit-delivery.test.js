'use strict';
// Live test of the limiter journal fields: the real tools/mcp-limit.js runs in a
// child process with a stub upstream, the journal is read back from disk.
// Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');

const SCRIPT = path.join(__dirname, 'mcp-limit.js');

// Правила доступа теперь обязательны: без файла ограничитель отказывает
// (пункт П19). Этот тест проверяет не правила, поэтому даёт файл в режиме
// наблюдения: решения пишутся в журнал, но вызов не блокируется.
function nonePolicy(dir) {
  const file = path.join(dir, 'access-policy.json');
  fs.writeFileSync(file, JSON.stringify({
    version: 1, mode: 'none', identities: [], rules: [],
    default: { allow: false, reason: 'наблюдение' }
  }));
  return file;
}

function tmp() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'mcp-limit-delivery-'));
}

function freePort() {
  return new Promise((resolve) => {
    const s = http.createServer();
    s.listen(0, '127.0.0.1', () => {
      const p = s.address().port;
      s.close(() => resolve(p));
    });
  });
}

function upstream() {
  return new Promise((resolve) => {
    const s = http.createServer((req, res) => {
      req.resume();
      req.on('end', () => {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end('{"jsonrpc":"2.0","id":1,"result":{}}');
      });
    });
    s.listen(0, '127.0.0.1', () => resolve({ server: s, port: s.address().port }));
  });
}

function waitHealth(port, deadline) {
  return new Promise((resolve, reject) => {
    const tryOnce = () => {
      const req = http.get({ host: '127.0.0.1', port: port, path: '/__limit/health' }, (res) => {
        res.resume();
        resolve();
      });
      req.on('error', () => {
        if (Date.now() > deadline) { reject(new Error('limiter did not start')); return; }
        setTimeout(tryOnce, 50);
      });
    };
    tryOnce();
  });
}

function call(port, headers) {
  return new Promise((resolve, reject) => {
    const body = JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'x', arguments: {} } });
    const req = http.request({ host: '127.0.0.1', port: port, method: 'POST', path: '/mcp', headers: Object.assign({ 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body) }, headers) }, (res) => {
      res.resume();
      res.on('end', () => resolve(res.statusCode));
    });
    req.on('error', reject);
    req.end(body);
  });
}

function start(port, upPort, dir) {
  const env = Object.assign({}, process.env, {
    LIMIT_LISTEN: String(port),
    LIMIT_UPSTREAM_HOST: '127.0.0.1',
    LIMIT_UPSTREAM_PORT: String(upPort),
    LIMIT_MODE: 'count',
    LIMIT_JOURNAL: path.join(dir, 'limitguard.jsonl'),
    LIMIT_MARK_JOURNAL: path.join(dir, 'mark.jsonl'),
    LIMIT_STATE: path.join(dir, 'limit-state.json'),
    LIMIT_REG: path.join(dir, 'sessions'),
    LIMIT_DELIVERY_ATTEMPTS_DIR: path.join(dir, 'delivery-attempts'),
    LIMIT_ACCESS_JOURNAL: path.join(dir, 'access-decisions.jsonl'),
    // Файла политики нет намеренно: без него режим политики 'none', и мост не читает живую политику узла.
    // Переменную LIMIT_POLICY_MODE код не читает, поэтому её здесь нет.
    LIMIT_POLICY: nonePolicy(dir)
  });
  const child = spawn(process.execPath, [SCRIPT], { env: env, stdio: 'ignore' });
  return child;
}

function stop(child) {
  return new Promise((resolve) => {
    child.on('exit', () => resolve());
    child.kill();
  });
}

function marks(dir) {
  const file = path.join(dir, 'mark.jsonl');
  let text = '';
  try { text = fs.readFileSync(file, 'utf8'); } catch (e) { return []; }
  return text.trim().split('\n').filter(Boolean).map((l) => JSON.parse(l));
}

test('two deliveries with one request id show one key and two attempt numbers', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const child = start(port, up.port, dir);
  try {
    await waitHealth(port, Date.now() + 5000);
    assert.strictEqual(await call(port, { 'x-request-id': 'delivery-7' }), 200);
    assert.strictEqual(await call(port, { 'x-request-id': 'delivery-7' }), 200);
    const rows = marks(dir).filter((r) => r.action === 'call');
    assert.strictEqual(rows.length, 2);
    assert.strictEqual(rows[0].delivery_id, 'delivery-7');
    assert.strictEqual(rows[0].delivery_key_source, 'header');
    assert.strictEqual(rows[0].delivery_attempt, 1);
    assert.strictEqual(rows[1].delivery_id, 'delivery-7');
    assert.strictEqual(rows[1].delivery_attempt, 2);
  } finally {
    await stop(child);
    up.server.close();
  }
});

test('a delivery without a request id says the key was not given', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const child = start(port, up.port, dir);
  try {
    await waitHealth(port, Date.now() + 5000);
    assert.strictEqual(await call(port, {}), 200);
    const rows = marks(dir).filter((r) => r.action === 'call');
    assert.strictEqual(rows.length, 1);
    assert.strictEqual(rows[0].delivery_id, '');
    assert.strictEqual(rows[0].delivery_key_source, 'none');
    assert.strictEqual(rows[0].delivery_attempt, '');
  } finally {
    await stop(child);
    up.server.close();
  }
});

test('the attempt number continues after the limiter restarts', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const first = start(port, up.port, dir);
  try {
    await waitHealth(port, Date.now() + 5000);
    assert.strictEqual(await call(port, { 'x-request-id': 'delivery-9' }), 200);
  } finally {
    await stop(first);
  }
  const again = start(port, up.port, dir);
  try {
    await waitHealth(port, Date.now() + 5000);
    assert.strictEqual(await call(port, { 'x-request-id': 'delivery-9' }), 200);
    const rows = marks(dir).filter((r) => r.action === 'call');
    assert.strictEqual(rows.length, 2);
    assert.strictEqual(rows[0].delivery_attempt, 1);
    assert.strictEqual(rows[1].delivery_attempt, 2);
  } finally {
    await stop(again);
    up.server.close();
  }
});
