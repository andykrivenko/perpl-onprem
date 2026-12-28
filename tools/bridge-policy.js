'use strict';
// Bridge policy: identity from token fingerprint, decision by identity, tool,
// object and process step. Pure decision logic plus a small cache and an
// append-only refusal journal. No token value ever leaves this module: only
// its sha256 prefix is used and reported.
const fs = require('fs');
const crypto = require('crypto');

const FP_LEN = 12;
const DEFAULT_JOURNAL_MAX_BYTES = 5 * 1024 * 1024;
const LEVELS = ['product', 'author', 'run'];

const DEFAULT_POLICY = {
  version: 1,
  identities: {},
  rules: [],
  default: { allow: false, reason: 'denied by default: no rule matches' }
};

function fingerprint(token) {
  if (typeof token !== 'string' || token.length === 0) { return ''; }
  return crypto.createHash('sha256').update(token, 'utf8').digest('hex').slice(0, FP_LEN);
}

function normalize(policy) {
  const p = Object.assign({}, DEFAULT_POLICY, policy || {});
  if (!p.identities || typeof p.identities !== 'object') { p.identities = {}; }
  if (!Array.isArray(p.rules)) { p.rules = []; }
  if (!p.default || typeof p.default !== 'object') { p.default = DEFAULT_POLICY.default; }
  return p;
}

function matches(pattern, value) {
  if (pattern === undefined || pattern === null || pattern === '' || pattern === '*') { return true; }
  return pattern === value;
}

function ruleFor(policy, level, tool, object, step) {
  for (const r of policy.rules) {
    if (!r || typeof r !== 'object') { continue; }
    if (r.level !== level) { continue; }
    if (!matches(r.tool, tool)) { continue; }
    if (!matches(r.object, object)) { continue; }
    if (!matches(r.step, step)) { continue; }
    return r;
  }
  return null;
}

function stepAllowed(identity, step, lastStep) {
  if (!step) { return { ok: true }; }
  const steps = identity && Array.isArray(identity.steps) ? identity.steps : null;
  if (!steps || steps.length === 0) { return { ok: true }; }
  const i = steps.indexOf(step);
  if (i < 0) { return { ok: false, reason: 'step not allowed for this identity: ' + step }; }
  if (!lastStep) { return { ok: true }; }
  const j = steps.indexOf(lastStep);
  if (j < 0) { return { ok: false, reason: 'previous step unknown for this identity: ' + lastStep }; }
  if (i !== j + 1) { return { ok: false, reason: 'step out of order: ' + lastStep + ' -> ' + step }; }
  return { ok: true };
}

// decide() is pure: no file system, no clock, no environment.
function decide(req, policy) {
  const p = normalize(policy);
  const r = req || {};
  const fp = fingerprint(r.token);
  if (!fp) {
    return { allow: false, code: 'no_token', reason: 'no credentials: token is missing', who: '' };
  }
  const identity = p.identities[fp];
  if (!identity || typeof identity !== 'object') {
    return { allow: false, code: 'unknown_identity', reason: 'unknown identity: token fingerprint ' + fp + ' is not registered', who: fp };
  }
  if (LEVELS.indexOf(identity.level) < 0) {
    return { allow: false, code: 'bad_level', reason: 'identity ' + String(identity.name || fp) + ' has no valid level', who: fp };
  }
  const st = stepAllowed(identity, r.step, r.lastStep);
  if (!st.ok) {
    return { allow: false, code: 'step_denied', reason: st.reason, who: fp, level: identity.level, name: identity.name || '' };
  }
  const rule = ruleFor(p, identity.level, r.tool, r.object, r.step);
  if (!rule) {
    return {
      allow: false, code: 'no_rule', reason: p.default.reason || DEFAULT_POLICY.default.reason,
      who: fp, level: identity.level, name: identity.name || ''
    };
  }
  const allow = rule.allow === true;
  return {
    allow: allow,
    code: allow ? 'allowed' : 'denied',
    reason: typeof rule.reason === 'string' && rule.reason.length > 0
      ? rule.reason
      : (allow ? 'allowed by rule' : 'denied by rule'),
    who: fp,
    level: identity.level,
    name: identity.name || '',
    rule: { tool: rule.tool === undefined ? '*' : rule.tool, object: rule.object === undefined ? '*' : rule.object, step: rule.step === undefined ? '*' : rule.step }
  };
}

