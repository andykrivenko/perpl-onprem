'use strict';
// Tests for tools/session-report.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const R = require('./session-report.js');
const C = require('./call-event.js');

const SESSION = 'session_0001';
const OTHER = 'session_9999';

function event(over) {
  const o = over || {};
  const request = Object.assign({
    call_id: 'call_00000001',
    run_id: 'run_00000001',
    session: SESSION,
    identity: 'architect_identity',
    role: 'architect_role',
    tool: 'example_tool',
    arguments: { path: 'a.txt' },
    object: 'a.txt'
  }, o.request || {});
  const input = {
    ts: o.ts || '2026-12-29T00:00:00Z',
    request: request,
    decision: o.decision || { allowed: true, code: '' }
  };
  if (o.result !== undefined) { input.result = o.result; }
  const built = C.buildEvent(input);
  assert.strictEqual(built.ok, true, built.reason);
  return built.event;
}

function refusedEvent(over, code) {
  return event(Object.assign({ decision: { allowed: false, code: code || 'no_rule' } }, over || {}));
}

function built(events) {
  const result = R.report(SESSION, events);
  assert.strictEqual(result.ok, true, result.reason);
  return result.report;
}

test('an empty journal gives an empty report for the session', () => {
  const report = built([]);
  assert.strictEqual(report.session, SESSION);
  assert.strictEqual(report.calls, 0);
  assert.deepStrictEqual(report.refusals, []);
  assert.deepStrictEqual(report.tools, []);
  assert.deepStrictEqual(report.runs, []);
});

test('calls are counted by decision', () => {
  const report = built([event(), event(), refusedEvent()]);
  assert.strictEqual(report.calls, 3);
  assert.strictEqual(report.allowed, 2);
  assert.strictEqual(report.refused, 1);
});

test('refusals are counted by code and sorted by code', () => {
  const report = built([
    refusedEvent({}, 'no_rule'),
    refusedEvent({}, 'calls_limit'),
    refusedEvent({}, 'no_rule')
  ]);
  assert.deepStrictEqual(report.refusals, [
    { code: 'calls_limit', count: 1 },
    { code: 'no_rule', count: 2 }
  ]);
});

test('tools are counted by decision and sorted by name', () => {
  const report = built([
    event({ request: { tool: 'tool_two' } }),
    event({ request: { tool: 'tool_one' } }),
    refusedEvent({ request: { tool: 'tool_one' } })
  ]);
  assert.deepStrictEqual(report.tools, [
    { tool: 'tool_one', calls: 2, allowed: 1, refused: 1 },
    { tool: 'tool_two', calls: 1, allowed: 1, refused: 0 }
  ]);
});

test('the chain of one run is restored from request to result in time order', () => {
  const report = built([
    event({ ts: '2026-12-29T00:00:03Z', request: { call_id: 'call_00000003' }, result: 'failed' }),
    event({ ts: '2026-12-29T00:00:01Z', request: { call_id: 'call_00000001' } }),
    refusedEvent({ ts: '2026-12-29T00:00:02Z', request: { call_id: 'call_00000002' } }, 'no_rule')
  ]);
  assert.strictEqual(report.runs.length, 1);
  const run = report.runs[0];
  assert.strictEqual(run.run_id, 'run_00000001');
  assert.strictEqual(run.calls, 3);
  assert.strictEqual(run.first_ts, '2026-12-29T00:00:01Z');
  assert.strictEqual(run.last_ts, '2026-12-29T00:00:03Z');
  assert.deepStrictEqual(run.chain.map((c) => c.call_id), ['call_00000001', 'call_00000002', 'call_00000003']);
  assert.deepStrictEqual(run.chain.map((c) => c.result), ['ok', 'not_executed', 'failed']);
  assert.deepStrictEqual(run.chain.map((c) => c.code), ['', 'no_rule', '']);
});

test('two calls at the same moment are ordered by call id, so the chain never depends on file order', () => {
  const report = built([
    event({ request: { call_id: 'call_00000002' } }),
    event({ request: { call_id: 'call_00000001' } })
  ]);
  assert.deepStrictEqual(report.runs[0].chain.map((c) => c.call_id), ['call_00000001', 'call_00000002']);
});

