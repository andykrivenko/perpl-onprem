'use strict';
// Document retention: decides whether a document is deleted or kept, by the
// retention of its record and the fact that its session closed. Pure logic: the
// clock is never read here, both moments come from the caller. The safe answer
// is always keep: a bad record or a bad moment never deletes a file.
const DAY_MS = 24 * 60 * 60 * 1000;
const SCOPES = ['session', 'library'];

function moment(value) {
  if (typeof value !== 'string' || value.length === 0) { return null; }
  const ms = Date.parse(value);
  return Number.isFinite(ms) ? ms : null;
}

function dueAt(closedAt, retentionDays) {
  const closed = moment(closedAt);
  if (closed === null) { return ''; }
  return new Date(closed + retentionDays * DAY_MS).toISOString();
}

function decision(action, code, reason, extra) {
  return Object.assign({ action: action, code: code, reason: reason }, extra || {});
}

// decide() takes one document record, the moment its session closed (empty when
// the session is still open) and the current moment. It returns action keep or
// delete with a code and, when the document is kept by age, the due moment.
function decide(request) {
  const req = request || {};
  const record = req.record;
  if (!record || typeof record !== 'object' || Array.isArray(record)) {
    return decision('keep', 'bad_record', 'no document record: keeping the file, a bad record never deletes');
  }
  if (!Number.isInteger(record.retention_days) || record.retention_days < 0 || record.retention_days > 3650) {
    return decision('keep', 'bad_record', 'retention_days is not an integer between 0 and 3650: keeping the file', { retention_days: record.retention_days });
  }
  if (SCOPES.indexOf(record.scope) < 0) {
    return decision('keep', 'bad_record', 'scope is neither session nor library: keeping the file', { retention_days: record.retention_days });
  }
  const retention = record.retention_days;
  if (record.scope === 'library') {
    return decision(
      'keep',
      'keep_library',
      'library document outlives the session: closing a session never deletes it, and retention by age needs a creation moment the record does not carry',
      { retention_days: retention, due: '' }
    );
  }
  const closedAt = typeof req.closedAt === 'string' ? req.closedAt : '';
  if (!closedAt) {
    return decision('keep', 'keep_open', 'session is open: nothing is deleted before it closes', { retention_days: retention, due: '' });
  }
  const closed = moment(closedAt);
  if (closed === null) {
    return decision('keep', 'bad_time', 'session close moment is not a usable moment: keeping the file', { retention_days: retention, due: '' });
  }
  const now = moment(req.now);
  if (now === null) {
    return decision('keep', 'bad_time', 'current moment is not supplied: keeping the file, this decision never reads a clock', { retention_days: retention, due: '' });
  }
  if (retention === 0) {
    return decision('delete', 'delete_at_close', 'retention is zero: the document is deleted when its session closes', {
      retention_days: 0,
      due: new Date(closed).toISOString(),
      session_closed_at: new Date(closed).toISOString()
    });
  }
  const due = new Date(closed + retention * DAY_MS).toISOString();
  if (now >= closed + retention * DAY_MS) {
    return decision('delete', 'delete_due', 'retention of ' + retention + ' days has run out since the session closed', {
      retention_days: retention,
      due: due,
      session_closed_at: new Date(closed).toISOString()
    });
  }
  return decision('keep', 'keep_until', 'retention of ' + retention + ' days has not run out yet', {
    retention_days: retention,
    due: due,
    session_closed_at: new Date(closed).toISOString()
  });
}

module.exports = { DAY_MS, SCOPES, dueAt, decide };
