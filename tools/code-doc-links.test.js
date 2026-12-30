'use strict';
// Tests for tools/code-doc-links.js and its gate (КОНТУР 2.0.0, principle 17).
// Every test builds a small real tree — product files, a document registry, real
// document texts and a manifest — so the gate is exercised on files, not on
// strings. Each test starts from a green tree, writes its artifact, and then
// breaks exactly one rule: a gate that stays green while a module has no
// description would be a recommendation, not a gate. Breaking the source also
// leaves the artifact stale, which is a true second defect, so a test that cares
// about one rule checks that the rule fired instead of pinning the whole list.
// Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const L = require('./code-doc-links.js');

function tree() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'code-doc-links-'));
}

function put(dir, name, body) {
  const full = path.join(dir, name);
  fs.mkdirSync(path.dirname(full), { recursive: true });
  fs.writeFileSync(full, body === undefined ? 'body of ' + name + '\n' : body);
  return full;
}

const GREEN_EXCEPTIONS = [
  { pattern: 'tools/two.js', category: 'проверка', reason: 'Поведение закреплено тестом.' }
];

// baseTree() writes two product files, one document that proves the link to the
// first file by its full path, the registry of that document and a manifest that
// covers the second file by an exception, then rebuilds the artifact. The tree is
// green when it is returned.
function baseTree() {
  const dir = tree();
  put(dir, 'tools/one.js', "'use strict';\n");
  put(dir, 'tools/two.js', "'use strict';\n");
  put(dir, 'docs/a.md', 'Модуль tools/one.js описан здесь.\n');
  put(dir, 'docs/perpl-docs-registry.json',
    JSON.stringify({ registry_version: '1.0.0', documents: [{ id: 'a', file: 'a.md' }] }, null, 2) + '\n');
  put(dir, 'manifests/code-doc-links.json', JSON.stringify({
    map: 'code-doc-links',
    version: '1.0.0',
    service_documents: [],
    module_exceptions: GREEN_EXCEPTIONS,
    links: []
  }, null, 2) + '\n');
  const written = L.write({ root: dir });
  assert.strictEqual(written.ok, true, JSON.stringify(written.errors));
  return dir;
}

function manifest(dir, patch) {
  const full = path.join(dir, 'manifests/code-doc-links.json');
  const data = JSON.parse(fs.readFileSync(full, 'utf8'));
  Object.assign(data, patch);
  fs.writeFileSync(full, JSON.stringify(data, null, 2) + '\n');
}

function registry(dir, documents) {
  const full = path.join(dir, 'docs/perpl-docs-registry.json');
  const data = JSON.parse(fs.readFileSync(full, 'utf8'));
  data.documents = documents;
  fs.writeFileSync(full, JSON.stringify(data, null, 2) + '\n');
}

function codes(result) {
  return result.errors.map((e) => e.code + ' ' + e.id);
}

function has(result, code) {
  return result.errors.some((e) => e.code === code);
}

function hasId(result, code, id) {
  return codes(result).includes(code + ' ' + id);
}

test('a complete map passes and counts both directions', () => {
  const dir = baseTree();
  const result = L.verify({ root: dir });
  assert.strictEqual(result.ok, true, JSON.stringify(result.errors));
  assert.deepStrictEqual(result.counts, {
    modules: 2, linked: 1, unlinked: 1, documents: 1, product: 1, service: 0
  });
});

test('a module without a link and without an exception is refused', () => {
  const dir = baseTree();
  manifest(dir, { module_exceptions: [] });
  const result = L.verify({ root: dir });
  assert.ok(hasId(result, 'module_unlinked', 'tools/two.js'), JSON.stringify(codes(result)));
});

test('an exception without a reason is refused', () => {
  const dir = baseTree();
  manifest(dir, {
    module_exceptions: [{ pattern: 'tools/two.js', category: 'проверка', reason: '   ' }]
  });
  const result = L.verify({ root: dir });
  assert.ok(has(result, 'exception_without_reason'), JSON.stringify(codes(result)));
});

