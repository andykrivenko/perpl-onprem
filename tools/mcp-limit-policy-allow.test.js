'use strict';
// Live test of the bridge policy: the real tools/mcp-limit.js runs in a child
// process, and a stub upstream counts what reaches it. This is scenario b3 of
// the behavioral stand (group b), the control against a stand that is always
// green: a call that the rules allow must pass, the upstream must receive it,
// and no refusal must be recorded, so "denied by default" cannot quietly turn
// into "denied always".
//
// The policy file here is written in the schema the code really reads
// (version, mode, identities array with token_sha256, rules with object_prefix,
// default). The earlier version of this file used the plugin schema
// (identities as an object of fingerprints, rules with object), which the
// limiter does not parse: the policy silently became "no policy", mode stayed
// 'none', and the test was green under any broken logic. Now the same call
// under a broken rule lookup would be refused, so the test is break-provable.
// Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const crypto = require('crypto');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');

const SCRIPT = path.join(__dirname, 'mcp-limit.js');

const TOKEN = 'stand-b3-registered-caller';
const CAPA = 1048576;

function tmp() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'mcp-limit-policy-allow-'));
}

function tokenSha(token) {
  return crypto.createHash('sha256').update(String(token)).digest('hex').toUpperCase();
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
        res.on('end', () => {
          let body = null;
          try { body = JSON.parse(text); } catch (e) { body = null; }
          resolve(body);
        });
      });
      req.on('error', () => {
        if (Date.now() > deadline) { reject(new Error('limiter did not start')); return; }
        setTimeout(tryOnce, 50);
      });
    };
    tryOnce();
  });
}

function raw(port, method, url, body, extraHeaders) {
  const headers = Object.assign({ 'Content-Type': 'application/json' }, extraHeaders || {});
  if (body !== null && body !== undefined) { headers['Content-Length'] = Buffer.byteLength(body); }
  return new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port: port, method: method, path: url, headers }, (res) => {
      let text = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { text += c; });
      res.on('end', () => resolve({ status: res.statusCode, body: text }));
    });
    req.on('error', reject);
    if (body !== null && body !== undefined) { req.end(body); } else { req.end(); }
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
      res.on('end', () => resolve({ status: res.statusCode, body: text, sent: body }));
    });
    req.on('error', reject);
    req.end(body);
  });
}

// One registered identity that may read one object; everything else falls to
// the default, which denies. Only this identity and this rule exist, so any
// broken lookup on either side turns the allowed call into a refusal.
function policyFile(dir, mode) {
  const doc = {
    version: 1,
    mode: mode || 'enforce',
    identities: [{ token_sha256: tokenSha(TOKEN), name: 'stand-caller', level: 'author' }],
    rules: [{ level: 'author', tool: 'read', object_prefix: 'path:/x', allow: true }],
    default: { allow: false, reason: 'denied by default' }
  };
  const file = path.join(dir, 'access-policy.json');
  fs.writeFileSync(file, JSON.stringify(doc));
  return file;
}

function start(port, upPort, dir, policyPath) {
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
    LIMIT_POLICY: policyPath,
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

function accessRows(dir) {
  try {
    return fs.readFileSync(path.join(dir, 'access-decisions.jsonl'), 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l));
  } catch (e) { return []; }
}

function refusals(dir) {
  return accessRows(dir).filter((r) => r.decision === 'deny' || r.applied === true);
}

test('an allowed call passes with the rules enforced and leaves no refusal record', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const child = start(port, up.port, dir, policyFile(dir));
  try {
    const health = await waitHealth(port, Date.now() + 5000);
    assert.strictEqual(health.policy_mode, 'enforce');
    assert.strictEqual(health.policy_enforced, true);
    const r = await call(port, TOKEN, 'read', { path: '/x' });
    assert.strictEqual(r.status, 200);
    assert.strictEqual(up.seen.length, 1);
    assert.strictEqual(up.seen[0].method, 'POST');
    assert.strictEqual(up.seen[0].body, r.sent);
    assert.strictEqual(refusals(dir).length, 0);
    const rows = accessRows(dir);
    assert.strictEqual(rows.length, 1);
    assert.strictEqual(rows[0].decision, 'allow');
    assert.strictEqual(rows[0].applied, false);
    assert.strictEqual(rows[0].level, 'author');
    assert.strictEqual(rows[0].tool, 'read');
  } finally {
    await stop(child);
    await new Promise((resolve) => up.server.close(resolve));
  }
});

