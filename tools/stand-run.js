'use strict';
// Runner of the behavioral stand (plan step 18a, document
// perpl-stend-povedencheskih-proverok-18a). It runs every scenario of the set
// as a series of k consecutive runs and decides the stand outcome by the
// criterion of the document: a scenario is green only when all k runs are
// green, and a run is green only when the process exited zero, the expected
// number of tests passed, nothing failed and nothing was skipped.
//
// The stand is a gate for step 24, so partial success is red: the exit code is
// zero only when every selected scenario passed its whole series.
//
// Nothing here touches live paths or services: the scenarios call the test
// files of the repository, which stand hermetic by construction.
//
// Usage:
//   node tools/stand-run.js [--group v|a|b] [--scenario ID]... [--k 5]
//        [--journal stand/runs.jsonl] [--no-journal] [--root DIR]
//        [--python CMD] [--timeout MS]
const { spawnSync } = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const scenariosLib = require('./stand-scenarios');

const DEFAULT_K = 5;
const DEFAULT_JOURNAL = 'stand/runs.jsonl';
const DEFAULT_TIMEOUT_MS = 600000;
const TAIL_MAX = 2000;

function sha256File(file) {
  try {
    return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex').toUpperCase();
  } catch (e) {
    return '';
  }
}

function parsePytest(text) {
  const body = String(text || '');
  const re = /(\d+) (passed|failed|errors?|skipped|xfailed|xpassed)\b/g;
  const counts = {};
  let m;
  while ((m = re.exec(body)) !== null) {
    const key = m[2] === 'error' ? 'errors' : m[2];
    counts[key] = Number(m[1]);
  }
  return {
    passed: counts.passed === undefined ? null : counts.passed,
    failed: counts.failed || 0,
    errors: counts.errors || 0,
    skipped: counts.skipped || 0,
    xfailed: counts.xfailed || 0,
    xpassed: counts.xpassed || 0,
  };
}

function parseNode(text) {
  const body = String(text || '');
  const counts = {};
  const re = /^# (pass|fail|skipped|todo|cancelled) (\d+)$/gm;
  let m;
  while ((m = re.exec(body)) !== null) { counts[m[1]] = Number(m[2]); }
  return {
    pass: counts.pass === undefined ? null : counts.pass,
    fail: counts.fail || 0,
    skipped: counts.skipped || 0,
    cancelled: counts.cancelled || 0,
  };
}

// judge returns null when the run is green, or the reason why it is red.
function judge(kind, counts, expected) {
  if (kind === 'pytest') {
    if (counts.passed === null) { return 'итог прогона не разобран, результат не проверен'; }
    if (counts.errors > 0) { return `ошибок ${counts.errors}`; }
    if (counts.failed > 0) { return `провалено ${counts.failed}`; }
    if (counts.skipped > 0) { return `пропущено ${counts.skipped}`; }
    if (counts.xfailed > 0 || counts.xpassed > 0) { return `ожидаемых отказов ${counts.xfailed}, неожиданных успехов ${counts.xpassed}`; }
    if (counts.passed !== expected) { return `пройдено ${counts.passed} из ${expected}`; }
    return null;
  }
  if (counts.pass === null) { return 'итог прогона не разобран, результат не проверен'; }
  if (counts.cancelled > 0) { return `отменено ${counts.cancelled}`; }
  if (counts.fail > 0) { return `провалено ${counts.fail}`; }
  if (counts.skipped > 0) { return `пропущено ${counts.skipped}`; }
  if (counts.pass !== expected) { return `пройдено ${counts.pass} из ${expected}`; }
  return null;
}

function tailOf(text) {
  const body = String(text || '').trim();
  if (body.length <= TAIL_MAX) { return body; }
  return body.slice(body.length - TAIL_MAX);
}

function commandOf(target, opts) {
  if (target.kind === 'pytest') {
    const py = opts.python || 'python3';
    return [py, ['-m', 'pytest', '-q'].concat(target.ids)];
  }
  const node = opts.node || process.execPath;
  return [node, ['--test'].concat(target.files)];
}

