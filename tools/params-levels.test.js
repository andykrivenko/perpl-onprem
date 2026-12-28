'use strict';
// Tests for tools/params-levels.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const P = require('./params-levels.js');

function doc(over) {
  return Object.assign({ version: 1, levels: { core: {}, stack: {}, process: {}, run: {} } }, over || {});
}

function codes(result) {
  return result.errors.map(function (e) { return e.code; });
}

test('the schema file declares exactly the four levels the code knows', () => {
  const schema = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'config', 'params-levels-schema.json'), 'utf8'));
  assert.deepStrictEqual(Object.keys(schema.properties.levels.properties), P.LEVELS);
  assert.deepStrictEqual(schema.properties.levels.required, P.LEVELS);
  assert.strictEqual(schema.additionalProperties, false);
});

test('an empty layout of four levels is valid', () => {
  const r = P.validate(doc());
  assert.strictEqual(r.ok, true);
  assert.deepStrictEqual(r.errors, []);
});

test('a parameter on one level only is valid, including a run override of a process name', () => {
  const d = doc();
  d.levels.core = { bridge_port: 8100 };
  d.levels.stack = { check_window_minutes: 15 };
  d.levels.process = { session_ttl_minutes: 120, retries: 2 };
  d.levels.run = { retries: 3, volume_date: '2026-12-29' };
  const r = P.validate(d);
  assert.strictEqual(r.ok, true);
  assert.deepStrictEqual(r.errors, []);
});

test('a process parameter may not shadow a core parameter', () => {
  const d = doc();
  d.levels.core = { bridge_port: 8100 };
  d.levels.process = { bridge_port: 9099 };
  const r = P.validate(d);
  assert.strictEqual(r.ok, false);
  assert.deepStrictEqual(codes(r), ['level_overlap']);
  assert.deepStrictEqual(r.errors[0].levels, ['core', 'process']);
  assert.strictEqual(r.errors[0].name, 'bridge_port');
});

test('no lower level may override the core', () => {
  const d = doc();
  d.levels.core = { scheduler_address: 'http://127.0.0.1:4200' };
  d.levels.stack = { scheduler_address: 'http://elsewhere:4200' };
  d.levels.run = { scheduler_address: 'http://third:4200' };
  const r = P.validate(d);
  assert.strictEqual(r.ok, false);
  assert.deepStrictEqual(codes(r), ['level_overlap', 'level_overlap', 'level_overlap']);
  assert.deepStrictEqual(r.errors.map(function (e) { return e.levels; }), [['core', 'stack'], ['core', 'run'], ['stack', 'run']]);
});

test('a process parameter may not shadow a stack parameter', () => {
  const d = doc();
  d.levels.stack = { check_window_minutes: 15 };
  d.levels.process = { check_window_minutes: 30 };
  const r = P.validate(d);
  assert.strictEqual(r.ok, false);
  assert.deepStrictEqual(r.errors[0].levels, ['stack', 'process']);
});

test('missing and unknown levels are refused', () => {
  const missing = P.validate({ version: 1, levels: { core: {}, stack: {}, process: {} } });
  assert.strictEqual(missing.ok, false);
  assert.deepStrictEqual(codes(missing), ['missing_level']);
  assert.strictEqual(missing.errors[0].level, 'run');
  const unknown = P.validate({ version: 1, levels: { core: {}, stack: {}, process: {}, run: {}, extra: {} } });
  assert.strictEqual(unknown.ok, false);
  assert.deepStrictEqual(codes(unknown), ['unknown_level']);
});

test('bad names and bad version are refused', () => {
  const d = doc();
  d.levels.process = { 'Bad-Name': 1, ok_name: 2 };
  const r = P.validate(d);
  assert.strictEqual(r.ok, false);
  assert.deepStrictEqual(codes(r), ['invalid_name']);
  assert.strictEqual(r.errors[0].name, 'Bad-Name');
  const v = P.validate({ version: 2, levels: { core: {}, stack: {}, process: {}, run: {} } });
  assert.deepStrictEqual(codes(v), ['invalid_version']);
  assert.deepStrictEqual(codes(P.validate({ version: 1 })), ['invalid_levels']);
  assert.deepStrictEqual(codes(P.validate(null)), ['invalid_document']);
});

test('file loading refuses broken input instead of passing silently', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'params-levels-'));
  const good = path.join(dir, 'good.json');
  fs.writeFileSync(good, JSON.stringify(doc()));
  assert.strictEqual(P.loadAndValidate(good).ok, true);
  const broken = path.join(dir, 'broken.json');
  fs.writeFileSync(broken, 'not json');
  assert.deepStrictEqual(codes(P.loadAndValidate(broken)), ['invalid_json']);
  assert.deepStrictEqual(codes(P.loadAndValidate(path.join(dir, 'no-such.json'))), ['read_failed']);
});
