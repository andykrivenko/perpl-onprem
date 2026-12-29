'use strict';
// Права оболочки: запись решений на стороне вызова.
//
// Повод — долг 26 плана доводки. Разрешённый вызов обёртки планировщика дважды
// получил отказ «оболочка запрещена», а журнала, по которому видно причину, не
// оказалось: движок не пишет решения по правам. Модуль закрывает этот пробел со
// стороны вызова: считает, какое правило прав совпадает с командой по правилам
// сопоставления самого движка, и пишет строку журнала — кто, действие, команда
// без секретов, совпавшее правило, вердикт. Расхождение ожидания и факта и есть
// та причина, которую мы ищем.
//
// Сопоставление повторяет описанное поведение движка: шаблон сравнивается с
// целым значением, звёздочка заменяет любое число знаков, вопросительный знак —
// ровно один; при нескольких совпадениях выигрывает последнее правило; если не
// совпало ни одно, движок спрашивает, а не запрещает. Ошибиться здесь нельзя:
// неверная копия правил даст ложную причину в журнале.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const DEFAULT_JOURNAL = path.join('state', 'ops', 'shell-permission.jsonl');
const DEFAULT_MAX_BYTES = 5 * 1024 * 1024;
const MASK = '<скрыто>';
const EFFECTS = ['allow', 'ask', 'deny'];
// Значения ключей и длинные непрозрачные строки в команде не пишем: команда
// может содержать токен, а журнал читают люди и сканер утечек.
const SECRET_RES = [
  /(sk-|pplx-)[A-Za-z0-9_\-]{8,}/g,
  /\b[A-Za-z0-9_\-]{32,}\b/g
];

function maskCommand(command) {
  let text = typeof command === 'string' ? command : '';
  for (const re of SECRET_RES) { text = text.replace(re, MASK); }
  return text;
}

function escapeLiteral(text) {
  return String(text).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

// Шаблон движка: «*» — любое число знаков, «?» — ровно один, остальное буквально.
function globToRegExp(pattern, caseInsensitive) {
  const parts = String(pattern).split('');
  let out = '';
  for (const ch of parts) {
    if (ch === '*') { out += '.*'; } else if (ch === '?') { out += '.'; } else { out += escapeLiteral(ch); }
  }
  return new RegExp('^' + out + '$', caseInsensitive === false ? '' : 'i');
}

function normalizeResource(value) {
  // Обратные слэши в путях движок приводит к прямым; для команд это безвредно.
  return String(value).replace(/\\/g, '/');
}

// Правила прав: массив объектов {action, resource, effect}. Поддерживается и
// запись объектом вида { shell: [...] } — она встречается в наших проверках.
function normalizeRules(config) {
  const rules = [];
  const push = (action, resource, effect) => {
    if (EFFECTS.indexOf(effect) < 0) { return; }
    rules.push({ action, resource: resource === undefined || resource === null ? '*' : String(resource), effect });
  };
  const visit = (value, action) => {
    if (!value) { return; }
    if (Array.isArray(value)) {
      for (const item of value) {
        if (item && typeof item === 'object' && item.action && item.effect) {
          push(item.action, item.resource, item.effect);
        } else {
          visit(item, action);
        }
      }
      return;
    }
    if (typeof value === 'string') {
      if (action) { push(action, '*', value); }
      return;
    }
    if (typeof value !== 'object') { return; }
    for (const key of Object.keys(value)) { visit(value[key], key); }
  };
  visit(config, null);
  return rules;
}

// Последнее совпавшее правило выигрывает — так движок применяет правила: широкое
// правило ставят первым, исключения после него.
function matchRule(command, rules, action, options) {
  const act = action || 'shell';
  const insensitive = !(options && options.caseInsensitive === false);
  const text = normalizeResource(command);
  let matched = null;
  for (const rule of rules) {
    if (rule.action !== act) { continue; }
    const pattern = normalizeResource(rule.resource);
    if (globToRegExp(pattern, insensitive).test(text)) { matched = rule; continue; }
    // Шаблон оболочки, оканчивающийся на « *», совпадает и с командой без
    // аргументов: «git status *» ловит и «git status».
    if (/ \*$/.test(pattern) && globToRegExp(pattern.slice(0, -2), insensitive).test(text)) {
      matched = rule;
    }
  }
  return matched;
}

function decide(command, rules, action, options) {
  if (typeof command !== 'string' || command.trim() === '') {
    return { verdict: 'unknown', resource: null, effect: null, reason: 'empty_command' };
  }
  const rule = matchRule(command, rules, action, options);
  if (!rule) {
    return { verdict: 'ask', resource: null, effect: 'ask', reason: 'no rule matches, engine asks' };
  }
  return { verdict: rule.effect, resource: rule.resource, effect: rule.effect, reason: 'last matching rule' };
}

// Настройка прав читается из того же файла, что читает движок: копии правил в
// плагине быть не должно. Комментарии и висячие запятые допускаются — файл в
// формате JSONC.
function stripJsonc(text) {
  let out = '';
  let i = 0;
  const src = String(text);
  while (i < src.length) {
    const ch = src[i];
    const next = src[i + 1];
    if (ch === '"') {
      out += ch;
      i += 1;
      while (i < src.length) {
        out += src[i];
        if (src[i] === '\\') { i += 1; if (i < src.length) { out += src[i]; } }
        else if (src[i] === '"') { i += 1; break; }
        i += 1;
      }
      continue;
    }
    if (ch === '/' && next === '/') { while (i < src.length && src[i] !== '\n') { i += 1; } continue; }
    if (ch === '/' && next === '*') { i += 2; while (i < src.length && !(src[i] === '*' && src[i + 1] === '/')) { i += 1; } i += 2; continue; }
    out += ch;
    i += 1;
  }
  return out.replace(/,(\s*[}\]])/g, '$1');
}

