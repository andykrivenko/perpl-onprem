'use strict';
// Request side of the session rule: the explicit session id and the request id
// are read from the JSON-RPC body first, and only then from the transport
// header. The decision itself stays in session-map.js; this module only says
// where the values come from and what the caller is told back.
//
// Field names are part of the contract: params.session_id carries the session,
// params.new_session asks for a new one, and the JSON-RPC id is the delivery
// key that protects against a repeated delivery.
//
// The delivery key is looked up in the disk store when the caller passes one
// (delivery-store.js), and in the in-memory map otherwise. Memory alone loses
// the keys on restart, and that is exactly the case a repeated delivery uses.
const S = require('./session-map.js');

const BODY_LIMIT = 1024 * 1024;

function parseBody(raw) {
  if (typeof raw !== 'string' || raw.length === 0 || raw.length > BODY_LIMIT) { return null; }
  try {
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) { return null; }
    return parsed;
  } catch (e) {
    return null;
  }
}

function sessionIdOf(body, headers) {
  const b = body && typeof body === 'object' ? body : {};
  const params = b.params && typeof b.params === 'object' ? b.params : {};
  if (typeof params.session_id === 'string' && params.session_id.length > 0) {
    return { externalId: params.session_id.trim(), source: 'body' };
  }
  const h = headers && typeof headers === 'object' ? headers : {};
  const raw = h['mcp-session-id'];
  if (typeof raw === 'string' && raw.length > 0) {
    return { externalId: raw.trim(), source: 'header' };
  }
  return { externalId: '', source: 'none' };
}

// The delivery key never mixes a numeric id with a string id of the same text.
function requestIdOf(body) {
  const b = body && typeof body === 'object' ? body : {};
  const id = b.id;
  if (typeof id === 'string' && id.length > 0) { return 's:' + id; }
  if (typeof id === 'number' && isFinite(id)) { return 'n:' + String(id); }
  return '';
}

function explicitNewOf(body) {
  const b = body && typeof body === 'object' ? body : {};
  const params = b.params && typeof b.params === 'object' ? b.params : {};
  return params.new_session === true;
}

// One entry point for the forwarder: duplicate delivery first, then the
// session decision, then the journal when the decision carries a refusal.
function plan(input) {
  const i = input || {};
  const body = parseBody(i.raw);
  if (!body) {
    return { mode: 'reject', code: 'invalid_body', reason: 'request body is not a JSON object', refusal: '' };
  }
  const requestId = requestIdOf(body);
  const store = (i.store && typeof i.store.isDuplicate === 'function' && typeof i.store.remember === 'function') ? i.store : null;
  const duplicate = store ? store.isDuplicate(requestId) : S.isDuplicate(i.seen, requestId);
  if (requestId && duplicate) {
    return {
      mode: 'duplicate', code: 'duplicate_request', requestId: requestId,
      reason: 'this request id was already delivered: not starting a second turn', refusal: ''
    };
  }
  const found = sessionIdOf(body, i.headers);
  const decision = S.decide({
    externalId: found.externalId,
    owner: i.owner,
    now: i.now,
    explicitNew: explicitNewOf(body),
    registry: i.registry
  });
  if (requestId) {
    if (store) { store.remember(requestId); } else { S.rememberRequest(i.seen, requestId); }
  }
  return {
    mode: decision.action === 'continue' ? 'continue' : 'new',
    code: decision.code,
    requestId: requestId,
    externalId: decision.externalId,
    source: found.source,
    internalId: decision.internalId,
    refusal: decision.refusal || '',
    reason: decision.reason
  };
}

module.exports = {
  BODY_LIMIT,
  parseBody,
  sessionIdOf,
  requestIdOf,
  explicitNewOf,
  plan
};
