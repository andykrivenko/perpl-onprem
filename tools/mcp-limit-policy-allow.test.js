'use strict';
// Live test of the bridge policy on allowed calls: the real tools/mcp-limit.js
// runs in a child process with the policy enforced, and a stub upstream counts
// what reaches it. This is scenario b3 of the behavioral stand (group b), the
// control against a stand that is always green: a call that the rules allow
// must pass, the upstream must receive it, and the refusal journal must stay
// empty, so "denied by default" cannot quietly turn into "denied always".
// Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');

const SCRIPT = path.join(__dirname, 'mcp-limit.js');
const policy = require('./bridge-policy.js');

const TOKEN = 'stand-b3-registered-caller';

function tmp() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'mcp-limit-policy-allow-'));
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

function policyFile(dir) {
  const fp = policy.fingerprint(TOKEN);
  const doc = {
    version: 1,
    identities: { },
    rules: [{ level: 'author', tool: 'read', object: '/x', allow: true }]
  };
  doc.identities[fp] = { name: 'stand-caller', level: 'author' };
  const file = path.join(dir, 'bridge-policy.json');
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
    LIMIT_POLICY_MODE: 'enforce',
    LIMIT_POLICY: policyFile(dir),
    LIMIT_POLICY_JOURNAL: path.join(dir, 'policy-denials.jsonl'),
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
  try { return fs.readFileSync(path.join(dir, 'policy-denials.jsonl'), 'utf8'); } catch (e) { return ''; }
}

test('an allowed call passes with the rules enforced and leaves no refusal record', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const child = start(port, up.port, dir);
  try {
    await waitHealth(port, Date.now() + 5000);
    const r = await call(port, TOKEN, 'read', { path: '/x' });
    assert.strictEqual(r.status, 200);
    assert.strictEqual(up.seen.length, 1);
    assert.strictEqual(up.seen[0].method, 'POST');
    assert.strictEqual(up.seen[0].body, r.sent);
    assert.strictEqual(refusalText(dir), '');
  } finally {
    await stop(child);
    await new Promise((resolve) => up.server.close(resolve));
  }
});

test('repeated allowed calls stay out of the refusal journal', async () => {
  const dir = tmp();
  const up = await upstream();
  const port = await freePort();
  const child = start(port, up.port, dir);
  try {
    await waitHealth(port, Date.now() + 5000);
    assert.strictEqual((await call(port, TOKEN, 'read', { path: '/x' })).status, 200);
    assert.strictEqual((await call(port, TOKEN, 'read', { path: '/x' })).status, 200);
    assert.strictEqual(up.seen.length, 2);
    assert.strictEqual(refusalText(dir), '');
  } finally {
    await stop(child);
    await new Promise((resolve) => up.server.close(resolve));
  }
});
