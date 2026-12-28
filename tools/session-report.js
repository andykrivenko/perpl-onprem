'use strict';
// Session report of stage 7.6: the plan says "the report of a session is
// assembled from the journal" and the criterion says "the chain of one run from
// request to result is restored from the journal". This module does exactly
// that and nothing else: it reads the call events of step 3, keeps the events
// of one session, and counts them by decision, by refusal code, by tool and by
// run. The chain of a run is the events of that run in time order, so one run
// reads from its request to its result.
//
// The report is built from the journal, not from counters in memory: a journal
// survives a restart and a memory counter does not, and a report that changes
// after a restart cannot be trusted. For the same reason a journal line that
// cannot be read stops the report with an error instead of being skipped: a
// report that silently drops lines understates the calls and looks healthy.
//
// Order is fixed everywhere, so the same journal always gives the same report:
// refusals by code are sorted by code, tools by name, runs by their first call
// and then by id, and calls inside a run by time and then by call id.
const fs = require('fs');

function bad(code, reason, extra) {
  return Object.assign({ ok: false, code: code, reason: reason }, extra || {});
}

function readJournal(path) {
  if (typeof path !== 'string' || path.length === 0) {
    return bad('unreadable', 'the journal path is missing');
  }
  let raw;
  try {
    raw = fs.readFileSync(path, 'utf8');
  } catch (e) {
    return bad('unreadable', 'the journal cannot be read: ' + e.message);
  }
  const lines = raw.split('\n').filter((line) => line.trim().length > 0);
  const events = [];
  for (let i = 0; i < lines.length; i += 1) {
    try {
      const event = JSON.parse(lines[i]);
      if (!event || typeof event !== 'object' || Array.isArray(event)) {
        return bad('bad_line', 'line ' + (i + 1) + ' is not a call event', { line: i + 1 });
      }
      events.push(event);
    } catch (e) {
      return bad('bad_line', 'line ' + (i + 1) + ' is not readable JSON: ' + e.message, { line: i + 1 });
    }
  }
  return { ok: true, events: events };
}

function compareCalls(a, b) {
  if (a.ts < b.ts) { return -1; }
  if (a.ts > b.ts) { return 1; }
  if (a.call_id < b.call_id) { return -1; }
  if (a.call_id > b.call_id) { return 1; }
  return 0;
}

// report() counts the events of one session. Events of other sessions are not
// part of this report and are left out: a session report answers for one
// session only, and mixing another session in would make its numbers wrong.
function report(session, events) {
  if (typeof session !== 'string' || session.length === 0) {
    return bad('bad_session', 'the report needs the session it answers for');
  }
  if (!Array.isArray(events)) {
    return bad('bad_event', 'the report needs the list of call events');
  }
  const mine = [];
  for (let i = 0; i < events.length; i += 1) {
    const event = events[i];
    if (!event || typeof event !== 'object' || Array.isArray(event)) {
      return bad('bad_event', 'event ' + i + ' is not a call event');
    }
    if (typeof event.ts !== 'string' || typeof event.call_id !== 'string' || typeof event.run_id !== 'string') {
      return bad('bad_event', 'event ' + i + ' lacks ts, call_id or run_id');
    }
    if (typeof event.tool !== 'string' || event.tool.length === 0) {
      return bad('bad_event', 'event ' + i + ' names no tool');
    }
    if (event.decision !== 'allowed' && event.decision !== 'refused') {
      return bad('bad_event', 'event ' + i + ' carries decision ' + JSON.stringify(event.decision));
    }
    if (event.session === session) { mine.push(event); }
  }
  const summary = {
    session: session,
    calls: 0,
    allowed: 0,
    refused: 0,
    refusals: [],
    tools: [],
    runs: []
  };
  const codes = {};
  const tools = {};
  const runs = {};
  mine.forEach((event) => {
    summary.calls += 1;
    summary[event.decision] += 1;
    if (event.decision === 'refused') {
      const code = typeof event.code === 'string' && event.code.length > 0 ? event.code : '';
      codes[code] = (codes[code] || 0) + 1;
    }
    if (!tools[event.tool]) { tools[event.tool] = { tool: event.tool, calls: 0, allowed: 0, refused: 0 }; }
    tools[event.tool].calls += 1;
    tools[event.tool][event.decision] += 1;
    if (!runs[event.run_id]) {
      runs[event.run_id] = { run_id: event.run_id, calls: 0, allowed: 0, refused: 0, first_ts: event.ts, last_ts: event.ts, chain: [] };
    }
    const run = runs[event.run_id];
    run.calls += 1;
    run[event.decision] += 1;
    if (event.ts < run.first_ts) { run.first_ts = event.ts; }
    if (event.ts > run.last_ts) { run.last_ts = event.ts; }
    run.chain.push({
      ts: event.ts,
      call_id: event.call_id,
      tool: event.tool,
      decision: event.decision,
      result: typeof event.result === 'string' ? event.result : '',
      code: typeof event.code === 'string' ? event.code : ''
    });
  });
  Object.keys(codes).sort().forEach((code) => {
    summary.refusals.push({ code: code, count: codes[code] });
  });
  Object.keys(tools).sort().forEach((name) => {
    summary.tools.push(tools[name]);
  });
  Object.keys(runs).sort().forEach((id) => {
    runs[id].chain.sort(compareCalls);
    summary.runs.push(runs[id]);
  });
  summary.runs.sort((a, b) => {
    if (a.first_ts < b.first_ts) { return -1; }
    if (a.first_ts > b.first_ts) { return 1; }
    if (a.run_id < b.run_id) { return -1; }
    if (a.run_id > b.run_id) { return 1; }
    return 0;
  });
  return { ok: true, report: summary };
}

module.exports = { readJournal, report };
