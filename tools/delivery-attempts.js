'use strict';
// Attempt numbers of the transport: one delivery key can arrive twice, and the
// journal has to show that the second line repeats the first one instead of
// being a new request. Memory alone loses the count when the service restarts,
// so every attempt is one append-only line and the numbering is restored at
// startup.
//
// Single writer: the file belongs to one service process, and every line is
// written by one synchronous append from a single-threaded event loop, so lines
// cannot interleave. Two processes must not share one directory: that case is
// not covered by this module and is not claimed to be safe.
//
// The numbering is bounded by the same window as the delivery keys: a repeat
// that comes a day later is not a retry of the first delivery, so its chain
// starts again at one.
const fs = require('fs');
const path = require('path');

const FILE = 'attempts.jsonl';
const KEY_MAX = 128;
const DEFAULT_WINDOW_MS = 24 * 60 * 60 * 1000;

function validKey(key) {
  return typeof key === 'string' && key.length > 0 && key.length <= KEY_MAX;
}

// Open the counter of one service instance: read the attempts already written,
// drop the ones outside the window, count the rest per key.
function open(dir, opts) {
  const o = opts || {};
  const windowMs = (typeof o.windowMs === 'number' && isFinite(o.windowMs) && o.windowMs > 0) ? o.windowMs : DEFAULT_WINDOW_MS;
  const now = (typeof o.now === 'number' && isFinite(o.now)) ? o.now : Date.now();
  const file = path.join(String(dir), FILE);
  const counts = new Map();
  let skipped = 0;
  let error = '';
  let lines = [];
  try { lines = fs.readFileSync(file, 'utf8').split('\n'); } catch (e) { lines = []; }
  for (const line of lines) {
    if (!line) { continue; }
    let rec = null;
    try { rec = JSON.parse(line); } catch (e) { skipped += 1; continue; }
    if (!rec || typeof rec !== 'object' || !validKey(rec.key)) { skipped += 1; continue; }
    const ts = (typeof rec.ts === 'number' && isFinite(rec.ts)) ? rec.ts : 0;
    if (now - ts > windowMs) { continue; }
    counts.set(rec.key, (counts.get(rec.key) || 0) + 1);
  }

  function count(key) {
    return validKey(key) ? (counts.get(key) || 0) : 0;
  }

  // Number the delivery and write the number down before the request is
  // forwarded: a crash in the middle then still leaves the attempt behind.
  // Zero means the attempt was not numbered, and the caller must say so.
  function nextAttempt(key, ts) {
    if (!validKey(key)) { return 0; }
    const n = (counts.get(key) || 0) + 1;
    const at = (typeof ts === 'number' && isFinite(ts)) ? ts : Date.now();
    try {
      fs.mkdirSync(String(dir), { recursive: true });
      fs.appendFileSync(file, JSON.stringify({ key: key, ts: at, attempt: n }) + '\n', 'utf8');
    } catch (e) {
      error = String(e && e.message ? e.message : e).slice(0, 200);
      return 0;
    }
    counts.set(key, n);
    return n;
  }

  return {
    file: file,
    nextAttempt: nextAttempt,
    count: count,
    size: function () { return counts.size; },
    skipped: function () { return skipped; },
    error: function () { return error; }
  };
}

module.exports = { FILE, KEY_MAX, DEFAULT_WINDOW_MS, validKey, open };
