'use strict';
// Tests for tools/document-retention.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const R = require('./document-retention.js');

const CLOSED = '2026-12-20T00:00:00Z';

function sessionRecord(over) {
  return Object.assign({ id: 'contract-draft', scope: 'session', retention_days: 7 }, over || {});
}

function libraryRecord(over) {
  return Object.assign({ id: 'policy-library', scope: 'library', retention_days: 365 }, over || {});
}

test('open session keeps everything', () => {
  const decision = R.decide({ record: sessionRecord(), closedAt: '', now: '2027-06-01T00:00:00Z' });
  assert.strictEqual(decision.action, 'keep');
  assert.strictEqual(decision.code, 'keep_open');
  assert.strictEqual(decision.due, '');
});

test('retention zero deletes the document when the session closes', () => {
  const decision = R.decide({ record: sessionRecord({ retention_days: 0 }), closedAt: CLOSED, now: CLOSED });
  assert.strictEqual(decision.action, 'delete');
  assert.strictEqual(decision.code, 'delete_at_close');
  assert.strictEqual(decision.due, '2026-12-20T00:00:00.000Z');
});

test('retention within its term keeps the document and names the due moment', () => {
  const decision = R.decide({ record: sessionRecord(), closedAt: CLOSED, now: '2026-12-22T00:00:00Z' });
  assert.strictEqual(decision.action, 'keep');
  assert.strictEqual(decision.code, 'keep_until');
  assert.strictEqual(decision.due, '2026-12-27T00:00:00.000Z');
});

test('retention past its term deletes the document', () => {
  const decision = R.decide({ record: sessionRecord(), closedAt: CLOSED, now: '2026-12-28T00:00:00Z' });
  assert.strictEqual(decision.action, 'delete');
  assert.strictEqual(decision.code, 'delete_due');
});

test('the exact due moment deletes, one millisecond earlier keeps', () => {
  const due = '2026-12-27T00:00:00Z';
  const exact = R.decide({ record: sessionRecord(), closedAt: CLOSED, now: due });
  assert.strictEqual(exact.action, 'delete');
  const before = R.decide({ record: sessionRecord(), closedAt: CLOSED, now: '2026-12-26T23:59:59.999Z' });
  assert.strictEqual(before.action, 'keep');
});

test('due moment crosses the month boundary exactly', () => {
  const decision = R.decide({ record: sessionRecord({ retention_days: 7 }), closedAt: '2026-12-28T12:00:00Z', now: '2026-12-29T00:00:00Z' });
  assert.strictEqual(decision.due, '2027-01-04T12:00:00.000Z');
  assert.strictEqual(R.dueAt('2026-12-28T12:00:00Z', 7), decision.due);
});

test('a missing current moment keeps the file and is never replaced by a clock', () => {
  for (const now of [undefined, null, '', 'today']) {
    const decision = R.decide({ record: sessionRecord({ retention_days: 0 }), closedAt: CLOSED, now: now });
    assert.strictEqual(decision.action, 'keep', String(now));
    assert.strictEqual(decision.code, 'bad_time', String(now));
  }
});

test('an unusable close moment keeps the file', () => {
  for (const closedAt of ['yesterday', '2026-13-40T00:00:00Z']) {
    const decision = R.decide({ record: sessionRecord({ retention_days: 0 }), closedAt: closedAt, now: '2026-12-29T00:00:00Z' });
    assert.strictEqual(decision.action, 'keep', closedAt);
    assert.strictEqual(decision.code, 'bad_time', closedAt);
  }
});

test('a bad record keeps the file', () => {
  for (const record of [null, [], 'record', sessionRecord({ retention_days: -1 }), sessionRecord({ retention_days: 7.5 }), sessionRecord({ scope: 'elsewhere' })]) {
    const decision = R.decide({ record: record, closedAt: CLOSED, now: '2026-12-29T00:00:00Z' });
    assert.strictEqual(decision.action, 'keep', JSON.stringify(record));
    assert.strictEqual(decision.code, 'bad_record', JSON.stringify(record));
  }
});

test('library document is never deleted by a session close', () => {
  for (const retention of [0, 1, 365, 3650]) {
    const decision = R.decide({ record: libraryRecord({ retention_days: retention }), closedAt: CLOSED, now: '2030-01-01T00:00:00Z' });
    assert.strictEqual(decision.action, 'keep', String(retention));
    assert.strictEqual(decision.code, 'keep_library', String(retention));
  }
});

test('bounds of retention are accepted and beyond them refused', () => {
  for (const good of [0, 3650]) {
    const decision = R.decide({ record: sessionRecord({ retention_days: good }), closedAt: CLOSED, now: CLOSED });
    assert.notStrictEqual(decision.code, 'bad_record', String(good));
  }
  const beyond = R.decide({ record: sessionRecord({ retention_days: 3651 }), closedAt: CLOSED, now: CLOSED });
  assert.strictEqual(beyond.code, 'bad_record');
});

test('decide is pure: same answer twice and no clock in the result', () => {
  const request = { record: sessionRecord(), closedAt: CLOSED, now: '2026-12-22T00:00:00Z' };
  const first = R.decide(request);
  const second = R.decide(request);
  assert.deepStrictEqual(first, second);
  assert.strictEqual(Object.prototype.hasOwnProperty.call(first, 'ts'), false);
});
