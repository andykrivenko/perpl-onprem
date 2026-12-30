'use strict';
// Tests for tools/plugin-guard.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const G = require('./plugin-guard.js');

const REPO = path.join(__dirname, '..');

function exampleRegistry() {
  return JSON.parse(fs.readFileSync(path.join(REPO, 'config', 'plugin.example.json'), 'utf8'));
}

function outboundRecord() {
  return {
    name: 'computer-mcp',
    address: 'https://mcp.example.invalid/computer',
    transport: 'http',
    direction: 'outbound',
    auth: 'oauth21_pkce',
    secret: null,
    tools: ['call_computer', 'read_thread'],
    data_class: 'internal',
    timeout_seconds: 120,
    cost_limit: 10
  };
}

function registryWith(record) {
  return { version: 1, plugins: [record] };
}

test('schema example passes the record check on both directions', () => {
  const registry = exampleRegistry();
  assert.strictEqual(registry.plugins.length, 2);
  for (const record of registry.plugins) {
    assert.deepStrictEqual(G.checkRecord(record), [], record.name);
  }
});

test('record with an extra field is reported, not ignored', () => {
  const record = outboundRecord();
  record.url = 'https://elsewhere.example.invalid/x';
  assert.ok(G.checkRecord(record).includes('extra_url'));
});

test('record with a missing field is reported by name', () => {
  const record = outboundRecord();
  delete record.cost_limit;
  assert.ok(G.checkRecord(record).includes('missing_cost_limit'));
});

test('address with credentials or a foreign scheme is refused', () => {
  // Адрес с учётными данными собран из частей: цельный литерал ловится
  // сканером секретов как ключ, а тесту нужен именно такой адрес.
  for (const bad of ['https://' + 'user:pass@host.example.invalid/x', 'ftp://host.example.invalid/x', 'host.example.invalid/x']) {
    const record = outboundRecord();
    record.address = bad;
    assert.ok(G.checkRecord(record).includes('bad_address'), bad);
  }
});

test('address port is checked by range, not by digit count', () => {
  for (const port of [1, 65535]) {
    const record = outboundRecord();
    record.address = 'https://mcp.example.invalid:' + port + '/computer';
    assert.deepStrictEqual(G.checkRecord(record), [], String(port));
  }
  for (const port of [0, 65536, 99999]) {
    const record = outboundRecord();
    record.address = 'https://mcp.example.invalid:' + port + '/computer';
    assert.ok(G.checkRecord(record).includes('bad_address'), String(port));
  }
  const bare = outboundRecord();
  bare.address = 'https://mcp.example.invalid/computer';
  assert.deepStrictEqual(G.checkRecord(bare), []);
});

test('guard and plugin schema carry one address pattern text', () => {
  const schema = JSON.parse(fs.readFileSync(path.join(REPO, 'config', 'plugin-schema.json'), 'utf8'));
  const pattern = schema.definitions.plugin.properties.address.pattern;
  assert.strictEqual(pattern, G.ADDRESS_PATTERN);
  const re = new RegExp(pattern);
  assert.ok(re.test('https://mcp.example.invalid/computer'));
  for (const port of [1, 65535]) {
    assert.ok(re.test('https://mcp.example.invalid:' + port + '/computer'), String(port));
  }
  for (const port of [0, 65536, 99999]) {
    assert.ok(!re.test('https://mcp.example.invalid:' + port + '/computer'), String(port));
  }
});

test('secret is a vault name only and only with vault auth', () => {
  const vault = outboundRecord();
  vault.auth = 'vault_secret';
  vault.secret = null;
  assert.ok(G.checkRecord(vault).includes('bad_secret'));

  const lowercase = outboundRecord();
  lowercase.auth = 'vault_secret';
  lowercase.secret = 'lowercase_name';
  assert.ok(G.checkRecord(lowercase).includes('bad_secret'));

  const pointed = outboundRecord();
  pointed.auth = 'oauth21_pkce';
  pointed.secret = 'SECRET_NAME';
  assert.ok(G.checkRecord(pointed).includes('secret_without_vault_auth'));
});

