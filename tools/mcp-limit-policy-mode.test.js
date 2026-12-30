'use strict';
// Unknown access-policy mode (пункт П30 аудита 30.12.2026).
// The rules file names a mode: 'none' (observe) or 'enforce' (refuse). A typo
// like 'enforced', or a file with no mode at all, used to be read as 'none', so
// a broken rule file turned into observation while the health page looked calm.
// Now such a mode is a policy fault: every call except health is refused with
// -32003, the fault is visible in health, and nothing reaches the bridge.
// Each scenario runs the real tools/mcp-limit.js in a child process with a stub
// upstream, so a pass-through is visible as a request that reached the bridge.
// Assertions, not logs: reverting the mode check turns these tests red.
// Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');

const SCRIPT = path.join(__dirname, 'mcp-limit.js');
const TOKEN = 'mode-check-caller';

function tmp() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'mcp-limit-mode-'));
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
    const seen = [];
    const s = http.createServer((req, res) => {
      const chunks = [];
      req.on('data', (c) => chunks.push(c));
      req.on('end', () => {
        seen.push({ method: req.method, url: req.url, body: Buffer.concat(chunks).toString('utf8') });
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end('{"jsonrpc":"2.0","id":1,"result":{}}');
      });
    });
    s.listen(0, '127.0.0.1', () => resolve({ server: s, port: s.address().port, seen }));
  });
}

function waitHealth(port, deadline) {
  return new Promise((resolve, reject) => {
    const tryOnce = () => {
      const req = http.get({ host: '127.0.0.1', port: port, path: '/__limit/health' }, (res) => {
        let text = '';
        res.setEncoding('utf8');
        res.on('data', (c) => { text += c; });
        res.on('end', () => resolve({ status: res.statusCode, body: text }));
      });
      req.on('error', () => {
        if (Date.now() > deadline) { reject(new Error('limiter did not start')); return; }
        setTimeout(tryOnce, 50);
      });
    };
    tryOnce();
  });
}

function call(port, token, tool, args) {
  const body = JSON.stringify({
    jsonrpc: '2.0', id: 1, method: 'tools/call',
    params: { name: tool, arguments: args || {} }
  });
  const headers = { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body) };
  if (token) { headers.Authorization = 'Bearer ' + token; }
  return new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port: port, method: 'POST', path: '/mcp', headers }, (res) => {
      let text = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { text += c; });
      res.on('end', () => resolve({ status: res.statusCode, body: text }));
    });
    req.on('error', reject);
    req.end(body);
  });
}

function start(port, upPort, dir, policyPath) {
  const env = Object.assign({}, process.env, {
    LIMIT_LISTEN: String(port),
    LIMIT_UPSTREAM_HOST: '127.0.0.1',
    LIMIT_UPSTREAM_PORT: String(upPort),
    LIMIT_MODE: 'count',
    LIMIT_POLICY: policyPath,
    LIMIT_JOURNAL: path.join(dir, 'limitguard.jsonl'),
    LIMIT_MARK_JOURNAL: path.join(dir, 'mark.jsonl'),
    LIMIT_STATE: path.join(dir, 'limit-state.json'),
    LIMIT_REG: path.join(dir, 'sessions'),
    LIMIT_DELIVERY_ATTEMPTS_DIR: path.join(dir, 'delivery-attempts'),
    LIMIT_ACCESS_JOURNAL: path.join(dir, 'access-decisions.jsonl')
  });
  return spawn(process.execPath, [SCRIPT], { env: env, stdio: 'ignore' });
}

function stop(child) {
  return new Promise((resolve) => {
    child.on('exit', () => resolve());
    child.kill();
  });
}

function decisions(dir) {
  try {
    return fs.readFileSync(path.join(dir, 'access-decisions.jsonl'), 'utf8')
      .trim().split('\n').filter(Boolean).map((l) => JSON.parse(l));
  } catch (e) { return []; }
}

function writePolicy(dir, policy) {
  const file = path.join(dir, 'access-policy.json');
  fs.writeFileSync(file, JSON.stringify(policy));
  return file;
}

async function scenario(policyPath) {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const child = start(port, up.port, dir, policyPath);
  try {
    const health = await waitHealth(port, Date.now() + 5000);
    assert.strictEqual(health.status, 200, 'health остаётся открытым при незнакомом режиме');
    const h = JSON.parse(health.body);
    assert.match(String(h.policy_fault), /policy-mode-invalid/,
      'незнакомый режим обязан быть виден в health как отказ правил');
    assert.strictEqual(h.policy_enforced, true, 'при отказе правил ограничитель работает как проверяющий');
    const r = await call(port, TOKEN, 'read', { path: '/x' });
    assert.strictEqual(r.status, 403, 'вызов при незнакомом режиме обязан быть красным');
    const answer = JSON.parse(r.body);
    assert.strictEqual(answer.error.code, -32003);
    assert.match(String(answer.error.reason), /policy-mode-invalid/);
    assert.strictEqual(up.seen.length, 0, 'запрос не должен дойти до моста');
    const rows = decisions(dir).filter((d) => d.decision === 'deny');
    assert.strictEqual(rows.length, 1);
    assert.strictEqual(rows[0].applied, true);
  } finally {
    await stop(child);
    await new Promise((resolve) => up.server.close(resolve));
  }
}

test('опечатка в режиме правил (enforced): отказ и видимый отказ правил', async () => {
  const dir = tmp();
  await scenario(writePolicy(dir, {
    version: 1, mode: 'enforced', identities: [], rules: [],
    default: { allow: false, reason: 'наблюдение' }
  }));
});

test('режим правил отсутствует: отказ и видимый отказ правил', async () => {
  const dir = tmp();
  await scenario(writePolicy(dir, {
    version: 1, identities: [], rules: [],
    default: { allow: false, reason: 'наблюдение' }
  }));
});

test('правильный режим наблюдения не даёт отказа правил', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const policy = writePolicy(dir, {
    version: 1, mode: 'none', identities: [], rules: [],
    default: { allow: false, reason: 'наблюдение' }
  });
  const child = start(port, up.port, dir, policy);
  try {
    const health = await waitHealth(port, Date.now() + 5000);
    assert.strictEqual(health.status, 200);
    const h = JSON.parse(health.body);
    assert.strictEqual(h.policy_fault, '', 'правильный режим наблюдения не должен давать отказ правил');
    assert.strictEqual(h.policy_enforced, false);
  } finally {
    await stop(child);
    await new Promise((resolve) => up.server.close(resolve));
  }
});
