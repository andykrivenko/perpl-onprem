'use strict';
// Bridge plugin policy: the insertion of the plugin checks into the live call
// path of the limiter, as designed in section 9.4 of
// docs/perpl-etap7-3-plaginy.md. This module is a composition layer, not a
// second gate: the plugin record is checked by tools/plugin-guard.js (step 3 of
// the stage), the conversation binding by tools/plugin-thread.js (step 4), and
// here they are put on the bridge, the registry presence refusal is added, and
// the refusal journal of its own is written. The order of checks inside those
// two modules is their own contract and is not re-implemented here.
//
// Coordinates of a call, as agreed by the design: the plugin is named by
// args.plugin (params.plugin as a fallback), the tool by params.name, the
// conversation by args.thread_id, the session by args.session_id, and the
// narrowing parameters by args.data_class, args.timeout_seconds and args.cost.
// Address fields are looked for at the levels the design names: inside
// arguments (address, url) and inside params (base_url); the address itself
// comes from the registry only.
//
// No token value ever reaches this module's decisions or journal: the caller
// passes the authorization header, the owner is its fingerprint, and only the
// fingerprint is compared, stored and reported. The decision function is pure:
// no file system, no clock, no environment.
const fs = require('fs');
const G = require('./plugin-guard.js');
const T = require('./plugin-thread.js');
const P = require('./bridge-policy.js');
const S = require('./session-map.js');

const DEFAULT_JOURNAL_MAX_BYTES = 5 * 1024 * 1024;
const CACHE_MS = 5000;

let cacheReg = null, cacheRegPath = '', cacheRegTs = 0;

function str(value) {
  return typeof value === 'string' ? value : '';
}

function isEnforce(mode) {
  return String(mode || '').toLowerCase() === 'enforce';
}

function fingerprint(token) {
  return P.fingerprint(token);
}

function ownerOf(headers) {
  const h = headers && typeof headers === 'object' ? headers : {};
  const auth = typeof h.authorization === 'string' ? h.authorization : '';
  const token = auth.replace(/^Bearer\s+/i, '');
  return token ? fingerprint(token) : '';
}

function requestCoordinates(body, headers) {
  const b = body && typeof body === 'object' ? body : {};
  const params = b.params && typeof b.params === 'object' ? b.params : {};
  const args = params.arguments && typeof params.arguments === 'object' ? params.arguments : {};
  const h = headers && typeof headers === 'object' ? headers : {};
  const auth = typeof h.authorization === 'string' ? h.authorization : '';
  return {
    token: auth.replace(/^Bearer\s+/i, ''),
    plugin: str(args.plugin) || str(params.plugin),
    tool: str(params.name),
    object: str(args.path) || str(args.object),
    threadId: str(args.thread_id),
    sessionId: str(args.session_id),
    dataClass: args.data_class,
    timeoutSeconds: args.timeout_seconds,
    cost: args.cost,
    args: args,
    params: params
  };
}

// What the plugin guard is allowed to see: no token, only the coordinates it
// checks and the two containers the address rule looks into.
function guardView(coords) {
  const c = coords && typeof coords === 'object' ? coords : {};
  return {
    plugin: str(c.plugin),
    tool: str(c.tool),
    dataClass: c.dataClass,
    timeoutSeconds: c.timeoutSeconds,
    cost: c.cost,
    args: c.args && typeof c.args === 'object' ? c.args : {},
    params: c.params && typeof c.params === 'object' ? c.params : {}
  };
}

function refuse(code, reason, base) {
  const b = base || {};
  return {
    allow: false,
    code: code,
    reason: reason,
    who: str(b.who),
    plugin: str(b.plugin),
    tool: str(b.tool),
    object: str(b.object)
  };
}

