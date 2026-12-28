'use strict';
// Call event of stage 7.6: the record of one tool call and the journal that
// writes it. This is the second journal of the stack that writes every call,
// allowed and refused alike; the first one with this semantics is the document
// access journal of stage 7.4. Every earlier journal writes refusals only.
// The plan says "every call is written as an event", not "every refusal".
// Do not narrow this journal to refusals: an allowed call that leaves no trace
// cannot be told apart from a call that never happened, and the session report
// of stage 7.6 counts allowed calls as well as refusals.
//
// Masking. A field whose name marks a secret is masked at any nesting level,
// not only at the top: a token inside options or inside an array item is the
// same secret as a token at the top. A hidden value never reaches the journal
// even truncated: the whole value is replaced by the label, so neither the
// value nor its prefix nor its length is written. The list of field names is a
// parameter, never a hardcoded detector: the caller decides what counts as a
// secret name, and an empty or malformed list falls back to the default set,
// because there is no way to switch masking off by passing nothing. Names are
// compared in lowercase; a name matches a field exactly or contains the field
// as a whole segment separated by non-alphanumerics, so api_key and gh-token
// are masked by the keywords key and token.
// An ordinary string value is limited in length: the journal keeps the
// beginning of a long value up to the limit instead of growing without bound.
// A value that points back to itself is written as null instead of looping.
//
// Time comes from the caller: this module reads no clock, like the rest of the
// decision code of the stack.
const fs = require('fs');
const { rotateIfNeeded } = require('./bridge-policy');

const DEFAULT_MASK_FIELDS = ['token', 'password', 'secret', 'key', 'authorization'];
const MASK_LABEL = '<masked>';
const DEFAULT_MAX_VALUE_LENGTH = 500;
const OBJECT_MAX_LENGTH = 500;
const DEFAULT_JOURNAL_MAX_BYTES = 5 * 1024 * 1024;
const TS_RE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$/;
const CODE_RE = /^[a-z0-9_]{0,64}$/;
const RESULT_VALUES = ['ok', 'failed', 'not_executed'];

function maskFieldsOf(fields) {
  if (!Array.isArray(fields)) { return DEFAULT_MASK_FIELDS.slice(); }
  const list = fields
    .filter((f) => typeof f === 'string' && f.length > 0)
    .map((f) => f.toLowerCase());
  return list.length > 0 ? list : DEFAULT_MASK_FIELDS.slice();
}

function isSecretName(name, fields) {
  const lower = String(name).toLowerCase();
  if (fields.indexOf(lower) >= 0) { return true; }
  const segments = lower.split(/[^a-z0-9]+/).filter((s) => s.length > 0);
  return segments.some((seg) => fields.indexOf(seg) >= 0);
}

function maskValue(value, fields, maxLength, seen) {
  if (typeof value === 'string') {
    return value.length > maxLength ? value.slice(0, maxLength) : value;
  }
  if (typeof value === 'number') { return isFinite(value) ? value : null; }
  if (typeof value === 'boolean') { return value; }
  if (value === null || value === undefined) { return null; }
  if (typeof value !== 'object') { return null; }
  if (seen.has(value)) { return null; }
  seen.add(value);
  let masked;
  if (Array.isArray(value)) {
    masked = value.map((item) => maskValue(item, fields, maxLength, seen));
  } else {
    masked = {};
    Object.keys(value).forEach((key) => {
      masked[key] = isSecretName(key, fields) ? MASK_LABEL : maskValue(value[key], fields, maxLength, seen);
    });
  }
  seen.delete(value);
  return masked;
}

// maskArguments() returns a copy of the arguments with every secret value
// replaced by the label at any depth. The input is never mutated: the caller
// keeps the real arguments, the journal gets the masked copy.
function maskArguments(args, fields, maxLength) {
  const list = maskFieldsOf(fields);
  const max = typeof maxLength === 'number' && maxLength > 0 ? Math.floor(maxLength) : DEFAULT_MAX_VALUE_LENGTH;
  const source = args && typeof args === 'object' && !Array.isArray(args) ? args : {};
  return maskValue(source, list, max, new Set());
}

