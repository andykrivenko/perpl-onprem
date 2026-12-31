'use strict';
// Live test of the duplicate protection in tools/mcp-limit.js: the real limiter
// runs in a child process against a stub upstream that answers slowly, so two
// calls really overlap. Facts behind the cases are in the defect record of
// docs/perpl-bridge-limits-plan.md: one connector token for all sessions, and
// opencode_ask repeats of one source produced 53 duplicate_inflight and 11
// duplicate_replay records on 31.12.2026.
// Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');

const SCRIPT = path.join(__dirname, 'mcp-limit.js');

// The rules file is mandatory: without it the limiter refuses every call. These
// cases test duplicate protection, so the file is given in watch mode: decisions
// are recorded, calls are not blocked.
function nonePolicy(dir) {
  const file = path.join(dir, 'access-policy.json');
  fs.writeFileSync(file, JSON.stringify({
    version: 1, mode: 'none', identities: [], rules: [],
    default: { allow: false, reason: 'наблюдение' }
  }));
  return file;
}

function tmp() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mcp-limit-dedupe-'));
  // The limiter keeps the session register in sessions/ and writes its decisions
  // into sessions/../ops: both directories must exist, otherwise the record is
  // dropped silently and the checks below would pass on an empty journal.
  fs.mkdirSync(path.join(dir, 'sessions'), { recursive: true });
  fs.mkdirSync(path.join(dir, 'ops'), { recursive: true });
  return dir;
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