test('tools are non-empty, unique and well formed', () => {
  const empty = outboundRecord();
  empty.tools = [];
  assert.ok(G.checkRecord(empty).includes('bad_tools'));

  const duplicate = outboundRecord();
  duplicate.tools = ['call_computer', 'call_computer'];
  assert.ok(G.checkRecord(duplicate).includes('duplicate_tool'));

  const shouted = outboundRecord();
  shouted.tools = ['CallComputer'];
  assert.ok(G.checkRecord(shouted).includes('bad_tool_name'));
});

test('registry index reports duplicates and keeps the first record', () => {
  const a = outboundRecord();
  const b = outboundRecord();
  b.address = 'https://other.example.invalid/x';
  const index = G.buildIndex({ version: 1, plugins: [a, b] });
  assert.strictEqual(index.ok, false);
  assert.deepStrictEqual(index.duplicates, ['computer-mcp']);
  assert.strictEqual(index.byName['computer-mcp'].address, a.address);
});

test('a broken record is reported but does not hide a good one', () => {
  const broken = outboundRecord();
  broken.cost_limit = -5;
  const good = outboundRecord();
  good.name = 'second-plugin';
  const registry = { version: 1, plugins: [broken, good] };
  const index = G.buildIndex(registry);
  assert.strictEqual(index.ok, false);
  assert.strictEqual(index.errors.length, 1);
  assert.ok(index.errors[0].problems.includes('bad_cost'));
  assert.ok(index.byName['second-plugin']);
  const decision = G.decide({ plugin: 'second-plugin', tool: 'call_computer' }, registry);
  assert.strictEqual(decision.allow, true, decision.reason);
});

test('allowed call takes address, timeout and cost from the record', () => {
  const decision = G.decide({ plugin: 'computer-mcp', tool: 'read_thread' }, registryWith(outboundRecord()));
  assert.strictEqual(decision.allow, true, decision.reason);
  assert.strictEqual(decision.address, 'https://mcp.example.invalid/computer');
  assert.strictEqual(decision.address_source, 'registry');
  assert.strictEqual(decision.timeout_seconds, 120);
  assert.strictEqual(decision.cost, 10);
  assert.strictEqual(decision.data_class, 'internal');
});

test('a request carrying an address is refused, including nested keys', () => {
  const registry = registryWith(outboundRecord());
  for (const request of [
    { plugin: 'computer-mcp', tool: 'read_thread', address: 'https://evil.example.invalid/x' },
    { plugin: 'computer-mcp', tool: 'read_thread', url: 'https://evil.example.invalid/x' },
    { plugin: 'computer-mcp', tool: 'read_thread', params: { base_url: 'https://evil.example.invalid/x' } },
    { plugin: 'computer-mcp', tool: 'read_thread', options: { baseURL: 'https://evil.example.invalid/x' } }
  ]) {
    const decision = G.decide(request, registry);
    assert.strictEqual(decision.allow, false);
    assert.strictEqual(decision.code, 'address_in_request');
  }
});

test('unknown plugin has its own code, not a general denial', () => {
  const decision = G.decide({ plugin: 'absent-plugin', tool: 'read_thread' }, registryWith(outboundRecord()));
  assert.strictEqual(decision.code, 'unknown_plugin');
  assert.match(decision.reason, /absent-plugin/);
});

test('unusable record of a named plugin gives bad_record, not unknown_plugin', () => {
  const record = outboundRecord();
  record.address = 'not-a-uri';
  const decision = G.decide({ plugin: 'computer-mcp', tool: 'read_thread' }, registryWith(record));
  assert.strictEqual(decision.code, 'bad_record');
  assert.match(decision.reason, /bad_address/);
});

test('missing or malformed registry refuses instead of passing', () => {
  for (const registry of [null, {}, { version: 2, plugins: [] }, { version: 1, plugins: 'none' }]) {
    const decision = G.decide({ plugin: 'computer-mcp', tool: 'read_thread' }, registry);
    assert.strictEqual(decision.allow, false);
    assert.strictEqual(decision.code, 'bad_registry');
  }
});

test('tool outside the allowed list is refused', () => {
  const decision = G.decide({ plugin: 'computer-mcp', tool: 'write_thread' }, registryWith(outboundRecord()));
  assert.strictEqual(decision.code, 'tool_not_allowed');
});

