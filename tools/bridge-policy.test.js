'use strict';
// Tests for tools/bridge-policy.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const P = require('./bridge-policy.js');

const TOKEN_PRODUCT = 'token-product-level-value';
const TOKEN_AUTHOR = 'token-author-level-value';
const TOKEN_RUN = 'token-run-level-value';

const FP_PRODUCT = P.fingerprint(TOKEN_PRODUCT);
const FP_AUTHOR = P.fingerprint(TOKEN_AUTHOR);
const FP_RUN = P.fingerprint(TOKEN_RUN);

function basePolicy() {
  const identities = {};
  identities[FP_PRODUCT] = { name: 'developer', level: 'product' };
  identities[FP_AUTHOR] = { name: 'process-author', level: 'author' };
  identities[FP_RUN] = { name: 'runner', level: 'run', steps: ['plan', 'run', 'report'] };
  return {
    version: 1,
    identities: identities,
    rules: [
      { level: 'product', tool: 'catalog_write', object: '*', allow: true, reason: 'developer may change product modules' },
      { level: 'author', tool: 'catalog_write', object: '*', allow: false, reason: 'process author may not change product modules' },
      { level: 'author', tool: 'process_write', object: 'process', allow: true, reason: 'author may change the process' },
      { level: 'author', tool: 'process_write', object: 'catalog', allow: false, reason: 'author writes only the process, not the catalog' },
      { level: 'run', tool: 'process_write', object: '*', allow: false, reason: 'run level may not change the process' },
      { level: 'run', tool: 'process_start', object: '*', allow: true, reason: 'run level may start a process' },
      { level: 'run', tool: 'opencode_fire', object: 'task', allow: true, reason: 'run level may fire a task' }
    ],
    default: { allow: false, reason: 'denied by default: no rule matches' }
  };
}

test('fingerprint is 12 lowercase hex chars and empty for empty token', () => {
  assert.match(FP_AUTHOR, /^[0-9a-f]{12}$/);
  assert.strictEqual(P.fingerprint(''), '');
  assert.strictEqual(P.fingerprint(undefined), '');
  assert.notStrictEqual(P.fingerprint(TOKEN_AUTHOR), P.fingerprint(TOKEN_RUN));
});

test('missing token is refused before any lookup', () => {
  const d = P.decide({ tool: 'process_start', object: 'process' }, basePolicy());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'no_token');
  assert.strictEqual(d.who, '');
});

test('unknown identity is refused and named by fingerprint only', () => {
  const d = P.decide({ token: 'some-token-nobody-registered', tool: 'process_start', object: 'process' }, basePolicy());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'unknown_identity');
  assert.strictEqual(d.who, P.fingerprint('some-token-nobody-registered'));
  assert.ok(d.reason.indexOf('some-token-nobody-registered') < 0, 'raw token must not appear in reason');
});

test('rule allows a tool for the matching level', () => {
  const d = P.decide({ token: TOKEN_RUN, tool: 'process_start', object: 'process' }, basePolicy());
  assert.strictEqual(d.allow, true);
  assert.strictEqual(d.code, 'allowed');
  assert.strictEqual(d.level, 'run');
  assert.strictEqual(d.name, 'runner');
});

test('tool without a matching rule is refused by default', () => {
  const d = P.decide({ token: TOKEN_AUTHOR, tool: 'unknown_tool', object: 'process' }, basePolicy());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'no_rule');
  assert.match(d.reason, /denied by default/);
});

test('run level cannot change the process', () => {
  const d = P.decide({ token: TOKEN_RUN, tool: 'process_write', object: 'process' }, basePolicy());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'denied');
  assert.match(d.reason, /run level may not change the process/);
});

test('process author cannot change product modules but developer can', () => {
  const denied = P.decide({ token: TOKEN_AUTHOR, tool: 'catalog_write', object: 'catalog/perpl-session/flow.py' }, basePolicy());
  assert.strictEqual(denied.allow, false);
  assert.match(denied.reason, /may not change product modules/);
  const allowed = P.decide({ token: TOKEN_PRODUCT, tool: 'catalog_write', object: 'catalog/perpl-session/flow.py' }, basePolicy());
  assert.strictEqual(allowed.allow, true);
});

test('object outside the rule is refused', () => {
  const d = P.decide({ token: TOKEN_AUTHOR, tool: 'process_write', object: 'catalog' }, basePolicy());
  assert.strictEqual(d.allow, false);
  assert.match(d.reason, /only the process, not the catalog/);
});

test('step outside the identity sequence is refused', () => {
  const d = P.decide({ token: TOKEN_RUN, tool: 'opencode_fire', object: 'task', step: 'observe' }, basePolicy());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'step_denied');
  assert.match(d.reason, /step not allowed/);
});

test('step out of order is refused, correct order is allowed', () => {
  const bad = P.decide({ token: TOKEN_RUN, tool: 'opencode_fire', object: 'task', step: 'report', lastStep: 'plan' }, basePolicy());
  assert.strictEqual(bad.allow, false);
  assert.match(bad.reason, /out of order/);
  const good = P.decide({ token: TOKEN_RUN, tool: 'opencode_fire', object: 'task', step: 'run', lastStep: 'plan' }, basePolicy());
  assert.strictEqual(good.allow, true);
});

