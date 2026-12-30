'use strict';
// Live test of the bridge policy on refusals: the real tools/mcp-limit.js runs
// in a child process with the policy enforced, and a stub upstream counts what
// reaches it. This is scenario b1 of the behavioral stand (group b): a call
// outside the rules must be refused before forwarding, so the caller gets 403
// with a reason, the upstream sees nothing, and the refusal journal names the
// caller by token fingerprint without ever holding the token value.
// Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');

const SCRIPT = path.join(__dirname, 'mcp-limit.js');
const crypto = require('crypto');

const TOKEN = 'stand-b1-registered-caller';
const UNKNOWN = 'stand-b1-unregistered-caller';

// The limiter names a caller only by the first 16 hex characters of the token
// hash: the policy document holds the same value in full.
function tokenFp(t) { return crypto.createHash('sha256').update(String(t)).digest('hex').slice(0, 16); }
function tokenSha(t) { return crypto.createHash('sha256').update(String(t)).digest('hex').toUpperCase(); }

function tmp() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'mcp-limit-policy-refusal-'));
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

// The stub remembers every request that reached it: the count is the proof
// that a refused call never went upstream.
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

// One registered identity that may read one object: every other tool, object
// or token has no rule and must be refused by default.
function policyFile(dir) {
  const doc = {
    version: 1,
    mode: 'enforce',
    identities: [{ token_sha256: tokenSha(TOKEN), name: 'stand-caller', level: 'author' }],
    rules: [{ level: 'author', tool: 'read', object_prefix: 'path:/x', allow: true }],
    default: { allow: false, reason: 'denied by default' }
  };
  const file = path.join(dir, 'access-policy.json');
  fs.writeFileSync(file, JSON.stringify(doc));
  return file;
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
    LIMIT_POLICY: policyFile(dir),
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

function refusalText(dir) {
  try { return fs.readFileSync(path.join(dir, 'access-decisions.jsonl'), 'utf8'); } catch (e) { return ''; }
}

function refusals(dir) {
  return refusalText(dir).trim().split('\n').filter(Boolean).map((l) => JSON.parse(l)).filter((r) => r.decision === 'deny');
}

test('a token with no identity is refused before forwarding and named only by fingerprint', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const child = start(port, up.port, dir);
  try {
    await waitHealth(port, Date.now() + 5000);
    const r = await call(port, UNKNOWN, 'read', { path: '/x' });
    assert.strictEqual(r.status, 403);
    const answer = JSON.parse(r.body);
    assert.strictEqual(answer.error.code, -32003);
    assert.strictEqual(answer.error.message, 'forbidden by access policy');
    assert.match(String(answer.error.reason), /denied by default/);
    assert.strictEqual(up.seen.length, 0);
    const rows = refusals(dir);
    assert.strictEqual(rows.length, 1);
    assert.strictEqual(rows[0].decision, 'deny');
    assert.strictEqual(rows[0].applied, true);
    assert.strictEqual(rows[0].level, 'unmapped');
    assert.strictEqual(rows[0].token_fp, tokenFp(UNKNOWN));
    assert.ok(refusalText(dir).indexOf(UNKNOWN) < 0);
    assert.ok(String(answer.error.reason).indexOf(UNKNOWN) < 0);
  } finally {
    await stop(child);
    await new Promise((resolve) => up.server.close(resolve));
  }
});

test('a tool with no matching rule is refused by default with zero effects', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const child = start(port, up.port, dir);
  try {
    await waitHealth(port, Date.now() + 5000);
    const r = await call(port, TOKEN, 'write', { path: '/x' });
    assert.strictEqual(r.status, 403);
    const answer = JSON.parse(r.body);
    assert.strictEqual(answer.error.code, -32003);
    assert.match(String(answer.error.reason), /denied by default/);
    assert.strictEqual(up.seen.length, 0);
    const rows = refusals(dir);
    assert.strictEqual(rows.length, 1);
    assert.strictEqual(rows[0].decision, 'deny');
    assert.strictEqual(rows[0].tool, 'write');
    assert.strictEqual(rows[0].object, 'path:/x');
    assert.strictEqual(rows[0].level, 'author');
    assert.strictEqual(rows[0].token_fp, tokenFp(TOKEN));
    assert.ok(refusalText(dir).indexOf(TOKEN) < 0);
  } finally {
    await stop(child);
    await new Promise((resolve) => up.server.close(resolve));
  }
});
