'use strict';
// Tests for tools/delivery-attempts.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const A = require('./delivery-attempts.js');

function tmp() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'delivery-attempts-'));
}

test('the first delivery of a key is attempt one', () => {
  const s = A.open(tmp());
  assert.strictEqual(s.nextAttempt('r:1', 1000), 1);
  assert.strictEqual(s.count('r:1'), 1);
});

test('a repeated key gets the next number, another key starts from one', () => {
  const s = A.open(tmp());
  assert.strictEqual(s.nextAttempt('r:1', 1000), 1);
  assert.strictEqual(s.nextAttempt('r:1', 2000), 2);
  assert.strictEqual(s.nextAttempt('r:2', 3000), 1);
  assert.strictEqual(s.count('r:1'), 2);
});

test('numbering continues after the service restarts', () => {
  const dir = tmp();
  const before = A.open(dir, { now: 1000 });
  assert.strictEqual(before.nextAttempt('r:1', 1000), 1);
  assert.strictEqual(before.nextAttempt('r:1', 2000), 2);
  const after = A.open(dir, { now: 3000 });
  assert.strictEqual(after.nextAttempt('r:1', 3000), 3);
});

test('one line is appended per attempt, the key and the number are on it', () => {
  const dir = tmp();
  const s = A.open(dir, { now: 1000 });
  s.nextAttempt('r:1', 1000);
  s.nextAttempt('r:1', 2000);
  const lines = fs.readFileSync(path.join(dir, A.FILE), 'utf8').trim().split('\n');
  assert.strictEqual(lines.length, 2);
  assert.deepStrictEqual(JSON.parse(lines[1]), { key: 'r:1', ts: 2000, attempt: 2 });
});

test('a broken line is counted and does not break the numbering', () => {
  const dir = tmp();
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, A.FILE), 'not json\n{"key":"r:1","ts":1000,"attempt":1}\n', 'utf8');
  const s = A.open(dir, { now: 2000 });
  assert.strictEqual(s.skipped(), 1);
  assert.strictEqual(s.nextAttempt('r:1', 2000), 2);
});

test('a chain older than the window starts again at one', () => {
  const dir = tmp();
  const old = A.open(dir, { now: 1000 });
  assert.strictEqual(old.nextAttempt('r:1', 1000), 1);
  const fresh = A.open(dir, { now: 1000 + A.DEFAULT_WINDOW_MS + 1 });
  assert.strictEqual(fresh.count('r:1'), 0);
  assert.strictEqual(fresh.nextAttempt('r:1', 1000 + A.DEFAULT_WINDOW_MS + 1), 1);
});

test('an empty or oversized key is not numbered and is not written', () => {
  const dir = tmp();
  const s = A.open(dir);
  assert.strictEqual(s.nextAttempt('', 1000), 0);
  assert.strictEqual(s.nextAttempt('x'.repeat(A.KEY_MAX + 1), 1000), 0);
  assert.strictEqual(s.size(), 0);
  assert.strictEqual(fs.existsSync(path.join(dir, A.FILE)), false);
});
