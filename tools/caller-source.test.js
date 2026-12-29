'use strict';
// Tests for tools/caller-source.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const C = require('./caller-source.js');

test('source port comes from the socket', () => {
  const r = C.callerSource({ socket: { remoteAddress: '127.0.0.1', remotePort: 54321 }, headers: {} });
  assert.deepStrictEqual(r, { src_port: 54321, via_proxy: false });
});

test('missing socket gives a null port and no crash', () => {
  assert.deepStrictEqual(C.callerSource({ headers: {} }), { src_port: null, via_proxy: false });
  assert.deepStrictEqual(C.callerSource(null), { src_port: null, via_proxy: false });
});

test('a non numeric port is reported as null, not as text', () => {
  const r = C.callerSource({ socket: { remotePort: '54321' }, headers: {} });
  assert.strictEqual(r.src_port, null);
});

test('a forwarded header marks the call as coming through the tunnel', () => {
  const r = C.callerSource({ socket: { remotePort: 1000 }, headers: { 'x-forwarded-for': '203.0.113.9' } });
  assert.strictEqual(r.via_proxy, true);
});

test('every known proxy header marks the call', () => {
  C.PROXY_HEADERS.forEach(function (name) {
    const headers = {};
    headers[name] = '203.0.113.9';
    assert.strictEqual(C.callerSource({ socket: { remotePort: 1 }, headers: headers }).via_proxy, true, name);
  });
});

test('an empty proxy header value does not mark the call', () => {
  const r = C.callerSource({ socket: { remotePort: 1 }, headers: { 'x-forwarded-for': '' } });
  assert.strictEqual(r.via_proxy, false);
});

test('an unrelated header does not mark the call', () => {
  const r = C.callerSource({ socket: { remotePort: 1 }, headers: { 'content-type': 'application/json' } });
  assert.strictEqual(r.via_proxy, false);
});
