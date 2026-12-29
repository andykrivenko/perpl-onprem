'use strict';
// Tests for tools/delivery-store.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const D = require('./delivery-store.js');

function tmp() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'delivery-store-'));
}

test('a remembered key is still known after the process restarts', () => {
  const dir = tmp();
  const before = D.open(dir, { now: 1000 });
  assert.strictEqual(before.isDuplicate('s:7'), false);
  assert.strictEqual(before.remember('s:7', 1000), true);
  const after = D.open(dir, { now: 2000 });
  assert.strictEqual(after.isDuplicate('s:7'), true);
});

test('the same key is written once, not on every delivery', () => {
  const dir = tmp();
  const s = D.open(dir);
  assert.strictEqual(s.remember('s:7'), true);
  assert.strictEqual(s.remember('s:7'), false);
  const lines = fs.readFileSync(path.join(dir, D.FILE), 'utf8').trim().split('\n');
  assert.strictEqual(lines.length, 1);
  assert.strictEqual(JSON.parse(lines[0]).key, 's:7');
});

test('a key that is not a string of the right length is refused', () => {
  const dir = tmp();
  const s = D.open(dir);
  for (const bad of ['', null, 7, {}, 'x'.repeat(D.KEY_MAX + 1)]) {
    assert.strictEqual(s.isDuplicate(bad), false);
    assert.strictEqual(s.remember(bad), false);
  }
  assert.strictEqual(fs.existsSync(path.join(dir, D.FILE)), false);
});

test('a broken line is counted and does not hide the good ones', () => {
  const dir = tmp();
  const s = D.open(dir);
  s.remember('s:1', 1000);
  fs.appendFileSync(path.join(dir, D.FILE), 'not json\n{"key":""}\n', 'utf8');
  const again = D.open(dir, { now: 1000 });
  assert.strictEqual(again.skipped(), 2);
  assert.strictEqual(again.isDuplicate('s:1'), true);
});

test('a key older than the window is dropped at startup', () => {
  const dir = tmp();
  const s = D.open(dir);
  s.remember('s:old', 1000);
  const fresh = D.open(dir, { now: 1000 + D.DEFAULT_WINDOW_MS + 1 });
  assert.strictEqual(fresh.isDuplicate('s:old'), false);
  const inside = D.open(dir, { now: 1000 + 1000 });
  assert.strictEqual(inside.isDuplicate('s:old'), true);
});

test('the file only grows: earlier keys are not rewritten', () => {
  const dir = tmp();
  const s = D.open(dir);
  s.remember('s:1', 1000);
  const first = fs.readFileSync(path.join(dir, D.FILE), 'utf8');
  s.remember('s:2', 1001);
  const both = fs.readFileSync(path.join(dir, D.FILE), 'utf8');
  assert.strictEqual(both.startsWith(first), true);
  assert.strictEqual(both.trim().split('\n').length, 2);
});
