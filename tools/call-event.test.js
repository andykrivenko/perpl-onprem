'use strict';
// Tests for tools/call-event.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const C = require('./call-event.js');

const TS = '2026-12-29T00:00:00Z';
const SECRET = 'super-secret-value-12345';

function request(over) {
  return Object.assign({
    call_id: 'call_00000001',
    run_id: 'run_00000001',
    session: 'session_0001',
    identity: 'architect_identity',
    role: 'architect_role',
    tool: 'example_tool',
    arguments: { path: 'example/path.txt' },
    object: 'example/path.txt'
  }, over || {});
}

function allowed(over) {
  return Object.assign({ allowed: true, code: '' }, over || {});
}

function refused(code) {
  return { allowed: false, code: code || 'no_rule' };
}

function event(over, decision, result) {
  const input = Object.assign({ ts: TS, request: request(), decision: allowed() }, over || {});
  if (decision) { input.decision = decision; }
  if (result !== undefined) { input.result = result; }
  const built = C.buildEvent(input);
  assert.strictEqual(built.ok, true, built.reason);
  return built.event;
}

function tempFile() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'call-event-'));
  return { dir: dir, file: path.join(dir, 'calls.jsonl') };
}

function lines(file) {
  return fs.readFileSync(file, 'utf8').trim().split('\n').map((line) => JSON.parse(line));
}

test('an allowed call is written with an empty code and result ok', () => {
  const built = event();
  assert.deepStrictEqual(Object.keys(built).sort(), [
    'arguments', 'call_id', 'code', 'decision', 'identity', 'object',
    'result', 'role', 'run_id', 'session', 'tool', 'ts'
  ]);
  assert.strictEqual(built.decision, 'allowed');
  assert.strictEqual(built.result, 'ok');
  assert.strictEqual(built.code, '');
});

test('a refused call derives result not_executed and keeps the code of its reason', () => {
  const built = event({}, refused('not_in_access'));
  assert.strictEqual(built.decision, 'refused');
  assert.strictEqual(built.result, 'not_executed');
  assert.strictEqual(built.code, 'not_in_access');
});

test('a failed execution is result failed, never dressed up as a refusal', () => {
  const built = event({}, allowed(), 'failed');
  assert.strictEqual(built.decision, 'allowed');
  assert.strictEqual(built.result, 'failed');
  assert.strictEqual(built.code, '');
});

test('the moment comes from outside and a bad moment is refused', () => {
  assert.strictEqual(C.buildEvent({ request: request(), decision: allowed() }).code, 'bad_time');
  assert.strictEqual(C.buildEvent({ ts: '2026-12-29 00:00:00', request: request(), decision: allowed() }).code, 'bad_time');
  assert.strictEqual(C.buildEvent({ ts: '2026-13-29T00:00:00Z', request: request(), decision: allowed() }).ok, true);
});

test('a call that cannot be identified is refused with the missing names', () => {
  const built = C.buildEvent({ ts: TS, request: request({ tool: '' }), decision: allowed() });
  assert.strictEqual(built.ok, false);
  assert.strictEqual(built.code, 'bad_request');
  assert.match(built.reason, /lacks tool/);
});

test('the decision is a boolean from outside, not a string', () => {
  assert.strictEqual(C.buildEvent({ ts: TS, request: request(), decision: { code: 'x' } }).code, 'bad_decision');
  assert.strictEqual(C.buildEvent({ ts: TS, request: request(), decision: { allowed: 'yes' } }).code, 'bad_decision');
});

test('a refusal without a code is refused by the builder', () => {
  const built = C.buildEvent({ ts: TS, request: request(), decision: { allowed: false, code: '' } });
  assert.strictEqual(built.code, 'bad_code');
  const upper = C.buildEvent({ ts: TS, request: request(), decision: { allowed: false, code: 'No_Rule' } });
  assert.strictEqual(upper.code, 'bad_code');
});

test('a contradictory decision and result are refused instead of written', () => {
  const refusedExecuted = C.buildEvent({ ts: TS, request: request(), decision: refused(), result: 'ok' });
  assert.strictEqual(refusedExecuted.code, 'result_contradicts_decision');
  const allowedNotExecuted = C.buildEvent({ ts: TS, request: request(), decision: allowed(), result: 'not_executed' });
  assert.strictEqual(allowedNotExecuted.code, 'result_contradicts_decision');
  const unknown = C.buildEvent({ ts: TS, request: request(), decision: allowed(), result: 'maybe' });
  assert.strictEqual(unknown.code, 'bad_result');
});

test('a token at the top is replaced by the label', () => {
  const built = event({ request: request({ arguments: { path: 'a.txt', token: SECRET } }) });
  assert.strictEqual(built.arguments.token, C.MASK_LABEL);
  assert.strictEqual(built.arguments.path, 'a.txt');
});

