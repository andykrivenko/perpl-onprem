'use strict';
// Tests for tools/document-guard.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const G = require('./document-guard.js');

const REPO = path.join(__dirname, '..');
const SESSION_A = 'session_one_0001';
const SESSION_B = 'session_two_0002';

function exampleRegistry() {
  return JSON.parse(fs.readFileSync(path.join(REPO, 'config', 'document.example.json'), 'utf8'));
}

function sessionDoc(over) {
  return Object.assign({
    id: 'contract-draft',
    scope: 'session',
    owner: 'owner_identity',
    session: SESSION_A,
    source: 'upload',
    version: '1.0.0',
    retention_days: 7,
    access: ['owner_identity']
  }, over || {});
}

function libraryDoc(over) {
  return Object.assign({
    id: 'policy-library',
    scope: 'library',
    owner: 'owner_identity',
    session: null,
    source: 'agent',
    version: '2.0.0',
    retention_days: 365,
    access: ['all']
  }, over || {});
}

function registryWith() {
  return { version: 1, documents: Array.prototype.slice.call(arguments) };
}

function read(session, identity, document) {
  return { identity: identity || 'owner_identity', level: 'author', session: session || SESSION_A, document: document || 'contract-draft' };
}

test('example registry indexes both scopes', () => {
  const index = G.buildIndex(exampleRegistry());
  assert.strictEqual(index.ok, true, JSON.stringify(index.errors));
  assert.deepStrictEqual(Object.keys(index.byId).sort(), ['example-library-document', 'example-session-document']);
});

test('checkRecord accepts both example records', () => {
  for (const record of exampleRegistry().documents) {
    assert.deepStrictEqual(G.checkRecord(record), [], record.id);
  }
});

test('checkRecord refuses an extra field and a missing field', () => {
  const extra = sessionDoc({ path: 'C:/elsewhere/contract.txt' });
  assert.ok(G.checkRecord(extra).some((p) => p.indexOf('undeclared field: path') >= 0));
  const missing = sessionDoc();
  delete missing.access;
  assert.ok(G.checkRecord(missing).some((p) => p.indexOf('missing field: access') >= 0));
});

test('checkRecord keeps the scope boundary of the schema', () => {
  const openSession = sessionDoc({ access: ['all'] });
  assert.ok(G.checkRecord(openSession).some((p) => p.indexOf('must not be open to all') >= 0));
  const libraryWithSession = libraryDoc({ session: SESSION_A });
  assert.ok(G.checkRecord(libraryWithSession).some((p) => p.indexOf('must not name a session') >= 0));
  const sessionWithoutSession = sessionDoc({ session: null });
  assert.ok(G.checkRecord(sessionWithoutSession).some((p) => p.indexOf('needs a well formed session') >= 0));
});

test('checkRecord refuses bad retention, bad version and empty access', () => {
  assert.ok(G.checkRecord(sessionDoc({ retention_days: -1 })).length > 0);
  assert.ok(G.checkRecord(sessionDoc({ retention_days: 5.5 })).length > 0);
  assert.ok(G.checkRecord(sessionDoc({ version: 'v1' })).length > 0);
  assert.ok(G.checkRecord(sessionDoc({ access: [] })).length > 0);
  assert.ok(G.checkRecord(sessionDoc({ access: ['owner_identity', 'owner_identity'] })).length > 0);
});

test('buildIndex marks duplicate ids and a malformed registry', () => {
  const duplicate = G.buildIndex(registryWith(sessionDoc(), sessionDoc()));
  assert.strictEqual(duplicate.ok, false);
  assert.deepStrictEqual(duplicate.duplicates, ['contract-draft']);
  const malformed = G.buildIndex({ version: 1 });
  assert.strictEqual(malformed.ok, false);
  assert.deepStrictEqual(malformed.errors, ['bad_registry']);
});

test('owner reads own session document inside its session', () => {
  const decision = G.decide(read(), registryWith(sessionDoc()));
  assert.strictEqual(decision.allow, true, decision.reason);
  assert.strictEqual(decision.code, 'allowed');
  assert.strictEqual(decision.catalog, 'session');
  assert.strictEqual(decision.scope, 'session');
});

test('a listed identity reads the session document, an outsider does not', () => {
  const registry = registryWith(sessionDoc({ access: ['owner_identity', 'partner_identity'] }));
  const partner = G.decide(read(SESSION_A, 'partner_identity'), registry);
  assert.strictEqual(partner.allow, true, partner.reason);
  const outsider = G.decide(read(SESSION_A, 'other_identity'), registry);
  assert.strictEqual(outsider.allow, false);
  assert.strictEqual(outsider.code, 'not_in_access');
});

test('another session is refused even when the identity is in the access list', () => {
  const registry = registryWith(sessionDoc({ access: ['owner_identity', 'partner_identity'] }));
  const decision = G.decide(read(SESSION_B, 'partner_identity'), registry);
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'foreign_session');
  assert.ok(decision.reason.indexOf('catalog of a session is the boundary') > 0);
});

