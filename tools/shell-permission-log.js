'use strict';
// Права оболочки: запись решений на стороне вызова.
//
// Повод — долг 26 плана доводки. Разрешённый вызов обёртки планировщика дважды
// получил отказ «оболочка запрещена», а журнала, по которому видно причину, не
// оказалось: движок не пишет решения по правам. Модуль закрывает этот пробел со
// стороны вызова. Он считает, какое правило прав совпадает с командой по тем же
// правилам сопоставления, что заданы в настройке прав, и пишет строку журнала:
// кто, команда без секретов, совпавшее правило, ожидаемый вердикт, а при
// наличии — фактический исход.
//
// Расхождение ожидания и факта и есть та причина, которую мы ищем: если правило
// разрешает, а движок отказал, строка покажет это без воспроизведения.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const DEFAULT_JOURNAL = path.join('state', 'ops', 'shell-permission.jsonl');
const DEFAULT_MAX_BYTES = 5 * 1024 * 1024;
const MASK = '<скрыто>';
// Значения ключей и длинные непрозрачные строки в команде не пишем: команда
// может содержать токен, а журнал читают люди и сканер утечек.
const SECRET_RES = [
  /(sk-|pplx-)[A-Za-z0-9_\-]{8,}/g,
  /\b[A-Za-z0-9_\-]{32,}\b/g
];
const VERDICTS = ['allow', 'ask', 'deny', 'allow-expected', 'unknown'];

function maskCommand(command) {
  let text = typeof command === 'string' ? command : '';
  for (const re of SECRET_RES) { text = text.replace(re, MASK); }
  return text;
}

function globToRegExp(pattern) {
  const escaped = String(pattern).split('*').map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  return new RegExp('^' + escaped.join('.*') + '$');
}

// Правила прав приводятся к плоскому виду: действие, шаблон ресурса, эффект.
// Поддерживаются обе формы записи, которые встречаются в настройке: список
// объектов и объект вида { "шаблон": "allow" }.
function normalizeRules(config) {
  const rules = [];
  const visit = (value, action) => {
    if (!value) { return; }
    if (Array.isArray(value)) {
      for (const item of value) { visit(item, action); }
      return;
    }
    if (typeof value === 'string') {
      // Строкой задаётся только эффект: allow, ask или deny. Прочие строки
      // (например, «*» у действия execute) правилом прав не являются.
      if (action && ['allow', 'ask', 'deny'].indexOf(value) >= 0) {
        rules.push({ action, resource: '*', effect: value });
      }
      return;
    }
    if (typeof value !== 'object') { return; }
    if (typeof value.action === 'string' && typeof value.effect === 'string') {
      rules.push({ action: value.action, resource: value.resource || '*', effect: value.effect });
      return;
    }
    for (const key of Object.keys(value)) { visit(value[key], key); }
  };
  visit(config, null);
  return rules;
}

// Первое совпавшее правило выигрывает: так же устроен просмотр правил сверху
// вниз в настройке прав.
function matchRule(command, rules, action) {
  const act = action || 'shell';
  for (const rule of rules) {
    if (rule.action !== act) { continue; }
    if (globToRegExp(rule.resource).test(command)) { return rule; }
  }
  return null;
}

function decide(command, rules, action) {
  if (typeof command !== 'string' || command.trim() === '') {
    return { verdict: 'unknown', resource: null, effect: null, reason: 'empty_command' };
  }
  const rule = matchRule(command, rules, action);
  if (!rule) {
    return { verdict: 'deny', resource: null, effect: 'deny', reason: 'no rule matches, denied by default' };
  }
  return { verdict: rule.effect, resource: rule.resource, effect: rule.effect, reason: 'rule matched' };
}

function journalPath(options) {
  const custom = options && options.journal;
  if (custom) { return custom; }
  const env = process.env.PERPL_SHELL_PERMISSION_LOG;
  if (env) { return env; }
  const root = process.env.PERPL_ROOT || process.cwd();
  return path.join(root, DEFAULT_JOURNAL);
}

function append(entry, options) {
  const target = journalPath(options);
  const max = (options && options.maxBytes) || DEFAULT_MAX_BYTES;
  try { fs.mkdirSync(path.dirname(target), { recursive: true }); } catch (err) { /* каталог уже есть */ }
  let line;
  try { line = JSON.stringify(entry) + '\n'; } catch (err) { return { ok: false, reason: 'unserializable' }; }
  try {
    const st = fs.existsSync(target) ? fs.statSync(target) : null;
    if (st && st.size + line.length > max) {
      fs.renameSync(target, target + '.1');
    }
    fs.appendFileSync(target, line, 'utf8');
    return { ok: true, journal: target };
  } catch (err) {
    return { ok: false, reason: err && err.code ? err.code : 'append_failed' };
  }
}

// Строка журнала: кто, команда без секретов, совпавшее правило, вердикт.
function buildEntry(input) {
  const source = input || {};
  const decision = decide(source.command, source.rules || [], source.action);
  return {
    ts: source.ts || new Date().toISOString(),
    who: source.who || 'unknown',
    session: source.session || '',
    call: source.call || '',
    tool: source.tool || 'shell',
    command: maskCommand(source.command).slice(0, 400),
    command_sha256: crypto.createHash('sha256').update(String(source.command || ''), 'utf8').digest('hex').slice(0, 16),
    rule: decision.resource,
    verdict: source.outcome || decision.verdict,
    expected: decision.verdict,
    reason: source.reason || decision.reason,
    outcome: source.outcome || null
  };
}

// Обёртка для движка: два хука, до вызова и после. До вызова пишем ожидание по
// настройке прав, после — фактический исход, если движок его сообщил.
function shellPermissionLog(options) {
  const opts = options || {};
  const pending = new Map();
  return {
    'tool.execute.before': async (input, output) => {
      try {
        const call = (input && input.callID) || '';
        const args = (output && output.args) || {};
        const command = args.command || args.cmd || '';
        if (String(input && input.tool) !== 'shell' && String(input && input.tool) !== 'bash') { return; }
        const entry = buildEntry({
          who: opts.who || 'engine',
          session: (input && input.sessionID) || '',
          call,
          command,
          rules: opts.rules ? opts.rules() : []
        });
        pending.set(call, entry);
        append(entry, opts);
      } catch (err) { /* журнал не должен ломать вызов */ }
    },
    'tool.execute.after': async (input) => {
      try {
        const call = (input && input.callID) || '';
        const entry = pending.get(call);
        if (!entry) { return; }
        pending.delete(call);
        const failed = Boolean(input && input.error);
        append(Object.assign({}, entry, {
          ts: new Date().toISOString(),
          verdict: failed ? 'deny' : 'allow',
          outcome: failed ? 'failed' : 'completed'
        }), opts);
      } catch (err) { /* журнал не должен ломать вызов */ }
    }
  };
}

module.exports = {
  MASK,
  VERDICTS,
  maskCommand,
  globToRegExp,
  normalizeRules,
  matchRule,
  decide,
  journalPath,
  append,
  buildEntry,
  shellPermissionLog
};
