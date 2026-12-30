'use strict';
// Tests for tools/netaddr-scan.js and its gate (П9). Every test builds a small real
// tree of documents and code with a real manifest, so the gate is exercised on
// files, not on strings. Each test starts from a green tree and then breaks or
// proves exactly one rule: a gate that stays green while a document carries the
// address of a live node would be a recommendation, not a gate.
//
// The address values of the fixtures are assembled from parts, so this file does
// not become a finding of the gate it tests. A test file that carries its own test
// data as a whole address would have to be listed in the whitelist, and the list
// would grow with the tests instead of the product.
// Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const S = require('./netaddr-scan.js');

function tree() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'netaddr-scan-'));
}

function put(dir, name, body) {
  const full = path.join(dir, name);
  fs.mkdirSync(path.dirname(full), { recursive: true });
  fs.writeFileSync(full, body);
  return full;
}

// The values are built from parts on purpose: a literal address in this file would
// be scanned by the gate itself.
const NODE_IP = ['203', '0', '113', '9'].join('.');
const NODE_ADDR = NODE_IP + ':8443';
const TUNNEL_HOST = ['3', 'tcp', 'eu', 'ngrok', 'io'].join('.');
const TUNNEL_FULL = TUNNEL_HOST + ':14332';
const DEV_DOMAIN = ['example', 'ngrok-free', 'app'].join('.');
const PATTERN = '^[a-z]+$';
const TAIL = ['eu', 'ngrok', 'io'].join('.');
const VER = ['1', '0', '0', '0'].join('.');

function manifest(dir, allowlist) {
  put(dir, 'manifests/netaddr-scan.json', JSON.stringify({
    map: 'netaddr-scan',
    version: '1.0.0',
    rule: 'test',
    allowlist: allowlist
  }, null, 2) + '\n');
}

function green(docBody) {
  const dir = tree();
  put(dir, 'docs/one.md', docBody === undefined ? 'Пример адреса в документации: ' + NODE_ADDR + '.\n' : docBody);
  manifest(dir, [{
    file: 'docs/one.md',
    address: NODE_ADDR,
    category: 'пример значения в документации',
    reason: 'Образец формы адреса, живого узла за ним нет.'
  }]);
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, true, JSON.stringify(result.errors));
  return dir;
}

function codes(result) {
  return result.errors.map((e) => e.code + ' ' + e.id);
}

function hasId(result, code, id) {
  return codes(result).includes(code + ' ' + id);
}

test('a listed example address passes and is counted', () => {
  const dir = green();
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, true, JSON.stringify(result.errors));
  assert.strictEqual(result.counts.findings, 1, 'одно вхождение адреса');
  assert.strictEqual(result.counts.listed, 1, 'одна запись списка');
});

test('a live address of a node outside the whitelist is refused', () => {
  const dir = green();
  put(dir, 'docs/two.md', 'Узел отвечает на ' + NODE_ADDR + '.\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'адрес вне списка обязан быть красным');
  assert.ok(hasId(result, 'address_not_listed', 'docs/two.md ' + NODE_ADDR), JSON.stringify(codes(result)));
});

test('a public ngrok host outside the whitelist is refused', () => {
  const dir = green();
  put(dir, 'docs/two.md', 'Туннель поднят на ' + TUNNEL_HOST + '.\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'домен ngrok вне списка обязан быть красным');
  assert.ok(hasId(result, 'address_not_listed', 'docs/two.md ' + TUNNEL_HOST), JSON.stringify(codes(result)));
});

test('an address with a port in code is refused, not only in documents', () => {
  const dir = green();
  put(dir, 'tools/probe.js', "const target = '" + NODE_ADDR + "';\n");
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'адрес в коде обязан быть красным');
  assert.ok(hasId(result, 'address_not_listed', 'tools/probe.js ' + NODE_ADDR), JSON.stringify(codes(result)));
});

test('loopback and the all-zero address are not findings', () => {
  const dir = green();
  put(dir, 'tools/local.js', "const a = '127.0.0.1:5985';\nconst b = '0.0.0.0:8080';\nconst c = '127.1.2.3:443';\n");
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, true, JSON.stringify(result.errors));
  assert.strictEqual(result.counts.findings, 1, 'петля не считается находкой');
});