function objectOf(value) {
  if (typeof value !== 'string') { return ''; }
  return value.length > OBJECT_MAX_LENGTH ? value.slice(0, OBJECT_MAX_LENGTH) : value;
}

function fail(code, reason) {
  return { ok: false, code: code, reason: reason };
}

// buildEvent() turns one call into one event. The moment is supplied outside;
// the decision is supplied by the guard outside the model; the result is what
// execution reported. A contradictory pair is refused here instead of being
// written: a refused call is never executed, and a call with result
// not_executed is a refused call, so a journal line never tells both stories.
// When the result is not supplied it follows from the decision.
function buildEvent(input) {
  const i = input || {};
  const request = i.request && typeof i.request === 'object' ? i.request : {};
  const decision = i.decision && typeof i.decision === 'object' ? i.decision : {};
  const ts = typeof i.ts === 'string' ? i.ts : '';
  if (!TS_RE.test(ts)) {
    return fail('bad_time', 'the moment of the event is supplied from outside in UTC, got ' + JSON.stringify(ts));
  }
  const missing = ['call_id', 'run_id', 'session', 'identity', 'role', 'tool']
    .filter((name) => typeof request[name] !== 'string' || request[name].length === 0);
  if (missing.length > 0) {
    return fail('bad_request', 'the call lacks ' + missing.join(', ') + ': a call that cannot be identified cannot be tied to its run or its session');
  }
  if (decision.allowed !== true && decision.allowed !== false) {
    return fail('bad_decision', 'the decision about the call is made outside the model and must be true or false, got ' + JSON.stringify(decision.allowed));
  }
  const refused = decision.allowed !== true;
  let code = '';
  if (refused) {
    code = typeof decision.code === 'string' ? decision.code : '';
    if (!CODE_RE.test(code) || code.length === 0) {
      return fail('bad_code', 'a refusal is written with the code that names its reason, got ' + JSON.stringify(decision.code));
    }
  }
  let result = i.result;
  if (result === undefined) {
    result = refused ? 'not_executed' : 'ok';
  }
  if (RESULT_VALUES.indexOf(result) < 0) {
    return fail('bad_result', 'the result of the call is ok, failed or not_executed, got ' + JSON.stringify(result));
  }
  if (refused && result !== 'not_executed') {
    return fail('result_contradicts_decision', 'a refused call is never executed: result ' + result + ' contradicts decision refused');
  }
  if (!refused && result === 'not_executed') {
    return fail('result_contradicts_decision', 'a call with result not_executed is a refused call: decision allowed contradicts it');
  }
  const event = {
    ts: ts,
    call_id: request.call_id,
    run_id: request.run_id,
    session: request.session,
    identity: request.identity,
    role: request.role,
    tool: request.tool,
    arguments: maskArguments(request.arguments, i.maskFields, i.maxValueLength),
    object: objectOf(request.object),
    decision: refused ? 'refused' : 'allowed',
    result: result,
    code: code
  };
  return { ok: true, event: event };
}

// journalCall() writes every event it is given. There is no decision filter
// here and there must not be one: no code path in this function skips a call,
// allowed or refused, and a caller has nothing to switch on.
function journalCall(path, event, opts) {
  if (!path || !event || typeof event !== 'object' || Array.isArray(event)) { return false; }
  const o = opts || {};
  const maxBytes = typeof o.maxBytes === 'number' && o.maxBytes > 0 ? o.maxBytes : DEFAULT_JOURNAL_MAX_BYTES;
  const line = JSON.stringify(event) + '\n';
  rotateIfNeeded(path, Buffer.byteLength(line, 'utf8'), maxBytes);
  try { fs.appendFileSync(path, line); return true; } catch (e) { return false; }
}

module.exports = {
  DEFAULT_MASK_FIELDS,
  MASK_LABEL,
  DEFAULT_MAX_VALUE_LENGTH,
  DEFAULT_JOURNAL_MAX_BYTES,
  maskFieldsOf,
  isSecretName,
  maskArguments,
  buildEvent,
  journalCall
};