test('a secret is masked at any nesting level, in objects and in arrays', () => {
  const args = {
    options: { mode: 'read', password: SECRET, deeper: { authorization: SECRET } },
    items: [{ key: SECRET }, { note: 'plain' }]
  };
  const built = event({ request: request({ arguments: args }) });
  assert.strictEqual(built.arguments.options.password, C.MASK_LABEL);
  assert.strictEqual(built.arguments.options.deeper.authorization, C.MASK_LABEL);
  assert.strictEqual(built.arguments.items[0].key, C.MASK_LABEL);
  assert.strictEqual(built.arguments.options.mode, 'read');
  assert.strictEqual(built.arguments.items[1].note, 'plain');
  assert.strictEqual(JSON.stringify(built).indexOf(SECRET), -1);
});

test('a hidden value never reaches the journal even truncated', () => {
  const long = SECRET + 'x'.repeat(600);
  const built = event({ request: request({ arguments: { api_token: long } }) });
  assert.strictEqual(built.arguments.api_token, C.MASK_LABEL);
  assert.strictEqual(JSON.stringify(built).indexOf(SECRET), -1);
  assert.strictEqual(JSON.stringify(built).indexOf('xxxx'), -1);
});

test('the list of masked fields is a parameter, not a hardcoded set', () => {
  const args = { token: SECRET, pin_code: SECRET };
  const custom = event({ request: request({ arguments: args }), maskFields: ['pin_code'] });
  assert.strictEqual(custom.arguments.pin_code, C.MASK_LABEL);
  assert.strictEqual(custom.arguments.token, SECRET);
  const bySegment = event({ request: request({ arguments: { session_pin: SECRET } }), maskFields: ['pin'] });
  assert.strictEqual(bySegment.arguments.session_pin, C.MASK_LABEL);
  const exact = event({ request: request({ arguments: { 'api-key': SECRET } }) });
  assert.strictEqual(exact.arguments['api-key'], C.MASK_LABEL);
});

test('an empty or malformed list falls back to the default set', () => {
  const args = { token: SECRET };
  assert.strictEqual(event({ request: request({ arguments: args }), maskFields: [] }).arguments.token, C.MASK_LABEL);
  assert.strictEqual(event({ request: request({ arguments: args }), maskFields: 'token' }).arguments.token, C.MASK_LABEL);
  assert.deepStrictEqual(C.maskFieldsOf('token'), C.DEFAULT_MASK_FIELDS);
});

test('an ordinary long value is limited in length by the default and by the parameter', () => {
  const text = 'y'.repeat(600);
  const built = event({ request: request({ arguments: { note: text } }) });
  assert.strictEqual(built.arguments.note.length, C.DEFAULT_MAX_VALUE_LENGTH);
  const shortLimit = event({ request: request({ arguments: { note: text } }), maxValueLength: 10 });
  assert.strictEqual(shortLimit.arguments.note, 'y'.repeat(10));
  const longObject = event({ request: request({ object: 'z'.repeat(600) }) });
  assert.strictEqual(longObject.object.length, 500);
});

test('a call without arguments and without object is written with an empty object and empty object name', () => {
  const built = event({ request: request({ arguments: undefined, object: undefined }) });
  assert.deepStrictEqual(built.arguments, {});
  assert.strictEqual(built.object, '');
});

test('a value that points back to itself is written as null instead of looping', () => {
  const cyclic = { name: 'a' };
  cyclic.self = cyclic;
  const built = event({ request: request({ arguments: cyclic }) });
  assert.strictEqual(built.arguments.name, 'a');
  assert.strictEqual(built.arguments.self, null);
});

test('the journal writes an allowed call', () => {
  const tmp = tempFile();
  assert.strictEqual(C.journalCall(tmp.file, event()), true);
  const records = lines(tmp.file);
  assert.strictEqual(records.length, 1);
  assert.strictEqual(records[0].decision, 'allowed');
  assert.strictEqual(records[0].result, 'ok');
});

test('the journal writes a refused call as well: every call, not only refusals', () => {
  const tmp = tempFile();
  C.journalCall(tmp.file, event());
  C.journalCall(tmp.file, event({}, refused('no_rule')));
  C.journalCall(tmp.file, event({}, allowed(), 'failed'));
  const records = lines(tmp.file);
  assert.strictEqual(records.length, 3);
  assert.deepStrictEqual(records.map((r) => r.decision), ['allowed', 'refused', 'allowed']);
  assert.deepStrictEqual(records.map((r) => r.result), ['ok', 'not_executed', 'failed']);
});

test('the journal rotates instead of growing past the limit', () => {
  const tmp = tempFile();
  C.journalCall(tmp.file, event(), { maxBytes: 10 });
  C.journalCall(tmp.file, event({}, refused('no_rule')), { maxBytes: 10 });
  assert.strictEqual(fs.existsSync(tmp.file + '.1'), true);
  const previous = lines(tmp.file + '.1');
  assert.strictEqual(previous.length, 1);
  assert.strictEqual(previous[0].decision, 'allowed');
  const current = lines(tmp.file);
  assert.strictEqual(current[0].decision, 'refused');
});

test('the journal refuses to write without a path and does not throw', () => {
  assert.strictEqual(C.journalCall('', event()), false);
  assert.strictEqual(C.journalCall(null, event()), false);
  assert.strictEqual(C.journalCall(tempFile().file, null), false);
});
