'use strict';
// Upstream outcome: classify what came back from a plugin server so that a
// refusal is reported with its own code instead of being swallowed. The one
// case the plan names by hand is a lack of account credits: a return call is a
// new message in the conversation and it spends credits, so insufficient
// credits is a refusal with its own code, never a silent retry.
const G = require('./plugin-guard');

const CREDIT_MARKERS = ['insufficient_credits', 'insufficient credits', 'not enough credits'];

function asText(value) {
  if (typeof value === 'string') { return value; }
  if (value === undefined || value === null) { return ''; }
  try { return JSON.stringify(value); } catch (e) { return String(value); }
}

function looksLikeNoCredits(text) {
  const lower = String(text || '').toLowerCase();
  return CREDIT_MARKERS.some((marker) => lower.indexOf(marker) >= 0);
}

function refuse(code, reason, extra) {
  return Object.assign({ allow: false, code: code, reason: reason }, extra || {});
}

// classify() is pure: it reads the status and the body the caller already has,
// and it never returns the body itself, so no conversation data leaks into a
// journal or a report.
function classify(input) {
  const i = input || {};
  const status = Number.isInteger(i.status) ? i.status : null;
  const text = asText(i.body) + ' ' + asText(i.error);
  const base = { status: status };
  if (status === 402 || looksLikeNoCredits(text)) {
    return refuse(
      'insufficient_credits',
      'the Perplexity account has not enough credits for this call: reported, not retried',
      base
    );
  }
  if (status === 401 || status === 403) {
    return refuse('auth_failed', 'the plugin server refused our credentials', base);
  }
  if (status === 429) {
    return refuse('rate_limited', 'the plugin server asked us to slow down', Object.assign({ retryable: true }, base));
  }
  if (status === 408 || (status !== null && status >= 500)) {
    return refuse('upstream_unavailable', 'the plugin server is unavailable now', Object.assign({ retryable: true }, base));
  }
  if (status !== null && status >= 200 && status < 300) {
    return { allow: true, code: 'ok', reason: 'the plugin server answered', status: status };
  }
  return refuse('upstream_refused', 'the plugin server refused the call', base);
}

// A refusal goes to the same plugin journal as the registry refusals, with the
// same shape, so one journal holds every reason a call did not happen.
function journalRefusal(path, decision, request, opts) {
  const d = decision || {};
  if (d.allow) { return false; }
  return G.journalRefusal(path, d, request, opts);
}

module.exports = {
  CREDIT_MARKERS,
  looksLikeNoCredits,
  classify,
  journalRefusal
};
