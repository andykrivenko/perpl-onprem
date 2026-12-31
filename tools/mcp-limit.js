'use strict';
const http = require('http');
const fs = require('fs');
const crypto = require('crypto');
const bridgePlugin = require('./bridge-plugin.js');
const deliveryFields = require('./delivery-fields.js').deliveryFields;
const deliveryAttempts = require('./delivery-attempts.js');

const CFG = {
  listen: parseInt(process.env.LIMIT_LISTEN || '8099', 10),
  upHost: process.env.LIMIT_UPSTREAM_HOST || '127.0.0.1',
  upPort: parseInt(process.env.LIMIT_UPSTREAM_PORT || '8100', 10),
  mode: process.env.LIMIT_MODE || '',
  journal: process.env.LIMIT_JOURNAL || 'C:\\Perpl_onprem\\state\\limitguard.jsonl',
  params: process.env.LIMIT_PARAMS || 'C:\\Perpl_onprem\\state\\params\\baseline.json'
};
CFG.statePath = process.env.LIMIT_STATE || 'C:\\Perpl_onprem\\state\\limit-state.json';
CFG.flushMs = (function () { const v = parseInt(process.env.LIMIT_FLUSH_MS || '5000', 10); return (isFinite(v) && v > 0) ? v : 5000; })();
// Attempt numbers of delivery keys live next to the journal they describe:
// one file per service instance, no sharing between processes.
CFG.deliveryAttemptsDir = process.env.LIMIT_DELIVERY_ATTEMPTS_DIR || 'C:\\Perpl_onprem\\state\\delivery-attempts';
const ATTEMPTS = deliveryAttempts.open(CFG.deliveryAttemptsDir);
// Check of the plugin record and of the conversation binding on the same call
// path, off by default: without the flag the bridge behaves exactly as before.
CFG.pluginMode = (process.env.PLUGIN_POLICY_MODE || 'off').toLowerCase();
CFG.pluginRegistry = process.env.PLUGIN_REGISTRY || 'C:\\Perpl_onprem\\state\\plugins\\registry.json';
CFG.pluginJournal = process.env.PLUGIN_JOURNAL || 'C:\\Perpl_onprem\\state\\plugin-denials.jsonl';
CFG.pluginJournalMax = (function () { const v = parseInt(process.env.PLUGIN_JOURNAL_MAX || '5242880', 10); return (isFinite(v) && v > 0) ? v : 5242880; })();

const DEFAULTS = { requests_per_minute: 60, burst: 30, call_bytes: 2097152, concurrent: 8, mode: 'count' };
const WINDOW_MS = 60000;
const BURST_MS = 10000;
let cacheLimits = null, cacheTs = 0, cacheSource = 'default';

function readJson(p) { try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch (e) { return null; } }

function limitsNow() {
  const now = Date.now();
  if (cacheLimits && now - cacheTs < 5000) { return { limits: cacheLimits, source: cacheSource }; }
  let limits = Object.assign({}, DEFAULTS), source = 'default';
  const base = readJson(CFG.params);
  if (base && base.limitguard && typeof base.limitguard === 'object') {
    const g = base.limitguard; let ok = true;
    const keys = ['requests_per_minute', 'burst', 'call_bytes', 'concurrent'];
    for (const k of keys) { const v = g[k]; if (typeof v !== 'number' || !isFinite(v) || v <= 0) { ok = false; } }
    if (ok) { for (const k of keys) { limits[k] = g[k]; } source = 'baseline'; } else { source = 'invalid'; }
    if (typeof g.mode === 'string' && (g.mode === 'count' || g.mode === 'enforce')) { limits.mode = g.mode; }
  } else { source = 'absent'; }
  cacheLimits = limits; cacheTs = now; cacheSource = source;
  return { limits: limits, source: source };
}

function journal(rec) {
  try { fs.appendFileSync(CFG.journal, JSON.stringify(rec) + '\n'); } catch (e) {}
}

