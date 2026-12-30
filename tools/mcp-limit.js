'use strict';
const http = require('http');
const fs = require('fs');
const policy = require('./bridge-policy.js');
const bridgePlugin = require('./bridge-plugin.js');
const callerSource = require('./caller-source.js').callerSource;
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
// Attempt numbers of delivery keys live next to the journal they describe:
// one file per service instance, no sharing between processes.
CFG.deliveryAttemptsDir = process.env.LIMIT_DELIVERY_ATTEMPTS_DIR || 'C:\\Perpl_onprem\\state\\delivery-attempts';
const ATTEMPTS = deliveryAttempts.open(CFG.deliveryAttemptsDir);
CFG.flushMs = (function () { const v = parseInt(process.env.LIMIT_FLUSH_MS || '5000', 10); return (isFinite(v) && v > 0) ? v : 5000; })();
// Policy enforcement is off unless the flag says enforce, so the default
// behaviour of this forwarder and every limit above stay exactly as they are.
CFG.policyMode = (process.env.LIMIT_POLICY_MODE || 'off').toLowerCase();
CFG.policy = process.env.LIMIT_POLICY || 'C:\\Perpl_onprem\\state\\params\\bridge-policy.json';
CFG.policyJournal = process.env.LIMIT_POLICY_JOURNAL || 'C:\\Perpl_onprem\\state\\policy-denials.jsonl';
CFG.policyJournalMax = (function () { const v = parseInt(process.env.LIMIT_POLICY_JOURNAL_MAX || '5242880', 10); return (isFinite(v) && v > 0) ? v : 5242880; })();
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

const state = new Map();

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

// Maps a JSON-RPC call to the policy coordinates: identity comes from the
// authorization header, the rest from the call itself. The token value is only
// ever hashed by bridge-policy, never logged here.
function policyRequest(body, headers) {
  const params = body && typeof body === 'object' && body.params && typeof body.params === 'object' ? body.params : {};
  const args = params.arguments && typeof params.arguments === 'object' ? params.arguments : {};
  const auth = typeof headers['authorization'] === 'string' ? headers['authorization'] : '';
  return {
    token: auth.replace(/^Bearer\s+/i, ''),
    tool: typeof params.name === 'string' ? params.name : '',
    object: typeof args.path === 'string' ? args.path : (typeof args.object === 'string' ? args.object : ''),
    step: typeof args.step === 'string' ? args.step : '',
    lastStep: typeof args.last_step === 'string' ? args.last_step : (typeof args.lastStep === 'string' ? args.lastStep : '')
  };
}

const server = http.createServer(function (req, res) {
  const id = keyOf(req);
  const src = callerSource(req);
  const b = bucket(id.key);
  const now = Date.now();

  if (req.url === '/__limit/health') {
    const L = limitsNow();
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ ok: true, mode: CFG.mode || L.limits.mode, source: L.source, limits: L.limits, keys: state.size }));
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
  const dm = deliveryFields(req.headers, ATTEMPTS, now);
  journalMark({ ts: new Date().toISOString(), who: id.key, role: 'caller', action: 'call', object: object, decision: 'mark', result: 'seen', session: id.label, src_port: src.src_port, via_proxy: src.via_proxy, category: categoryOf(id), method: req.method, path: req.url, clen: String(req.headers['content-length'] || ''), ...dm });
  if (limitName) {
    journal({ ts: new Date().toISOString(), who: id.key, role: 'caller', action: 'call', object: object, decision: limitName, result: mode === 'enforce' ? 'rejected' : 'would_reject', session: id.label, src_port: src.src_port, via_proxy: src.via_proxy, retry_after: retryAfter, limit_value: L.limits[limitName], ...dm });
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
      journal({ ts: new Date().toISOString(), who: id.key, role: 'caller', action: 'call', object: object, decision: 'call_bytes', result: mode === 'enforce' ? 'rejected' : 'would_reject', session: id.label, src_port: src.src_port, via_proxy: src.via_proxy, bytes: bytes, limit_value: L.limits.call_bytes, ...dm });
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
    pres.pipe(res);
  });
  preq.on('error', function (e) {
    journal({ ts: new Date().toISOString(), who: id.key, role: 'caller', action: 'call', object: object, decision: 'upstream_error', result: 'failed', session: id.label, src_port: src.src_port, via_proxy: src.via_proxy, error: String(e && e.message ? e.message : e).slice(0, 200), ...dm });
    try { if (!res.writableEnded) { if (!res.headersSent) { res.writeHead(502, { 'Content-Type': 'application/json' }); } res.end(JSON.stringify({ error: 'upstream_unavailable' })); } } catch (e2) {}
    done();
  });
  res.on('close', done);
  req.on('error', function () { done(); try { preq.destroy(); } catch (e3) {} });

  const policyOn = CFG.policyMode === 'enforce';
  const pluginOn = bridgePlugin.isEnforce(CFG.pluginMode);
  if ((!policyOn && !pluginOn) || req.method !== 'POST') { req.pipe(preq); return; }

  const chunks = [];
  let denied = false;
  req.on('data', function (chunk) { if (!blocked && !denied) { chunks.push(chunk); } });
  req.on('end', function () {
    if (blocked || denied) { return; }
    let body = null;
    try { body = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch (e) { body = null; }
    if (policyOn) {
      const pr = policyRequest(body, req.headers);
      const decision = policy.decideStrict(pr, policy.loadPolicy(CFG.policy));
      if (!decision.allow) {
        denied = true;
        policy.journalRefusal(CFG.policyJournal, decision, pr, { maxBytes: CFG.policyJournalMax });
        journal({ ts: new Date().toISOString(), who: decision.who, role: 'caller', action: 'policy', object: pr.object, decision: decision.code, result: 'rejected', session: id.label, tool: pr.tool, step: pr.step, reason: decision.reason, ...dm });
        try { preq.destroy(); } catch (eD) {}
        if (!res.writableEnded) {
          res.writeHead(403, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ error: 'policy_denied', code: decision.code, reason: decision.reason }));
        }
        done();
        return;
      }
    }
    if (pluginOn) {
      const pl = bridgePlugin.requestCoordinates(body, req.headers);
      const pd = bridgePlugin.decide(pl, {
        pluginRegistry: bridgePlugin.loadRegistry(CFG.pluginRegistry),
        sessionRegistry: bridgePlugin.loadSessions(CFG.reg),
        owner: bridgePlugin.ownerOf(req.headers),
        now: new Date()
      });
      if (!pd.allow) {
        denied = true;
        bridgePlugin.journalRefusal(CFG.pluginJournal, pd, pl, { maxBytes: CFG.pluginJournalMax });
        journal({ ts: new Date().toISOString(), who: pd.who, role: 'caller', action: 'plugin', object: pl.object, decision: pd.code, result: 'rejected', session: id.label, tool: pl.tool, step: '', reason: pd.reason, ...dm });
        try { preq.destroy(); } catch (eP) {}
        if (!res.writableEnded) {
          res.writeHead(403, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ error: 'plugin_denied', code: pd.code, reason: pd.reason }));
        }
        done();
        return;
      }
    }
    try { preq.end(Buffer.concat(chunks)); } catch (eW) { done(); }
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