test('runs are counted apart and sorted by their first call', () => {
  const report = built([
    event({ ts: '2026-12-29T00:00:05Z', request: { run_id: 'run_00000002', call_id: 'call_00000002' } }),
    event({ ts: '2026-12-29T00:00:01Z', request: { run_id: 'run_00000001', call_id: 'call_00000001' } }),
    refusedEvent({ ts: '2026-12-29T00:00:06Z', request: { run_id: 'run_00000002', call_id: 'call_00000003' } })
  ]);
  assert.deepStrictEqual(report.runs.map((r) => r.run_id), ['run_00000001', 'run_00000002']);
  assert.strictEqual(report.runs[1].calls, 2);
  assert.strictEqual(report.runs[1].refused, 1);
});

test('events of another session are not part of this report', () => {
  const report = built([event(), event({ request: { session: OTHER } })]);
  assert.strictEqual(report.calls, 1);
  assert.strictEqual(report.tools.length, 1);
});

test('a report without a session or with a malformed event is refused, not guessed', () => {
  assert.strictEqual(R.report('', []).code, 'bad_session');
  assert.strictEqual(R.report(SESSION, 'events').code, 'bad_event');
  assert.strictEqual(R.report(SESSION, [null]).code, 'bad_event');
  assert.strictEqual(R.report(SESSION, [{ ts: 5, call_id: 'c', run_id: 'r', tool: 't', decision: 'allowed', session: SESSION }]).code, 'bad_event');
  assert.strictEqual(R.report(SESSION, [{ ts: 'x', call_id: 'c', run_id: 'r', tool: '', decision: 'allowed' }]).code, 'bad_event');
  assert.strictEqual(R.report(SESSION, [{ ts: 'x', call_id: 'c', run_id: 'r', tool: 't', decision: 'maybe' }]).code, 'bad_event');
});

test('the journal written by step 3 is read back line by line', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'session-report-'));
  const file = path.join(dir, 'calls.jsonl');
  C.journalCall(file, event());
  C.journalCall(file, refusedEvent({ request: { call_id: 'call_00000002' } }));
  const read = R.readJournal(file);
  assert.strictEqual(read.ok, true, read.reason);
  assert.strictEqual(read.events.length, 2);
  const report = R.report(SESSION, read.events).report;
  assert.strictEqual(report.calls, 2);
  assert.strictEqual(report.refused, 1);
});

test('an unreadable line stops the report and names the line', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'session-report-'));
  const file = path.join(dir, 'calls.jsonl');
  fs.writeFileSync(file, JSON.stringify(event()) + '\nnot json\n');
  const read = R.readJournal(file);
  assert.strictEqual(read.ok, false);
  assert.strictEqual(read.code, 'bad_line');
  assert.strictEqual(read.line, 2);
  assert.match(read.reason, /line 2/);
});

test('a journal that cannot be read is reported, not treated as an empty one', () => {
  const missing = R.readJournal(path.join(os.tmpdir(), 'no-such-journal-' + Date.now() + '.jsonl'));
  assert.strictEqual(missing.ok, false);
  assert.strictEqual(missing.code, 'unreadable');
  assert.strictEqual(R.readJournal('').code, 'unreadable');
});

test('the full path journal to report gives the same numbers as the events themselves', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'session-report-'));
  const file = path.join(dir, 'calls.jsonl');
  const events = [
    event({ request: { tool: 'tool_one' } }),
    refusedEvent({ request: { tool: 'tool_one', call_id: 'call_00000002' } }, 'not_in_access'),
    event({ ts: '2026-12-29T00:00:09Z', request: { tool: 'tool_two', call_id: 'call_00000003' }, result: 'failed' })
  ];
  events.forEach((e) => C.journalCall(file, e));
  const read = R.readJournal(file);
  const fromFile = R.report(SESSION, read.events).report;
  const fromMemory = R.report(SESSION, events).report;
  assert.deepStrictEqual(fromFile, fromMemory);
  assert.strictEqual(fromFile.calls, 3);
  assert.deepStrictEqual(fromFile.refusals, [{ code: 'not_in_access', count: 1 }]);
  assert.strictEqual(fromFile.runs[0].chain.length, 3);
});
