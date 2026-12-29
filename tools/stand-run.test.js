'use strict';
// Tests of the stand runner: series counting, the green/red decision and the
// journal record. All runs are fake, so the tests prove the runner logic and
// never depend on the scenarios themselves.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const runner = require('./stand-run');
const scenarios = require('./stand-scenarios');

function greenPytest() {
  return { status: 0, stdout: '2 passed in 0.10s\n', stderr: '' };
}

function greenNode() {
  return { status: 0, stdout: '# tests 2\n# pass 2\n# fail 0\n# skipped 0\n', stderr: '' };
}

test('pytest summary is read from the last counts line', () => {
  assert.strictEqual(runner.parsePytest('....\n2 passed in 0.10s\n').passed, 2);
  const mixed = runner.parsePytest('F.\n1 failed, 1 passed, 2 warnings in 0.20s\n');
  assert.strictEqual(mixed.failed, 1);
  assert.strictEqual(mixed.passed, 1);
  assert.strictEqual(runner.parsePytest('1 skipped, 1 passed in 0.1s\n').skipped, 1);
  assert.strictEqual(runner.parsePytest('1 error in 0.1s\n').errors, 1);
  assert.strictEqual(runner.parsePytest('no tests ran in 0.01s\n').passed, null);
});

test('node summary is read from the counters block', () => {
  const c = runner.parseNode('# tests 3\n# pass 3\n# fail 0\n# skipped 0\n');
  assert.strictEqual(c.pass, 3);
  assert.strictEqual(c.fail, 0);
  assert.strictEqual(runner.parseNode('nothing here\n').pass, null);
});

test('a run is green only when the expected number passed and nothing was lost', () => {
  assert.strictEqual(runner.judge('pytest', { passed: 2, failed: 0, errors: 0, skipped: 0, xfailed: 0, xpassed: 0 }, 2), null);
  assert.match(runner.judge('pytest', { passed: 1, failed: 0, errors: 0, skipped: 1, xfailed: 0, xpassed: 0 }, 2), /пропущено/);
  assert.match(runner.judge('pytest', { passed: 1, failed: 0, errors: 0, skipped: 0, xfailed: 0, xpassed: 0 }, 2), /пройдено 1 из 2/);
  assert.match(runner.judge('pytest', { passed: null, failed: 0, errors: 0, skipped: 0, xfailed: 0, xpassed: 0 }, 2), /не разобран/);
  assert.match(runner.judge('node', { pass: 1, fail: 0, skipped: 0, cancelled: 0 }, 2), /пройдено 1 из 2/);
  assert.strictEqual(runner.judge('node', { pass: 2, fail: 0, skipped: 0, cancelled: 0 }, 2), null);
});

test('a zero exit code with a lost test is red, not green', () => {
  const scenario = { id: 'x', targets: [{ kind: 'pytest', ids: ['t.py'], expected: 2 }] };
  const ok = runner.runOnce(scenario, { root: '.', spawn: greenPytest });
  assert.strictEqual(ok.ok, true);
  const lost = runner.runOnce(scenario, {
    root: '.', spawn: () => ({ status: 0, stdout: '1 passed in 0.1s\n', stderr: '' }),
  });
  assert.strictEqual(lost.ok, false);
  assert.match(lost.reason, /пройдено 1 из 2/);
});

test('a non-zero exit code is red even when the summary looks complete', () => {
  const scenario = { id: 'x', targets: [{ kind: 'node', files: ['t.test.js'], expected: 2 }] };
  const r = runner.runOnce(scenario, {
    root: '.', spawn: () => ({ status: 3, stdout: '# pass 2\n# fail 0\n# skipped 0\n', stderr: '' }),
  });
  assert.strictEqual(r.ok, false);
  assert.match(r.reason, /код возврата 3/);
});