CFG.reg = process.env.LIMIT_REG || 'C:/Perpl_onprem/state/sessions';
CFG.markJournal = process.env.LIMIT_MARK_JOURNAL || 'C:/Perpl_onprem/state/limitguard-mark.jsonl';
CFG.mark = (process.env.LIMIT_MARK || 'on') !== 'off';
function journalMark(rec) {
  if (!CFG.mark) { return; }
  try { fs.appendFileSync(CFG.markJournal, JSON.stringify(rec) + String.fromCharCode(10)); } catch (e) {}
}
var SES_CFG = null, SES_TS = 0;
function sbSessionParams() {
  var nw = Date.now();
  if (SES_CFG && nw - SES_TS < 5000) { return SES_CFG; }
  var b = readJson(CFG.params) || {};
  var p = (b && b.sessions) || {};
  var ttl = Number(p.bridge_ttl_minutes);
  if (!isFinite(ttl) || ttl <= 0) { ttl = 60; }
  var lim = Number(p.tool_limit_default);
  if (!isFinite(lim) || lim < 0) { lim = 0; }
  SES_CFG = { ttlMs: ttl * 60000, toolLimit: lim };
  SES_TS = nw;
  return SES_CFG;
}
function sbRegSession(sid, fp) {
  try {
    if (!sid) { return; }
    var sp = sbSessionParams();
    var path = CFG.reg + '/' + sid + '.json';
    var now = Date.now();
    var rec = null;
    if (fs.existsSync(path)) {
      try { rec = JSON.parse(fs.readFileSync(path, 'utf8')); } catch (e) { rec = null; }
    }
    if (rec && rec.state !== 'open') { return; }
    if (!rec) { rec = { session_id: sid, owner: String(fp).slice(0, 12), task_id: 'bridge', created: new Date(now).toISOString(), tool_limit: sp.toolLimit, state: 'open' }; }
    rec.expires = new Date(now + sp.ttlMs).toISOString();
    fs.writeFileSync(path, JSON.stringify(rec));
  } catch (e) {
    try { sbLog({ ts: new Date().toISOString(), who: String(fp).slice(0, 8), action: 'reg-error', session: String(sid).slice(0, 14), error: String((e && e.message) || e).slice(0, 120) }); } catch (e2) { }
  }
}

function categoryOf(id) {
  if (!id || !id.label || id.label === 'no-session') { return 'no-session'; }
  try { return fs.existsSync(CFG.reg + '/' + id.label + '.json') ? 'dispatcher' : 'bridge'; } catch (e) { return 'unknown'; }
}
function keyOf(req) {
  const sid = req.headers['mcp-session-id'];
  if (typeof sid === 'string' && sid.length > 0) { return { key: sid, label: sid }; }
  const ip = (req.socket && req.socket.remoteAddress) || 'unknown';
  return { key: 'addr:' + ip, label: 'no-session' };
}

