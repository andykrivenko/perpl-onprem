'use strict';
// Права оболочки: решения и журнал. Проверяем то, ради чего модуль появился —
// что совпавшее правило считается по правилам движка (последнее совпадение,
// «спросить» при отсутствии правила), что расхождение ожидания и факта попадает
// в журнал, и что секреты из команды в журнал не уходят.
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

// Широкое правило первым, исключение после него — так движок читает правила.
const RULES = log.normalizeRules([
  { action: 'shell', resource: '*', effect: 'allow' },
  { action: 'shell', resource: '*blocked.cmd*', effect: 'deny' }
]);

test('последнее совпавшее правило выигрывает', () => {
  const allow = log.decide('powershell -File C:\\Perpl_onprem\\bin\\prefect-run.cmd flow cred-scan', RULES);
  assert.strictEqual(allow.verdict, 'allow');
  assert.strictEqual(allow.resource, '*');
  const deny = log.decide('powershell -File C:\\blocked.cmd flow', RULES);
  assert.strictEqual(deny.verdict, 'deny');
  assert.strictEqual(deny.resource, '*blocked.cmd*');
});

test('без совпадения движок спрашивает, а не запрещает', () => {
  const rules = log.normalizeRules([{ action: 'shell', resource: '*prefect-run.cmd*', effect: 'allow' }]);
  const d = log.decide('powershell -Command "Get-ChildItem C:\\"', rules);
  assert.strictEqual(d.verdict, 'ask');
  assert.strictEqual(d.reason, 'no rule matches, engine asks');
});

test('шаблон: звездочка любое число знаков, вопрос ровно один', () => {
  const re = log.globToRegExp('git status*');
  assert.ok(re.test('git status --short'));
  assert.ok(re.test('git status'));
  assert.ok(!re.test('git statu'));
  const one = log.globToRegExp('file?.txt');
  assert.ok(one.test('file1.txt'));
  assert.ok(!one.test('file12.txt'));
});

test('шаблон с пробелом и звездочкой ловит команду без аргументов', () => {
  const rules = log.normalizeRules([{ action: 'shell', resource: 'git status *', effect: 'allow' }]);
  assert.strictEqual(log.decide('git status', rules).verdict, 'allow');
  assert.strictEqual(log.decide('git status --short', rules).verdict, 'allow');
  assert.strictEqual(log.decide('git push', rules).verdict, 'ask');
});

test('обратные слэши приводятся к прямым', () => {
  const rules = log.normalizeRules([{ action: 'shell', resource: '*Perpl_onprem/bin/*', effect: 'allow' }]);
  assert.strictEqual(log.decide('powershell C:\\Perpl_onprem\\bin\\x.cmd', rules).verdict, 'allow');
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
  assert.strictEqual(entry.rule, '*');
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

test('решение движка пишется с его эффектом и нашим правилом', () => {
  const file = tmpJournal();
  log.recordPermission({
    sessionID: 'ses_9', agent: 'build', action: 'shell',
    resources: ['C:\\Perpl_onprem\\bin\\prefect-run.cmd flow cred-scan'],
    effect: 'allow', source: { type: 'tool', messageID: 'msg_1', id: 'call_9' }
  }, { journal: file, rules: () => RULES });
  const rows = lines(file);
  assert.strictEqual(rows.length, 1);
  assert.strictEqual(rows[0].who, 'build');
  assert.strictEqual(rows[0].verdict, 'allow');
  assert.strictEqual(rows[0].expected, 'allow');
  assert.strictEqual(rows[0].call, 'call_9');
});

test('расхождение решения движка с правилом видно в журнале', () => {
  const file = tmpJournal();
  log.recordPermission({
    sessionID: 'ses_9', agent: 'build', action: 'shell',
    resources: ['powershell -File C:\\Perpl_onprem\\bin\\prefect-run.cmd'],
    effect: 'deny', message: 'shell is not allowed'
  }, { journal: file, rules: () => RULES });
  const row = lines(file)[0];
  assert.strictEqual(row.expected, 'allow');
  assert.strictEqual(row.verdict, 'deny');
  assert.strictEqual(row.reason, 'shell is not allowed');
});

test('плагин подписывается на решения и на вызовы инструментов', async () => {
  const file = tmpJournal();
  const hooks = {};
  const ctx = {
    permission: { hook: async (name, cb) => { hooks['permission.' + name] = cb; } },
    tool: { hook: async (name, cb) => { hooks['tool.' + name] = cb; } }
  };
  await log.pluginModule({ journal: file, rules: () => RULES }).setup(ctx);
  assert.deepStrictEqual(Object.keys(hooks).sort(), ['permission.evaluate', 'tool.execute.after', 'tool.execute.before']);
  await hooks['permission.evaluate']({ sessionID: 's1', agent: 'build', action: 'shell', resources: ['x prefect-run.cmd'], effect: 'allow' });
  await hooks['tool.execute.before']({ sessionID: 's1', callID: 'c1', tool: 'shell', input: { command: 'x prefect-run.cmd' } });
  await hooks['tool.execute.after']({ sessionID: 's1', callID: 'c1', tool: 'shell', input: { command: 'x prefect-run.cmd' }, error: { message: 'denied' } });
  const rows = lines(file);
  assert.strictEqual(rows.length, 3);
  assert.strictEqual(rows[0].verdict, 'allow');
  assert.strictEqual(rows[1].outcome, null);
  assert.strictEqual(rows[2].outcome, 'failed');
});

test('настройка прав читается из файла движка с комментариями', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'shellcfg-'));
  const file = path.join(dir, 'opencode.jsonc');
  fs.writeFileSync(file, '{\n  // правила\n  "permissions": [\n    { "action": "shell", "resource": "*", "effect": "allow" },\n    { "action": "shell", "resource": "*blocked.cmd*", "effect": "deny" },\n  ],\n}\n', 'utf8');
  const rules = log.loadRules(file);
  assert.strictEqual(rules.length, 2);
  assert.strictEqual(log.decide('x blocked.cmd', rules).verdict, 'deny');
});

test('плагин читает правила из файла и пишет совпавшее правило', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'shellcfg-'));
  const file = path.join(dir, 'opencode.jsonc');
  const journal = path.join(dir, 'j.jsonl');
  fs.writeFileSync(file, '{ "permissions": [ { "action": "shell", "resource": "*", "effect": "allow" } ] }', 'utf8');
  const hooks = {};
  const ctx = {
    permission: { hook: async (n, cb) => { hooks[n] = cb; } },
    tool: { hook: async () => {} }
  };
  await log.pluginModule({ journal, configFile: file }).setup(ctx);
  await hooks.evaluate({ sessionID: 's2', action: 'shell', resources: ['x prefect-run.cmd'], effect: 'allow' });
  const row = lines(journal)[0];
  assert.strictEqual(row.rule, '*');
  assert.strictEqual(row.expected, 'allow');
});

test('плагин объявляет идентификатор для движка', () => {
  assert.strictEqual(log.pluginModule().id, 'perpl-shell-permission-log');
});

test('файл подключения отдаёт движку модуль плагина', async () => {
  process.env.PERPL_ROOT = path.dirname(__dirname);
  const url = require('node:url').pathToFileURL(path.join(__dirname, 'shell-permission-log.plugin.mjs')).href;
  const mod = await import(url);
  assert.strictEqual(mod.default.id, 'perpl-shell-permission-log');
  assert.strictEqual(typeof mod.default.setup, 'function');
});
