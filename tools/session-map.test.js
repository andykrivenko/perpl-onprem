'use strict';
// Tests for tools/session-map.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const S = require('./session-map.js');

const EXT = 'ext-session-0001';
const INTERNAL = 'ses_internal_0001';
const OWNER = 'a1b2c3d4e5f6';
const OTHER = '0f0e0d0c0b0a';
const NOW = '2026-12-29T00:00:00.000Z';
const FUTURE = '2026-12-29T02:00:00.000Z';
const PAST = '2026-12-28T22:00:00.000Z';

function rec(over) {
  return Object.assign({
    external_id: EXT, internal_id: INTERNAL, owner: OWNER,
    created: PAST, expires: FUTURE, state: 'open', name: ''
  }, over || {});
}

function registryWith(record) {
  const r = {};
  r[record.external_id] = record;
  return r;
}

test('external id and owner format are validated', () => {
  assert.strictEqual(S.isId(EXT), true);
  assert.strictEqual(S.isId('short'), false);
  assert.strictEqual(S.isId('bad id with space'), false);
  assert.strictEqual(S.isId(''), false);
  assert.strictEqual(S.isOwner(OWNER), true);
  assert.strictEqual(S.isOwner(OWNER.toUpperCase()), false);
  assert.strictEqual(S.isOwner(''), false);
});

test('no session id starts a new session', () => {
  const d = S.decide({ owner: OWNER, now: NOW, registry: {} });
  assert.strictEqual(d.action, 'new');
  assert.strictEqual(d.code, 'no_session_id');
  assert.strictEqual(d.refusal, undefined);
});

test('explicit new instruction wins over an existing session', () => {
  const d = S.decide({ externalId: EXT, owner: OWNER, now: NOW, explicitNew: true, registry: registryWith(rec()) });
  assert.strictEqual(d.action, 'new');
  assert.strictEqual(d.code, 'explicit_new');
});

test('known open session of the same owner continues', () => {
  const d = S.decide({ externalId: EXT, owner: OWNER, now: NOW, registry: registryWith(rec()) });
  assert.strictEqual(d.action, 'continue');
  assert.strictEqual(d.code, 'continue_session');
  assert.strictEqual(d.internalId, INTERNAL);
  assert.strictEqual(d.refusal, undefined);
});

test('unknown session id starts a new one and is not a refusal', () => {
  const d = S.decide({ externalId: 'ext-session-9999', owner: OWNER, now: NOW, registry: registryWith(rec()) });
  assert.strictEqual(d.action, 'new');
  assert.strictEqual(d.code, 'unknown_session');
  assert.strictEqual(d.refusal, undefined);
});

test('malformed session id starts a new one', () => {
  const d = S.decide({ externalId: 'x', owner: OWNER, now: NOW, registry: {} });
  assert.strictEqual(d.action, 'new');
  assert.strictEqual(d.code, 'invalid_session_id');
});

test('closed and expired sessions start a new one', () => {
  const closed = S.decide({ externalId: EXT, owner: OWNER, now: NOW, registry: registryWith(rec({ state: 'closed' })) });
  assert.strictEqual(closed.action, 'new');
  assert.strictEqual(closed.code, 'closed_session');
  const expired = S.decide({ externalId: EXT, owner: OWNER, now: NOW, registry: registryWith(rec({ expires: PAST })) });
  assert.strictEqual(expired.action, 'new');
  assert.strictEqual(expired.code, 'expired_session');
});

test('foreign session looks like a new one from outside and leaves a refusal', () => {
  const d = S.decide({ externalId: EXT, owner: OTHER, now: NOW, registry: registryWith(rec()) });
  assert.strictEqual(d.action, 'new');
  assert.strictEqual(d.code, 'foreign_session');
  assert.strictEqual(d.refusal, 'foreign_session');
  assert.strictEqual(d.internalId, undefined);
  const noOwner = S.decide({ externalId: EXT, owner: '', now: NOW, registry: registryWith(rec()) });
  assert.strictEqual(noOwner.code, 'foreign_session');
});