function loadRules(file) {
  const text = fs.readFileSync(file, 'utf8');
  const config = JSON.parse(stripJsonc(text));
  return normalizeRules(config.permissions || config.permission || []);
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
    if (st && st.size + line.length > max) { fs.renameSync(target, target + '.1'); }
    fs.appendFileSync(target, line, 'utf8');
    return { ok: true, journal: target };
  } catch (err) {
    return { ok: false, reason: err && err.code ? err.code : 'append_failed' };
  }
}

// Строка журнала: кто, действие, команда без секретов, совпавшее правило, вердикт.
function buildEntry(input) {
  const source = input || {};
  const rules = source.rules || [];
  const decision = decide(source.command, rules, source.action, source.match);
  const effect = source.effect || decision.verdict;
  return {
    ts: source.ts || new Date().toISOString(),
    who: source.who || 'unknown',
    session: source.session || '',
    call: source.call || '',
    action: source.action || 'shell',
    command: maskCommand(source.command).slice(0, 400),
    command_sha256: crypto.createHash('sha256').update(String(source.command || ''), 'utf8').digest('hex').slice(0, 16),
    rule: decision.resource,
    verdict: effect,
    expected: decision.verdict,
    reason: source.reason || decision.reason,
    outcome: source.outcome || null
  };
}

// Решение по правам из движка: он сообщает, кто, какое действие и какие
// ресурсы, и свой итоговый эффект. Наше дело — записать это вместе с правилом,
// которое мы считаем совпавшим.
function recordPermission(event, options) {
  const opts = options || {};
  const e = event || {};
  const resources = Array.isArray(e.resources) ? e.resources : [];
  const command = resources.join(' ');
  return append(buildEntry({
    who: e.agent || opts.who || 'unknown',
    session: e.sessionID || '',
    call: (e.source && e.source.id) || '',
    action: e.action || 'shell',
    command,
    rules: opts.rules ? opts.rules() : [],
    match: opts.match,
    effect: e.effect,
    reason: e.message || undefined
  }), opts);
}

// Модуль плагина движка V2: движок читает у экспорта id и setup. В setup мы
// подписываемся на решения по правам и на вызовы инструментов. Отдельного
// файла-обёртки не нужно, поэтому подключение — одна запись пути к этому файлу.
function pluginModule(options) {
  const opts = options || {};
  // Правила берутся из настройки движка, если путь задан: так плагин не хранит
  // своей копии правил и не расходится с ней.
  const rules = opts.rules ? opts.rules : (opts.configFile ? () => {
    try { return loadRules(opts.configFile); } catch (err) { return []; }
  } : () => []);
  const effective = Object.assign({}, opts, { rules });
  return {
    id: 'perpl-shell-permission-log',
    async setup(ctx) {
      await ctx.permission.hook('evaluate', async (event) => {
        try { recordPermission(event, effective); } catch (err) { /* журнал не ломает решение */ }
      });
      await ctx.tool.hook('execute.before', async (event) => {
        try {
          const input = (event && event.input) || {};
          const command = input.command || input.cmd || '';
          if (!command) { return; }
          append(buildEntry({
            who: opts.who || 'engine',
            session: (event && event.sessionID) || '',
            call: (event && event.callID) || '',
            action: 'shell',
            command,
            rules: rules(),
            match: opts.match
          }), opts);
        } catch (err) { /* журнал не ломает вызов */ }
      });
      await ctx.tool.hook('execute.after', async (event) => {
        try {
          const input = (event && event.input) || {};
          const command = input.command || input.cmd || '';
          if (!command) { return; }
          const failed = Boolean(event && (event.error || event.failure));
          append(buildEntry({
            who: opts.who || 'engine',
            session: (event && event.sessionID) || '',
            call: (event && event.callID) || '',
            action: 'shell',
            command,
            rules: rules(),
            match: opts.match,
            effect: failed ? 'deny' : 'allow',
            outcome: failed ? 'failed' : 'completed'
          }), opts);
        } catch (err) { /* журнал не ломает вызов */ }
      });
    }
  };
}

module.exports = {
  MASK,
  EFFECTS,
  maskCommand,
  globToRegExp,
  normalizeRules,
  stripJsonc,
  loadRules,
  matchRule,
  decide,
  journalPath,
  append,
  buildEntry,
  recordPermission,
  pluginModule
};
