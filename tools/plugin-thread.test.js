'use strict';
// Tests for tools/plugin-thread.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const T = require('./plugin-thread.js');

const OWNER = '0123456789ab';
const OTHER = 'ba9876543210';
const THREAD = 'thr_0000000000000001';
const SESSION = 'ses_0000000000000001';
const NOW = new Date('2026-12-28T20:00:00.000Z');

function record(overrides) {
  return Object.assign({
    external_id: SESSION,
    internal_id: 'internal-session-1',
    owner: OWNER,
    created: '2026-12-28T19:00:00.000Z',
    expires: '2026-12-28T21:00:00.000Z',
    state: 'open',
    name: 'process:demo',
    process: 'demo',
    thread_id: THREAD
  }, overrides || {});
}

function registryWith(overrides) {
  const reg = {};
  reg[SESSION] = record(overrides);
  return reg;
}

function ask(request, registry, owner) {
  return T.decide({
    request: request,
    registry: registry === undefined ? registryWith() : registry,
    owner: owner === undefined ? OWNER : owner,
    now: NOW
  });
}

test('a matching thread and session is allowed', () => {
  const d = ask({ thread_id: THREAD, session_id: SESSION });
  assert.strictEqual(d.allow, true, d.reason);
  assert.strictEqual(d.code, 'bound');
  assert.strictEqual(d.thread_id, THREAD);
  assert.strictEqual(d.internal_id, 'internal-session-1');
});

test('thread id must come from the request and has no fallback to the record', () => {
  const d = ask({ session_id: SESSION });
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'no_thread_id');
});

test('badly formed thread id is refused', () => {
  for (const bad of ['short', 'has space here', 'thr/0000000001', '']) {
    const d = ask({ thread_id: bad, session_id: SESSION });
    assert.strictEqual(d.allow, false);
    assert.strictEqual(d.code, bad ? 'bad_thread_id' : 'no_thread_id', bad);
  }
});

test('writing without a call from a session is refused even when the thread matches', () => {
  const d = ask({ thread_id: THREAD });
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'no_call_context');
});

test('unknown session and foreign session look the same from outside', () => {
  const unknown = ask({ thread_id: THREAD, session_id: 'ses_9999999999999999' });
  const foreign = ask({ thread_id: THREAD, session_id: SESSION }, registryWith(), OTHER);
  assert.strictEqual(unknown.allow, false);
  assert.strictEqual(foreign.allow, false);
  assert.strictEqual(unknown.code, 'unknown_session');
  assert.strictEqual(foreign.code, 'unknown_session');
  assert.strictEqual(foreign.internal_id, undefined);
  assert.strictEqual(unknown.refusal, 'unknown_session');
  assert.strictEqual(foreign.refusal, 'foreign_session');
});

test('closed and expired sessions are refused', () => {
  const closed = ask({ thread_id: THREAD, session_id: SESSION }, registryWith({ state: 'closed' }));
  assert.strictEqual(closed.code, 'closed_session');
  const expired = ask({ thread_id: THREAD, session_id: SESSION }, registryWith({ expires: '2026-12-28T19:30:00.000Z' }));
  assert.strictEqual(expired.code, 'expired_session');
});

test('session record without a thread id cannot prove the conversation', () => {
  const d = ask({ thread_id: THREAD, session_id: SESSION }, registryWith({ thread_id: '' }));
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'unbound_session');
});

test('thread id of another session is refused and journaled as mismatch', () => {
  const d = ask({ thread_id: 'thr_0000000000000002', session_id: SESSION });
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'thread_mismatch');
  assert.strictEqual(d.refusal, 'thread_mismatch');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plugin-thread-'));
  const file = path.join(dir, 'refusals.jsonl');
  assert.strictEqual(T.journalRefusal(file, d), true);
  const rec = JSON.parse(fs.readFileSync(file, 'utf8').trim());
  assert.strictEqual(rec.refusal, 'thread_mismatch');
  assert.strictEqual(rec.result, 'refused');
  assert.strictEqual(rec.action, 'thread');
  assert.strictEqual(rec.session_fp, T.decide({ request: { thread_id: THREAD, session_id: SESSION }, registry: {}, owner: OWNER, now: NOW }).sessionFp);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('journal stores digests only, never the thread or session value', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plugin-thread-'));
  const file = path.join(dir, 'refusals.jsonl');
  const d = ask({ thread_id: THREAD, session_id: SESSION }, registryWith(), OTHER);
  assert.strictEqual(T.journalRefusal(file, d), true);
  const text = fs.readFileSync(file, 'utf8');
  assert.strictEqual(text.includes(THREAD), false);
  assert.strictEqual(text.includes(SESSION), false);
  const rec = JSON.parse(text.trim());
  assert.strictEqual(rec.refusal, 'foreign_session');
  assert.strictEqual(rec.who, OTHER);
  assert.strictEqual(rec.thread_fp.length, 12);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('a write without a call from a conversation is journaled', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plugin-thread-'));
  const file = path.join(dir, 'refusals.jsonl');
  const d = ask({ thread_id: THREAD });
  assert.strictEqual(d.code, 'no_call_context');
  assert.strictEqual(T.journalRefusal(file, d), true);
  const rec = JSON.parse(fs.readFileSync(file, 'utf8').trim());
  assert.strictEqual(rec.decision, 'no_call_context');
  assert.strictEqual(rec.result, 'refused');
  assert.strictEqual(rec.action, 'thread');
  assert.strictEqual(rec.thread_fp.length, 12);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('a request without a thread id is journaled too', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plugin-thread-'));
  const file = path.join(dir, 'refusals.jsonl');
  const d = ask({ session_id: SESSION });
  assert.strictEqual(d.code, 'no_thread_id');
  assert.strictEqual(T.journalRefusal(file, d), true);
  const rec = JSON.parse(fs.readFileSync(file, 'utf8').trim());
  assert.strictEqual(rec.decision, 'no_thread_id');
  assert.strictEqual(rec.refusal, '');
  assert.strictEqual(rec.session_fp.length, 12);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('every early refusal reaches the journal, allowed does not', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plugin-thread-'));
  const file = path.join(dir, 'refusals.jsonl');
  const cases = [
    ask({ thread_id: 'short', session_id: SESSION }),
    ask({ thread_id: THREAD, session_id: 'bad' })
  ];
  for (const d of cases) {
    assert.strictEqual(d.allow, false, d.code);
    assert.strictEqual(T.journalRefusal(file, d), true, d.code);
  }
  const allowed = ask({ thread_id: THREAD, session_id: SESSION });
  assert.strictEqual(T.journalRefusal(file, allowed), false);
  const lines = fs.readFileSync(file, 'utf8').trim().split('\n');
  assert.strictEqual(lines.length, 2);
  assert.deepStrictEqual(lines.map((l) => JSON.parse(l).decision), ['bad_thread_id', 'bad_session_id']);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('allowed decision writes nothing to the refusal journal', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plugin-thread-'));
  const file = path.join(dir, 'refusals.jsonl');
  const d = ask({ thread_id: THREAD, session_id: SESSION });
  assert.strictEqual(T.journalRefusal(file, d), false);
  assert.strictEqual(fs.existsSync(file), false);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('session record without internal id is refused as invalid', () => {
  const d = ask({ thread_id: THREAD, session_id: SESSION }, registryWith({ internal_id: '' }));
  assert.strictEqual(d.code, 'invalid_record');
  assert.strictEqual(d.refusal, 'invalid_record');
});
