'use strict';
// Thread binding: a return call may write into a Perplexity conversation only
// when the thread id comes from the request itself and the session registry
// confirms that this very session is bound to that thread. There is no other
// source of a thread id: no record field, no default, no derivation.
const fs = require('fs');
const crypto = require('crypto');
const { rotateIfNeeded } = require('./bridge-policy');
const S = require('./session-map');

const DEFAULT_JOURNAL_MAX_BYTES = 5 * 1024 * 1024;
const ID_RE = S.ID_RE;
const STATES = ['open', 'closed'];

function digest(value) {
  return crypto.createHash('sha256').update(String(value), 'utf8').digest('hex').slice(0, 12);
}

function str(value) {
  return typeof value === 'string' ? value.trim() : '';
}

function refuse(code, reason, extra) {
  return Object.assign({ allow: false, code: code, reason: reason }, extra || {});
}

// decide() is pure: registry, owner fingerprint, request and clock come from
// the caller. The answer never carries the internal session id on refusal, so a
// foreign session and an unknown one look the same from the outside.
function decide(input) {
  const i = input || {};
  const req = i.request && typeof i.request === 'object' ? i.request : {};
  const registry = i.registry && typeof i.registry === 'object' ? i.registry : {};
  const owner = typeof i.owner === 'string' ? i.owner : '';
  const now = S.toDate(i.now) || new Date();
  const threadId = str(req.thread_id);
  const sessionId = str(req.session_id);
  const base = {
    sessionFp: sessionId ? S.sessionFp(sessionId) : '',
    threadFp: threadId ? digest(threadId) : '',
    owner: S.isOwner(owner) ? owner : ''
  };

  if (!threadId) {
    return refuse('no_thread_id', 'no thread id in the request: the thread id is taken from the request only', base);
  }
  if (!ID_RE.test(threadId)) {
    return refuse('bad_thread_id', 'thread id is not well formed', base);
  }
  if (!sessionId) {
    return refuse(
      'no_call_context',
      'the request carries no session: writing into a conversation without a call from it is forbidden',
      base
    );
  }
  if (!ID_RE.test(sessionId)) {
    return refuse('bad_session_id', 'session id is not well formed', base);
  }
  const record = registry[sessionId];
  if (!record || typeof record !== 'object') {
    return refuse('unknown_session', 'session is not visible to this caller', Object.assign({ refusal: 'unknown_session' }, base));
  }
  if (STATES.indexOf(String(record.state || '')) < 0) {
    return refuse('invalid_record', 'session record has no valid state', Object.assign({ refusal: 'invalid_record' }, base));
  }
  if (String(record.state) !== 'open') {
    return refuse('closed_session', 'session is closed', Object.assign({ refusal: 'closed_session' }, base));
  }
  const expires = S.toDate(record.expires);
  if (!expires || expires.getTime() <= now.getTime()) {
    return refuse('expired_session', 'session expired', Object.assign({ refusal: 'expired_session' }, base));
  }
  if (!S.isOwner(owner) || record.owner !== owner) {
    return refuse('unknown_session', 'session is not visible to this caller', Object.assign({ refusal: 'foreign_session' }, base));
  }
  if (typeof record.internal_id !== 'string' || record.internal_id.length === 0) {
    return refuse('invalid_record', 'session record has no internal id', Object.assign({ refusal: 'invalid_record' }, base));
  }
  const bound = str(record.thread_id);
  if (!bound) {
    return refuse(
      'unbound_session',
      'session record carries no thread id: this session cannot prove the call comes from its conversation',
      Object.assign({ refusal: 'unbound_session' }, base)
    );
  }
  if (bound !== threadId) {
    return refuse(
      'thread_mismatch',
      'thread id in the request belongs to another session: refusing to write into a conversation this call did not come from',
      Object.assign({ refusal: 'thread_mismatch' }, base)
    );
  }
  return {
    allow: true,
    code: 'bound',
    reason: 'thread id confirmed by the session registry for this session',
    session_id: sessionId,
    thread_id: threadId,
    internal_id: record.internal_id,
    owner: base.owner,
    sessionFp: base.sessionFp,
    threadFp: base.threadFp
  };
}

// Journal keeps digests only: neither the thread id nor the session id is
// written as a value, same rule as the session journal. Every refusal is
// journaled, including the ones decided before any registry lookup: an attempt
// to write without a call from a conversation is exactly what an audit needs.
function journalRecord(decision) {
  const d = decision || {};
  return {
    ts: new Date().toISOString(),
    who: S.isOwner(d.owner) ? d.owner : '',
    action: 'thread',
    decision: String(d.code || ''),
    refusal: String(d.refusal || ''),
    result: d.allow ? 'allowed' : 'refused',
    session_fp: String(d.sessionFp || ''),
    thread_fp: String(d.threadFp || '')
  };
}

function journalRefusal(path, decision, opts) {
  const d = decision || {};
  if (!path || d.allow) { return false; }
  const o = opts || {};
  const maxBytes = typeof o.maxBytes === 'number' && o.maxBytes > 0 ? o.maxBytes : DEFAULT_JOURNAL_MAX_BYTES;
  const record = journalRecord(d);
  const line = JSON.stringify(record) + '\n';
  rotateIfNeeded(path, Buffer.byteLength(line, 'utf8'), maxBytes);
  try { fs.appendFileSync(path, line); return true; } catch (e) { return false; }
}

module.exports = {
  DEFAULT_JOURNAL_MAX_BYTES,
  digest,
  decide,
  journalRecord,
  journalRefusal
};
