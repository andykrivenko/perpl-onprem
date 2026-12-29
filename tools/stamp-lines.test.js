'use strict';
// Tests for tools/stamp-lines.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const { execFileSync } = require('child_process');
const S = require('./stamp-lines.js');

const FIXED = new Date(2026, 11, 30, 1, 2, 3, 4);

function collect() {
  const out = [];
  const stamper = new S.LineStamper(function (text) { out.push(text); }, function () { return FIXED; });
  return { out: out, stamper: stamper };
}

test('stamp is zero padded to milliseconds', () => {
  assert.strictEqual(S.formatStamp(FIXED), '2026-12-30 01:02:03.004');
});

test('a line gets one prefix and keeps its text', () => {
  assert.strictEqual(S.stampLine('2026-12-30 01:02:03.004', 'server listening on http://127.0.0.1:4096'),
    '2026-12-30 01:02:03.004 server listening on http://127.0.0.1:4096');
});

test('an empty line gets a stamp without trailing space', () => {
  assert.strictEqual(S.stampLine('2026-12-30 01:02:03.004', ''), '2026-12-30 01:02:03.004');
});

test('each line of a multi line chunk is stamped separately', () => {
  const c = collect();
  c.stamper.write('one\ntwo\nthree\n');
  assert.deepStrictEqual(c.out, [
    '2026-12-30 01:02:03.004 one\n',
    '2026-12-30 01:02:03.004 two\n',
    '2026-12-30 01:02:03.004 three\n'
  ]);
});

test('carriage return before newline is not kept in the line', () => {
  const c = collect();
  c.stamper.write('first\r\nsecond\r\n');
  assert.deepStrictEqual(c.out, [
    '2026-12-30 01:02:03.004 first\n',
    '2026-12-30 01:02:03.004 second\n'
  ]);
});

test('a line split across chunks is stamped once, after the rest arrives', () => {
  const c = collect();
  c.stamper.write('par');
  assert.deepStrictEqual(c.out, []);
  c.stamper.write('tial\n');
  assert.deepStrictEqual(c.out, ['2026-12-30 01:02:03.004 partial\n']);
});

test('a tail without a newline is stamped at end of stream', () => {
  const c = collect();
  c.stamper.write('no newline at end');
  c.stamper.end();
  assert.deepStrictEqual(c.out, ['2026-12-30 01:02:03.004 no newline at end\n']);
});

test('nothing is emitted for an empty stream', () => {
  const c = collect();
  c.stamper.end();
  assert.deepStrictEqual(c.out, []);
});

test('the command line filter stamps stdin and exits', () => {
  const script = path.join(__dirname, 'stamp-lines.js');
  const out = execFileSync(process.execPath, [script], { input: 'alpha\nbeta\n', encoding: 'utf8' });
  const lines = out.split('\n').filter(function (l) { return l.length > 0; });
  assert.strictEqual(lines.length, 2);
  assert.match(lines[0], /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} alpha$/);
  assert.match(lines[1], /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} beta$/);
});
