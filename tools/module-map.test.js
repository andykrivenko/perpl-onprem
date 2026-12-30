'use strict';
// Tests for tools/module-map.js and its gate (КОНТУР 2.0.0, artifact 7, principles
// 16-17). Every test builds a small real tree with the same directories the map
// collects, so the gate is exercised on files, not on strings. The point of the
// suite is that each rule must fail when its defect is present: a map that stays
// green while a product file has no description would be a recommendation, not a
// gate. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const M = require('./module-map.js');

function tree() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'module-map-'));
}

function put(dir, name, body) {
  const full = path.join(dir, name);
  fs.mkdirSync(path.dirname(full), { recursive: true });
  fs.writeFileSync(full, body === undefined ? 'body of ' + name + '\n' : body);
  return full;
}

// sourceTree() writes one product file per collected directory plus the source of
// descriptions that the caller gives, so every test starts from a correct map and
// breaks exactly one rule.
function sourceTree(entries) {
  const dir = tree();
  put(dir, 'tools/one.ps1');
  put(dir, 'tools/two.js');
  put(dir, 'catalog/flow/flow.py');
  put(dir, 'installer/three.py');
  const list = entries || [
    { path: 'tools/one.ps1', role: 'установка', purpose: 'Первый инструмент.' },
    { path: 'tools/two.js', role: 'контроль', purpose: 'Второй инструмент.' },
    { path: 'catalog/flow/flow.py', role: 'исполнение', purpose: 'Задача каталога.' },
    { path: 'installer/three.py', role: 'установка', purpose: 'Шаг установки.' }
  ];
  put(dir, 'manifests/module-map.json',
    JSON.stringify({ map: 'module-map', version: '1.0.0', entries: list }, null, 2) + '\n');
  const written = M.write({ root: dir });
  assert.strictEqual(written.ok, true, JSON.stringify(written.errors));
  return dir;
}

function codes(result) {
  return result.errors.map((e) => e.code + ' ' + e.id);
}

// has() checks that one rule fired. A defect that changes the collected set also
// makes the artifact stale, which is a true second defect, so a test that only
// cares about the first one does not pin the whole list.
function has(result, code) {
  return codes(result).includes(code);
}

test('a complete map passes and counts every collected file', () => {
  const dir = sourceTree();
  const result = M.verify({ root: dir });
  assert.deepStrictEqual(codes(result), []);
  assert.strictEqual(result.ok, true);
  assert.strictEqual(result.counts.files, 4);
  assert.strictEqual(result.counts.described, 4);
});

test('a product file without an entry is red', () => {
  const dir = sourceTree();
  put(dir, 'tools/new-file.ps1');
  const result = M.verify({ root: dir });
  assert.strictEqual(result.ok, false);
  assert.ok(has(result, 'missing_entry tools/new-file.ps1'), JSON.stringify(codes(result)));
});

test('an entry without a purpose is red', () => {
  const dir = sourceTree([
    { path: 'tools/one.ps1', role: 'установка', purpose: '   ' },
    { path: 'tools/two.js', role: 'контроль', purpose: 'Второй инструмент.' },
    { path: 'catalog/flow/flow.py', role: 'исполнение', purpose: 'Задача каталога.' },
    { path: 'installer/three.py', role: 'установка', purpose: 'Шаг установки.' }
  ]);
  const result = M.verify({ root: dir });
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['entry_without_purpose tools/one.ps1']);
});

test('a role outside the four allowed ones is red', () => {
  const dir = sourceTree([
    { path: 'tools/one.ps1', role: 'обслуживание', purpose: 'Первый инструмент.' },
    { path: 'tools/two.js', role: 'контроль', purpose: 'Второй инструмент.' },
    { path: 'catalog/flow/flow.py', role: 'исполнение', purpose: 'Задача каталога.' },
    { path: 'installer/three.py', role: 'установка', purpose: 'Шаг установки.' }
  ]);
  const result = M.verify({ root: dir });
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['role_invalid tools/one.ps1']);
});

test('an entry for a file that is gone is red', () => {
  const dir = sourceTree();
  fs.unlinkSync(path.join(dir, 'tools/two.js'));
  const result = M.verify({ root: dir });
  assert.strictEqual(result.ok, false);
  assert.ok(has(result, 'stale_entry tools/two.js'), JSON.stringify(codes(result)));
});

