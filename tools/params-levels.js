'use strict';
// Parameter levels: a parameter belongs to exactly one level, and a process
// parameter may not shadow a core or a stack parameter. The rule is the one
// from plan stage 7.2: parameters of a process must not override parameters of
// the core, because a process author would otherwise be able to change a
// service term or a scheduler address.
//
// A run parameter may repeat a process name on purpose: a run overrides the
// deployment default for one run, that is what run parameters exist for.
const fs = require('fs');

const LEVELS = ['core', 'stack', 'process', 'run'];
const NAME_RE = /^[a-z][a-z0-9_.]{0,63}$/;
// Forbidden pairs: first level owns the name, second level must not repeat it.
const FORBIDDEN = [
  ['core', 'stack'],
  ['core', 'process'],
  ['core', 'run'],
  ['stack', 'process'],
  ['stack', 'run']
];

function isPlainObject(value) {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

function parse(raw) {
  if (typeof raw !== 'string' || raw.length === 0) { return null; }
  try {
    const doc = JSON.parse(raw);
    return isPlainObject(doc) ? doc : null;
  } catch (e) {
    return null;
  }
}

function validate(doc) {
  const errors = [];
  if (!isPlainObject(doc)) {
    return { ok: false, errors: [{ code: 'invalid_document', reason: 'parameter layout must be a JSON object' }] };
  }
  if (doc.version !== 1) {
    errors.push({ code: 'invalid_version', reason: 'layout version must be 1' });
  }
  if (!isPlainObject(doc.levels)) {
    return { ok: false, errors: errors.concat([{ code: 'invalid_levels', reason: 'levels must be an object with core, stack, process and run' }]) };
  }
  const extra = Object.keys(doc.levels).filter(function (k) { return LEVELS.indexOf(k) < 0; });
  for (const k of extra) {
    errors.push({ code: 'unknown_level', level: k, reason: 'level is not part of the layout: ' + k });
  }
  const names = {};
  for (const level of LEVELS) {
    if (!isPlainObject(doc.levels[level])) {
      errors.push({ code: 'missing_level', level: level, reason: 'level is missing or not an object: ' + level });
      continue;
    }
    for (const name of Object.keys(doc.levels[level])) {
      if (!NAME_RE.test(name)) {
        errors.push({ code: 'invalid_name', level: level, name: name, reason: 'parameter name is not a lowercase identifier: ' + name });
        continue;
      }
      if (!names[name]) { names[name] = []; }
      names[name].push(level);
    }
  }
  for (const name of Object.keys(names)) {
    const where = names[name];
    for (const pair of FORBIDDEN) {
      if (where.indexOf(pair[0]) >= 0 && where.indexOf(pair[1]) >= 0) {
        errors.push({
          code: 'level_overlap', name: name, levels: pair,
          reason: 'parameter ' + name + ' is set on both ' + pair[0] + ' and ' + pair[1] + ': a lower level must not override a higher one'
        });
      }
    }
  }
  return { ok: errors.length === 0, errors: errors };
}

function loadAndValidate(path) {
  let raw = '';
  try { raw = fs.readFileSync(path, 'utf8'); } catch (e) {
    return { ok: false, errors: [{ code: 'read_failed', reason: String(e && e.message ? e.message : e).slice(0, 200) }] };
  }
  const doc = parse(raw);
  if (!doc) {
    return { ok: false, errors: [{ code: 'invalid_json', reason: 'file is not a JSON object' }] };
  }
  return validate(doc);
}

module.exports = {
  LEVELS,
  NAME_RE,
  FORBIDDEN,
  isPlainObject,
  parse,
  validate,
  loadAndValidate
};
