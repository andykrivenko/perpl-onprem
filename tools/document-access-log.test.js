'use strict';
// Tests for tools/document-access-log.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const G = require('./document-guard.js');
const L = require('./document-access-log.js');

const SESSION_A = 'session_one_0001';
const SESSION_B = 'session_two_0002';

function registry() {
  return {
    version: 1,
    documents: [{
      id: 'contract-draft',
      scope: 'session',
      owner: 'owner_identity',
      session: SESSION_A,
      source: 'upload',
      version: '1.0.0',
      retention_days: 7,
      access: ['owner_identity', 'partner_identity']
    }]
  };
}

function read(session, identity) {
  return { identity: identity || 'owner_identity', level: 'author', session: session || SESSION_A, document: 'contract-draft' };
}

function tempFile() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'document-access-log-'));
  return { dir: dir, file: path.join(dir, 'access.jsonl') };
}

function lines(file) {
  return fs.readFileSync(file, 'utf8').trim().split('\n').map((line) => JSON.parse(line));
}

test('a successful read is written here and nowhere else', () => {
  const tmp = tempFile();
  const allowed = G.decide(read(), registry());
  assert.strictEqual(allowed.allow, true, allowed.reason);
  assert.strictEqual(G.journalRefusal(tmp.file, allowed, read()), false);
  assert.strictEqual(L.journalAccess(tmp.file, allowed, read()), true);
  const records = lines(tmp.file);
  assert.strictEqual(records.length, 1);
  assert.strictEqual(records[0].result, 'allowed');
  assert.strictEqual(records[0].code, 'allowed');
  assert.strictEqual(records[0].decision, 'document');
  fs.rmSync(tmp.dir, { recursive: true, force: true });
});

test('a refusal is written here too', () => {
  const tmp = tempFile();
  const refused = G.decide(read(SESSION_B), registry());
  assert.strictEqual(refused.code, 'foreign_session');
  assert.strictEqual(L.journalAccess(tmp.file, refused, read(SESSION_B)), true);
  const records = lines(tmp.file);
  assert.strictEqual(records.length, 1);
  assert.strictEqual(records[0].result, 'rejected');
  assert.strictEqual(records[0].code, 'foreign_session');
  fs.rmSync(tmp.dir, { recursive: true, force: true });
});

test('every access is written, not only the first or the last', () => {
  const tmp = tempFile();
  const allowed = G.decide(read(), registry());
  const refused = G.decide(read(SESSION_B, 'partner_identity'), registry());
  L.journalAccess(tmp.file, allowed, read());
  L.journalAccess(tmp.file, refused, read(SESSION_B, 'partner_identity'));
  L.journalAccess(tmp.file, allowed, read());
  const records = lines(tmp.file);
  assert.deepStrictEqual(records.map((r) => r.result), ['allowed', 'rejected', 'allowed']);
  assert.deepStrictEqual(records.map((r) => r.code), ['allowed', 'foreign_session', 'allowed']);
  fs.rmSync(tmp.dir, { recursive: true, force: true });
});

test('the record carries a session digest, never the session value or a path', () => {
  const tmp = tempFile();
  const allowed = G.decide(read(), registry());
  L.journalAccess(tmp.file, allowed, read());
  const record = lines(tmp.file)[0];
  assert.strictEqual(record.session_digest, G.digest(SESSION_A));
  assert.strictEqual(Object.prototype.hasOwnProperty.call(record, 'session'), false);
  assert.strictEqual(Object.prototype.hasOwnProperty.call(record, 'path'), false);
  assert.strictEqual(record.who, 'owner_identity');
  assert.strictEqual(record.document, 'contract-draft');
  assert.strictEqual(record.level, 'author');
  fs.rmSync(tmp.dir, { recursive: true, force: true });
});

test('the record names the outcome out of the same code the guard returned', () => {
  const tmp = tempFile();
  for (const document of ['contract-draft', 'absent-document']) {
    const decision = G.decide({ identity: 'owner_identity', level: 'run', session: SESSION_A, document: document }, registry());
    assert.strictEqual(L.journalAccess(tmp.file, decision, { identity: 'owner_identity', level: 'run', session: SESSION_A, document: document }), true);
  }
  const records = lines(tmp.file);
  assert.strictEqual(records[0].code, 'allowed');
  assert.strictEqual(records[0].result, 'allowed');
  assert.strictEqual(records[1].code, 'unknown_document');
  assert.strictEqual(records[1].result, 'rejected');
  fs.rmSync(tmp.dir, { recursive: true, force: true });
});

test('a missing path or decision writes nothing', () => {
  const tmp = tempFile();
  const allowed = G.decide(read(), registry());
  assert.strictEqual(L.journalAccess('', allowed, read()), false);
  assert.strictEqual(L.journalAccess(tmp.file, null, read()), false);
  assert.strictEqual(fs.existsSync(tmp.file), false);
  fs.rmSync(tmp.dir, { recursive: true, force: true });
});

test('the journal rotates before it grows past the limit and keeps both outcomes', () => {
  const tmp = tempFile();
  const allowed = G.decide(read(), registry());
  L.journalAccess(tmp.file, allowed, read(), { maxBytes: 120 });
  L.journalAccess(tmp.file, allowed, read(), { maxBytes: 120 });
  assert.strictEqual(fs.existsSync(tmp.file + '.1'), true);
  assert.strictEqual(lines(tmp.file).length, 1);
  assert.strictEqual(lines(tmp.file + '.1')[0].result, 'allowed');
  fs.rmSync(tmp.dir, { recursive: true, force: true });
});

test('each line is one parseable record with a moment', () => {
  const tmp = tempFile();
  const allowed = G.decide(read(), registry());
  L.journalAccess(tmp.file, allowed, read());
  const raw = fs.readFileSync(tmp.file, 'utf8');
  assert.strictEqual(raw.endsWith('\n'), true);
  assert.strictEqual(raw.trim().split('\n').length, 1);
  const record = JSON.parse(raw.trim());
  assert.strictEqual(Number.isFinite(Date.parse(record.ts)), true);
  fs.rmSync(tmp.dir, { recursive: true, force: true });
});