const DED = new Map();
let DED_CFG = null, DED_CFG_TS = 0;;function dedCfg() { const nw = Date.now(); if (DED_CFG && nw - DED_CFG_TS < 5000) { return DED_CFG; } const b = readJson(CFG.params) || {}; const g = (b && b.limitguard) || {}; DED_CFG = { ttl: (typeof g.dedupe_ttl_ms === 'number' && g.dedupe_ttl_ms > 0) ? g.dedupe_ttl_ms : 5000, cap: (typeof g.dedupe_cap === 'number' && g.dedupe_cap > 0) ? g.dedupe_cap : 400 }; DED_CFG_TS = nw; return DED_CFG; }
function sbReadJson(p, d) {
  try { if (!fs.existsSync(p)) { return d; } return JSON.parse(fs.readFileSync(p, 'utf8')); } catch (e) { return d; }
}
function sbWriteJson(p, o) {
  try { fs.writeFileSync(p, JSON.stringify(o)); } catch (e) {}
}
function sbLog(rec) {
  try { fs.appendFileSync(CFG.reg + '/../ops/session-decisions.jsonl', JSON.stringify(rec) + String.fromCharCode(10)); } catch (e) {}
}
function sbFpOf(headers) {
  const h = headers || {};
  const a = h['authorization'];
  const t = (typeof a === 'string' && a.toLowerCase().indexOf('bearer ') === 0) ? a.slice(7).trim() : '';
  return t ? tokenFp(t) : 'anon';
}
function sbSessionBody(bodyA, toolA, tokA) {
  try {
    if (toolA !== 'opencode_run' && toolA !== 'opencode_reply') { return ''; }
    let j = null;
    try { j = JSON.parse(bodyA); } catch (e0) { return ''; }
    const pA = (j && j.params) ? j.params : null;
    const aA = (pA && pA.arguments && typeof pA.arguments === 'object') ? pA.arguments : null;
    if (!aA) { return ''; }
    const fp = tokA ? tokenFp(tokA) : 'anon';
    const cur = sbReadJson(CFG.reg + '/current.json', {});
    const own = sbReadJson(CFG.reg + '/owned.json', {});
    const sA = (typeof aA.sessionId === 'string') ? aA.sessionId.trim() : '';
    if (sA) {
      const o = own[sA];
      if (o && o !== fp) {
        delete aA.sessionId;
        sbLog({ ts: new Date().toISOString(), who: fp.slice(0, 8), action: 'foreign_session', wanted: sA.slice(0, 14), tool: toolA, reason: 'not_owner' });
        return JSON.stringify(j);
      }
      own[sA] = fp; cur[fp] = { sessionId: sA, ts: new Date().toISOString() };
      sbWriteJson(CFG.reg + '/owned.json', own);
      sbRegSession(sA, fp);
      sbWriteJson(CFG.reg + '/current.json', cur);
      return '';
    }
    if (typeof aA.title === 'string' && aA.title) {
      const tA = aA.title;
      const okp = /^[a-z][a-z0-9_-]{1,23}:/.test(tA);
      if (!okp) {
        aA.title = 'untagged:' + tA;
        sbLog({ ts: new Date().toISOString(), who: fp.slice(0, 8), action: 'title_prefixed', title: tA.slice(0, 20), tool: toolA, reason: 'machine_prefix_added' });
        return JSON.stringify(j);
      }
      sbLog({ ts: new Date().toISOString(), who: fp.slice(0, 8), action: 'new_by_title', title: tA.slice(0, 20), tool: toolA, reason: 'explicit_new' });
      return '';
    }
    const c = cur[fp];
    if (c && typeof c.sessionId === 'string' && c.sessionId) {
      const o2 = own[c.sessionId];
      if (!o2 || o2 === fp) {
        aA.sessionId = c.sessionId;
        sbLog({ ts: new Date().toISOString(), who: fp.slice(0, 8), action: 'continue', session: c.sessionId.slice(0, 14), tool: toolA, reason: 'default_continue' });
        return JSON.stringify(j);
      }
    }
    sbLog({ ts: new Date().toISOString(), who: fp.slice(0, 8), action: 'new_no_current', tool: toolA, reason: 'no_open_session' });
    return '';
  } catch (eS) { return ''; }
}
function sbDedupe(req, bodyA, toolA, tokA) {
  try {
    if (toolA !== 'opencode_run' && toolA !== 'opencode_ask' && toolA !== 'opencode_reply') { return; }
    const src = req.__perplBody || bodyA;
    let j = null;
    try { j = JSON.parse(src); } catch (e0) { return; }
    const aA = (j && j.params && j.params.arguments) ? j.params.arguments : null;
    if (!aA) { return; }
    const fp = tokA ? tokenFp(tokA) : 'anon';
    // The jsonrpc id of the transmission is part of the key: a retry of the same
    // transmission still collides and is caught, while a new call with the same
    // arguments (another session, another retry with a fresh id) gets its own key.
    // Without the id every consumer of one connector token sends an identical key,
    // so a long call in flight answered the second caller with 409 and the same
    // request within dedupe_ttl_ms received a stale cached answer.
    const idA = (j && j.id !== undefined && j.id !== null) ? String(j.id) : '';
    const key = crypto.createHash('sha256').update(fp + '|' + toolA + '|' + idA + '|' + JSON.stringify(aA)).digest('hex').slice(0, 24);
    const now = Date.now();
    if (DED.size > dedCfg().cap) {
      const ks = Array.from(DED.keys());
      for (let iK = 0; iK < ks.length; iK++) {
        const e = DED.get(ks[iK]);
        if (!e || (now - e.ts) > dedCfg().ttl) { DED.delete(ks[iK]); }
      }
    }
    const e0 = DED.get(key);
    if (e0 && (now - e0.ts) < dedCfg().ttl) {
      if (e0.state === 'done') {
        req.__perplReplay = e0;
        sbLog({ ts: new Date().toISOString(), who: fp.slice(0, 8), action: 'duplicate_replay', tool: toolA, key: key.slice(0, 12), reason: 'same_request' });
        return;
      }
      req.__perplBusy = true;
      sbLog({ ts: new Date().toISOString(), who: fp.slice(0, 8), action: 'duplicate_inflight', tool: toolA, key: key.slice(0, 12), reason: 'same_request_running' });
      return;
    }
    DED.set(key, { state: 'inflight', ts: now, status: 0, headers: null, body: '' });
    req.__perplDedKey = key;
  } catch (eD) {}
}
function sbTap(pres, req) {
  try {
    let buf = '';
    pres.on('data', function (c) { if (buf.length < 200000) { buf += c.toString('utf8'); } });
    pres.on('end', function () {
      try {
        const dk = req.__perplDedKey;
        if (dk) {
          const e = DED.get(dk);
          if (e) { e.state = 'done'; e.status = pres.statusCode; e.headers = pres.headers; e.body = buf.slice(0, 200000); e.ts = Date.now(); }
        }
      } catch (eD1) {}
      try {
        const m = buf.match(/"sessionId"\s*:\s*"(ses_[A-Za-z0-9]+)"/);
        if (!m) { return; }
        const fp = sbFpOf(req.headers);
        const cur = sbReadJson(CFG.reg + '/current.json', {});
        const own = sbReadJson(CFG.reg + '/owned.json', {});
        if (own[m[1]] && own[m[1]] !== fp) { sbLog({ ts: new Date().toISOString(), who: fp.slice(0, 8), action: 'capture_foreign', session: m[1].slice(0, 14), reason: 'not_owner' }); return; }
        own[m[1]] = fp; cur[fp] = { sessionId: m[1], ts: new Date().toISOString() };
        sbWriteJson(CFG.reg + '/owned.json', own);
        sbRegSession(m[1], fp);
        sbWriteJson(CFG.reg + '/current.json', cur);
        sbLog({ ts: new Date().toISOString(), who: fp.slice(0, 8), action: 'capture', session: m[1].slice(0, 14), reason: 'from_response' });
      } catch (e1) {}
    });
  } catch (e2) {}
}

