'use strict';
// Plugin guard: validates a plugin registry record and decides whether an
// external call may leave. Pure decision logic plus a refusal journal. The
// address of a server comes from the registry record only: a request that
// carries an address field of its own is refused, never silently cleaned.
const fs = require('fs');
const { rotateIfNeeded } = require('./bridge-policy');

const DEFAULT_JOURNAL_MAX_BYTES = 5 * 1024 * 1024;
const NAME_RE = /^[a-z][a-z0-9-]{2,31}$/;
// The port is checked by range, not by digit count: a five-digit form check
// let 99999 through, and such an address cannot be connected. The host part
// excludes the colon, so a colon may only introduce a port inside 1-65535.
// This pattern text is shared verbatim with config/plugin-schema.json, and a
// test keeps the two spellings equal.
const ADDRESS_PATTERN = '^https?://[^\\s@/:]+(:([1-9]|[1-9][0-9]|[1-9][0-9]{2}|[1-9][0-9]{3}|[1-5][0-9]{4}|6[0-4][0-9]{3}|65[0-4][0-9]{2}|655[0-2][0-9]|6553[0-5]))?(/\\S*)?$';
const ADDRESS_RE = new RegExp(ADDRESS_PATTERN);
const SECRET_RE = /^[A-Z][A-Z0-9_]{2,63}$/;
const TOOL_RE = /^[a-z][a-z0-9_]{1,63}$/;
const TRANSPORTS = ['http', 'sse', 'stdio'];
const DIRECTIONS = ['inbound', 'outbound'];
const AUTHS = ['oauth21_pkce', 'vault_secret', 'none'];
const DATA_CLASSES = ['public', 'internal', 'confidential'];
const FIELDS = [
  'name', 'address', 'transport', 'direction', 'auth', 'secret',
  'tools', 'data_class', 'timeout_seconds', 'cost_limit'
];
// Keys that would let a request choose a destination. Compared after lowering
// and dropping separators, so base_url, baseURL and base-url are all caught.
const ADDRESS_KEYS = [
  'address', 'url', 'uri', 'endpoint', 'server', 'host', 'hostname',
  'baseurl', 'serverurl', 'addressurl', 'mcpurl', 'remoteurl'
];

function normalizeKey(key) {
  return String(key).toLowerCase().replace(/[^a-z0-9]/g, '');
}

function carriesAddress(request) {
  const found = [];
  const visit = (value, depth) => {
    if (!value || typeof value !== 'object' || depth > 1) { return; }
    for (const key of Object.keys(value)) {
      if (ADDRESS_KEYS.indexOf(normalizeKey(key)) >= 0) { found.push(key); }
      visit(value[key], depth + 1);
    }
  };
  visit(request, 0);
  return found;
}

function classRank(name) {
  return DATA_CLASSES.indexOf(name);
}

