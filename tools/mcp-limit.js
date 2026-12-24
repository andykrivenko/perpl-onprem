'use strict';
const http = require('http');
const fs = require('fs');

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

const server = http.createServer(function (req, res) {
  const id = keyOf(req);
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
  journalMark({ ts: new Date().toISOString(), who: id.key, role: 'caller', action: 'call', object: object, decision: 'mark', result: 'seen', session: id.label, category: categoryOf(id), method: req.method, path: req.url, clen: String(req.headers['content-length'] || '') });
  if (limitName) {
    journal({ ts: new Date().toISOString(), who: id.key, role: 'caller', action: 'call', object: object, decision: limitName, result: mode === 'enforce' ? 'rejected' : 'would_reject', session: id.label, retry_after: retryAfter, limit_value: L.limits[limitName] });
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
      journal({ ts: new Date().toISOString(), who: id.key, role: 'caller', action: 'call', object: object, decision: 'call_bytes', result: mode === 'enforce' ? 'rejected' : 'would_reject', session: id.label, bytes: bytes, limit_value: L.limits.call_bytes });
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
    journal({ ts: new Date().toISOString(), who: id.key, role: 'caller', action: 'call', object: object, decision: 'upstream_error', result: 'failed', session: id.label, error: String(e && e.message ? e.message : e).slice(0, 200) });
    try { if (!res.writableEnded) { if (!res.headersSent) { res.writeHead(502, { 'Content-Type': 'application/json' }); } res.end(JSON.stringify({ error: 'upstream_unavailable' })); } } catch (e2) {}
    done();
  });
  res.on('close', done);
  req.on('error', function () { done(); try { preq.destroy(); } catch (e3) {} });
  req.pipe(preq);
});

server.on('error', function (e) {
  journal({ ts: new Date().toISOString(), who: 'limitguard', role: 'service', action: 'listen', object: String(CFG.listen), decision: 'error', result: 'failed', session: 'service', error: String(e && e.message ? e.message : e).slice(0, 200) });
  process.exit(1);
});

server.listen(CFG.listen, '127.0.0.1', function () {
  journal({ ts: new Date().toISOString(), who: 'limitguard', role: 'service', action: 'listen', object: String(CFG.listen), decision: 'started', result: 'ok', session: 'service', upstream: CFG.upHost + ':' + String(CFG.upPort) });
  setInterval(flushState, CFG.flushMs);
});
