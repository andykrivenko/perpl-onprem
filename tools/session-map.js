'use strict';
// Session map: external session id from the request <-> internal OpenCode
// session id, with owner fingerprint and expiry. Pure decision logic plus a
// small file registry and an append-only refusal journal. No token value ever
// reaches this module: the caller passes the token fingerprint, and only the
// fingerprint is compared, stored and reported.
//
// Rule from docs/perpl-sessiya-i-urovni-parametrov.md, section 3: continue the
// session that exists and belongs to the caller; start a new one when the id is
// absent, unknown or expired; a foreign id looks exactly like an unknown one
// from the outside and leaves a separate refusal event in the journal.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const OWNER_RE = /^[0-9a-f]{12}$/;
const ID_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{7,127}$/;
const PROCESS_RE = /^[a-z][a-z0-9-]{0,31}$/;
const NAME_SEP = ' - ';
const NAME_PREFIX = 'process:';
const TTL_MIN = 1;
const TTL_MAX = 1440;
const DEFAULT_JOURNAL_MAX_BYTES = 5 * 1024 * 1024;
const STATES = ['open', 'closed'];

function isOwner(value) {
  return typeof value === 'string' && OWNER_RE.test(value);
}

function isId(value) {
  return typeof value === 'string' && ID_RE.test(value);
}

function toDate(value) {
  if (value instanceof Date) { return isNaN(value.getTime()) ? null : value; }
  if (typeof value === 'string' && value.length > 0) {
    const d = new Date(value);
    return isNaN(d.getTime()) ? null : d;
  }
  return null;
}

// A record file name never contains the external id itself: only its digest.
function fileKey(externalId) {
  return crypto.createHash('sha256').update(String(externalId), 'utf8').digest('hex').slice(0, 32);
}

function sessionFp(externalId) {
  return crypto.createHash('sha256').update(String(externalId), 'utf8').digest('hex').slice(0, 12);
}

// The only decision point: continue, or start a new session. A refusal is a
// separate flag, never a different visible answer for a foreign session.
function decide(input) {
  const i = input || {};
  const now = toDate(i.now) || new Date();
  const registry = (i.registry && typeof i.registry === 'object') ? i.registry : {};
  const owner = typeof i.owner === 'string' ? i.owner : '';
  const externalId = typeof i.externalId === 'string' ? i.externalId.trim() : '';
  const base = { externalId: externalId, owner: owner };

  if (i.explicitNew === true) {
    return Object.assign({ action: 'new', code: 'explicit_new', reason: 'explicit new session requested' }, base);
  }
  if (!externalId) {
    return Object.assign({ action: 'new', code: 'no_session_id', reason: 'no session id in request: starting a new session' }, base);
  }
  if (!isId(externalId)) {
    return Object.assign({ action: 'new', code: 'invalid_session_id', reason: 'session id is not well formed: starting a new session' }, base);
  }
  const rec = registry[externalId];
  if (!rec || typeof rec !== 'object') {
    return Object.assign({ action: 'new', code: 'unknown_session', reason: 'session id unknown: starting a new session' }, base);
  }
  if (String(rec.state || '') !== 'open') {
    return Object.assign({ action: 'new', code: 'closed_session', reason: 'session is closed: starting a new session' }, base);
  }
  const expires = toDate(rec.expires);
  if (!expires || expires.getTime() <= now.getTime()) {
    return Object.assign({ action: 'new', code: 'expired_session', reason: 'session expired: starting a new session' }, base);
  }
  if (!isOwner(owner) || rec.owner !== owner) {
    return Object.assign({
      action: 'new', code: 'foreign_session', refusal: 'foreign_session',
      reason: 'session is not visible to this caller: starting a new session'
    }, base);
  }
  if (typeof rec.internal_id !== 'string' || rec.internal_id.length === 0) {
    return Object.assign({
      action: 'new', code: 'invalid_record', refusal: 'invalid_record',
      reason: 'session record has no internal id: starting a new session'
    }, base);
  }
  return Object.assign({
    action: 'continue', code: 'continue_session', internalId: rec.internal_id,
    reason: 'continuing the existing session'
  }, base);
}

function createRecord(input) {
  const i = input || {};
  const externalId = typeof i.externalId === 'string' ? i.externalId.trim() : '';
  const internalId = typeof i.internalId === 'string' ? i.internalId.trim() : '';
  const owner = typeof i.owner === 'string' ? i.owner : '';
  const ttl = i.ttlMinutes;
  const now = toDate(i.now) || new Date();

  if (!isId(externalId)) { return { ok: false, code: 'invalid_session_id', reason: 'external session id is not well formed' }; }
  if (internalId.length === 0 || internalId.length > 128) { return { ok: false, code: 'invalid_internal_id', reason: 'internal session id is empty or too long' }; }
  if (!isOwner(owner)) { return { ok: false, code: 'invalid_owner', reason: 'owner must be a 12 char lowercase hex token fingerprint' }; }
  const threadId = typeof i.threadId === 'string' ? i.threadId.trim() : '';
  if (threadId && !isId(threadId)) { return { ok: false, code: 'invalid_thread_id', reason: 'thread id is not well formed' }; }
  if (!Number.isInteger(ttl) || ttl < TTL_MIN || ttl > TTL_MAX) { return { ok: false, code: 'invalid_ttl', reason: 'ttl must be an integer from 1 to 1440 minutes' }; }

  const record = {
    external_id: externalId,
    internal_id: internalId,
    owner: owner,
    created: now.toISOString(),
    expires: new Date(now.getTime() + ttl * 60000).toISOString(),
    state: 'open',
    name: typeof i.name === 'string' ? i.name.slice(0, 200) : '',
    process: (typeof i.process === 'string' && PROCESS_RE.test(i.process)) ? i.process : '',
    thread_id: threadId
  };
  return { ok: true, record: record };
}