// checkRecord() returns a list of problem codes; an empty list means the record
// is usable. It mirrors config/plugin-schema.json without trusting the caller
// to have validated the file first.
function checkRecord(record) {
  const problems = [];
  if (!record || typeof record !== 'object' || Array.isArray(record)) { return ['record_not_object']; }
  for (const field of FIELDS) {
    if (!Object.prototype.hasOwnProperty.call(record, field)) { problems.push('missing_' + field); }
  }
  for (const key of Object.keys(record)) {
    if (FIELDS.indexOf(key) < 0) { problems.push('extra_' + key); }
  }
  if (typeof record.name !== 'string' || !NAME_RE.test(record.name)) { problems.push('bad_name'); }
  if (typeof record.address !== 'string' || !ADDRESS_RE.test(record.address)) { problems.push('bad_address'); }
  if (TRANSPORTS.indexOf(record.transport) < 0) { problems.push('bad_transport'); }
  if (DIRECTIONS.indexOf(record.direction) < 0) { problems.push('bad_direction'); }
  if (AUTHS.indexOf(record.auth) < 0) { problems.push('bad_auth'); }
  const secret = record.secret;
  if (record.auth === 'vault_secret') {
    if (typeof secret !== 'string' || !SECRET_RE.test(secret)) { problems.push('bad_secret'); }
  } else if (secret !== null) {
    problems.push('secret_without_vault_auth');
  }
  if (!Array.isArray(record.tools) || record.tools.length === 0) {
    problems.push('bad_tools');
  } else {
    const seen = new Set();
    for (const tool of record.tools) {
      if (typeof tool !== 'string' || !TOOL_RE.test(tool)) { problems.push('bad_tool_name'); continue; }
      if (seen.has(tool)) { problems.push('duplicate_tool'); }
      seen.add(tool);
    }
  }
  if (DATA_CLASSES.indexOf(record.data_class) < 0) { problems.push('bad_data_class'); }
  if (!Number.isInteger(record.timeout_seconds) || record.timeout_seconds < 1 || record.timeout_seconds > 600) {
    problems.push('bad_timeout');
  }
  if (typeof record.cost_limit !== 'number' || !Number.isFinite(record.cost_limit) || record.cost_limit < 0 || record.cost_limit > 1000) {
    problems.push('bad_cost');
  }
  return problems;
}

// buildIndex() turns the registry document into a name index and reports every
// record that cannot be used. A broken record is reported, not skipped
// silently: a plugin with a bad record must not quietly disappear from review.
function buildIndex(registry) {
  const index = { ok: true, byName: {}, errors: [], duplicates: [] };
  if (!registry || typeof registry !== 'object' || registry.version !== 1 || !Array.isArray(registry.plugins)) {
    index.ok = false;
    index.errors.push('bad_registry');
    return index;
  }
  for (const record of registry.plugins) {
    const problems = checkRecord(record);
    const name = record && typeof record.name === 'string' ? record.name : '';
    if (problems.length > 0) {
      index.ok = false;
      index.errors.push({ name: name, problems: problems });
      continue;
    }
    if (Object.prototype.hasOwnProperty.call(index.byName, name)) {
      index.ok = false;
      index.duplicates.push(name);
      continue;
    }
    index.byName[name] = record;
  }
  if (index.duplicates.length > 0) { index.ok = false; }
  return index;
}

function refuse(code, reason, extra) {
  return Object.assign({ allow: false, code: code, reason: reason }, extra || {});
}