test('an entry for a file outside the collected scope is red', () => {
  const dir = sourceTree([
    { path: 'tools/one.ps1', role: 'установка', purpose: 'Первый инструмент.' },
    { path: 'tools/two.js', role: 'контроль', purpose: 'Второй инструмент.' },
    { path: 'catalog/flow/flow.py', role: 'исполнение', purpose: 'Задача каталога.' },
    { path: 'installer/three.py', role: 'установка', purpose: 'Шаг установки.' },
    { path: 'docs/readme.md', role: 'документ', purpose: 'Документ.' }
  ]);
  const result = M.verify({ root: dir });
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['stale_entry docs/readme.md']);
});

test('an artifact that differs from the render is red', () => {
  const dir = sourceTree();
  fs.writeFileSync(path.join(dir, M.ARTIFACT_FILE), '# Карта модулей\n\nручная правка\n');
  const result = M.verify({ root: dir });
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['artifact_stale docs/module-map.md']);
});

test('a missing artifact is red instead of an absence of defects', () => {
  const dir = sourceTree();
  fs.unlinkSync(path.join(dir, M.ARTIFACT_FILE));
  const result = M.verify({ root: dir });
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['artifact_missing docs/module-map.md']);
});

test('a missing source of descriptions is red', () => {
  const dir = sourceTree();
  fs.unlinkSync(path.join(dir, M.SOURCE_FILE));
  const result = M.verify({ root: dir });
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['unreadable manifests/module-map.json']);
});

// The gate report names the map and the source by the same strings on every
// platform. Built with path.join they carried the platform separator, and the
// three negative scenarios above went red on the Windows CI leg while staying
// green on Linux: the defect was the same, the message differed. This test pins
// the spelling itself, so the separator cannot come back through path.join.
test('gate identifiers use slashes on every platform', () => {
  assert.strictEqual(M.SOURCE_FILE, 'manifests/module-map.json');
  assert.strictEqual(M.ARTIFACT_FILE, 'docs/module-map.md');
  const dir = sourceTree();
  fs.unlinkSync(path.join(dir, M.ARTIFACT_FILE));
  const result = M.verify({ root: dir });
  const ids = codes(result);
  assert.deepStrictEqual(ids, ['artifact_missing docs/module-map.md']);
  assert.ok(!ids.some((id) => id.includes('\\')), 'идентификатор не несёт разделитель платформы: ' + JSON.stringify(ids));
});

test('a duplicated entry is red', () => {
  const dir = sourceTree([
    { path: 'tools/one.ps1', role: 'установка', purpose: 'Первый инструмент.' },
    { path: 'tools/one.ps1', role: 'исполнение', purpose: 'Он же второй раз.' },
    { path: 'tools/two.js', role: 'контроль', purpose: 'Второй инструмент.' },
    { path: 'catalog/flow/flow.py', role: 'исполнение', purpose: 'Задача каталога.' },
    { path: 'installer/three.py', role: 'установка', purpose: 'Шаг установки.' }
  ]);
  const result = M.verify({ root: dir });
  assert.strictEqual(result.ok, false);
  assert.ok(has(result, 'duplicate_entry tools/one.ps1'), JSON.stringify(codes(result)));
});

test('the collected list follows the directories, not a hand-written list', () => {
  const dir = sourceTree();
  put(dir, 'catalog/another/flow.py');
  put(dir, 'bootstrap/entry.ps1');
  const result = M.verify({ root: dir });
  assert.strictEqual(result.ok, false);
  assert.ok(has(result, 'missing_entry bootstrap/entry.ps1'), JSON.stringify(codes(result)));
  assert.ok(has(result, 'missing_entry catalog/another/flow.py'), JSON.stringify(codes(result)));
});

test('the render puts every file and purpose into the artifact', () => {
  const dir = sourceTree();
  const text = fs.readFileSync(path.join(dir, M.ARTIFACT_FILE), 'utf8');
  assert.match(text, /\| `tools\/one\.ps1` \| установка \| Первый инструмент\. \|/);
  assert.match(text, /\| `catalog\/flow\/flow\.py` \| исполнение \| Задача каталога\. \|/);
  assert.match(text, /Всего файлов в карте: 4\./);
});

test('write is idempotent: a second rebuild changes nothing', () => {
  const dir = sourceTree();
  const first = fs.readFileSync(path.join(dir, M.ARTIFACT_FILE), 'utf8');
  M.write({ root: dir });
  const second = fs.readFileSync(path.join(dir, M.ARTIFACT_FILE), 'utf8');
  assert.strictEqual(first, second);
  assert.strictEqual(M.verify({ root: dir }).ok, true);
});