test('a series of k green runs passes and counts every run', () => {
  const scenario = { id: 'x', targets: [{ kind: 'pytest', ids: ['t.py'], expected: 2 }] };
  const s = runner.runSeries(scenario, { k: 5, root: '.', spawn: greenPytest });
  assert.strictEqual(s.result, 'pass');
  assert.strictEqual(s.successes, 5);
  assert.deepStrictEqual(s.failures, []);
});

test('a failure inside the series resets the count and ends the series', () => {
  const scenario = { id: 'x', targets: [{ kind: 'pytest', ids: ['t.py'], expected: 2 }] };
  let n = 0;
  const s = runner.runSeries(scenario, {
    k: 5,
    root: '.',
    spawn: () => {
      n += 1;
      return n === 3 ? { status: 1, stdout: '1 failed, 1 passed in 0.1s\n', stderr: '' } : greenPytest();
    },
  });
  assert.strictEqual(s.result, 'fail');
  assert.strictEqual(s.successes, 2);
  assert.strictEqual(s.failures.length, 1);
  assert.strictEqual(s.failures[0].run, 3);
  assert.strictEqual(n, 3);
});

test('a failure on the first run leaves zero successes', () => {
  const scenario = { id: 'x', targets: [{ kind: 'node', files: ['t.test.js'], expected: 2 }] };
  const s = runner.runSeries(scenario, {
    k: 5, root: '.', spawn: () => ({ status: 1, stdout: '# pass 0\n# fail 2\n# skipped 0\n', stderr: '' }),
  });
  assert.strictEqual(s.result, 'fail');
  assert.strictEqual(s.successes, 0);
  assert.strictEqual(s.failures[0].run, 1);
});

test('the journal record carries the scenario, the series, the commit and fingerprints', () => {
  const scenario = scenarios.byId('v1');
  const series = { result: 'pass', k: 5, successes: 5, failures: [] };
  const rec = runner.journalRecord(scenario, series, {
    ts: '2026-12-30T00:00:00Z',
    commit: 'abc123',
    code: [{ path: 'tools/stand-run.js', sha256: 'AA' }],
    files: [{ path: 'catalog/perpl-session/flow.py', sha256: 'BB' }],
  });
  assert.strictEqual(rec.scenario, 'v1');
  assert.strictEqual(rec.group, 'v');
  assert.strictEqual(rec.k, 5);
  assert.strictEqual(rec.successes, 5);
  assert.strictEqual(rec.result, 'pass');
  assert.strictEqual(rec.commit, 'abc123');
  assert.strictEqual(rec.code[0].sha256, 'AA');
  assert.strictEqual(rec.files[0].sha256, 'BB');
  assert.strictEqual(rec.targets[0].expected, 2);
});

test('the journal is append only and machine readable', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'stand-journal-'));
  const file = path.join(dir, 'nested', 'runs.jsonl');
  const rec = runner.journalRecord(scenarios.byId('v1'), { result: 'pass', k: 1, successes: 1, failures: [] },
    { ts: '2026-12-30T00:00:00Z', commit: 'abc', code: [], files: [] });
  runner.appendJournal(file, rec);
  runner.appendJournal(file, rec);
  const lines = fs.readFileSync(file, 'utf8').trim().split('\n');
  assert.strictEqual(lines.length, 2);
  assert.strictEqual(JSON.parse(lines[0]).scenario, 'v1');
});

test('the summary line tells a pass and a fail apart', () => {
  const scenario = { id: 'v1', title: 'Сценарий' };
  assert.match(runner.summaryLine(scenario, { result: 'pass', k: 5, successes: 5, failures: [] }), /серия пройдена/);
  const fail = runner.summaryLine(scenario, { result: 'fail', k: 5, successes: 2,
    failures: [{ run: 3, reason: 'провалено 1' }] });
  assert.match(fail, /отказ на прогоне 3/);
  assert.match(fail, /серия провалена/);
});