test('library document is served by rule in any session', () => {
  const registry = registryWith(libraryDoc());
  const first = G.decide(read(SESSION_A, 'other_identity', 'policy-library'), registry);
  assert.strictEqual(first.allow, true, first.reason);
  assert.strictEqual(first.catalog, 'library');
  const second = G.decide(read(SESSION_B, 'partner_identity', 'policy-library'), registry);
  assert.strictEqual(second.allow, true, second.reason);
  const named = registryWith(libraryDoc({ access: ['partner_identity'] }));
  assert.strictEqual(G.decide(read(SESSION_B, 'partner_identity', 'policy-library'), named).allow, true);
  const outsider = G.decide(read(SESSION_B, 'other_identity', 'policy-library'), named);
  assert.strictEqual(outsider.allow, false);
  assert.strictEqual(outsider.code, 'not_in_access');
});

test('owner reads own library document even when access names others', () => {
  const registry = registryWith(libraryDoc({ access: ['partner_identity'] }));
  const decision = G.decide(read(SESSION_A, 'owner_identity', 'policy-library'), registry);
  assert.strictEqual(decision.allow, true, decision.reason);
});

test('unknown document and unusable record are refused differently', () => {
  const registry = registryWith(sessionDoc());
  const unknown = G.decide(read(SESSION_A, 'owner_identity', 'absent-document'), registry);
  assert.strictEqual(unknown.code, 'unknown_document');
  const brokenRecord = sessionDoc();
  delete brokenRecord.access;
  const broken = G.decide(read(SESSION_A, 'owner_identity', 'contract-draft'), registryWith(brokenRecord));
  assert.strictEqual(broken.code, 'bad_record');
});

test('identity, session, level and document are required with distinct codes', () => {
  const registry = registryWith(sessionDoc());
  assert.strictEqual(G.decide({ level: 'author', session: SESSION_A, document: 'contract-draft' }, registry).code, 'bad_identity');
  assert.strictEqual(G.decide({ identity: 'owner_identity', level: 'author', document: 'contract-draft' }, registry).code, 'bad_session');
  assert.strictEqual(G.decide({ identity: 'owner_identity', level: 'root', session: SESSION_A, document: 'contract-draft' }, registry).code, 'bad_level');
  assert.strictEqual(G.decide({ identity: 'owner_identity', level: 'author', session: SESSION_A }, registry).code, 'bad_request');
});

test('malformed registry is refused, never passed silently', () => {
  const decision = G.decide(read(), null);
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'bad_registry');
});

test('decide is pure: same answer twice and no clock in the result', () => {
  const registry = registryWith(sessionDoc());
  const first = G.decide(read(), registry);
  const second = G.decide(read(), registry);
  assert.deepStrictEqual(first, second);
  assert.strictEqual(Object.prototype.hasOwnProperty.call(first, 'ts'), false);
});

test('refusal journal keeps refusals only and carries a session digest', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'document-guard-'));
  const file = path.join(dir, 'refusals.jsonl');
  const registry = registryWith(sessionDoc({ access: ['owner_identity', 'partner_identity'] }));
  const refusal = G.decide(read(SESSION_B, 'partner_identity'), registry);
  assert.strictEqual(G.journalRefusal(file, refusal, read(SESSION_B, 'partner_identity')), true);
  const allowed = G.decide(read(SESSION_A), registry);
  assert.strictEqual(G.journalRefusal(file, allowed, read(SESSION_A)), false);
  const lines = fs.readFileSync(file, 'utf8').trim().split('\n');
  assert.strictEqual(lines.length, 1);
  const record = JSON.parse(lines[0]);
  assert.strictEqual(record.code, 'foreign_session');
  assert.strictEqual(record.result, 'rejected');
  assert.strictEqual(record.decision, 'document');
  assert.strictEqual(record.session_digest, G.digest(SESSION_B));
  assert.strictEqual(Object.prototype.hasOwnProperty.call(record, 'session'), false);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('journal rotates before it grows past the limit', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'document-guard-'));
  const file = path.join(dir, 'refusals.jsonl');
  const registry = registryWith(sessionDoc());
  const refusal = G.decide(read(SESSION_A, 'owner_identity', 'absent-document'), registry);
  G.journalRefusal(file, refusal, read(SESSION_A, 'owner_identity', 'absent-document'), { maxBytes: 120 });
  G.journalRefusal(file, refusal, read(SESSION_A, 'owner_identity', 'absent-document'), { maxBytes: 120 });
  assert.strictEqual(fs.existsSync(file + '.1'), true);
  assert.strictEqual(fs.readFileSync(file, 'utf8').trim().split('\n').length, 1);
  fs.rmSync(dir, { recursive: true, force: true });
});
