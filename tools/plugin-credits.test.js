'use strict';
// Tests for tools/plugin-credits.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const C = require('./plugin-credits.js');
const G = require('./plugin-guard.js');

function registry() {
  return {
    version: 1,
    plugins: [{
      name: 'computer-mcp',
      address: 'https://mcp.example.invalid/computer',
      transport: 'http',
      direction: 'outbound',
      auth: 'oauth21_pkce',
      secret: null,
      tools: ['call_computer'],
      data_class: 'internal',
      timeout_seconds: 120,
      cost_limit: 10
    }]
  };
}

test('payment required is insufficient credits', () => {
  const d = C.classify({ status: 402 });
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'insufficient_credits');
  assert.strictEqual(d.status, 402);
});

test('credit wording in the body is caught with a plain status', () => {
  for (const body of [
    'error: insufficient_credits',
    'Insufficient credits for this request',
    'not enough credits on the account',
    { error: { code: 'insufficient_credits' } }
  ]) {
    const d = C.classify({ status: 400, body: body });
    assert.strictEqual(d.code, 'insufficient_credits', JSON.stringify(body));
  }
});

test('a normal answer is allowed and carries no refusal', () => {
  const d = C.classify({ status: 200, body: { result: 'done' } });
  assert.strictEqual(d.allow, true);
  assert.strictEqual(d.code, 'ok');
});

test('credentials, rate limit and outage have their own codes', () => {
  assert.strictEqual(C.classify({ status: 401 }).code, 'auth_failed');
  assert.strictEqual(C.classify({ status: 403 }).code, 'auth_failed');
  const slow = C.classify({ status: 429 });
  assert.strictEqual(slow.code, 'rate_limited');
  assert.strictEqual(slow.retryable, true);
  const down = C.classify({ status: 503 });
  assert.strictEqual(down.code, 'upstream_unavailable');
  assert.strictEqual(down.retryable, true);
  assert.strictEqual(C.classify({ status: 418 }).code, 'upstream_refused');
});

test('the body is never echoed back in the decision', () => {
  const d = C.classify({ status: 500, body: { secret_payload: 'conversation text' } });
  assert.strictEqual(JSON.stringify(d).includes('conversation text'), false);
});

test('insufficient credits lands in the plugin journal with its code', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plugin-credits-'));
  const file = path.join(dir, 'refusals.jsonl');
  const d = C.classify({ status: 402 });
  const decision = Object.assign({ plugin: 'computer-mcp' }, d);
  assert.strictEqual(C.journalRefusal(file, decision, { plugin: 'computer-mcp', tool: 'call_computer' }), true);
  const rec = JSON.parse(fs.readFileSync(file, 'utf8').trim());
  assert.strictEqual(rec.code, 'insufficient_credits');
  assert.strictEqual(rec.plugin, 'computer-mcp');
  assert.strictEqual(rec.action, 'call_computer');
  assert.strictEqual(rec.result, 'rejected');
  fs.rmSync(dir, { recursive: true, force: true });
});

test('an allowed answer writes nothing to the journal', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plugin-credits-'));
  const file = path.join(dir, 'refusals.jsonl');
  const d = C.classify({ status: 200 });
  assert.strictEqual(C.journalRefusal(file, Object.assign({ plugin: 'computer-mcp' }, d), { tool: 'call_computer' }), false);
  assert.strictEqual(fs.existsSync(file), false);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('a plugin absent from the registry is refused and journaled as unknown', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plugin-credits-'));
  const file = path.join(dir, 'refusals.jsonl');
  const d = G.decide({ plugin: 'switched-off-plugin', tool: 'call_computer' }, registry());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'unknown_plugin');
  assert.strictEqual(G.journalRefusal(file, d, { plugin: 'switched-off-plugin', tool: 'call_computer' }), true);
  const rec = JSON.parse(fs.readFileSync(file, 'utf8').trim());
  assert.strictEqual(rec.code, 'unknown_plugin');
  assert.strictEqual(rec.result, 'rejected');
  fs.rmSync(dir, { recursive: true, force: true });
});