test('record without internal id is refused instead of continuing', () => {
  const d = S.decide({ externalId: EXT, owner: OWNER, now: NOW, registry: registryWith(rec({ internal_id: '' })) });
  assert.strictEqual(d.action, 'new');
  assert.strictEqual(d.code, 'invalid_record');
  assert.strictEqual(d.refusal, 'invalid_record');
});

test('createRecord validates inputs and computes expiry', () => {
  const ok = S.createRecord({ externalId: EXT, internalId: INTERNAL, owner: OWNER, ttlMinutes: 90, now: NOW, name: 'process:demo - first run' });
  assert.strictEqual(ok.ok, true);
  assert.strictEqual(ok.record.external_id, EXT);
  assert.strictEqual(ok.record.internal_id, INTERNAL);
  assert.strictEqual(ok.record.state, 'open');
  assert.strictEqual(ok.record.created, '2026-12-29T00:00:00.000Z');
  assert.strictEqual(ok.record.expires, '2026-12-29T01:30:00.000Z');
  assert.strictEqual(S.createRecord({ externalId: 'x', internalId: INTERNAL, owner: OWNER, ttlMinutes: 90, now: NOW }).code, 'invalid_session_id');
  assert.strictEqual(S.createRecord({ externalId: EXT, internalId: '', owner: OWNER, ttlMinutes: 90, now: NOW }).code, 'invalid_internal_id');
  assert.strictEqual(S.createRecord({ externalId: EXT, internalId: INTERNAL, owner: 'owner', ttlMinutes: 90, now: NOW }).code, 'invalid_owner');
  assert.strictEqual(S.createRecord({ externalId: EXT, internalId: INTERNAL, owner: OWNER, ttlMinutes: 0, now: NOW }).code, 'invalid_ttl');
  assert.strictEqual(S.createRecord({ externalId: EXT, internalId: INTERNAL, owner: OWNER, ttlMinutes: 1441, now: NOW }).code, 'invalid_ttl');
  assert.strictEqual(S.createRecord({ externalId: EXT, internalId: INTERNAL, owner: OWNER, ttlMinutes: 1.5, now: NOW }).code, 'invalid_ttl');
});

test('createRecord keeps a thread id only in its well formed form', () => {
  const withThread = S.createRecord({ externalId: EXT, internalId: INTERNAL, owner: OWNER, ttlMinutes: 90, now: NOW, threadId: 'thr_0000000000000001' });
  assert.strictEqual(withThread.ok, true);
  assert.strictEqual(withThread.record.thread_id, 'thr_0000000000000001');
  const withoutThread = S.createRecord({ externalId: EXT, internalId: INTERNAL, owner: OWNER, ttlMinutes: 90, now: NOW });
  assert.strictEqual(withoutThread.record.thread_id, '');
  assert.strictEqual(S.createRecord({ externalId: EXT, internalId: INTERNAL, owner: OWNER, ttlMinutes: 90, now: NOW, threadId: 'bad thread' }).code, 'invalid_thread_id');
});

test('name prefix is a hint and disappears when the name is changed', () => {
  const built = S.buildName('invoice-check', 'monthly run');
  assert.strictEqual(built, 'process:invoice-check - monthly run');
  const parsed = S.parseName(built);
  assert.strictEqual(parsed.process, 'invoice-check');
  assert.strictEqual(parsed.text, 'monthly run');
  assert.strictEqual(parsed.hint, true);
  const renamed = S.parseName('renamed by hand');
  assert.strictEqual(renamed.process, null);
  assert.strictEqual(renamed.hint, false);
  assert.strictEqual(S.buildName('bad process', 'text'), 'text');
  assert.strictEqual(S.buildName('invoice-check', ''), 'process:invoice-check');
});

test('duplicate request id is remembered once', () => {
  const seen = {};
  assert.strictEqual(S.isDuplicate(seen, 'req-1'), false);
  assert.strictEqual(S.rememberRequest(seen, 'req-1'), true);
  assert.strictEqual(S.isDuplicate(seen, 'req-1'), true);
  assert.strictEqual(S.rememberRequest(seen, 'req-1'), false);
  assert.strictEqual(S.isDuplicate(seen, 'req-2'), false);
  assert.strictEqual(S.rememberRequest(seen, ''), false);
});