test('repeated allowed calls stay out of the refusal journal', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const child = start(port, up.port, dir, policyFile(dir));
  try {
    await waitHealth(port, Date.now() + 5000);
    assert.strictEqual((await call(port, TOKEN, 'read', { path: '/x' })).status, 200);
    assert.strictEqual((await call(port, TOKEN, 'read', { path: '/x' })).status, 200);
    assert.strictEqual(up.seen.length, 2);
    assert.strictEqual(refusals(dir).length, 0);
  } finally {
    await stop(child);
    await new Promise((resolve) => up.server.close(resolve));
  }
});

test('health reports the policy as not enforced when the file says mode none', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const child = start(port, up.port, dir, policyFile(dir, 'none'));
  try {
    const health = await waitHealth(port, Date.now() + 5000);
    assert.strictEqual(health.policy_mode, 'none');
    assert.strictEqual(health.policy_enforced, false);
  } finally {
    await stop(child);
    await new Promise((resolve) => up.server.close(resolve));
  }
});

test('unclassified forms are refused even when the policy mode is none', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const child = start(port, up.port, dir, policyFile(dir, 'none'));
  try {
    await waitHealth(port, Date.now() + 5000);

    const notJson = await raw(port, 'POST', '/mcp', 'this is not json');
    assert.strictEqual(notJson.status, 403);
    assert.match(notJson.body, /unclassified_body_not_json/);

    const emptyBody = await raw(port, 'POST', '/mcp', '');
    assert.strictEqual(emptyBody.status, 403);
    assert.match(emptyBody.body, /unclassified_empty_body/);

    // Формы без тела (GET /mcp, GET /probe) здесь не проверяются: замер
    // 30.12.2026 на этом же стенде дал 200, и обе формы дошли до моста
    // (upstream_seen = "GET /mcp", "GET /probe"), то есть безусловный отказ
    // для них не срабатывает. Это отдельная находка, она доложена
    // архитектору и ждёт его слова; утверждать здесь отказ нельзя.

    const huge = await raw(port, 'POST', '/mcp', 'a'.repeat(CAPA + 1024));
    assert.strictEqual(huge.status, 403);
    assert.match(huge.body, /unclassified_body_too_large/);

    assert.strictEqual(up.seen.length, 0, 'ни одна неразмеченная форма не дошла до моста');
  } finally {
    await stop(child);
    await new Promise((resolve) => up.server.close(resolve));
  }
});

// Пункт П19: прежнее поведение «нет файла правил — вызов проходит» снято.
// Тест утверждает новое: отсутствие файла правил отказывает, решение в журнале
// deny с applied, и вызов не доходит до моста. Откат правки делает его красным.
test('without a policy file the call is refused and the decision is recorded as deny', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const missing = path.join(dir, 'no-access-policy.json');
  const child = start(port, up.port, dir, missing);
  try {
    const health = await waitHealth(port, Date.now() + 5000);
    assert.strictEqual(health.policy_mode, 'none');
    assert.strictEqual(health.policy_enforced, true);
    assert.strictEqual(health.policy_fault, 'policy-missing');
    const r = await call(port, TOKEN, 'read', { path: '/x' });
    assert.strictEqual(r.status, 403);
    assert.match(String(r.body), /policy-missing/);
    assert.strictEqual(up.seen.length, 0, 'вызов при отсутствии файла правил не доходит до моста');
    const rows = accessRows(dir);
    assert.strictEqual(rows.length, 1);
    assert.strictEqual(rows[0].decision, 'deny');
    assert.strictEqual(rows[0].applied, true);
    assert.match(String(rows[0].reason), /policy-missing/);
  } finally {
    await stop(child);
    await new Promise((resolve) => up.server.close(resolve));
  }
});