test('an exception without a category is refused', () => {
  const dir = baseTree();
  manifest(dir, {
    module_exceptions: [{ pattern: 'tools/two.js', category: '', reason: 'Причина есть.' }]
  });
  const result = L.verify({ root: dir });
  assert.ok(has(result, 'exception_without_category'), JSON.stringify(codes(result)));
});

test('an exception that covers nothing is refused as stale', () => {
  const dir = baseTree();
  manifest(dir, {
    module_exceptions: GREEN_EXCEPTIONS.concat([
      { pattern: 'tools/gone-*.js', category: 'проверка', reason: 'Старый шаблон.' }
    ])
  });
  const result = L.verify({ root: dir });
  assert.ok(hasId(result, 'stale_module_exception', 'tools/gone-*.js'), JSON.stringify(codes(result)));
});

test('an exception that overlaps an explicit link is refused', () => {
  const dir = baseTree();
  manifest(dir, {
    links: [{ module: 'tools/one.js', document: 'docs/a.md', reason: 'Явная связь сильнее.' }],
    module_exceptions: [
      { pattern: 'tools/one.js', category: 'проверка', reason: 'Пересекается со связью.' },
      GREEN_EXCEPTIONS[0]
    ]
  });
  const result = L.verify({ root: dir });
  assert.ok(has(result, 'exception_overlaps_link'), JSON.stringify(codes(result)));
});

test('a link to a missing document and to a missing module is refused', () => {
  const dir = baseTree();
  manifest(dir, {
    links: [
      { module: 'tools/one.js', document: 'docs/none.md', reason: 'Документа нет.' },
      { module: 'tools/none.js', document: 'docs/a.md', reason: 'Модуля нет.' }
    ]
  });
  const result = L.verify({ root: dir });
  const missing = result.errors.filter((e) => e.code === 'link_to_missing').length;
  assert.strictEqual(missing, 2, JSON.stringify(codes(result)));
});

test('a link without a reason is refused', () => {
  const dir = baseTree();
  manifest(dir, { links: [{ module: 'tools/one.js', document: 'docs/a.md', reason: '' }] });
  const result = L.verify({ root: dir });
  assert.ok(has(result, 'link_without_reason'), JSON.stringify(codes(result)));
});

test('a service document used as evidence is refused', () => {
  const dir = baseTree();
  manifest(dir, {
    service_documents: [{ file: 'docs/a.md', category: 'учёт', reason: 'Служебный документ.' }],
    links: [{ module: 'tools/one.js', document: 'docs/a.md', reason: 'Служебный в доказательства.' }]
  });
  const result = L.verify({ root: dir });
  assert.ok(has(result, 'service_document_in_evidence'), JSON.stringify(codes(result)));
});

test('a service document is never evidence, so its mention proves nothing', () => {
  const dir = baseTree();
  manifest(dir, {
    service_documents: [{ file: 'docs/a.md', category: 'учёт', reason: 'Упоминание в журнале не описание.' }],
    module_exceptions: []
  });
  const result = L.verify({ root: dir });
  assert.ok(hasId(result, 'module_unlinked', 'tools/one.js'), JSON.stringify(codes(result)));
});

test('a document that is neither product nor service is refused', () => {
  const dir = baseTree();
  put(dir, 'docs/b.md', 'Ни одного модуля здесь не названо.\n');
  registry(dir, [{ id: 'a', file: 'a.md' }, { id: 'b', file: 'b.md' }]);
  const result = L.verify({ root: dir });
  assert.ok(hasId(result, 'document_unclassified', 'docs/b.md'), JSON.stringify(codes(result)));
});

test('a service document without a category or reason is refused', () => {
  const dir = baseTree();
  manifest(dir, { service_documents: [{ file: 'docs/a.md', category: '', reason: '' }] });
  const result = L.verify({ root: dir });
  assert.ok(has(result, 'service_without_reason'), JSON.stringify(codes(result)));
  assert.ok(has(result, 'service_without_category'), JSON.stringify(codes(result)));
});