const state = new Map();
CFG.policyPath = process.env.LIMIT_POLICY || 'C:\\Perpl_onprem\\state\\params\\access-policy.json';
CFG.accessJournal = process.env.LIMIT_ACCESS_JOURNAL || 'C:\\Perpl_onprem\\state\\access-decisions.jsonl';
let polCache = null, polTs = 0;
function policyNow() {
  const now = Date.now();
  if (polCache !== null && now - polTs < 5000) { return polCache; }
  const p = readJson(CFG.policyPath);
  polCache = (p && typeof p === 'object' && p.version) ? p : null;
  polTs = now;
  return polCache;
}
function policyFault() {
  // Fail-closed marker: null when the policy file is present, parses and names a
  // known mode, otherwise a short reason. An absent or unreadable policy is not
  // a reason to pass calls through: the caller sees a refusal, not a silent skip.
  // A mode other than 'none' or 'enforce' — a typo like 'enforced' or no field at
  // all — is a fault too (пункт П30): reading it as 'none' would turn a broken
  // rule file into observation and let every call through while the health page
  // looked calm. An unknown mode refuses calls until the file is fixed.
  try {
    if (!fs.existsSync(CFG.policyPath)) { return 'policy-missing'; }
  } catch (e) { return 'policy-unreadable'; }
  const p = readJson(CFG.policyPath);
  if (!p || typeof p !== 'object' || !p.version) { return 'policy-unreadable'; }
  if (p.mode !== 'none' && p.mode !== 'enforce') { return 'policy-mode-invalid'; }
  return null;
}
function tokenFp(t) { try { return crypto.createHash('sha256').update(String(t)).digest('hex').slice(0, 16); } catch (e) { return 'err'; } }
function levelOf(pol, token) {
  if (!token) { return 'anonymous'; }
  if (!pol || !Array.isArray(pol.identities)) { return 'unmapped'; }
  const hh = crypto.createHash('sha256').update(String(token)).digest('hex').toUpperCase();
  for (const it of pol.identities) {
    if (it && typeof it.token_sha256 === 'string' && it.token_sha256.toUpperCase() === hh) { return it.level || 'unmapped'; }
  }
  return 'unmapped';
}
function decideAccess(pol, level, tool, object, step) {
  if (!pol || !Array.isArray(pol.rules)) { return { allow: false, reason: 'no-policy' }; }
  for (const r of pol.rules) {
    if (!r) { continue; }
    if (r.level && r.level !== '*' && r.level !== level) { continue; }
    if (r.tool && r.tool !== '*' && r.tool !== tool) { continue; }
    if (r.object_prefix && (object || '').indexOf(String(r.object_prefix)) !== 0) { continue; }
    if (r.step && r.step !== '*' && r.step !== step) { continue; }
    return { allow: r.allow === true, reason: r.reason || (r.allow === true ? 'allowed' : 'denied') };
  }
  const d = pol.default || {};
  return { allow: d.allow === true, reason: d.reason || 'default' };
}
function journalAccess(rec) { try { fs.appendFileSync(CFG.accessJournal, JSON.stringify(rec) + String.fromCharCode(10)); } catch (e) {} }


