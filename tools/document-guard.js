'use strict';
// Document guard: decides whether a document may be read, before any file is
// opened. Pure decision logic plus a refusal journal. The catalog is the
// boundary: a session document is served only inside its own session, and a
// library document is served by rule in any session. No file system access and
// no clock in decide(): the caller supplies identity, level and session.
const fs = require('fs');
const crypto = require('crypto');
const { LEVELS, rotateIfNeeded } = require('./bridge-policy');

const DEFAULT_JOURNAL_MAX_BYTES = 5 * 1024 * 1024;
const ID_RE = /^[a-z0-9][a-z0-9-]{2,63}$/;
const OWNER_RE = /^[a-z][a-z0-9_-]{1,31}$/;
const SESSION_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{7,127}$/;
const SOURCE_RE = /^[a-z][a-z0-9_.-]{1,63}$/;
const VERSION_RE = /^[0-9]+(\.[0-9]+){0,2}$/;
const ACCESS_RE = /^(all|[a-z][a-z0-9_-]{1,31})$/;
const SCOPES = ['session', 'library'];
const FIELDS = ['id', 'scope', 'owner', 'session', 'source', 'version', 'retention_days', 'access'];

function digest(value) {
  if (typeof value !== 'string' || value.length === 0) { return ''; }
  return crypto.createHash('sha256').update(value, 'utf8').digest('hex').slice(0, 12);
}

// checkRecord() mirrors config/document-schema.json: the record carries exactly
// the eight metadata fields, and a field the schema would refuse is refused here.
function checkRecord(record) {
  const problems = [];
  if (!record || typeof record !== 'object' || Array.isArray(record)) {
    return ['record is not an object'];
  }
  for (const key of Object.keys(record)) {
    if (FIELDS.indexOf(key) < 0) { problems.push('undeclared field: ' + key); }
  }
  for (const field of FIELDS) {
    if (!Object.prototype.hasOwnProperty.call(record, field)) { problems.push('missing field: ' + field); }
  }
  if (typeof record.id !== 'string' || !ID_RE.test(record.id)) { problems.push('id is not a lowercase identifier'); }
  if (SCOPES.indexOf(record.scope) < 0) { problems.push('scope is neither session nor library'); }
  if (typeof record.owner !== 'string' || !OWNER_RE.test(record.owner)) { problems.push('owner is not an identity name'); }
  if (record.scope === 'session') {
    if (typeof record.session !== 'string' || !SESSION_RE.test(record.session)) {
      problems.push('session document needs a well formed session');
    }
    if (Array.isArray(record.access) && record.access.indexOf('all') >= 0) {
      problems.push('session document must not be open to all');
    }
  }
  if (record.scope === 'library' && record.session !== null) {
    problems.push('library document must not name a session');
  }
  if (typeof record.source !== 'string' || !SOURCE_RE.test(record.source)) { problems.push('source is not a named origin'); }
  if (typeof record.version !== 'string' || !VERSION_RE.test(record.version)) { problems.push('version is not numeric and dotted'); }
  if (!Number.isInteger(record.retention_days) || record.retention_days < 0 || record.retention_days > 3650) {
    problems.push('retention_days is not an integer between 0 and 3650');
  }
  if (!Array.isArray(record.access) || record.access.length === 0) {
    problems.push('access is empty');
  } else {
    const seen = {};
    for (const who of record.access) {
      if (typeof who !== 'string' || !ACCESS_RE.test(who)) { problems.push('access entry is not an identity name: ' + String(who)); continue; }
      if (seen[who]) { problems.push('access entry repeats: ' + who); }
      seen[who] = true;
    }
  }
  return problems;
}

function buildIndex(registry) {
  const index = { ok: true, byId: {}, errors: [], duplicates: [] };
  if (!registry || typeof registry !== 'object' || !Array.isArray(registry.documents)) {
    index.ok = false;
    index.errors.push('bad_registry');
    return index;
  }
  for (const record of registry.documents) {
    const problems = checkRecord(record);
    const id = record && typeof record.id === 'string' ? record.id : '';
    if (problems.length > 0) {
      index.ok = false;
      index.errors.push({ id: id, problems: problems });
      continue;
    }
    if (Object.prototype.hasOwnProperty.call(index.byId, record.id)) {
      index.ok = false;
      index.duplicates.push(record.id);
      continue;
    }
    index.byId[record.id] = record;
  }
  if (index.duplicates.length > 0) { index.ok = false; }
  return index;
}

function refuse(code, reason, extra) {
  return Object.assign({ allow: false, code: code, reason: reason }, extra || {});
}

