'use strict';
// Tests for tools/bridge-plugin.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const B = require('./bridge-plugin.js');
const P = require('./bridge-policy.js');
const S = require('./session-map.js');

const TOKEN = 'token-of-the-caller-value';
const FP = P.fingerprint(TOKEN);
const OTHER_TOKEN = 'token-of-another-caller';
const OTHER_FP = P.fingerprint(OTHER_TOKEN);
const THREAD = 'thread-0001-abcd';
const SESSION = 'session-0001-abcd';
const EXPIRES = '2099-01-01T00:00:00.000Z';

function makeRegistry() {
  return {
    version: 1,
    plugins: [
      {
        name: 'outbound-x',
        address: 'https://mcp.example.invalid/plugin',
        transport: 'http',
        direction: 'outbound',
        auth: 'vault_secret',
        secret: 'SECRET_NAME_PLACEHOLDER',
        tools: ['perplexity_search', 'perplexity_read'],
        data_class: 'internal',
        timeout_seconds: 120,
        cost_limit: 10
      }
    ]
  };
}

function makeSessions(over) {
  const rec = Object.assign({
    external_id: SESSION,
    owner: FP,
    state: 'open',
    expires: EXPIRES,
    internal_id: 'internal-session-id-0001',
    thread_id: THREAD
  }, over || {});
  return { [SESSION]: rec };
}

function body(args, paramsOver) {
  return {
    jsonrpc: '2.0',
    id: 1,
    method: 'tools/call',
    params: Object.assign({ name: 'perplexity_search', arguments: args || {} }, paramsOver || {})
  };
}

function headers(token) {
  return { authorization: 'Bearer ' + (token || TOKEN) };
}

function coords(b, token) {
  return B.requestCoordinates(b || body({ plugin: 'outbound-x', thread_id: THREAD, session_id: SESSION }), headers(token));
}

function ctx(over) {
  return Object.assign({
    pluginRegistry: makeRegistry(),
    sessionRegistry: makeSessions(),
    owner: FP,
    now: new Date('2027-01-01T00:00:00Z')
  }, over || {});
}

test('call that satisfies the record and the conversation binding is allowed', function () {
  const c = coords();
  const d = B.decide(c, ctx());
  assert.strictEqual(d.allow, true);
  assert.strictEqual(d.code, 'allowed');
  assert.strictEqual(d.plugin, 'outbound-x');
  assert.strictEqual(d.tool, 'perplexity_search');
  assert.strictEqual(d.address, 'https://mcp.example.invalid/plugin');
  assert.strictEqual(d.who, FP);
});

test('missing registry file is a visible refusal, not a silent pass', function () {
  const d = B.decide(coords(), ctx({ pluginRegistry: null }));
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'no_registry');
});

test('request without a plugin name is refused', function () {
  const d = B.decide(coords(body({ thread_id: THREAD, session_id: SESSION })), ctx());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'bad_request');
});

test('plugin absent from the registry counts as disabled', function () {
  const d = B.decide(coords(body({ plugin: 'not-there', thread_id: THREAD, session_id: SESSION })), ctx());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'unknown_plugin');
});

test('inbound plugin is not called by us', function () {
  const reg = makeRegistry();
  reg.plugins[0].direction = 'inbound';
  reg.plugins[0].auth = 'oauth21_pkce';
  reg.plugins[0].secret = null;
  const d = B.decide(coords(), ctx({ pluginRegistry: reg }));
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'wrong_direction');
});

test('tool outside the record list is refused', function () {
  const d = B.decide(coords(body({ plugin: 'outbound-x', thread_id: THREAD, session_id: SESSION }, { name: 'other_tool' })), ctx());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'tool_not_allowed');
});

test('address inside arguments is refused', function () {
  const d = B.decide(coords(body({ plugin: 'outbound-x', thread_id: THREAD, session_id: SESSION, url: 'https://evil.invalid/x' })), ctx());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'address_in_request');
});

test('address inside params is refused at the level the design names', function () {
  const d = B.decide(coords(body({ plugin: 'outbound-x', thread_id: THREAD, session_id: SESSION }, { base_url: 'https://evil.invalid/y' })), ctx());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'address_in_request');
});

test('request without a thread id is refused', function () {
  const d = B.decide(coords(body({ plugin: 'outbound-x', session_id: SESSION })), ctx());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'no_thread_id');
});

test('request without a session cannot write into a conversation', function () {
  const d = B.decide(coords(body({ plugin: 'outbound-x', thread_id: THREAD })), ctx());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'no_call_context');
});

test('foreign conversation of the same session is refused', function () {
  const d = B.decide(coords(body({ plugin: 'outbound-x', thread_id: 'thread-9999-zzzz', session_id: SESSION })), ctx());
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'thread_mismatch');
});

test('session of another owner looks unknown from outside', function () {
  const d = B.decide(coords(), ctx({ sessionRegistry: makeSessions({ owner: OTHER_FP }) }));
  assert.strictEqual(d.allow, false);
  assert.strictEqual(d.code, 'unknown_session');
});

