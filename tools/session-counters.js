'use strict';
// Session call counters of stage 7.6: the plan says "counters per session stop
// the work when the limit is exceeded". The counters count the calls of one
// session by decision and by tool; the limit comes from a parameter, never from
// a constant here. A call over the limit is refused with a code that names the
// dimension, so the refusal can be written as an event and counted like any
// other refusal.
//
// This is not the transport limiter. tools/mcp-limit.js counts requests per
// minute, burst, call size and concurrency for a caller at the transport, and
// answers 429 or 413; its limits stay untouched. These counters answer a
// different question: how many calls one session made, allowed and refused, and
// by which tool, so an agent that went past its allowance stops instead of
// continuing. No transport limit, no limit-state.json and no config of the
// running services is involved here.
//
// The counters hold no clock and write no file: they live in memory of the
// session, and they can be rebuilt from the call journal of step 3 by replaying
// its lines, because every call is written there, allowed and refused alike.
// Adding a call never mutates the counters it is given: it returns new ones, so
// a caller can keep the previous state and a test can compare both.
const DEFAULT_DECISIONS = ['allowed', 'refused'];

function emptyCounters(session) {
  return {
    session: typeof session === 'string' ? session : '',
    total: 0,
    allowed: 0,
    refused: 0,
    tools: {}
  };
}

function toolEntry(counters, tool) {
  const entry = counters.tools[tool];
  if (entry) { return entry; }
  return { total: 0, allowed: 0, refused: 0 };
}

function copyCounters(counters) {
  const tools = {};
  Object.keys(counters.tools).forEach((name) => {
    const t = counters.tools[name];
    tools[name] = { total: t.total, allowed: t.allowed, refused: t.refused };
  });
  return {
    session: counters.session,
    total: counters.total,
    allowed: counters.allowed,
    refused: counters.refused,
    tools: tools
  };
}

// addCall() counts one call event. The session of the event must be the session
// of the counters: a call of another session counted here would make both
// sessions' numbers wrong, and a wrong counter stops the wrong work.
function addCall(counters, event) {
  if (!counters || typeof counters !== 'object' || !counters.tools) {
    return { ok: false, code: 'bad_counters', reason: 'counters are missing or malformed' };
  }
  if (!event || typeof event !== 'object' || Array.isArray(event)) {
    return { ok: false, code: 'bad_event', reason: 'the call event is missing or malformed' };
  }
  if (typeof event.tool !== 'string' || event.tool.length === 0) {
    return { ok: false, code: 'bad_event', reason: 'the call event names no tool' };
  }
  if (DEFAULT_DECISIONS.indexOf(event.decision) < 0) {
    return { ok: false, code: 'bad_event', reason: 'the call event carries decision ' + JSON.stringify(event.decision) + ', not allowed or refused' };
  }
  if (event.session !== counters.session) {
    return { ok: false, code: 'other_session', reason: 'the call belongs to session ' + JSON.stringify(event.session) + ', not to ' + JSON.stringify(counters.session) };
  }
  const next = copyCounters(counters);
  const entry = toolEntry(next, event.tool);
  next.total += 1;
  next[event.decision] += 1;
  entry.total += 1;
  entry[event.decision] += 1;
  next.tools[event.tool] = entry;
  return { ok: true, counters: next };
}

function countersFrom(session, events) {
  let counters = emptyCounters(session);
  const list = Array.isArray(events) ? events : [];
  for (let i = 0; i < list.length; i += 1) {
    const added = addCall(counters, list[i]);
    if (!added.ok) { return added; }
    counters = added.counters;
  }
  return { ok: true, counters: counters };
}

function isLimit(value) {
  return typeof value === 'number' && isFinite(value) && Math.floor(value) === value && value > 0;
}

function refuse(code, reason, extra) {
  return Object.assign({ allow: false, code: code, reason: reason }, extra || {});
}

// checkLimits() answers one question before the call: may this session make one
// more call. A limit that is present but malformed is a refusal, never a silent
// pass: a cap that cannot be read must not open the door. An absent limit means
// no cap on that dimension. The dimensions are checked in a fixed order, so the
// same state always gives the same answer.
function checkLimits(counters, limits) {
  if (!counters || typeof counters !== 'object' || !counters.tools) {
    return refuse('bad_counters', 'counters are missing or malformed');
  }
  const l = limits && typeof limits === 'object' ? limits : {};
  const names = ['maxCalls', 'maxAllowed', 'maxRefused', 'maxPerTool'];
  for (let i = 0; i < names.length; i += 1) {
    const name = names[i];
    if (l[name] !== undefined && l[name] !== null && !isLimit(l[name])) {
      return refuse('bad_limit', 'limit ' + name + ' must be a positive whole number, got ' + JSON.stringify(l[name]));
    }
  }
  if (isLimit(l.maxCalls) && counters.total >= l.maxCalls) {
    return refuse('calls_limit', 'session ' + counters.session + ' made ' + counters.total + ' calls, limit ' + l.maxCalls,
      { dimension: 'calls', count: counters.total, limit: l.maxCalls });
  }
  if (isLimit(l.maxAllowed) && counters.allowed >= l.maxAllowed) {
    return refuse('allowed_limit', 'session ' + counters.session + ' has ' + counters.allowed + ' allowed calls, limit ' + l.maxAllowed,
      { dimension: 'allowed', count: counters.allowed, limit: l.maxAllowed });
  }
  if (isLimit(l.maxRefused) && counters.refused >= l.maxRefused) {
    return refuse('refused_limit', 'session ' + counters.session + ' has ' + counters.refused + ' refused calls, limit ' + l.maxRefused,
      { dimension: 'refused', count: counters.refused, limit: l.maxRefused });
  }
  if (isLimit(l.maxPerTool)) {
    const names2 = Object.keys(counters.tools).sort();
    for (let i = 0; i < names2.length; i += 1) {
      const tool = names2[i];
      const entry = counters.tools[tool];
      if (entry.total >= l.maxPerTool) {
        return refuse('tool_limit', 'tool ' + tool + ' was called ' + entry.total + ' times in session ' + counters.session + ', limit ' + l.maxPerTool,
          { dimension: 'tool', tool: tool, count: entry.total, limit: l.maxPerTool });
      }
    }
  }
  return { allow: true, code: 'allowed' };
}

module.exports = {
  emptyCounters,
  addCall,
  countersFrom,
  checkLimits
};
