'use strict';
// Права оболочки: решения и журнал. Проверяем то, ради чего модуль появился —
// что по настройке прав видно совпавшее правило, что расхождение ожидания и
// факта попадает в журнал, и что секреты из команды в журнал не уходят.
// Запуск: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const log = require('./shell-permission-log.js');

function tmpJournal() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'shellperm-'));
  return path.join(dir, 'shell-permission.jsonl');
}

function lines(file) {
  return fs.readFileSync(file, 'utf8').trim().split('\n').map((l) => JSON.parse(l));
}

const RULES = log.normalizeRules({
  shell: [
    { action: 'shell', resource: '*prefect-run.cmd*', effect: 'allow' },
    { action: 'shell', resource: '*', effect: 'deny' }
  ],
  execute: '*'
});

test('совпавшее правило разрешает обёртку планировщика', () => {
  const d = log.decide('powershell -File C:\\Perpl_onprem\\bin\\prefect-run.cmd flow cred-scan', RULES);
  assert.strictEqual(d.verdict, 'allow');
  assert.strictEqual(d.resource, '*prefect-run.cmd*');
});

test('запрет по правилу ловит прочие команды', () => {
  const d = log.decide('powershell -Command "Get-ChildItem C:\\"', RULES);
  assert.strictEqual(d.verdict, 'deny');
  assert.strictEqual(d.resource, '*');
});

test('без подходящего правила запрет по умолчанию', () => {
  const rules = log.normalizeRules({ shell: [{ action: 'shell', resource: '*prefect-run.cmd*', effect: 'allow' }] });
  const d = log.decide('powershell -Command "Get-ChildItem C:\\"', rules);
  assert.strictEqual(d.verdict, 'deny');
  assert.strictEqual(d.reason, 'no rule matches, denied by default');
});

test('строка не-эффект не становится правилом', () => {
  const rules = log.normalizeRules({ execute: '*', shell: 'allow' });
  assert.deepStrictEqual(rules, [{ action: 'shell', resource: '*', effect: 'allow' }]);
});

test('шаблон со звёздочкой сопоставляется как подстрока', () => {
  assert.ok(log.globToRegExp('*prefect-run.cmd*').test('x prefect-run.cmd y'));
  assert.ok(!log.globToRegExp('*prefect-run.cmd*').test('prefect-runxcmd'));
  assert.ok(log.globToRegExp('*').test('anything'));
});

test('маскировка не трогает имя обёртки и убирает секрет', () => {
  const masked = log.maskCommand('powershell -File C:\\Perpl_onprem\\bin\\prefect-run.cmd flow cred-scan');
  assert.ok(masked.indexOf('prefect-run.cmd') > 0);
  assert.strictEqual(log.maskCommand('sk-abcdefgh12345678').indexOf('abcdefgh12345678'), -1);
});

test('строка журнала содержит правило, ожидание и вердикт', () => {
  const entry = log.buildEntry({
    who: 'engine',
    session: 'ses_1',
    call: 'call_1',
    command: 'C:\\Perpl_onprem\\bin\\prefect-run.cmd flow cred-scan',
    rules: RULES
  });
  assert.strictEqual(entry.rule, '*prefect-run.cmd*');
  assert.strictEqual(entry.expected, 'allow');
  assert.strictEqual(entry.verdict, 'allow');
  assert.strictEqual(entry.session, 'ses_1');
  assert.strictEqual(entry.command_sha256.length, 16);
});

test('журнал дописывается и ротируется по пределу', () => {
  const file = tmpJournal();
  log.append(log.buildEntry({ command: 'a prefect-run.cmd', rules: RULES }), { journal: file });
  log.append(log.buildEntry({ command: 'b prefect-run.cmd', rules: RULES }), { journal: file });
  assert.strictEqual(lines(file).length, 2);
  log.append(log.buildEntry({ command: 'c prefect-run.cmd', rules: RULES }), { journal: file, maxBytes: 1 });
  assert.ok(fs.existsSync(file + '.1'));
  assert.strictEqual(lines(file).length, 1);
});

test('хуки пишут попытку и фактический исход', async () => {
  const file = tmpJournal();
  const hooks = log.shellPermissionLog({ journal: file, who: 'engine', rules: () => RULES });
  await hooks['tool.execute.before']({ tool: 'shell', sessionID: 'ses_2', callID: 'c1' },
    { args: { command: 'C:\\Perpl_onprem\\bin\\prefect-run.cmd flow cred-scan' } });
  let rows = lines(file);
  assert.strictEqual(rows.length, 1);
  assert.strictEqual(rows[0].expected, 'allow');
  assert.strictEqual(rows[0].outcome, null);
  await hooks['tool.execute.after']({ tool: 'shell', sessionID: 'ses_2', callID: 'c1', error: { message: 'denied' } });
  rows = lines(file);
  assert.strictEqual(rows.length, 2);
  assert.strictEqual(rows[1].outcome, 'failed');
  assert.strictEqual(rows[1].verdict, 'deny');
});

test('другие инструменты не пишутся в журнал прав оболочки', async () => {
  const file = tmpJournal();
  const hooks = log.shellPermissionLog({ journal: file, rules: () => RULES });
  await hooks['tool.execute.before']({ tool: 'read', sessionID: 's', callID: 'x' }, { args: {} });
  assert.ok(!fs.existsSync(file));
});
