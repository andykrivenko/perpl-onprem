'use strict';
// Tests for tools/session-request.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const R = require('./session-request.js');

const EXT = 'ext-session-0001';
const INTERNAL = 'ses_internal_0001';
const OWNER = 'a1b2c3d4e5f6';
const OTHER = '0f0e0d0c0b0a';
const NOW = '2026-12-29T00:00:00.000Z';
const FUTURE = '2026-12-29T02:00:00.000Z';

function registryWith() {
  const r = {};
  r[EXT] = { external_id: EXT, internal_id: INTERNAL, owner: OWNER, created: NOW, expires: FUTURE, state: 'open', name: '' };
  return r;
}

function body(over) {
  return JSON.stringify(Object.assign({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'opencode_fire' } }, over || {}));
}

test('session id comes from the explicit body field before the header', () => {
  const raw = body({ params: { session_id: EXT } });
  const found = R.sessionIdOf(JSON.parse(raw), { 'mcp-session-id': 'header-session-1' });
  assert.strictEqual(found.externalId, EXT);
  assert.strictEqual(found.source, 'body');
});

test('header is a fallback and its absence is reported as none', () => {
  const b = JSON.parse(body());
  const h = R.sessionIdOf(b, { 'mcp-session-id': 'header-session-1' });
  assert.strictEqual(h.externalId, 'header-session-1');
  assert.strictEqual(h.source, 'header');
  const n = R.sessionIdOf(b, {});
  assert.strictEqual(n.externalId, '');
  assert.strictEqual(n.source, 'none');
});

test('request id keeps numbers and strings apart', () => {
  assert.strictEqual(R.requestIdOf({ id: 7 }), 'n:7');
  assert.strictEqual(R.requestIdOf({ id: '7' }), 's:7');
  assert.strictEqual(R.requestIdOf({}), '');
});

test('a request without a session id starts a new session', () => {
  const p = R.plan({ raw: body(), headers: {}, owner: OWNER, now: NOW, registry: {}, seen: {} });
  assert.strictEqual(p.mode, 'new');
  assert.strictEqual(p.code, 'no_session_id');
  assert.strictEqual(p.refusal, '');
});

test('a known session of the same owner continues with the internal id', () => {
  const p = R.plan({ raw: body({ params: { session_id: EXT } }), headers: {}, owner: OWNER, now: NOW, registry: registryWith(), seen: {} });
  assert.strictEqual(p.mode, 'continue');
  assert.strictEqual(p.internalId, INTERNAL);
  assert.strictEqual(p.source, 'body');
});

test('a foreign session starts a new one and is marked for the journal', () => {
  const p = R.plan({ raw: body({ params: { session_id: EXT } }), headers: {}, owner: OTHER, now: NOW, registry: registryWith(), seen: {} });
  assert.strictEqual(p.mode, 'new');
  assert.strictEqual(p.code, 'foreign_session');
  assert.strictEqual(p.refusal, 'foreign_session');
  assert.strictEqual(p.internalId, undefined);
});

test('an explicit new session request wins over a known session', () => {
  const p = R.plan({ raw: body({ params: { session_id: EXT, new_session: true } }), headers: {}, owner: OWNER, now: NOW, registry: registryWith(), seen: {} });
  assert.strictEqual(p.mode, 'new');
  assert.strictEqual(p.code, 'explicit_new');
});

test('a repeated delivery of one request id does not start a second turn', () => {
  const seen = {};
  const first = R.plan({ raw: body({ params: { session_id: EXT } }), headers: {}, owner: OWNER, now: NOW, registry: registryWith(), seen: seen });
  assert.strictEqual(first.mode, 'continue');
  const second = R.plan({ raw: body({ params: { session_id: EXT } }), headers: {}, owner: OWNER, now: NOW, registry: registryWith(), seen: seen });
  assert.strictEqual(second.mode, 'duplicate');
  assert.strictEqual(second.code, 'duplicate_request');
  const other = R.plan({ raw: body({ id: 2, params: { session_id: EXT } }), headers: {}, owner: OWNER, now: NOW, registry: registryWith(), seen: seen });
  assert.strictEqual(other.mode, 'continue');
});

test('a body that is not a JSON object is rejected, not passed silently', () => {
  assert.strictEqual(R.plan({ raw: 'not json', owner: OWNER, now: NOW, seen: {} }).code, 'invalid_body');
  assert.strictEqual(R.plan({ raw: '[1,2]', owner: OWNER, now: NOW, seen: {} }).mode, 'reject');
  assert.strictEqual(R.plan({ raw: '', owner: OWNER, now: NOW, seen: {} }).mode, 'reject');
});

test('a repeated delivery is refused after a restart when the store is on disk', () => {
  const fs = require('fs');
  const os = require('os');
  const path = require('path');
  const D = require('./delivery-store.js');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'delivery-'));
  const first = D.open(dir, { now: Date.parse(NOW) });
  const p1 = R.plan({ raw: body({ params: { session_id: EXT } }), headers: {}, owner: OWNER, now: NOW, registry: registryWith(), store: first });
  assert.strictEqual(p1.mode, 'continue');
  const afterRestart = D.open(dir, { now: Date.parse(NOW) });
  const p2 = R.plan({ raw: body({ params: { session_id: EXT } }), headers: {}, owner: OWNER, now: NOW, registry: registryWith(), store: afterRestart });
  assert.strictEqual(p2.mode, 'duplicate');
  assert.strictEqual(p2.code, 'duplicate_request');
});