const track = new Map();
const peaks = { window_requests: 0, request_bytes: 0, inflight: 0 };
const allHits = [];
let allInflight = 0;

function trackSession(key) {
  let t = track.get(key);
  if (!t) { t = { requests: 0, bytes: 0, max_bytes: 0, inflight: 0, max_inflight: 0 }; track.set(key, t); }
  return t;
}

function flushState() {
  try {
    const sessions = {};
    for (const [k, v] of track) {
      sessions[k] = { requests: v.requests, bytes: v.bytes, max_bytes: v.max_bytes, inflight: v.inflight, max_inflight: v.max_inflight };
    }
    const payload = { ts: new Date().toISOString(), period_ms: CFG.flushMs, sessions: sessions, peaks: { window_requests: peaks.window_requests, request_bytes: peaks.request_bytes, inflight: peaks.inflight } };
    const tmp = CFG.statePath + '.tmp';
    fs.writeFileSync(tmp, JSON.stringify(payload));
    fs.renameSync(tmp, CFG.statePath);
  } catch (e) {}
}

function bucket(key) {
  let b = state.get(key);
  if (!b) { b = { hits: [], inflight: 0 }; state.set(key, b); }
  return b;
}

function trim(arr, now, span) { while (arr.length && now - arr[0] > span) { arr.shift(); } }