// Slow upstream: the answer comes after a delay, so a second call arrives while
// the first one is still in flight. Every hit is counted to tell replay from a
// fresh delivery.
function slowUpstream(delayMs) {
  const hits = [];
  return new Promise((resolve) => {
    const s = http.createServer((req, res) => {
      let body = '';
      req.on('data', (c) => { body += c.toString('utf8'); });
      req.on('end', () => {
        hits.push(body);
        setTimeout(() => {
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end('{"jsonrpc":"2.0","id":null,"result":{"ok":true}}');
        }, delayMs);
      });
    });
    s.listen(0, '127.0.0.1', () => resolve({ server: s, port: s.address().port, hits }));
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

function call(port, body) {
  return new Promise((resolve, reject) => {
    const text = JSON.stringify(body);
    const req = http.request({
      host: '127.0.0.1', port: port, method: 'POST', path: '/mcp',
      headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(text) }
    }, (res) => {
      let out = '';
      res.on('data', (c) => { out += c.toString('utf8'); });
      res.on('end', () => resolve({ status: res.statusCode, body: out }));
    });
    req.on('error', reject);
    req.end(text);
  });
}

function toolsCall(id, name, args) {
  return { jsonrpc: '2.0', id: id, method: 'tools/call', params: { name: name, arguments: args } };
}

function start(port, upPort, dir, ttlMs) {
  const params = path.join(dir, 'params.json');
  fs.writeFileSync(params, JSON.stringify({ limitguard: { dedupe_ttl_ms: ttlMs } }));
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
    LIMIT_PARAMS: params,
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

// The limiter writes its decisions next to the session register: sessions/../ops.
function decisions(dir) {
  const file = path.join(dir, 'ops', 'session-decisions.jsonl');
  let text = '';
  try { text = fs.readFileSync(file, 'utf8'); } catch (e) { return []; }
  return text.trim().split('\n').filter(Boolean).map((l) => JSON.parse(l));
}

test('identical arguments with different call ids both pass while one is in flight', async () => {
  const dir = tmp();
  const up = await slowUpstream(400);
  const port = await freePort();
  const child = start(port, up.port, dir, 5000);
  try {
    await waitHealth(port, Date.now() + 5000);
    const args = { prompt: 'сбор показателей', directory: 'C:\\Perpl_onprem' };
    const first = call(port, toolsCall(11, 'opencode_ask', args));
    const second = call(port, toolsCall(12, 'opencode_ask', args));
    const [a, b] = await Promise.all([first, second]);
    assert.strictEqual(a.status, 200, 'первый вызов прошёл');
    assert.strictEqual(b.status, 200, 'второй вызов с тем же аргументом и другим id прошёл, а не получил 409');
    assert.strictEqual(up.hits.length, 2, 'оба вызова дошли до внешнего сервиса');
    const busy = decisions(dir).filter((r) => r.action === 'duplicate_inflight');
    assert.deepStrictEqual(busy, [], 'ни один вызов не помечен как повтор в полёте');
  } finally {
    await stop(child);
    up.server.close();
  }
});

test('the same call id in flight is refused with the duplicate code', async () => {
  const dir = tmp();
  const up = await slowUpstream(400);
  const port = await freePort();
  const child = start(port, up.port, dir, 5000);
  try {
    await waitHealth(port, Date.now() + 5000);
    const args = { prompt: 'сбор показателей' };
    const first = call(port, toolsCall(21, 'opencode_ask', args));
    const second = call(port, toolsCall(21, 'opencode_ask', args));
    const [a, b] = await Promise.all([first, second]);
    assert.strictEqual(a.status, 200, 'первая передача обслужена');
    assert.strictEqual(b.status, 409, 'повтор той же передачи получил отказ');
    const err = JSON.parse(b.body);
    assert.strictEqual(err.error.code, -32010);
    assert.strictEqual(err.error.message, 'duplicate in flight');
    assert.strictEqual(up.hits.length, 1, 'повтор не дошёл до внешнего сервиса');
    const busy = decisions(dir).filter((r) => r.action === 'duplicate_inflight');
    assert.strictEqual(busy.length, 1);
    assert.strictEqual(busy[0].tool, 'opencode_ask');
  } finally {
    await stop(child);
    up.server.close();
  }
});

test('an instrument outside the duplicate protection never gets the busy refusal', async () => {
  const dir = tmp();
  const up = await slowUpstream(300);
  const port = await freePort();
  const child = start(port, up.port, dir, 5000);
  try {
    await waitHealth(port, Date.now() + 5000);
    const outside = ['opencode_status', 'opencode_check', 'opencode_session_list',
      'opencode_conversation', 'opencode_job_get', 'opencode_job_list',
      'opencode_provider_list', 'opencode_provider_models', 'opencode_context',
      'opencode_permission_list', 'opencode_question_list'];
    const args = { directory: 'C:\\Perpl_onprem' };
    const pairs = outside.map((name) => Promise.all([
      call(port, toolsCall(31, name, args)),
      call(port, toolsCall(31, name, args))
    ]));
    const results = await Promise.all(pairs);
    for (let i = 0; i < outside.length; i++) {
      assert.strictEqual(results[i][0].status, 200, outside[i] + ': первый вызов прошёл');
      assert.strictEqual(results[i][1].status, 200, outside[i] + ': одинаковый вызов с тем же id не получил 409');
    }
    const busy = decisions(dir).filter((r) => r.action === 'duplicate_inflight' || r.action === 'duplicate_replay');
    assert.deepStrictEqual(busy, [], 'дедуп не срабатывает ни для одного инструмента вне ask/run/reply');
  } finally {
    await stop(child);
    up.server.close();
  }
});

test('a repeated transmission is answered from the cache only inside the ttl', async () => {
  const dir = tmp();
  const up = await slowUpstream(50);
  const port = await freePort();
  const ttl = 600;
  const child = start(port, up.port, dir, ttl);
  try {
    await waitHealth(port, Date.now() + 5000);
    const one = toolsCall(41, 'opencode_reply', { prompt: 'повтор передачи' });
    const first = await call(port, one);
    assert.strictEqual(first.status, 200);
    const again = await call(port, one);
    assert.strictEqual(again.status, 200);
    assert.strictEqual(again.body, first.body, 'внутри ttl ответ отдан из кэша');
    assert.strictEqual(up.hits.length, 1, 'внутри ttl внешний сервис не вызывался');
    await new Promise((r) => setTimeout(r, ttl + 400));
    const later = await call(port, one);
    assert.strictEqual(later.status, 200);
    assert.strictEqual(up.hits.length, 2, 'после ttl та же передача ушла во внешний сервис, а не получила старый ответ');
    const replay = decisions(dir).filter((r) => r.action === 'duplicate_replay');
    assert.strictEqual(replay.length, 1, 'в журнале ровно один отданный из кэша ответ');
  } finally {
    await stop(child);
    up.server.close();
  }
});

// The replay window is a decision about how long a stale answer may be served,
// so its default has to be nailed down, not only recorded in the defect record.
// A silent return of the old 300000 ms default would bring five minute replays
// back without any failing check; this case ties the code literal to the shipped
// parameter example so both drift together or not at all.
test('the default replay window is fixed in code and matches the parameter example', () => {
  const src = fs.readFileSync(SCRIPT, 'utf8');
  const m = /ttl:\s*\(typeof g\.dedupe_ttl_ms === 'number' && g\.dedupe_ttl_ms > 0\)\s*\?\s*g\.dedupe_ttl_ms\s*:\s*(\d+)/.exec(src);
  assert.ok(m, 'в исходнике найдено умолчание срока повтора');
  const inCode = Number(m[1]);
  assert.strictEqual(inCode, 5000, 'умолчание срока повтора в коде — 5000 мс');
  const example = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'config', 'limit-params.example.json'), 'utf8'));
  assert.strictEqual(example.limitguard.dedupe_ttl_ms, inCode, 'пример параметров совпадает с умолчанием в коде');
});
