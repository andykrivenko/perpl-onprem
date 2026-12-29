'use strict';
// Tests for tools/delivery-fields.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const F = require('./delivery-fields.js');
const A = require('./delivery-attempts.js');

function tmp() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'delivery-fields-'));
}

function fakeStore() {
  const seen = new Map();
  return {
    nextAttempt: function (key) {
      const n = (seen.get(key) || 0) + 1;
      seen.set(key, n);
      return n;
    }
  };
}

test('a request without a request id says the key was not given', () => {
  const f = F.deliveryFields({}, fakeStore(), 1000);
  assert.deepStrictEqual(f, { delivery_id: '', delivery_attempt: '', delivery_key_source: 'none' });
});

test('a request id becomes the delivery key, the first delivery is attempt one', () => {
  const f = F.deliveryFields({ 'x-request-id': 'abc-1' }, fakeStore(), 1000);
  assert.deepStrictEqual(f, { delivery_id: 'abc-1', delivery_attempt: 1, delivery_key_source: 'header' });
});

test('the same request id twice gives one key and two attempt numbers', () => {
  const store = fakeStore();
  const first = F.deliveryFields({ 'x-request-id': 'abc-1' }, store, 1000);
  const second = F.deliveryFields({ 'x-request-id': 'abc-1' }, store, 2000);
  assert.strictEqual(first.delivery_id, second.delivery_id);
  assert.strictEqual(first.delivery_attempt, 1);
  assert.strictEqual(second.delivery_attempt, 2);
});

test('the attempt number survives a restart because it is read from the file', () => {
  const dir = tmp();
  const first = F.deliveryFields({ 'x-request-id': 'abc-1' }, A.open(dir, { now: 1000 }), 1000);
  const again = F.deliveryFields({ 'x-request-id': 'abc-1' }, A.open(dir, { now: 2000 }), 2000);
  assert.strictEqual(first.delivery_attempt, 1);
  assert.strictEqual(again.delivery_attempt, 2);
});

test('an unusable request id is treated as not given', () => {
  const store = fakeStore();
  assert.strictEqual(F.deliveryFields({ 'x-request-id': '' }, store, 1000).delivery_key_source, 'none');
  assert.strictEqual(F.deliveryFields({ 'x-request-id': '   ' }, store, 1000).delivery_key_source, 'none');
  assert.strictEqual(F.deliveryFields({ 'x-request-id': 'x'.repeat(F.KEY_MAX + 1) }, store, 1000).delivery_key_source, 'none');
  assert.strictEqual(F.deliveryFields({ 'x-request-id': ['a', 'b'] }, store, 1000).delivery_key_source, 'none');
});

test('a failing counter leaves the key visible and the number unknown', () => {
  const store = { nextAttempt: function () { return 0; } };
  const f = F.deliveryFields({ 'x-request-id': 'abc-1' }, store, 1000);
  assert.deepStrictEqual(f, { delivery_id: 'abc-1', delivery_attempt: 0, delivery_key_source: 'header' });
});

test('a missing counter does not throw and does not invent a number', () => {
  const f = F.deliveryFields({ 'x-request-id': 'abc-1' }, null, 1000);
  assert.deepStrictEqual(f, { delivery_id: 'abc-1', delivery_attempt: 0, delivery_key_source: 'header' });
});