// decide() is pure: no file system, no clock, no environment. A request names
// the identity, its level, the session it works in and the document it wants.
// It carries no path: the scope of the record picks the catalog.
function decide(request, registry) {
  const req = request || {};
  const index = buildIndex(registry);
  if (index.errors.some((e) => e === 'bad_registry')) {
    return refuse('bad_registry', 'document registry is missing or malformed: refusing instead of passing silently', { document: '' });
  }
  const identity = typeof req.identity === 'string' ? req.identity : '';
  if (!identity || !OWNER_RE.test(identity)) {
    return refuse('bad_identity', 'the request names no usable identity', { document: typeof req.document === 'string' ? req.document : '' });
  }
  const session = typeof req.session === 'string' ? req.session : '';
  if (!session || !SESSION_RE.test(session)) {
    return refuse('bad_session', 'the request names no usable session', { document: typeof req.document === 'string' ? req.document : '', identity: identity });
  }
  if (LEVELS.indexOf(req.level) < 0) {
    return refuse('bad_level', 'identity ' + identity + ' comes with no valid level', { document: typeof req.document === 'string' ? req.document : '', identity: identity });
  }
  const id = typeof req.document === 'string' ? req.document : '';
  if (!id) {
    return refuse('bad_request', 'the request names no document', { identity: identity, level: req.level });
  }
  const record = index.byId[id];
  if (!record) {
    const broken = index.errors.find((e) => e && e.id === id);
    if (broken) {
      return refuse('bad_record', 'document ' + id + ' has an unusable registry record: ' + broken.problems.join(', '), { document: id, identity: identity, level: req.level });
    }
    return refuse('unknown_document', 'unknown document: ' + id + ' is not in the registry', { document: id, identity: identity, level: req.level });
  }
  const allowed = {
    allow: true,
    code: 'allowed',
    reason: 'allowed by document record ' + id + ' in the ' + record.scope + ' catalog',
    document: id,
    scope: record.scope,
    catalog: record.scope === 'session' ? 'session' : 'library',
    owner: record.owner,
    retention_days: record.retention_days,
    identity: identity,
    level: req.level
  };
  if (record.scope === 'session') {
    if (record.session !== session) {
      return refuse(
        'foreign_session',
        'document ' + id + ' belongs to another session: the catalog of a session is the boundary, a matching access entry does not cross it',
        { document: id, identity: identity, level: req.level, scope: record.scope }
      );
    }
    if (identity !== record.owner && record.access.indexOf(identity) < 0) {
      return refuse(
        'not_in_access',
        'identity ' + identity + ' is neither the owner nor in the access list of document ' + id,
        { document: id, identity: identity, level: req.level, scope: record.scope }
      );
    }
    return allowed;
  }
  if (identity !== record.owner && record.access.indexOf(identity) < 0 && record.access.indexOf('all') < 0) {
    return refuse(
      'not_in_access',
      'identity ' + identity + ' is neither the owner nor in the access list of document ' + id,
      { document: id, identity: identity, level: req.level, scope: record.scope }
    );
  }
  return allowed;
}

function journalRecord(decision, request) {
  const req = request || {};
  return {
    ts: new Date().toISOString(),
    document: decision.document || (typeof req.document === 'string' ? req.document : ''),
    who: decision.identity || (typeof req.identity === 'string' ? req.identity : ''),
    session_digest: digest(typeof req.session === 'string' ? req.session : ''),
    scope: decision.scope || '',
    level: decision.level || '',
    decision: 'document',
    result: decision.allow ? 'allowed' : 'rejected',
    code: decision.code,
    reason: decision.reason
  };
}

function appendJournal(path, record) {
  try { fs.appendFileSync(path, JSON.stringify(record) + '\n'); return true; } catch (e) { return false; }
}

// Every refusal goes to the refusal journal, whatever its code: a refusal that
// is not written cannot be investigated later. Allows are written by the access
// journal of stage 7.4 step 5, not here.
function journalRefusal(path, decision, request, opts) {
  if (!path || !decision || decision.allow) { return false; }
  const o = opts || {};
  const maxBytes = typeof o.maxBytes === 'number' && o.maxBytes > 0 ? o.maxBytes : DEFAULT_JOURNAL_MAX_BYTES;
  const record = journalRecord(decision, request);
  const line = JSON.stringify(record) + '\n';
  rotateIfNeeded(path, Buffer.byteLength(line, 'utf8'), maxBytes);
  return appendJournal(path, record);
}

module.exports = {
  DEFAULT_JOURNAL_MAX_BYTES,
  SCOPES,
  FIELDS,
  digest,
  checkRecord,
  buildIndex,
  decide,
  journalRecord,
  journalRefusal
};