test('registry roundtrip keeps the external id out of the file name', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'session-map-'));
  const created = S.createRecord({ externalId: EXT, internalId: INTERNAL, owner: OWNER, ttlMinutes: 60, now: NOW });
  const saved = S.saveRecord(dir, created.record);
  assert.strictEqual(saved.ok, true);
  assert.match(path.basename(saved.path), /^[0-9a-f]{32}\.json$/);
  assert.strictEqual(path.basename(saved.path).indexOf(EXT), -1);
  const loaded = S.loadRegistry(dir);
  assert.deepStrictEqual(Object.keys(loaded), [EXT]);
  const decision = S.decide({ externalId: EXT, owner: OWNER, now: NOW, registry: loaded });
  assert.strictEqual(decision.action, 'continue');
  assert.strictEqual(decision.internalId, INTERNAL);
  assert.strictEqual(S.saveRecord(dir, { external_id: EXT, owner: 'bad', state: 'open' }).code, 'invalid_owner');
  assert.deepStrictEqual(S.loadRegistry(path.join(dir, 'no-such-dir')), {});
});

test('refusal journal stores a digest, not the session id, and rotates past the cap', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'session-journal-'));
  const jp = path.join(dir, 'refusals.jsonl');
  const d = S.decide({ externalId: EXT, owner: OTHER, now: NOW, registry: registryWith(rec()) });
  assert.strictEqual(S.journalRefusal(jp, d, { now: NOW }), true);
  const line = fs.readFileSync(jp, 'utf8').trim();
  assert.strictEqual(line.indexOf(EXT), -1);
  const parsed = JSON.parse(line);
  assert.strictEqual(parsed.decision, 'foreign_session');
  assert.strictEqual(parsed.result, 'refused');
  assert.strictEqual(parsed.session_fp, S.sessionFp(EXT));
  assert.strictEqual(S.journalRefusal(jp, { action: 'new', code: 'no_session_id' }, { now: NOW }), false);
  fs.writeFileSync(jp, 'x'.repeat(64));
  assert.strictEqual(S.journalRefusal(jp, d, { now: NOW, maxBytes: 16 }), true);
  assert.strictEqual(fs.existsSync(jp + '.1'), true);
});

test('routing hint comes from the name first and from the record second', () => {
  const byName = S.routingHint(rec({ name: 'process:invoice-check - monthly run', process: 'other-process' }), ['invoice-check']);
  assert.strictEqual(byName.process, 'invoice-check');
  assert.strictEqual(byName.source, 'name');
  assert.strictEqual(byName.allowed, true);
  const byRecord = S.routingHint(rec({ name: 'renamed by hand', process: 'invoice-check' }), ['invoice-check']);
  assert.strictEqual(byRecord.process, 'invoice-check');
  assert.strictEqual(byRecord.source, 'record');
  const none = S.routingHint(rec({ name: 'renamed by hand', process: '' }), ['invoice-check']);
  assert.strictEqual(none.process, null);
  assert.strictEqual(none.source, 'none');
  assert.strictEqual(none.allowed, false);
  assert.strictEqual(S.routingHint(rec({ name: 'process:payments - run' }), ['invoice-check']).allowed, false);
});

test('the session decision never reads the name', () => {
  const withForeignName = S.decide({ externalId: EXT, owner: OWNER, now: NOW, registry: registryWith(rec({ name: 'process:payments - run' })) });
  assert.strictEqual(withForeignName.action, 'continue');
  assert.strictEqual(withForeignName.refusal, undefined);
  const foreignOwner = S.decide({ externalId: EXT, owner: OTHER, now: NOW, registry: registryWith(rec({ name: 'process:invoice-check - run', process: 'invoice-check' })) });
  assert.strictEqual(foreignOwner.code, 'foreign_session');
});
