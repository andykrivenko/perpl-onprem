'use strict';
// Two journal fields for a delivery: the key the caller gave the request and
// the number of the attempt with that key. Without them two lines of one
// repeated request look like two different requests, and the question "who
// repeats and starting from which try" cannot be answered by reading.
//
// The key is the caller's request id header, the only place a key can appear
// without reading the body: this forwarder passes the body through as a stream
// and must not buffer it. When the caller gives no usable id, the record says
// the key was not given instead of inventing one.
const HEADER = 'x-request-id';
const KEY_MAX = 128;

function requestIdOf(headers) {
  const h = headers && typeof headers === 'object' ? headers : {};
  const value = h[HEADER];
  if (typeof value !== 'string') { return ''; }
  const trimmed = value.trim();
  if (!trimmed || trimmed.length > KEY_MAX) { return ''; }
  for (let i = 0; i < trimmed.length; i += 1) {
    const code = trimmed.charCodeAt(i);
    if (code < 32 || code === 127) { return ''; }
  }
  return trimmed;
}

// Zero as the attempt number means the counter could not number the delivery;
// the key itself is still reported, so the line does not pretend to know less
// than it does.
function deliveryFields(headers, attempts, now) {
  const key = requestIdOf(headers);
  if (!key) { return { delivery_id: '', delivery_attempt: '', delivery_key_source: 'none' }; }
  const at = (typeof now === 'number' && isFinite(now)) ? now : Date.now();
  let n = 0;
  if (attempts && typeof attempts.nextAttempt === 'function') {
    try { n = attempts.nextAttempt(key, at); } catch (e) { n = 0; }
    if (typeof n !== 'number' || !isFinite(n) || n < 0) { n = 0; }
  }
  return { delivery_id: key, delivery_attempt: n, delivery_key_source: 'header' };
}

module.exports = { HEADER, KEY_MAX, requestIdOf, deliveryFields };