function targetName(target) {
  if (target.kind === 'pytest') { return target.ids.join(' '); }
  return target.files.join(' ');
}

function runTarget(target, opts) {
  const [cmd, args] = commandOf(target, opts);
  const res = opts.spawn(cmd, args, {
    cwd: opts.root,
    timeout: opts.timeoutMs,
    encoding: 'utf8',
    maxBuffer: 32 * 1024 * 1024,
  });
  const stdout = res.stdout || '';
  const stderr = res.stderr || '';
  const text = `${stdout}\n${stderr}`;
  const counts = target.kind === 'pytest' ? parsePytest(stdout + '\n' + stderr) : parseNode(stdout);
  const reason = judge(target.kind, counts, target.expected);
  const status = res.status === null || res.status === undefined ? -1 : res.status;
  if (status !== 0) {
    return { ok: false, reason: `код возврата ${status}${reason ? ', ' + reason : ''}`, counts, tail: tailOf(text) };
  }
  if (reason) { return { ok: false, reason, counts, tail: tailOf(text) }; }
  return { ok: true, reason: '', counts, tail: '' };
}

function runOnce(scenario, opts) {
  for (const target of scenario.targets) {
    const r = runTarget(target, opts);
    if (!r.ok) {
      return { ok: false, reason: r.reason, target: targetName(target), tail: r.tail };
    }
  }
  return { ok: true };
}

// runSeries executes at most k runs. The first red run resets the series to
// zero and ends it: a series with a failure inside can no longer be "k in a
// row", and a retry that hides the failure would turn the gate into decoration.
function runSeries(scenario, opts) {
  const k = opts.k;
  const failures = [];
  let successes = 0;
  for (let i = 1; i <= k; i += 1) {
    const r = opts.runOnce ? opts.runOnce(scenario, opts) : runOnce(scenario, opts);
    if (!r.ok) {
      failures.push({ run: i, reason: r.reason, target: r.target || '', tail: r.tail || '' });
      return { result: 'fail', k, successes, failures };
    }
    successes += 1;
  }
  return { result: 'pass', k, successes, failures };
}

function gitCommit(root) {
  const r = spawnSync('git', ['rev-parse', 'HEAD'], { cwd: root, encoding: 'utf8' });
  if (r.status !== 0 || !r.stdout) { return 'unknown'; }
  return r.stdout.trim();
}

function fingerprints(root, files) {
  return files.map((f) => ({ path: f, sha256: sha256File(path.join(root, f)) }));
}

function journalRecord(scenario, series, meta) {
  return {
    ts: meta.ts,
    scenario: scenario.id,
    group: scenario.group,
    title: scenario.title,
    k: series.k,
    successes: series.successes,
    result: series.result,
    failures: series.failures,
    targets: scenario.targets.map((t) => ({ kind: t.kind, name: targetName(t), expected: t.expected })),
    commit: meta.commit,
    code: meta.code,
    files: meta.files,
  };
}

function appendJournal(file, record) {
  const dir = path.dirname(file);
  if (dir && dir !== '.') { fs.mkdirSync(dir, { recursive: true }); }
  fs.appendFileSync(file, JSON.stringify(record) + '\n', { encoding: 'utf8' });
}

function summaryLine(scenario, series) {
  if (series.result === 'pass') {
    return `${scenario.id} ${scenario.title}: успехов ${series.successes} из ${series.k} подряд, серия пройдена`;
  }
  const f = series.failures[0] || { run: 0, reason: 'причина не записана' };
  return `${scenario.id} ${scenario.title}: отказ на прогоне ${f.run} (${f.reason}), `
    + `успехов до отказа ${series.successes} из ${series.k}, серия провалена`;
}

function usage() {
  return 'usage: node tools/stand-run.js [--group v|a|b] [--scenario ID]... [--k 5] '
    + '[--journal stand/runs.jsonl] [--no-journal] [--root DIR] [--python CMD] [--timeout MS]';
}