function journalRecord(decision, req) {
  const r = req || {};
  return {
    ts: new Date().toISOString(),
    who: decision.who || '',
    role: 'caller',
    action: typeof r.tool === 'string' ? r.tool : '',
    object: typeof r.object === 'string' ? r.object : '',
    step: typeof r.step === 'string' ? r.step : '',
    decision: 'policy',
    result: decision.allow ? 'allowed' : 'rejected',
    code: decision.code,
    reason: decision.reason,
    level: decision.level || ''
  };
}

function appendJournal(path, record) {
  try { fs.appendFileSync(path, JSON.stringify(record) + '\n'); return true; } catch (e) { return false; }
}

// The refusal journal must not grow without a limit: when the next line would
// push the file over maxBytes, the old file is rotated to <path>.1 and a new
// one starts. One rotation slot is enough for the refusal rate of this bridge.
function rotateIfNeeded(path, incoming, maxBytes) {
  try {
    const st = fs.statSync(path);
    if (st.size + incoming > maxBytes) {
      const rot = path + '.1';
      try { fs.unlinkSync(rot); } catch (eU) { /* no previous rotation */ }
      fs.renameSync(path, rot);
      return true;
    }
  } catch (e) { /* file does not exist yet, nothing to rotate */ }
  return false;
}

// Refusals go to their own journal; allows are not written there.
function journalRefusal(path, decision, req, opts) {
  if (!path || decision.allow) { return false; }
  const o = opts || {};
  const maxBytes = typeof o.maxBytes === 'number' && o.maxBytes > 0 ? o.maxBytes : DEFAULT_JOURNAL_MAX_BYTES;
  const line = JSON.stringify(journalRecord(decision, req)) + '\n';
  rotateIfNeeded(path, Buffer.byteLength(line, 'utf8'), maxBytes);
  return appendJournal(path, journalRecord(decision, req));
}

// A policy is active only when it carries at least one rule. With enforcement
// switched on and no rules loaded the answer is refusal, never a silent pass.
function isActive(policy) {
  const p = normalize(policy);
  return Array.isArray(p.rules) && p.rules.length > 0;
}

function decideStrict(req, policy) {
  const p = normalize(policy);
  if (!isActive(p)) {
    const fp = fingerprint(req && req.token);
    return {
      allow: false, code: 'no_policy', who: fp,
      reason: 'enforcement is on but no policy rules are loaded: refusing instead of passing silently'
    };
  }
  return decide(req, p);
}

const cache = { path: '', policy: null, ts: 0 };
function loadPolicy(path, opts) {
  const o = opts || {};
  const ttl = typeof o.ttlMs === 'number' ? o.ttlMs : 5000;
  const now = typeof o.now === 'number' ? o.now : Date.now();
  if (cache.path === path && cache.policy && now - cache.ts < ttl) { return cache.policy; }
  let parsed = null;
  try { parsed = JSON.parse(fs.readFileSync(path, 'utf8')); } catch (e) { parsed = null; }
  const policy = normalize(parsed);
  cache.path = path; cache.policy = policy; cache.ts = now;
  return policy;
}

function resetCache() { cache.path = ''; cache.policy = null; cache.ts = 0; }

module.exports = {
  FP_LEN,
  DEFAULT_JOURNAL_MAX_BYTES,
  LEVELS,
  DEFAULT_POLICY,
  fingerprint,
  normalize,
  ruleFor,
  stepAllowed,
  decide,
  journalRecord,
  journalRefusal,
  rotateIfNeeded,
  isActive,
  decideStrict,
  loadPolicy,
  resetCache
};