// decide() is pure: no file system, no clock, no environment. A request names
// the plugin, the tool, the data class and, optionally, the timeout and cost it
// wants. It cannot name an address: that field does not exist here.
function decide(request, registry) {
  const req = request || {};
  const addressKeys = carriesAddress(req);
  if (addressKeys.length > 0) {
    return refuse(
      'address_in_request',
      'the request carries an address field (' + addressKeys.join(', ') + '): the address comes from the registry only',
      { plugin: typeof req.plugin === 'string' ? req.plugin : '' }
    );
  }
  const index = buildIndex(registry);
  if (index.errors.some((e) => e === 'bad_registry')) {
    return refuse('bad_registry', 'plugin registry is missing or malformed: refusing instead of passing silently', { plugin: '' });
  }
  const name = typeof req.plugin === 'string' ? req.plugin : '';
  if (!name) {
    return refuse('bad_request', 'the request names no plugin', { plugin: '' });
  }
  const record = index.byName[name];
  if (!record) {
    const broken = index.errors.find((e) => e && e.name === name);
    if (broken) {
      return refuse('bad_record', 'plugin ' + name + ' has an unusable registry record: ' + broken.problems.join(', '), { plugin: name });
    }
    return refuse('unknown_plugin', 'unknown plugin: ' + name + ' is not in the registry', { plugin: name });
  }
  if (record.direction !== 'outbound') {
    return refuse(
      'wrong_direction',
      'plugin ' + name + ' is inbound: it is called by Perplexity, we do not call it',
      { plugin: name, direction: record.direction }
    );
  }
  const tool = typeof req.tool === 'string' ? req.tool : '';
  if (!tool) {
    return refuse('bad_request', 'the request names no tool', { plugin: name });
  }
  if (record.tools.indexOf(tool) < 0) {
    return refuse('tool_not_allowed', 'tool ' + tool + ' is not allowed for plugin ' + name, { plugin: name, tool: tool });
  }
  const wanted = req.dataClass === undefined ? record.data_class : req.dataClass;
  const wantedRank = classRank(wanted);
  if (wantedRank < 0) {
    return refuse('bad_data_class', 'unknown data class in request: ' + String(wanted), { plugin: name, tool: tool });
  }
  if (wantedRank > classRank(record.data_class)) {
    return refuse(
      'data_class_denied',
      'data class ' + wanted + ' is above what plugin ' + name + ' may send (' + record.data_class + ')',
      { plugin: name, tool: tool, data_class: wanted }
    );
  }
  let timeout = record.timeout_seconds;
  if (req.timeoutSeconds !== undefined) {
    if (!Number.isInteger(req.timeoutSeconds) || req.timeoutSeconds < 1) {
      return refuse('bad_timeout', 'the requested timeout is not a positive integer', { plugin: name, tool: tool });
    }
    if (req.timeoutSeconds > record.timeout_seconds) {
      return refuse(
        'timeout_exceeded',
        'the requested timeout ' + req.timeoutSeconds + 's is above the plugin limit ' + record.timeout_seconds + 's',
        { plugin: name, tool: tool }
      );
    }
    timeout = req.timeoutSeconds;
  }
  let cost = record.cost_limit;
  if (req.cost !== undefined) {
    if (typeof req.cost !== 'number' || !Number.isFinite(req.cost) || req.cost < 0) {
      return refuse('bad_cost', 'the expected cost is not a non-negative number', { plugin: name, tool: tool });
    }
    if (req.cost > record.cost_limit) {
      return refuse(
        'cost_exceeded',
        'the expected cost ' + req.cost + ' is above the plugin limit ' + record.cost_limit,
        { plugin: name, tool: tool }
      );
    }
    cost = req.cost;
  }
  return {
    allow: true,
    code: 'allowed',
    reason: 'allowed by plugin record ' + name,
    plugin: name,
    tool: tool,
    direction: record.direction,
    address: record.address,
    address_source: 'registry',
    transport: record.transport,
    auth: record.auth,
    data_class: wanted,
    timeout_seconds: timeout,
    cost: cost
  };
}

function journalRecord(decision, request) {
  const req = request || {};
  return {
    ts: new Date().toISOString(),
    plugin: decision.plugin || '',
    action: typeof req.tool === 'string' ? req.tool : '',
    decision: 'plugin',
    result: decision.allow ? 'allowed' : 'rejected',
    code: decision.code,
    reason: decision.reason,
    data_class: decision.data_class || (typeof req.dataClass === 'string' ? req.dataClass : '')
  };
}

function appendJournal(path, record) {
  try { fs.appendFileSync(path, JSON.stringify(record) + '\n'); return true; } catch (e) { return false; }
}

// Refusals go to their own journal; allows are not written there. The journal
// is rotated before it grows past maxBytes, same as the bridge journal.
function journalRefusal(path, decision, request, opts) {
  if (!path || !decision || decision.allow) { return false; }
  const o = opts || {};
  const maxBytes = typeof o.maxBytes === 'number' && o.maxBytes > 0 ? o.maxBytes : DEFAULT_JOURNAL_MAX_BYTES;
  const record = journalRecord(decision, request);
  const line = JSON.stringify(record) + '\n';
  rotateIfNeeded(path, Buffer.byteLength(line, 'utf8'), maxBytes);
  return appendJournal(path, record);
}

module.exports = {
  DEFAULT_JOURNAL_MAX_BYTES,
  DATA_CLASSES,
  ADDRESS_KEYS,
  ADDRESS_PATTERN,
  carriesAddress,
  checkRecord,
  buildIndex,
  decide,
  journalRecord,
  journalRefusal
};