// The name carries a machine readable prefix as a routing hint only. It never
// decides rights: the decision is made by decide() from the token fingerprint.
function buildName(processName, text) {
  const p = typeof processName === 'string' ? processName.trim() : '';
  const t = typeof text === 'string' ? text.trim() : '';
  if (!PROCESS_RE.test(p)) { return t; }
  const head = NAME_PREFIX + p;
  return t ? head + NAME_SEP + t : head;
}

function parseName(name) {
  const raw = typeof name === 'string' ? name : '';
  const m = raw.match(/^process:([a-z][a-z0-9-]{0,31})(?:\s+-\s+([\s\S]*))?$/);
  if (!m) { return { process: null, text: raw, hint: false }; }
  return { process: m[1], text: m[2] ? m[2] : '', hint: true };
}

// Duplicate delivery of one request id must not create a second turn.
// The routing hint is read from the name prefix first and from the registry
// record second. It says which process the session suggests; it never says what
// the caller may do. decide() does not read the name at all.
function routingHint(record, allowedProcesses) {
  const r = record && typeof record === 'object' ? record : {};
  const allowed = Array.isArray(allowedProcesses) ? allowedProcesses.filter(function (x) { return typeof x === 'string'; }) : [];
  const parsed = parseName(r.name);
  const fromName = parsed.hint ? parsed.process : null;
  const fromRecord = (typeof r.process === 'string' && PROCESS_RE.test(r.process)) ? r.process : null;
  const processName = fromName || fromRecord;
  return {
    process: processName,
    source: fromName ? 'name' : (fromRecord ? 'record' : 'none'),
    allowed: processName ? allowed.indexOf(processName) >= 0 : false
  };
}

function isDuplicate(seen, requestId) {
  if (typeof requestId !== 'string' || requestId.length === 0 || requestId.length > 128) { return false; }
  return !!(seen && typeof seen === 'object' && seen[requestId] === true);
}

function rememberRequest(seen, requestId) {
  if (typeof requestId !== 'string' || requestId.length === 0 || requestId.length > 128) { return false; }
  if (!seen || typeof seen !== 'object') { return false; }
  if (seen[requestId] === true) { return false; }
  seen[requestId] = true;
  return true;
}

function recordPath(dir, externalId) {
  return path.join(dir, fileKey(externalId) + '.json');
}

function saveRecord(dir, record) {
  const r = record || {};
  if (!isId(r.external_id)) { return { ok: false, code: 'invalid_session_id', reason: 'record has no well formed external id' }; }
  if (!isOwner(r.owner)) { return { ok: false, code: 'invalid_owner', reason: 'record has no owner fingerprint' }; }
  if (STATES.indexOf(String(r.state || '')) < 0) { return { ok: false, code: 'invalid_state', reason: 'record state must be open or closed' }; }
  try {
    fs.mkdirSync(dir, { recursive: true });
    const p = recordPath(dir, r.external_id);
    fs.writeFileSync(p, JSON.stringify(r), 'utf8');
    return { ok: true, path: p };
  } catch (e) {
    return { ok: false, code: 'write_failed', reason: String(e && e.message ? e.message : e).slice(0, 200) };
  }
}

function loadRegistry(dir) {
  const out = {};
  let names = [];
  try { names = fs.readdirSync(dir); } catch (e) { return out; }
  for (const n of names) {
    if (!/^[0-9a-f]{32}\.json$/.test(n)) { continue; }
    try {
      const r = JSON.parse(fs.readFileSync(path.join(dir, n), 'utf8'));
      if (r && typeof r.external_id === 'string' && r.external_id.length > 0) { out[r.external_id] = r; }
    } catch (e) { continue; }
  }
  return out;
}

function rotateIfNeeded(journalPath, maxBytes) {
  const cap = typeof maxBytes === 'number' && maxBytes > 0 ? maxBytes : DEFAULT_JOURNAL_MAX_BYTES;
  try {
    const st = fs.statSync(journalPath);
    if (st.size >= cap) { fs.renameSync(journalPath, journalPath + '.1'); }
  } catch (e) { return false; }
  return true;
}

// A refusal is written only when the decision carries one: a foreign or broken
// session record. The external id is stored as a digest, never as a value.
function journalRefusal(journalPath, decision, opts) {
  const d = decision || {};
  if (!d.refusal) { return false; }
  const o = opts || {};
  const rec = {
    ts: toDate(o.now) ? toDate(o.now).toISOString() : new Date().toISOString(),
    who: isOwner(d.owner) ? d.owner : '',
    action: 'session',
    decision: String(d.code || ''),
    result: 'refused',
    session_fp: sessionFp(d.externalId || '')
  };
  try {
    rotateIfNeeded(journalPath, o.maxBytes);
    fs.appendFileSync(journalPath, JSON.stringify(rec) + String.fromCharCode(10));
    return true;
  } catch (e) {
    return false;
  }
}

module.exports = {
  OWNER_RE,
  ID_RE,
  TTL_MIN,
  TTL_MAX,
  DEFAULT_JOURNAL_MAX_BYTES,
  STATES,
  isOwner,
  isId,
  toDate,
  fileKey,
  sessionFp,
  decide,
  createRecord,
  buildName,
  parseName,
  routingHint,
  isDuplicate,
  rememberRequest,
  recordPath,
  saveRecord,
  loadRegistry,
  rotateIfNeeded,
  journalRefusal
};
