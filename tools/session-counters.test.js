'use strict';
// Tests for tools/session-counters.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const S = require('./session-counters.js');
const C = require('./call-event.js');

const SESSION = 'session_0001';
const TS = '2026-12-29T00:00:00Z';

function request(over) {
  return Object.assign({
    call_id: 'call_00000001',
    run_id: 'run_00000001',
    session: SESSION,
    identity: 'architect_identity',
    role: 'architect_role',
    tool: 'example_tool',
    arguments: { path: 'a.txt' },
    object: 'a.txt'
  }, over || {});
}

function event(decision, tool) {
  const built = C.buildEvent({
    ts: TS,
    request: request({ tool: tool || 'example_tool' }),
    decision: decision === 'refused' ? { allowed: false, code: 'no_rule' } : { allowed: true, code: '' }
  });
  assert.strictEqual(built.ok, true, built.reason);
  return built.event;
}

function counted(list) {
  const replayed = S.countersFrom(SESSION, list);
  assert.strictEqual(replayed.ok, true, replayed.reason);
  return replayed.counters;
}

test('empty counters carry the session and zero counts without tools', () => {
  assert.deepStrictEqual(S.emptyCounters(SESSION), { session: SESSION, total: 0, allowed: 0, refused: 0, tools: {} });
});

test('an allowed call moves the total and the allowed count', () => {
  const counters = counted([event('allowed')]);
  assert.strictEqual(counters.total, 1);
  assert.strictEqual(counters.allowed, 1);
  assert.strictEqual(counters.refused, 0);
});

test('a refused call is counted apart from an allowed one', () => {
  const counters = counted([event('allowed'), event('refused')]);
  assert.strictEqual(counters.total, 2);
  assert.strictEqual(counters.allowed, 1);
  assert.strictEqual(counters.refused, 1);
});

test('counts are kept by tool as well as by session', () => {
  const counters = counted([event('allowed', 'tool_one'), event('refused', 'tool_one'), event('allowed', 'tool_two')]);
  assert.deepStrictEqual(counters.tools.tool_one, { total: 2, allowed: 1, refused: 1 });
  assert.deepStrictEqual(counters.tools.tool_two, { total: 1, allowed: 1, refused: 0 });
  assert.strictEqual(counters.total, 3);
});

test('adding a call never mutates the counters it was given', () => {
  const before = counted([event('allowed')]);
  const copy = JSON.parse(JSON.stringify(before));
  const added = S.addCall(before, event('allowed', 'other_tool'));
  assert.strictEqual(added.ok, true);
  assert.deepStrictEqual(before, copy);
  assert.strictEqual(added.counters.total, 2);
  assert.strictEqual(before.total, 1);
});

test('a call of another session is not counted here', () => {
  const built = C.buildEvent({ ts: TS, request: request({ session: 'session_9999' }), decision: { allowed: true, code: '' } });
  const added = S.addCall(S.emptyCounters(SESSION), built.event);
  assert.strictEqual(added.ok, false);
  assert.strictEqual(added.code, 'other_session');
});

test('a malformed call event is refused instead of counted', () => {
  assert.strictEqual(S.addCall(S.emptyCounters(SESSION), null).code, 'bad_event');
  assert.strictEqual(S.addCall(S.emptyCounters(SESSION), { session: SESSION, decision: 'allowed' }).code, 'bad_event');
  assert.strictEqual(S.addCall(S.emptyCounters(SESSION), { session: SESSION, tool: 'example_tool', decision: 'maybe' }).code, 'bad_event');
  assert.strictEqual(S.addCall(null, event('allowed')).code, 'bad_counters');
});

test('without limits the counters never stop a call', () => {
  const counters = counted([event('allowed'), event('refused')]);
  assert.deepStrictEqual(S.checkLimits(counters, {}), { allow: true, code: 'allowed' });
  assert.strictEqual(S.checkLimits(counters, null).allow, true);
});

test('the calls limit stops the session and names the count and the limit', () => {
  const counters = counted([event('allowed'), event('refused')]);
  const decision = S.checkLimits(counters, { maxCalls: 2 });
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'calls_limit');
  assert.strictEqual(decision.count, 2);
  assert.strictEqual(decision.limit, 2);
  assert.match(decision.reason, /made 2 calls, limit 2/);
  assert.strictEqual(S.checkLimits(counters, { maxCalls: 3 }).allow, true);
});

test('the allowed limit counts only allowed calls, so refusals do not eat the allowance', () => {
  const counters = counted([event('allowed'), event('refused'), event('refused')]);
  assert.strictEqual(S.checkLimits(counters, { maxAllowed: 1 }).code, 'allowed_limit');
  assert.strictEqual(S.checkLimits(counters, { maxAllowed: 2 }).allow, true);
});

test('the refused limit counts refusals, so probing ends at the cap', () => {
  const counters = counted([event('refused'), event('refused'), event('allowed')]);
  assert.strictEqual(S.checkLimits(counters, { maxRefused: 2 }).code, 'refused_limit');
  assert.strictEqual(S.checkLimits(counters, { maxRefused: 3 }).allow, true);
});

test('the per tool limit names the tool that reached it', () => {
  const counters = counted([event('allowed', 'tool_one'), event('allowed', 'tool_one'), event('allowed', 'tool_two')]);
  const decision = S.checkLimits(counters, { maxPerTool: 2 });
  assert.strictEqual(decision.code, 'tool_limit');
  assert.strictEqual(decision.tool, 'tool_one');
  assert.match(decision.reason, /tool tool_one was called 2 times/);
});

test('dimensions are checked in a fixed order, so the same state gives the same answer', () => {
  const counters = counted([event('allowed'), event('allowed')]);
  const decision = S.checkLimits(counters, { maxCalls: 2, maxAllowed: 2, maxPerTool: 2 });
  assert.strictEqual(decision.code, 'calls_limit');
});

test('a malformed limit is a refusal, never a silent pass', () => {
  const counters = counted([event('allowed')]);
  assert.strictEqual(S.checkLimits(counters, { maxCalls: '10' }).code, 'bad_limit');
  assert.strictEqual(S.checkLimits(counters, { maxCalls: 0 }).code, 'bad_limit');
  assert.strictEqual(S.checkLimits(counters, { maxCalls: 1.5 }).code, 'bad_limit');
  assert.strictEqual(S.checkLimits(counters, { maxPerTool: -1 }).code, 'bad_limit');
});

test('the counters can be rebuilt from the journal lines of step 3', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'session-counters-'));
  const file = path.join(dir, 'calls.jsonl');
  const events = [event('allowed'), event('refused'), event('allowed', 'tool_two')];
  events.forEach((e) => C.journalCall(file, e));
  const lines = fs.readFileSync(file, 'utf8').trim().split('\n').map((line) => JSON.parse(line));
  assert.deepStrictEqual(counted(lines), counted(events));
  assert.strictEqual(counted(lines).total, 3);
});

test('a call stopped by the counters is written as a refusal with the limit code', () => {
  const counters = counted([event('allowed')]);
  const decision = S.checkLimits(counters, { maxCalls: 1 });
  assert.strictEqual(decision.code, 'calls_limit');
  const built = C.buildEvent({ ts: TS, request: request(), decision: { allowed: false, code: decision.code } });
  assert.strictEqual(built.ok, true, built.reason);
  assert.strictEqual(built.event.decision, 'refused');
  assert.strictEqual(built.event.result, 'not_executed');
  assert.strictEqual(built.event.code, 'calls_limit');
});