function parseArgs(argv) {
  const out = { k: DEFAULT_K, journal: DEFAULT_JOURNAL, useJournal: true, root: process.cwd(),
    timeoutMs: DEFAULT_TIMEOUT_MS, python: '', scenarios: [], group: '' };
  for (let i = 0; i < argv.length; i += 1) {
    const a = argv[i];
    const need = () => {
      const v = argv[i + 1];
      if (v === undefined) { throw new Error(`нет значения для ${a}`); }
      i += 1;
      return v;
    };
    if (a === '--k') { out.k = Number(need()); }
    else if (a === '--journal') { out.journal = need(); }
    else if (a === '--no-journal') { out.useJournal = false; }
    else if (a === '--root') { out.root = need(); }
    else if (a === '--python') { out.python = need(); }
    else if (a === '--timeout') { out.timeoutMs = Number(need()); }
    else if (a === '--group') { out.group = need(); }
    else if (a === '--scenario') { out.scenarios.push(need()); }
    else if (a === '--help' || a === '-h') { out.help = true; }
    else { throw new Error(`неизвестный аргумент ${a}`); }
  }
  return out;
}

function selectScenarios(args) {
  if (args.scenarios.length) {
    return args.scenarios.map((id) => {
      const s = scenariosLib.byId(id);
      if (!s) { throw new Error(`сценарий ${id} не найден в наборе`); }
      return s;
    });
  }
  if (args.group) {
    const list = scenariosLib.byGroup(args.group);
    if (!list.length) { throw new Error(`в наборе нет группы ${args.group}`); }
    return list;
  }
  return scenariosLib.SCENARIOS.slice();
}

function explain(summary) {
  const lines = [`Стенд поведенческих проверок 18а, серия k=${summary.k}`];
  for (const item of summary.items) { lines.push(summaryLine(item.scenario, item.series)); }
  lines.push(`Итог: пройдено сценариев ${summary.passed} из ${summary.total}, серия k=${summary.k}`);
  return lines.join('\n');
}

function main(argv, deps) {
  const d = deps || {};
  const log = d.log || ((s) => process.stdout.write(s + '\n'));
  let args;
  try {
    args = parseArgs(argv);
  } catch (e) {
    log(`${e.message}\n${usage()}`);
    return 2;
  }
  if (args.help) { log(usage()); return 0; }
  if (!Number.isInteger(args.k) || args.k < 1) {
    log(`k должен быть целым числом не меньше 1\n${usage()}`);
    return 2;
  }
  let scenarios;
  try {
    scenarios = selectScenarios(args);
  } catch (e) {
    log(`${e.message}\n${usage()}`);
    return 2;
  }
  const root = path.resolve(args.root);
  const opts = {
    k: args.k,
    root,
    timeoutMs: args.timeoutMs,
    python: args.python || d.python || process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3'),
    node: d.node || process.execPath,
    spawn: d.spawn || spawnSync,
    runOnce: d.runOnce,
  };
  const ts = (d.now ? d.now() : new Date()).toISOString().replace(/\.\d{3}Z$/, 'Z');
  const meta = {
    ts,
    commit: gitCommit(root),
    code: fingerprints(root, ['tools/stand-run.js', 'tools/stand-scenarios.js']),
  };
  const items = [];
  for (const scenario of scenarios) {
    const series = runSeries(scenario, opts);
    items.push({ scenario, series });
    log(summaryLine(scenario, series));
    if (args.useJournal) {
      const record = journalRecord(scenario, series, Object.assign({ files: fingerprints(root, scenario.files) }, meta));
      appendJournal(path.resolve(root, args.journal), record);
    }
  }
  const passed = items.filter((i) => i.series.result === 'pass').length;
  const summary = { k: args.k, items, passed, total: items.length };
  log(`Итог: пройдено сценариев ${passed} из ${items.length}, серия k=${args.k}`);
  return passed === items.length ? 0 : 1;
}

module.exports = { parsePytest, parseNode, judge, runSeries, runOnce, journalRecord, summaryLine,
  explain, main, parseArgs, selectScenarios, appendJournal, sha256File };

if (require.main === module) {
  process.exitCode = main(process.argv.slice(2));
}
