'use strict';
// Delivery keys of the transport: one repeated JSON-RPC request id must not
// start a second turn, and the refusal has to survive a restart of the service.
// The set therefore lives in an append-only file, one key per line, and is
// restored at startup; memory alone loses it and lets the duplicate through.
//
// Single writer: the file belongs to one service process, and every line is
// written by one synchronous append from a single-threaded event loop, so lines
// cannot interleave. Two processes must not share one directory: that case is
// not covered by this module and is not claimed to be safe.
const fs = require('fs');
const path = require('path');

const FILE = 'delivery.jsonl';
const KEY_MAX = 128;
const DEFAULT_WINDOW_MS = 24 * 60 * 60 * 1000;

function validKey(key) {
  return typeof key === 'string' && key.length > 0 && key.length <= KEY_MAX;
}

// Open the store of one service instance: read the keys already written, drop
// the ones older than the window, keep the rest in memory for the fast check.
function open(dir, opts) {
  const o = opts || {};
  const windowMs = (typeof o.windowMs === 'number' && isFinite(o.windowMs) && o.windowMs > 0) ? o.windowMs : DEFAULT_WINDOW_MS;
  const now = (typeof o.now === 'number' && isFinite(o.now)) ? o.now : Date.now();
  const file = path.join(String(dir), FILE);
  const keys = new Set();
  let skipped = 0;
  let lines = [];
  try { lines = fs.readFileSync(file, 'utf8').split('\n'); } catch (e) { lines = []; }
  for (const line of lines) {
    if (!line) { continue; }
    let rec = null;
    try { rec = JSON.parse(line); } catch (e) { skipped += 1; continue; }
    if (!rec || typeof rec !== 'object' || !validKey(rec.key)) { skipped += 1; continue; }
    const ts = (typeof rec.ts === 'number' && isFinite(rec.ts)) ? rec.ts : 0;
    if (now - ts > windowMs) { continue; }
    keys.add(rec.key);
  }
  let error = '';

  function isDuplicate(key) {
    return validKey(key) && keys.has(key);
  }

  // Remember the key before the turn starts, not after it ends: a crash in the
  // middle then still leaves the refusal behind instead of a new turn.
  function remember(key, ts) {
    if (!validKey(key)) { return false; }
    if (keys.has(key)) { return false; }
    const at = (typeof ts === 'number' && isFinite(ts)) ? ts : Date.now();
    try {
      fs.mkdirSync(String(dir), { recursive: true });
      fs.appendFileSync(file, JSON.stringify({ key: key, ts: at }) + '\n', 'utf8');
    } catch (e) {
      error = String(e && e.message ? e.message : e).slice(0, 200);
      return false;
    }
    keys.add(key);
    return true;
  }

  return {
    file: file,
    isDuplicate: isDuplicate,
    remember: remember,
    size: function () { return keys.size; },
    skipped: function () { return skipped; },
    error: function () { return error; }
  };
}

module.exports = { FILE, KEY_MAX, DEFAULT_WINDOW_MS, validKey, open };