test('data class, timeout and cost above the record are refused', function () {
  const high = coords(body({ plugin: 'outbound-x', thread_id: THREAD, session_id: SESSION, data_class: 'confidential' }));
  assert.strictEqual(B.decide(high, ctx()).code, 'data_class_denied');
  const slow = coords(body({ plugin: 'outbound-x', thread_id: THREAD, session_id: SESSION, timeout_seconds: 300 }));
  assert.strictEqual(B.decide(slow, ctx()).code, 'timeout_exceeded');
  const pricey = coords(body({ plugin: 'outbound-x', thread_id: THREAD, session_id: SESSION, cost: 50 }));
  assert.strictEqual(B.decide(pricey, ctx()).code, 'cost_exceeded');
});

test('values below the record are narrowing and stay allowed', function () {
  const c = coords(body({ plugin: 'outbound-x', thread_id: THREAD, session_id: SESSION, data_class: 'public', timeout_seconds: 30, cost: 1 }));
  const d = B.decide(c, ctx());
  assert.strictEqual(d.allow, true);
  assert.strictEqual(d.data_class, 'public');
  assert.strictEqual(d.timeout_seconds, 30);
  assert.strictEqual(d.cost, 1);
});

test('refusal journal gets one line with the design fields and no token value', function () {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'bridge-plugin-'));
  const file = path.join(dir, 'plugin-denials.jsonl');
  const c = coords(body({ plugin: 'outbound-x', thread_id: THREAD, session_id: SESSION, object: 'notes/a.md' }));
  const d = B.decide(c, ctx({ pluginRegistry: null }));
  assert.strictEqual(B.journalRefusal(file, d, c), true);
  const lines = fs.readFileSync(file, 'utf8').trim().split('\n');
  assert.strictEqual(lines.length, 1);
  const rec = JSON.parse(lines[0]);
  assert.strictEqual(rec.code, 'no_registry');
  assert.strictEqual(rec.who, FP);
  assert.strictEqual(rec.tool, 'perplexity_search');
  assert.strictEqual(rec.object, 'notes/a.md');
  assert.strictEqual(typeof rec.ts, 'string');
  assert.strictEqual(typeof rec.reason, 'string');
  assert.ok(fs.readFileSync(file, 'utf8').indexOf(TOKEN) < 0, 'token value must not reach the journal');
  assert.ok(JSON.stringify(d).indexOf(TOKEN) < 0, 'token value must not reach the response');
  fs.rmSync(dir, { recursive: true, force: true });
});

test('allowed decision writes nothing to the refusal journal', function () {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'bridge-plugin-'));
  const file = path.join(dir, 'plugin-denials.jsonl');
  const c = coords();
  const d = B.decide(c, ctx());
  assert.strictEqual(d.allow, true);
  assert.strictEqual(B.journalRefusal(file, d, c), false);
  assert.strictEqual(fs.existsSync(file), false);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('refusal journal rotates before it grows past the limit', function () {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'bridge-plugin-'));
  const file = path.join(dir, 'plugin-denials.jsonl');
  const c = coords();
  const d = B.decide(c, ctx({ pluginRegistry: null }));
  assert.strictEqual(B.journalRefusal(file, d, c, { maxBytes: 200 }), true);
  assert.strictEqual(B.journalRefusal(file, d, c, { maxBytes: 200 }), true);
  assert.strictEqual(fs.existsSync(file + '.1'), true);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('registry loader reads the file and returns null when it is absent', function () {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'bridge-plugin-'));
  const file = path.join(dir, 'registry.json');
  B.resetCache();
  assert.strictEqual(B.loadRegistry(file), null);
  fs.writeFileSync(file, JSON.stringify(makeRegistry()), 'utf8');
  const reg = B.loadRegistry(file);
  assert.strictEqual(reg.version, 1);
  assert.strictEqual(reg.plugins[0].name, 'outbound-x');
  fs.rmSync(dir, { recursive: true, force: true });
  B.resetCache();
});

test('session registry is read from a directory of records', function () {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'bridge-plugin-'));
  const rec = makeSessions()[SESSION];
  fs.writeFileSync(path.join(dir, S.fileKey(SESSION) + '.json'), JSON.stringify(rec), 'utf8');
  const reg = B.loadSessions(dir);
  assert.strictEqual(typeof reg[SESSION], 'object');
  assert.strictEqual(reg[SESSION].thread_id, THREAD);
  const d = B.decide(coords(), ctx({ sessionRegistry: reg }));
  assert.strictEqual(d.allow, true);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('coordinates come from the body and the owner from the header only', function () {
  const c = coords();
  assert.strictEqual(c.plugin, 'outbound-x');
  assert.strictEqual(c.tool, 'perplexity_search');
  assert.strictEqual(c.threadId, THREAD);
  assert.strictEqual(c.sessionId, SESSION);
  assert.strictEqual(B.ownerOf(headers()), FP);
  assert.strictEqual(B.ownerOf(headers(OTHER_TOKEN)), OTHER_FP);
  assert.strictEqual(B.ownerOf({}), '');
  const view = B.guardView(c);
  assert.strictEqual(Object.prototype.hasOwnProperty.call(view, 'token'), false);
});

test('mode flag is enforced only by the word enforce', function () {
  assert.strictEqual(B.isEnforce('enforce'), true);
  assert.strictEqual(B.isEnforce('ENFORCE'), true);
  assert.strictEqual(B.isEnforce('off'), false);
  assert.strictEqual(B.isEnforce(undefined), false);
});