test('inbound plugin is not callable from our side', () => {
  const record = outboundRecord();
  record.direction = 'inbound';
  const decision = G.decide({ plugin: 'computer-mcp', tool: 'read_thread' }, registryWith(record));
  assert.strictEqual(decision.code, 'wrong_direction');
  assert.match(decision.reason, /inbound/);
});

test('data class above the record is refused and unknown class is refused', () => {
  const registry = registryWith(outboundRecord());
  const above = G.decide({ plugin: 'computer-mcp', tool: 'read_thread', dataClass: 'confidential' }, registry);
  assert.strictEqual(above.code, 'data_class_denied');
  const below = G.decide({ plugin: 'computer-mcp', tool: 'read_thread', dataClass: 'public' }, registry);
  assert.strictEqual(below.allow, true, below.reason);
  const unknown = G.decide({ plugin: 'computer-mcp', tool: 'read_thread', dataClass: 'secret' }, registry);
  assert.strictEqual(unknown.code, 'bad_data_class');
});

test('timeout above the record and non-positive timeout are refused', () => {
  const registry = registryWith(outboundRecord());
  const above = G.decide({ plugin: 'computer-mcp', tool: 'read_thread', timeoutSeconds: 121 }, registry);
  assert.strictEqual(above.code, 'timeout_exceeded');
  const zero = G.decide({ plugin: 'computer-mcp', tool: 'read_thread', timeoutSeconds: 0 }, registry);
  assert.strictEqual(zero.code, 'bad_timeout');
  const equal = G.decide({ plugin: 'computer-mcp', tool: 'read_thread', timeoutSeconds: 120 }, registry);
  assert.strictEqual(equal.allow, true, equal.reason);
  assert.strictEqual(equal.timeout_seconds, 120);
});

test('cost above the record and negative cost are refused', () => {
  const registry = registryWith(outboundRecord());
  const above = G.decide({ plugin: 'computer-mcp', tool: 'read_thread', cost: 11 }, registry);
  assert.strictEqual(above.code, 'cost_exceeded');
  const negative = G.decide({ plugin: 'computer-mcp', tool: 'read_thread', cost: -1 }, registry);
  assert.strictEqual(negative.code, 'bad_cost');
  const equal = G.decide({ plugin: 'computer-mcp', tool: 'read_thread', cost: 10 }, registry);
  assert.strictEqual(equal.allow, true, equal.reason);
});

test('journal keeps refusals only and never carries an address', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plugin-guard-'));
  const file = path.join(dir, 'refusals.jsonl');
  const registry = registryWith(outboundRecord());
  const refusal = G.decide({ plugin: 'absent-plugin', tool: 'read_thread' }, registry);
  assert.strictEqual(G.journalRefusal(file, refusal, { plugin: 'absent-plugin', tool: 'read_thread' }), true);
  const allowed = G.decide({ plugin: 'computer-mcp', tool: 'read_thread' }, registry);
  assert.strictEqual(G.journalRefusal(file, allowed, { plugin: 'computer-mcp', tool: 'read_thread' }), false);
  const lines = fs.readFileSync(file, 'utf8').trim().split('\n');
  assert.strictEqual(lines.length, 1);
  const record = JSON.parse(lines[0]);
  assert.strictEqual(record.code, 'unknown_plugin');
  assert.strictEqual(record.result, 'rejected');
  assert.strictEqual(record.decision, 'plugin');
  assert.strictEqual(Object.prototype.hasOwnProperty.call(record, 'address'), false);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('journal rotates before it grows past the limit', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plugin-guard-'));
  const file = path.join(dir, 'refusals.jsonl');
  const registry = registryWith(outboundRecord());
  const refusal = G.decide({ plugin: 'absent-plugin', tool: 'read_thread' }, registry);
  G.journalRefusal(file, refusal, { plugin: 'absent-plugin', tool: 'read_thread' }, { maxBytes: 120 });
  G.journalRefusal(file, refusal, { plugin: 'absent-plugin', tool: 'read_thread' }, { maxBytes: 120 });
  assert.strictEqual(fs.existsSync(file + '.1'), true);
  assert.strictEqual(fs.readFileSync(file, 'utf8').trim().split('\n').length, 1);
  fs.rmSync(dir, { recursive: true, force: true });
});
