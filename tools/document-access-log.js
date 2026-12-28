'use strict';
// Document access log: the one journal of this stack that writes every access
// to a document, successful reads included. Every earlier journal writes
// refusals only; here a successful read is as important as a refusal, because
// the plan says "a journal of every access", not "a journal of refusals".
// Do not narrow this journal to refusals: an allowed read that leaves no trace
// cannot be told apart from a read that never happened.
const fs = require('fs');
const { rotateIfNeeded } = require('./bridge-policy');
const { journalRecord, DEFAULT_JOURNAL_MAX_BYTES } = require('./document-guard');

function appendLine(path, record) {
  try { fs.appendFileSync(path, JSON.stringify(record) + '\n'); return true; } catch (e) { return false; }
}

// journalAccess() writes both outcomes: allowed and rejected. The record is the
// same shape the guard writes, so one journal can be read by one parser: the
// outcome is in result, the reason in code and reason.
function journalAccess(path, decision, request, opts) {
  if (!path || !decision || typeof decision !== 'object') { return false; }
  const o = opts || {};
  const maxBytes = typeof o.maxBytes === 'number' && o.maxBytes > 0 ? o.maxBytes : DEFAULT_JOURNAL_MAX_BYTES;
  const record = journalRecord(decision, request);
  const line = JSON.stringify(record) + '\n';
  rotateIfNeeded(path, Buffer.byteLength(line, 'utf8'), maxBytes);
  return appendLine(path, record);
}

module.exports = { journalAccess };