test('an artifact that differs from the rebuild is refused', () => {
  const dir = baseTree();
  fs.writeFileSync(path.join(dir, L.ARTIFACT_FILE), '# чужая карта\n');
  const result = L.verify({ root: dir });
  assert.ok(has(result, 'artifact_stale'), JSON.stringify(codes(result)));
});

test('a missing artifact is a defect, not an empty pass', () => {
  const dir = baseTree();
  fs.unlinkSync(path.join(dir, L.ARTIFACT_FILE));
  const result = L.verify({ root: dir });
  assert.ok(has(result, 'artifact_missing'), JSON.stringify(codes(result)));
  assert.strictEqual(result.ok, false);
});

test('a missing manifest is a defect, not an empty pass', () => {
  const dir = baseTree();
  fs.unlinkSync(path.join(dir, L.SOURCE_FILE));
  const result = L.verify({ root: dir });
  assert.strictEqual(result.ok, false);
  assert.ok(has(result, 'unreadable'), JSON.stringify(codes(result)));
});

test('a long unique file name proves the link, a short one does not', () => {
  const dir = tree();
  put(dir, 'tools/prefect-deployments.py', '# манифест развёртываний\n');
  put(dir, 'tools/state.py', '# состояние\n');
  put(dir, 'docs/a.md', 'Манифест — prefect-deployments.py, а state.py назван без пути.\n');
  put(dir, 'docs/perpl-docs-registry.json',
    JSON.stringify({ registry_version: '1.0.0', documents: [{ id: 'a', file: 'a.md' }] }, null, 2) + '\n');
  put(dir, 'manifests/code-doc-links.json', JSON.stringify({
    map: 'code-doc-links', version: '1.0.0', service_documents: [],
    module_exceptions: [{ pattern: 'tools/state.py', category: 'проверка', reason: 'Короткое имя.' }],
    links: []
  }, null, 2) + '\n');
  const result = L.verify({ root: dir });
  const list = codes(result);
  assert.ok(!list.some((c) => c.includes('tools/prefect-deployments.py')), JSON.stringify(list));
  assert.ok(hasId(result, 'module_unlinked', 'tools/state.py') === false, JSON.stringify(list));
});

test('a task catalog directory name proves the link', () => {
  const dir = tree();
  put(dir, 'catalog/flow/flow.py', '# задача\n');
  put(dir, 'docs/a.md', 'Задача flow описана здесь.\n');
  put(dir, 'docs/perpl-docs-registry.json',
    JSON.stringify({ registry_version: '1.0.0', documents: [{ id: 'a', file: 'a.md' }] }, null, 2) + '\n');
  put(dir, 'manifests/code-doc-links.json', JSON.stringify({
    map: 'code-doc-links', version: '1.0.0', service_documents: [],
    module_exceptions: [], links: []
  }, null, 2) + '\n');
  const result = L.verify({ root: dir });
  const list = codes(result);
  assert.ok(!list.some((c) => c.startsWith('module_unlinked')), JSON.stringify(list));
});

test('gate identifiers use slashes on every platform', () => {
  // The identifiers double as report text. Built with path.join they carried the
  // platform separator, so the same defect read 'docs\\x.md' on Windows against
  // 'docs/x.md' on Linux. The constants are compared as literals here, so the
  // test fails on the platform that starts building them.
  assert.strictEqual(L.SOURCE_FILE, 'manifests/code-doc-links.json');
  assert.strictEqual(L.ARTIFACT_FILE, 'docs/code-doc-links.md');
  assert.strictEqual(L.DOCS_REGISTRY, 'docs/perpl-docs-registry.json');
  assert.strictEqual(L.MODULE_MAP_SOURCE, 'manifests/module-map.json');
  const dir = baseTree();
  manifest(dir, { module_exceptions: [] });
  const result = L.verify({ root: dir });
  const ids = result.errors.map((e) => e.id);
  assert.ok(ids.includes('tools/two.js'), JSON.stringify(ids));
  assert.ok(!ids.some((id) => id.includes('\\')), JSON.stringify(ids));
});