const server = http.createServer(function (req, res) {
  const id = keyOf(req);
  const b = bucket(id.key);
  const now = Date.now();

  if (req.url === '/__limit/health') {
    const L = limitsNow();
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ ok: true, mode: CFG.mode || L.limits.mode, source: L.source, limits: L.limits, keys: state.size, policy_mode: ((policyNow()||{}).mode || 'none'), policy_enforced: (((policyNow()||{}).mode || 'none') === 'enforce') || !!policyFault(), policy_fault: (policyFault() || ''), reg: 1 }));
    return;
  }

  const L = limitsNow();
  const mode = CFG.mode || L.limits.mode;
  trim(b.hits, now, WINDOW_MS);
  const burstHits = b.hits.filter(function (t) { return now - t <= BURST_MS; });
  let limitName = '';
  let retryAfter = 0;

  if (b.inflight + 1 > L.limits.concurrent) { limitName = 'concurrent'; retryAfter = 1; }
  else if (burstHits.length + 1 > L.limits.burst) { limitName = 'burst'; retryAfter = Math.max(1, Math.ceil((burstHits[0] + BURST_MS - now) / 1000)); }
  else if (b.hits.length + 1 > L.limits.requests_per_minute) { limitName = 'requests_per_minute'; retryAfter = Math.max(1, Math.ceil((b.hits[0] + WINDOW_MS - now) / 1000)); }

  const object = req.method + ' ' + req.url;
  try {
    (function () {
      const polA = policyNow();
      const hA = req.headers || {};
      const authA = hA['authorization'];
      const tokA = (typeof authA === 'string' && authA.toLowerCase().indexOf('bearer ') === 0) ? authA.slice(7).trim() : '';
      const chA = []; let capA = 0; const CAPA = 1048576;
      req.on('data', function (cA) { if (capA < CAPA) { chA.push(cA); capA += cA.length; } });
      req.on('end', function () {
        let clsA = '';
        let toolA = '', objA = '', stepA = (typeof hA['x-perpl-step'] === 'string') ? hA['x-perpl-step'] : '';
        try {
          const bodyA = Buffer.concat(chA).toString('utf8');
          clsA = bodyA ? ((capA >= CAPA) ? 'unclassified_body_too_large' : 'rpc') : 'unclassified_empty_body';
          if (clsA === 'rpc') { try { const jA2 = JSON.parse(bodyA); if (Array.isArray(jA2)) { clsA = 'unclassified_batch'; } else if (!(jA2 && typeof jA2.method === 'string')) { clsA = 'unclassified_no_method'; } } catch (e3) { } }
          if (bodyA) {
            const jA = JSON.parse(bodyA);
            const mA = (jA && jA.method) ? jA.method : '';
            const pA = (jA && jA.params) ? jA.params : {};
            toolA = (typeof pA.name === 'string') ? pA.name : mA;
      if (!toolA) { toolA = 'transport'; }
            const aA = pA.arguments || {};
            const kindA = (typeof aA.module === 'string' && aA.module) ? 'module' : ((typeof aA.repo === 'string' && aA.repo) ? 'repo' : ((typeof aA.task_id === 'string' && aA.task_id) ? 'task' : ((typeof aA.process === 'string' && aA.process) ? 'process' : ((typeof aA.path === 'string' && aA.path) ? 'path' : ((typeof aA.object === 'string' && aA.object) ? 'object' : '')))));objA = kindA ? (kindA + ':' + String(aA[kindA])) : '';
            if (!stepA && pA._meta && typeof pA._meta.step === 'string') { stepA = pA._meta.step; }
          }
        } catch (eA) { if (capA < CAPA) { clsA = 'unclassified_body_not_json'; } }
        // Check of the plugin record and of the conversation binding on the same
        // call path, off by default: without the flag nothing here runs.
        let pluginDeny = null;
        if (bridgePlugin.isEnforce(CFG.pluginMode) && clsA === 'rpc' && String(req.method || '') === 'POST') {
          try {
            const jP = JSON.parse(Buffer.concat(chA).toString('utf8'));
            const pl = bridgePlugin.requestCoordinates(jP, req.headers);
            const pd = bridgePlugin.decide(pl, {
              pluginRegistry: bridgePlugin.loadRegistry(CFG.pluginRegistry),
              sessionRegistry: bridgePlugin.loadSessions(CFG.reg),
              owner: bridgePlugin.ownerOf(req.headers),
              now: new Date()
            });
            if (!pd.allow) {
              pluginDeny = { code: pd.code, reason: pd.reason };
              bridgePlugin.journalRefusal(CFG.pluginJournal, pd, pl, { maxBytes: CFG.pluginJournalMax });
              journal({ ts: new Date().toISOString(), who: pd.who, role: 'caller', action: 'plugin', object: pl.object, decision: pd.code, result: 'rejected', session: id.label, tool: pl.tool, step: '', reason: pd.reason, ...dm });
            }
          } catch (ePl) {}
        }
        const pathA = String(req.url || '').split('?')[0];
        const methA = String(req.method || '');
        if (clsA === 'unclassified_empty_body') {
          if (methA === 'GET' && pathA === '/mcp') { clsA = 'form_get_mcp'; }
          else if (methA === 'DELETE' && pathA === '/mcp') { clsA = 'form_delete_mcp'; }
          else if ((methA === 'GET' || methA === 'POST') && pathA === '/probe') { clsA = 'form_probe'; }
          else if (methA === 'GET' && pathA === '/health') { clsA = 'form_health'; }
          else if (methA === 'GET' && pathA === '/') { clsA = 'form_root_get'; }
          else if (methA === 'POST' && pathA === '/') { clsA = 'form_root_post'; }
        }
        if (clsA.indexOf('unclassified') === 0) { toolA = 'unclassified'; }
        const lvlA = levelOf(polA, tokA);
        if (!toolA) { toolA = 'transport'; } /*A5B*/
        const dA = decideAccess(polA, lvlA, toolA || 'unknown', objA, stepA);
        // Fail-closed (пункт П19): an absent or corrupt rules file refuses every
        // call, and only the health endpoint above stays open. The bridge token
        // check remains the second layer.
        const faultA = policyFault();
        const modeA = faultA ? 'enforce' : ((polA && typeof polA.mode === 'string') ? polA.mode : 'none');
        let denyA = faultA ? true : ((modeA === 'enforce') && !dA.allow);
        if (faultA) { dA.allow = false; dA.reason = faultA; }
        if (clsA.indexOf('unclassified') === 0) { denyA = true; dA.allow = false; dA.reason = 'unclassified: ' + clsA; }
        if (pluginDeny) { denyA = true; dA.allow = false; dA.reason = 'plugin: ' + pluginDeny.code; req.__perplPluginDeny = pluginDeny; }
        req.__perplChunks = chA; try { if (clsA === 'rpc') { const bT = Buffer.concat(chA).toString('utf8'); req.__perplBody = sbSessionBody(bT, toolA, tokA); sbDedupe(req, bT, toolA, tokA); } } catch (eSB) {} req.__perplDeny = denyA; req.__perplReason = dA.reason || '';
        journalAccess({
          ts: new Date().toISOString(), who: id.key, session: id.label, level: lvlA,
token_fp: tokA ? tokenFp(tokA) : '', has_token: !!tokA, tool: toolA, object: objA, step: stepA, form: clsA,
          decision: (modeA === 'enforce') ? (dA.allow ? 'allow' : 'deny') : (dA.allow ? 'would_allow' : 'would_deny'), mode: modeA, applied: (modeA === 'enforce' && !dA.allow), reason: dA.reason,
          remote: (req.socket && req.socket.remoteAddress) || '', ua: String(hA['user-agent'] || '').slice(0, 64)
        });
      });
    })();
  } catch (eAcc) {}

  const dm = deliveryFields(req.headers, ATTEMPTS, now);
  journalMark({ ts: new Date().toISOString(), who: id.key, role: 'caller', action: 'call', object: object, decision: 'mark', result: 'seen', session: id.label, category: categoryOf(id), method: req.method, path: req.url, clen: String(req.headers['content-length'] || ''), ...dm });
  if (limitName) {
    journal({ ts: new Date().toISOString(), who: id.key, role: 'caller', action: 'call', object: object, decision: limitName, result: mode === 'enforce' ? 'rejected' : 'would_reject', session: id.label, retry_after: retryAfter, limit_value: L.limits[limitName], ...dm });
    if (mode === 'enforce') {
      res.writeHead(429, { 'Content-Type': 'application/json', 'Retry-After': String(retryAfter) });
      res.end(JSON.stringify({ error: 'rate_limited', limit: limitName, retry_after: retryAfter }));
      return;
    }
  }

  b.hits.push(now);
  b.inflight += 1;
  const T = trackSession(id.key);
  T.requests += 1;
  T.inflight += 1;
  if (T.inflight > T.max_inflight) { T.max_inflight = T.inflight; }
  allInflight += 1;
  if (allInflight > peaks.inflight) { peaks.inflight = allInflight; }
  allHits.push(now);
  trim(allHits, now, WINDOW_MS);
  if (allHits.length > peaks.window_requests) { peaks.window_requests = allHits.length; }
  let tdone = false;
  function tfinish() { if (!tdone) { tdone = true; T.inflight -= 1; allInflight -= 1; } }
  res.on('close', tfinish);
  req.on('error', tfinish);
  let finished = false;
  function done() { if (!finished) { finished = true; b.inflight -= 1; } }

  let bytes = 0;
  let blocked = false;
  req.on('data', function (chunk) {
    bytes += chunk.length;
    if (bytes > L.limits.call_bytes && !blocked) {
      blocked = true;
      journal({ ts: new Date().toISOString(), who: id.key, role: 'caller', action: 'call', object: object, decision: 'call_bytes', result: mode === 'enforce' ? 'rejected' : 'would_reject', session: id.label, bytes: bytes, limit_value: L.limits.call_bytes, ...dm });
      if (mode === 'enforce') {
        res.writeHead(413, { 'Content-Type': 'application/json', 'Connection': 'close' });
        res.end(JSON.stringify({ error: 'too_large', limit: 'call_bytes', limit_value: L.limits.call_bytes }));
        done();
        try { req.unpipe(); } catch (eU) {}
        try { if (preq) { preq.destroy(); } } catch (eP) {}
        try { req.resume(); } catch (eR) {}
      }
    }
  });
  let tbytes = 0;
  req.on('data', function (chunk) {
    tbytes += chunk.length;
    T.bytes += chunk.length;
    if (tbytes > T.max_bytes) { T.max_bytes = tbytes; }
    if (tbytes > peaks.request_bytes) { peaks.request_bytes = tbytes; }
  });

  const opts = { host: CFG.upHost, port: CFG.upPort, method: req.method, path: req.url, headers: req.headers };
  const preq = http.request(opts, function (pres) {
    if (res.headersSent || res.writableEnded) { pres.resume(); return; }
    res.writeHead(pres.statusCode, pres.headers);
    pres.pipe(res); sbTap(pres, req);
  });
  preq.on('error', function (e) {
    journal({ ts: new Date().toISOString(), who: id.key, role: 'caller', action: 'call', object: object, decision: 'upstream_error', result: 'failed', session: id.label, error: String(e && e.message ? e.message : e).slice(0, 200), ...dm });
    try { if (!res.writableEnded) { if (!res.headersSent) { res.writeHead(502, { 'Content-Type': 'application/json' }); } res.end(JSON.stringify({ error: 'upstream_unavailable' })); } } catch (e2) {}
    done();
  });
  res.on('close', done);
  req.on('error', function () { done(); try { preq.destroy(); } catch (e3) {} });
  req.on('end', function () {
    if (req.__perplDeny) {
      try { preq.destroy(); } catch (eD1) {}
      try {
        if (!res.headersSent && !res.writableEnded) {
          res.writeHead(403, { 'Content-Type': 'application/json' });
          if (req.__perplPluginDeny) {
            res.end(JSON.stringify({ error: 'plugin_denied', code: req.__perplPluginDeny.code, reason: req.__perplPluginDeny.reason }));
          } else {
            res.end(JSON.stringify({ jsonrpc: '2.0', id: null, error: { code: -32003, message: 'forbidden by access policy', reason: req.__perplReason || 'denied' } }));
          }
        }
      } catch (eD2) {}
      return;
    }
    try {
      if (req.__perplReplay) { try { res.writeHead(req.__perplReplay.status || 200, req.__perplReplay.headers || { 'Content-Type': 'application/json' }); res.end(req.__perplReplay.body || ''); } catch (eR) {} try { preq.destroy(); } catch (eR2) {} return; }
if (req.__perplBusy) { try { res.writeHead(409, { 'Content-Type': 'application/json' }); res.end(JSON.stringify({ jsonrpc: '2.0', id: null, error: { code: -32010, message: 'duplicate in flight' } })); } catch (eB) {} try { preq.destroy(); } catch (eB2) {} return; }
if (req.__perplBody) { try { preq.setHeader('Content-Length', String(Buffer.byteLength(req.__perplBody))); } catch (eSC) {} }
const csB = req.__perplBody ? [Buffer.from(req.__perplBody, 'utf8')] : (req.__perplChunks || []);
      for (let iB = 0; iB < csB.length; iB++) { preq.write(csB[iB]); }
      preq.end();
    } catch (eW1) { try { preq.destroy(); } catch (eW2) {} }
  });
});

server.on('error', function (e) {
  journal({ ts: new Date().toISOString(), who: 'limitguard', role: 'service', action: 'listen', object: String(CFG.listen), decision: 'error', result: 'failed', session: 'service', error: String(e && e.message ? e.message : e).slice(0, 200) });
  process.exit(1);
});

server.listen(CFG.listen, '127.0.0.1', function () {
  journal({ ts: new Date().toISOString(), who: 'limitguard', role: 'service', action: 'listen', object: String(CFG.listen), decision: 'started', result: 'ok', session: 'service', upstream: CFG.upHost + ':' + String(CFG.upPort) });
  setInterval(flushState, CFG.flushMs);
});