function decide(request, ctx) {
  const c = request && typeof request === 'object' ? request : {};
  const x = ctx && typeof ctx === 'object' ? ctx : {};
  const base = {
    who: str(x.owner),
    plugin: str(c.plugin),
    tool: str(c.tool),
    object: str(c.object)
  };
  if (!x.pluginRegistry || typeof x.pluginRegistry !== 'object') {
    return refuse(
      'no_registry',
      'plugin enforcement is on but the plugin registry file is missing or unreadable: refusing instead of passing silently',
      base
    );
  }
  const g = G.decide(guardView(c), x.pluginRegistry);
  if (!g.allow) {
    return refuse(g.code, g.reason, base);
  }
  const t = T.decide({
    request: { thread_id: str(c.threadId), session_id: str(c.sessionId) },
    registry: x.sessionRegistry && typeof x.sessionRegistry === 'object' ? x.sessionRegistry : {},
    owner: base.who,
    now: x.now
  });
  if (!t.allow) {
    return refuse(t.code, t.reason, base);
  }
  return {
    allow: true,
    code: 'allowed',
    reason: 'plugin ' + base.plugin + ' may be called with tool ' + base.tool + ' and the conversation binding is confirmed',
    who: base.who,
    plugin: base.plugin,
    tool: base.tool,
    object: base.object,
    address: str(g.address),
    data_class: str(g.data_class),
    timeout_seconds: g.timeout_seconds,
    cost: g.cost
  };
}

// One line per refusal: time, identity fingerprint, plugin, tool, object, code,
// reason. No token value, no header content.
function journalRecord(decision, request) {
  const d = decision && typeof decision === 'object' ? decision : {};
  const r = request && typeof request === 'object' ? request : {};
  return {
    ts: new Date().toISOString(),
    who: str(d.who),
    plugin: str(d.plugin) || str(r.plugin),
    tool: str(d.tool) || str(r.tool),
    object: str(d.object) || str(r.object),
    code: str(d.code),
    reason: str(d.reason)
  };
}

function appendJournal(path, record) {
  try { fs.appendFileSync(path, JSON.stringify(record) + '\n'); return true; } catch (e) { return false; }
}

// Refusals go to their own journal; allows are not written there. The journal
// is rotated before it grows past maxBytes, same as the bridge journal.
function journalRefusal(path, decision, request, opts) {
  if (!path || !decision || decision.allow) { return false; }
  const o = opts || {};
  const maxBytes = typeof o.maxBytes === 'number' && o.maxBytes > 0 ? o.maxBytes : DEFAULT_JOURNAL_MAX_BYTES;
  const record = journalRecord(decision, request);
  const line = JSON.stringify(record) + '\n';
  P.rotateIfNeeded(path, Buffer.byteLength(line, 'utf8'), maxBytes);
  return appendJournal(path, record);
}

// Registry file with a short cache, like the rules of stage 7.1. A missing or
// unreadable file returns null, which the decision turns into a visible
// no_registry refusal under enforcement.
function loadRegistry(file) {
  const p = str(file);
  if (!p) { return null; }
  const now = Date.now();
  if (cacheReg !== null && cacheRegPath === p && now - cacheRegTs < CACHE_MS) { return cacheReg; }
  let reg = null;
  try { reg = JSON.parse(fs.readFileSync(p, 'utf8')); } catch (e) { reg = null; }
  cacheReg = reg;
  cacheRegPath = p;
  cacheRegTs = now;
  return reg;
}

// Sessions are read on every call: a stale binding is worse than a directory
// read, and the same registry is already read by the session path of the bridge.
function loadSessions(dir) {
  return S.loadRegistry(str(dir));
}

function resetCache() {
  cacheReg = null;
  cacheRegPath = '';
  cacheRegTs = 0;
}

module.exports = {
  DEFAULT_JOURNAL_MAX_BYTES,
  fingerprint,
  ownerOf,
  isEnforce,
  requestCoordinates,
  guardView,
  decide,
  journalRecord,
  journalRefusal,
  loadRegistry,
  loadSessions,
  resetCache
};