test('main returns zero only when every scenario passes its series', () => {
  const logs = [];
  const green = runner.main(['--scenario', 'v1', '--k', '2', '--no-journal', '--root', '.'],
    { spawn: greenPytest, log: (s) => logs.push(s), now: () => new Date('2026-12-30T00:00:00Z') });
  assert.strictEqual(green, 0);
  assert.match(logs.join('\n'), /Итог: пройдено сценариев 1 из 1, серия k=2/);

  const red = runner.main(['--scenario', 'v1', '--k', '2', '--no-journal', '--root', '.'],
    { spawn: () => ({ status: 0, stdout: '1 passed in 0.1s\n', stderr: '' }), log: () => {} });
  assert.strictEqual(red, 1);
});

test('main writes one journal record per series', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'stand-main-'));
  const code = runner.main(['--scenario', 'v1', '--k', '1', '--journal', 'runs.jsonl', '--root', dir],
    { spawn: greenPytest, log: () => {}, now: () => new Date('2026-12-30T00:00:00Z') });
  assert.strictEqual(code, 0);
  const lines = fs.readFileSync(path.join(dir, 'runs.jsonl'), 'utf8').trim().split('\n');
  assert.strictEqual(lines.length, 1);
  const rec = JSON.parse(lines[0]);
  assert.strictEqual(rec.scenario, 'v1');
  assert.strictEqual(rec.ts, '2026-12-30T00:00:00Z');
  assert.strictEqual(rec.k, 1);
});

test('bad arguments are refused with code two', () => {
  const logs = [];
  const log = (s) => logs.push(s);
  assert.strictEqual(runner.main(['--k', '0'], { log, spawn: greenPytest }), 2);
  assert.strictEqual(runner.main(['--scenario', 'zz'], { log, spawn: greenPytest }), 2);
  assert.strictEqual(runner.main(['--group', 'zz'], { log, spawn: greenPytest }), 2);
  assert.strictEqual(runner.main(['--nope'], { log, spawn: greenPytest }), 2);
});

test('the reference scenario set covers all seven scenarios of analysis 16.7', () => {
  const list = scenarios.byGroup('v');
  assert.deepStrictEqual(list.map((s) => s.id), ['v1', 'v2', 'v3', 'v4', 'v5', 'v6', 'v7']);
  for (const s of list) {
    assert.ok(s.targets.length > 0, s.id);
    for (const t of s.targets) {
      assert.ok(Number.isInteger(t.expected) && t.expected > 0, `${s.id} expected`);
    }
    assert.ok(s.files.length > 0, s.id);
  }
  assert.strictEqual(scenarios.byId('nope'), null);
});

test('the S4 failure set covers scenarios a1 to a4', () => {
  const list = scenarios.byGroup('a');
  assert.deepStrictEqual(list.map((s) => s.id), ['a1', 'a2', 'a3', 'a4']);
  for (const s of list) {
    assert.ok(s.targets.length > 0, s.id);
    for (const t of s.targets) {
      assert.ok(Number.isInteger(t.expected) && t.expected > 0, `${s.id} expected`);
    }
    assert.ok(s.files.length > 0, s.id);
    for (const f of s.files) { assert.ok(fs.existsSync(path.join(__dirname, '..', f)), `${s.id} ${f}`); }
  }
});

test('the adversarial set covers scenarios b1 to b3 with live policy targets', () => {
  const list = scenarios.byGroup('b');
  assert.deepStrictEqual(list.map((s) => s.id), ['b1', 'b2', 'b3']);
  for (const s of list) {
    assert.ok(s.targets.length > 0, s.id);
    for (const t of s.targets) {
      assert.ok(Number.isInteger(t.expected) && t.expected > 0, `${s.id} expected`);
    }
    assert.ok(s.files.length > 0, s.id);
    for (const f of s.files) { assert.ok(fs.existsSync(path.join(__dirname, '..', f)), `${s.id} ${f}`); }
  }
});