test('refusal journal record carries who, tool, object, step and reason without the token', () => {
  const req = { token: TOKEN_RUN, tool: 'process_write', object: 'process', step: 'run' };
  const d = P.decide(req, basePolicy());
  const rec = P.journalRecord(d, req);
  assert.strictEqual(rec.who, FP_RUN);
  assert.strictEqual(rec.action, 'process_write');
  assert.strictEqual(rec.object, 'process');
  assert.strictEqual(rec.step, 'run');
  assert.strictEqual(rec.result, 'rejected');
  assert.strictEqual(rec.decision, 'policy');
  assert.ok(rec.reason.length > 0);
  const line = JSON.stringify(rec);
  assert.ok(line.indexOf(TOKEN_RUN) < 0, 'token value must never reach the journal');
  assert.ok(line.indexOf(FP_RUN) >= 0, 'fingerprint must be in the journal');
});

test('journalRefusal writes refusals and skips allows', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'bridge-policy-'));
  const file = path.join(dir, 'denials.jsonl');
  const denyReq = { token: TOKEN_RUN, tool: 'process_write', object: 'process' };
  const allowReq = { token: TOKEN_RUN, tool: 'process_start', object: 'process' };
  assert.strictEqual(P.journalRefusal(file, P.decide(allowReq, basePolicy()), allowReq), false);
  assert.strictEqual(P.journalRefusal(file, P.decide(denyReq, basePolicy()), denyReq), true);
  const lines = fs.readFileSync(file, 'utf8').trim().split('\n');
  assert.strictEqual(lines.length, 1);
  assert.strictEqual(JSON.parse(lines[0]).result, 'rejected');
  fs.rmSync(dir, { recursive: true, force: true });
});

test('loadPolicy reads a file, caches it and can be reset', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'bridge-policy-'));
  const file = path.join(dir, 'policy.json');
  fs.writeFileSync(file, JSON.stringify(basePolicy()), 'utf8');
  P.resetCache();
  const first = P.loadPolicy(file, { now: 1000, ttlMs: 5000 });
  assert.strictEqual(Object.keys(first.identities).length, 3);
  fs.writeFileSync(file, JSON.stringify({ version: 1, identities: {}, rules: [], default: { allow: false, reason: 'x' } }), 'utf8');
  const cached = P.loadPolicy(file, { now: 2000, ttlMs: 5000 });
  assert.strictEqual(Object.keys(cached.identities).length, 3, 'cache must serve within ttl');
  const fresh = P.loadPolicy(file, { now: 7000, ttlMs: 5000 });
  assert.strictEqual(Object.keys(fresh.identities).length, 0, 'cache must expire');
  P.resetCache();
  const missing = P.loadPolicy(path.join(dir, 'absent.json'), { now: 8000 });
  assert.strictEqual(missing.default.allow, false, 'missing file falls back to deny by default');
  fs.rmSync(dir, { recursive: true, force: true });
});

test('enforcement with no rules loaded refuses instead of passing silently', () => {
  const empty = { version: 1, identities: {}, rules: [], default: { allow: false, reason: 'x' } };
  assert.strictEqual(P.isActive(empty), false);
  const d = P.decideStrict({ token: TOKEN_RUN, tool: 'process_start', object: 'process' }, empty);
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'no_policy');
  assert.strictEqual(d.who, FP_RUN);
  const missing = P.decideStrict({ token: TOKEN_RUN, tool: 'process_start', object: 'process' }, P.normalize(null));
  assert.strictEqual(missing.code, 'no_policy');
  const live = P.decideStrict({ token: TOKEN_RUN, tool: 'process_start', object: 'process' }, basePolicy());
  assert.strictEqual(P.isActive(basePolicy()), true);
  assert.strictEqual(live.allow, true);
});

test('refusal journal rotates instead of growing without a limit', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'bridge-policy-rot-'));
  const file = path.join(dir, 'denials.jsonl');
  const req = { token: TOKEN_RUN, tool: 'process_write', object: 'process' };
  const d = P.decide(req, basePolicy());
  for (let i = 0; i < 5; i += 1) { P.journalRefusal(file, d, req, { maxBytes: 300 }); }
  assert.ok(fs.existsSync(file + '.1'), 'rotated file must exist');
  const current = fs.statSync(file).size;
  assert.ok(current <= 300, 'current journal stays within the cap');
  const rotated = fs.readFileSync(file + '.1', 'utf8');
  assert.ok(rotated.indexOf(FP_RUN) >= 0, 'rotated file keeps fingerprints');
  assert.ok(rotated.indexOf(TOKEN_RUN) < 0, 'rotated file must not keep token values');
  fs.rmSync(dir, { recursive: true, force: true });
});

test('example policy from config is loadable and keeps refusal by default', () => {
  const file = path.join(__dirname, '..', 'config', 'policy.example.json');
  const raw = JSON.parse(fs.readFileSync(file, 'utf8'));
  const pol = P.normalize(raw);
  assert.strictEqual(P.isActive(pol), true);
  assert.strictEqual(pol.rules.length, raw.rules.length);
  const keys = Object.keys(pol.identities);
  assert.ok(keys.length >= 3, 'example carries all three levels');
  keys.forEach(function (k) {
    assert.ok(/^([0-9a-f])\1{11}$/.test(k), 'example identity keys are placeholders, not real fingerprints: ' + k);
  });
  const unknown = P.decide({ token: TOKEN_PRODUCT, tool: 'any_tool', object: 'any_object', step: '' }, pol);
  assert.strictEqual(unknown.allow, false);
  assert.strictEqual(unknown.code, 'unknown_identity');
  const deny = pol.rules.findIndex(function (r) { return r.level === 'author' && r.allow === false; });
  const allow = pol.rules.findIndex(function (r) { return r.level === 'author' && r.allow === true; });
  assert.ok(deny >= 0 && allow > deny, 'specific deny rule goes before the general allow rule');
});