test('placeholder forms and values that are not addresses are not findings', () => {
  const dir = green();
  put(dir, 'docs/forms.md', 'Форма: tcp://<адрес>, tcp://host:port, порт 99999 не порт, адрес ' + ['999', '1', '1', '1'].join('.') + ':80.\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, true, JSON.stringify(result.errors));
  assert.strictEqual(result.counts.findings, 1, 'заглушки не считаются находкой');
});

test('a port outside 1-65535 is not a live address', () => {
  const dir = green();
  put(dir, 'docs/ports.md', 'Порты ' + NODE_IP + ':0, ' + NODE_IP + ':65536, ' + NODE_IP + ':99999.\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, true, JSON.stringify(result.errors));
});

test('four numbers with a valid port are a finding, an octet above 255 is not', () => {
  const valid = S.findingsOf('Версия ядра ' + ['6', '1', '2', '3'].join('.') + ':4 в имени пакета.\n');
  const invalid = S.findingsOf('Версия ядра ' + ['999', '1', '2', '3'].join('.') + ':4 в имени пакета.\n');
  assert.strictEqual(valid.length, 1, 'форма из четырёх чисел с портом неотличима от адреса и остаётся находкой');
  assert.strictEqual(invalid.length, 0, 'октет выше 255 адресом не является');
});

test('a whitelist entry without a reason is refused', () => {
  const dir = green();
  put(dir, 'manifests/netaddr-scan.json', JSON.stringify({
    map: 'netaddr-scan',
    version: '1.0.0',
    allowlist: [{ file: 'docs/one.md', address: NODE_ADDR, category: 'пример значения в документации' }]
  }, null, 2) + '\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'запись без причины обязана быть красной');
  assert.ok(codes(result).some((c) => c.startsWith('entry_without_reason ')), JSON.stringify(codes(result)));
});

test('a whitelist entry without a category is refused', () => {
  const dir = green();
  put(dir, 'manifests/netaddr-scan.json', JSON.stringify({
    map: 'netaddr-scan',
    version: '1.0.0',
    allowlist: [{ file: 'docs/one.md', address: NODE_ADDR, reason: 'Образец формы адреса.' }]
  }, null, 2) + '\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'запись без категории обязана быть красной');
  assert.ok(codes(result).some((c) => c.startsWith('entry_without_reason ')), JSON.stringify(codes(result)));
});

test('a whitelist entry whose address left its file is refused', () => {
  const dir = green();
  put(dir, 'docs/one.md', 'Документ без адресов.\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'мёртвая запись обязана быть красной');
  assert.ok(hasId(result, 'dead_entry', 'docs/one.md ' + NODE_ADDR), JSON.stringify(codes(result)));
});

test('a whitelist entry for a file that is gone is refused', () => {
  const dir = green();
  fs.unlinkSync(path.join(dir, 'docs/one.md'));
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'запись для пропавшего файла обязана быть красной');
  assert.ok(hasId(result, 'dead_entry', 'docs/one.md ' + NODE_ADDR), JSON.stringify(codes(result)));
  assert.ok(result.errors.some((e) => e.detail === 'файла нет в дереве'), JSON.stringify(result.errors));
});

test('a duplicated whitelist entry is refused', () => {
  const dir = green();
  const entry = { file: 'docs/one.md', address: NODE_ADDR, category: 'пример значения в документации', reason: 'Образец формы адреса.' };
  put(dir, 'manifests/netaddr-scan.json', JSON.stringify({
    map: 'netaddr-scan', version: '1.0.0', allowlist: [entry, entry]
  }, null, 2) + '\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'двойная запись обязана быть красной');
  assert.ok(hasId(result, 'duplicate_entry', 'docs/one.md ' + NODE_ADDR), JSON.stringify(codes(result)));
});

test('a manifest without the allowlist field is refused instead of passing', () => {
  const dir = green();
  put(dir, 'manifests/netaddr-scan.json', JSON.stringify({ map: 'netaddr-scan', version: '1.0.0' }, null, 2) + '\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'список без поля allowlist обязан быть красным');
  assert.ok(codes(result).some((c) => c.startsWith('no_allowlist ')), JSON.stringify(codes(result)));
});

test('a manifest that cannot be read is a defect, not an absence of defects', () => {
  const dir = green();
  put(dir, 'manifests/netaddr-scan.json', '{ это не json');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'нечитаемый список обязан быть красным');
  assert.ok(codes(result).some((c) => c.startsWith('bad_json ')), JSON.stringify(codes(result)));
  fs.unlinkSync(path.join(dir, 'manifests/netaddr-scan.json'));
  const missing = S.verify({ root: dir });
  assert.strictEqual(missing.ok, false, 'пропавший список обязан быть красным');
  assert.ok(codes(missing).some((c) => c.startsWith('unreadable ')), JSON.stringify(codes(missing)));
});

test('a listed address in another file is still refused', () => {
  const dir = green();
  put(dir, 'docs/two.md', 'Тот же пример: ' + NODE_ADDR + '.\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'запись списка действует только в своём файле');
  assert.ok(hasId(result, 'address_not_listed', 'docs/two.md ' + NODE_ADDR), JSON.stringify(codes(result)));
});

test('a listed fragment does not cover a whole address of the same domain', () => {
  const dir = tree();
  put(dir, 'tests/part.py', '"' + TAIL + '",\n');
  manifest(dir, [{ file: 'tests/part.py', address: TAIL, category: 'тестовое значение', reason: 'Хвост домена в сборке значения из частей.' }]);
  const greenResult = S.verify({ root: dir });
  assert.strictEqual(greenResult.ok, true, JSON.stringify(greenResult.errors));
  put(dir, 'tests/whole.py', 'ADDR = "' + TUNNEL_HOST + '"\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'запись хвоста не разрешает полный адрес');
  assert.ok(hasId(result, 'address_not_listed', 'tests/whole.py ' + TUNNEL_HOST), JSON.stringify(codes(result)));
});

test('the manifest is not scanned as its own text', () => {
  const dir = green();
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, true, 'список не должен отказывать сам себе');
  assert.strictEqual(S.collect(dir).includes('manifests/netaddr-scan.json'), false, 'манифест вне обхода');
});

test('the wrapper turns a refusal into a non-zero exit code', () => {
  const dir = green();
  put(dir, 'docs/two.md', 'Узел отвечает на ' + NODE_ADDR + '.\n');
  const cli = require('./netaddr-scan-cli.js');
  const refused = cli.main(['--root', dir]);
  assert.strictEqual(refused, 1, 'отказ обязан дать код 1');
  fs.unlinkSync(path.join(dir, 'docs/two.md'));
  const passed = cli.main(['--root', dir]);
  assert.strictEqual(passed, 0, 'зелёное дерево обязано дать код 0');
});

test('a document of the product is scanned with its line number', () => {
  const dir = green();
  put(dir, 'docs/two.md', 'Первая строка.\nВторая строка с адресом ' + NODE_ADDR + '.\n');
  const result = S.verify({ root: dir });
  assert.ok(result.errors.some((e) => e.code === 'address_not_listed' && /строка 2$/.test(e.detail)), JSON.stringify(result.errors));
});

test('an ngrok host in upper case is caught and matched case-insensitively', () => {
  const dir = green();
  put(dir, 'docs/upper.md', 'Туннель ' + TUNNEL_HOST.toUpperCase() + '.\n');
  manifest(dir, [
    { file: 'docs/one.md', address: NODE_ADDR, category: 'пример значения в документации', reason: 'Образец формы адреса.' },
    { file: 'docs/upper.md', address: TUNNEL_HOST, category: 'пример значения в документации', reason: 'Образец имени хоста в верхнем регистре.' }
  ]);
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, true, JSON.stringify(result.errors));
});

test('a dev domain of ngrok is caught by the same rule as a tunnel host', () => {
  const dir = green();
  put(dir, 'docs/dev.md', 'Домен ' + DEV_DOMAIN + ' выдан аккаунту.\n');
  const unlisted = S.verify({ root: dir });
  assert.strictEqual(unlisted.ok, false, 'dev domain вне списка обязан быть красным');
  assert.ok(hasId(unlisted, 'address_not_listed', 'docs/dev.md ' + DEV_DOMAIN), JSON.stringify(codes(unlisted)));
});

test('the pattern constant of the fixture stays out of the scan', () => {
  const dir = green();
  put(dir, 'docs/pattern.md', 'Образец шаблона: ' + PATTERN + '\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, true, JSON.stringify(result.errors));
});

test('a document with several addresses reports every line', () => {
  const dir = green();
  put(dir, 'docs/many.md', 'Первый ' + NODE_ADDR + '.\nВторой ' + TUNNEL_FULL + '.\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'оба адреса обязаны быть красными');
  const listed = result.errors.filter((e) => e.code === 'address_not_listed').map((e) => e.id);
  assert.ok(listed.includes('docs/many.md ' + NODE_ADDR), JSON.stringify(listed));
  assert.ok(listed.includes('docs/many.md ' + TUNNEL_HOST), JSON.stringify(listed));
});

test('a live address without a port is refused, not only with a port', () => {
  const dir = green();
  put(dir, 'docs/noport.md', 'Узел отвечает на ' + NODE_IP + '.\n');
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'адрес без порта обязан быть красным');
  assert.ok(hasId(result, 'address_not_listed', 'docs/noport.md ' + NODE_IP), JSON.stringify(codes(result)));
});

test('an address with a port is reported once, with its port', () => {
  const found = S.findingsOf('Узел ' + NODE_ADDR + '.\n');
  assert.deepStrictEqual(found.map((f) => f.address), [NODE_ADDR], JSON.stringify(found));
});

test('a sentence period after a bare address does not hide it', () => {
  const found = S.findingsOf('Первый узел ' + NODE_IP + '. Второй узел ' + NODE_IP + '/24.\n');
  assert.strictEqual(found.length, 2, JSON.stringify(found));
});

test('loopback and the all-zero address without a port are not findings', () => {
  const found = S.findingsOf("const a = '127.0.0.1';\nconst b = '0.0.0.0';\nconst c = '127.1.2.3';\n");
  assert.strictEqual(found.length, 0, JSON.stringify(found));
});

test('a fifth dotted number and a number glued to a name are not addresses', () => {
  const five = ['1', '2', '3', '4', '5'].join('.');
  const glued = 'v' + ['9', '9', '9', '9'].join('.');
  const found = S.findingsOf('Версия ' + five + ' и метка ' + glued + ' в тексте.\n');
  assert.strictEqual(found.length, 0, JSON.stringify(found));
});

test('a version of four numbers without a port is a finding until it is listed', () => {
  const dir = green();
  put(dir, 'docs/ver.md', 'Значение версии ' + VER + ' в примере.\n');
  const refused = S.verify({ root: dir });
  assert.strictEqual(refused.ok, false, 'четыре числа без порта неотличимы от адреса');
  assert.ok(hasId(refused, 'address_not_listed', 'docs/ver.md ' + VER), JSON.stringify(codes(refused)));
  manifest(dir, [
    { file: 'docs/one.md', address: NODE_ADDR, category: 'пример значения в документации', reason: 'Образец формы адреса, живого узла за ним нет.' },
    { file: 'docs/ver.md', address: VER, category: 'тестовое значение', reason: 'Отрицательный пример версии, адреса узла за ним нет.' }
  ]);
  const passed = S.verify({ root: dir });
  assert.strictEqual(passed.ok, true, JSON.stringify(passed.errors));
});

test('a bare address in code is refused, not only in documents', () => {
  const dir = green();
  put(dir, 'tools/probe.js', "const target = '" + NODE_IP + "';\n");
  const result = S.verify({ root: dir });
  assert.strictEqual(result.ok, false, 'адрес без порта в коде обязан быть красным');
  assert.ok(hasId(result, 'address_not_listed', 'tools/probe.js ' + NODE_IP), JSON.stringify(codes(result)));
});
