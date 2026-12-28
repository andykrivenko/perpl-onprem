'use strict';
// Tests for tools/docs-registry-check.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const crypto = require('crypto');
const fs = require('fs');
const os = require('os');
const path = require('path');
const C = require('./docs-registry-check.js');

function tree() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'docs-check-'));
}

function sha(buffer) {
  return crypto.createHash('sha256').update(buffer).digest('hex').toUpperCase();
}

function put(dir, name, body) {
  const full = path.join(dir, name);
  fs.mkdirSync(path.dirname(full), { recursive: true });
  fs.writeFileSync(full, body);
  return full;
}

// oneDocument() writes a real file and returns the record that matches it, so
// every test starts from a registry that is correct and breaks exactly one rule.
function oneDocument(dir, over) {
  const o = over || {};
  const id = o.id || 'doc-one';
  const body = o.body !== undefined ? o.body : 'text of ' + id + '\n';
  const file = o.file || id + '.md';
  fs.writeFileSync(path.join(dir, file), body);
  const buffer = Buffer.from(body, 'utf8');
  const record = {
    id: id,
    file: file,
    title: o.title || 'Документ ' + id,
    version: o.version || '1.0.0',
    registered: '2026-12-22',
    revised: null,
    size: buffer.length,
    sha256: sha(buffer),
    owner: 'andykrivenko',
    access: 'all',
    retention: null,
    links: [],
    acceptance: null
  };
  Object.keys(o.fields || {}).forEach((key) => { record[key] = o.fields[key]; });
  return record;
}

function registry(documents, over) {
  const base = {
    registry_version: '1.0.0',
    generated: '2026-12-29T00:00:00Z',
    catalog: '/tmp/docs',
    index: 'perpl-docs-index.md',
    changelog: 'perpl-docs-changelog.md',
    rule: 'любое изменение зарегистрированного документа выпускается с поднятой версией и записью в changelog',
    documents: documents
  };
  Object.keys(over || {}).forEach((key) => { base[key] = over[key]; });
  return base;
}

function indexText(documents, version) {
  const lines = [
    '# Оглавление документов стека Perpl_onprem на laptop_2',
    '',
    'Версия оглавления: ' + (version || '2.0.0') + '. Дата обновления: 2026-12-29.',
    '',
    '| Идентификатор | Название | Версия | Дата | Байт | Отпечаток SHA-256, первые 16 |',
    '|---|---|---|---|---|---|'
  ];
  documents.forEach((doc) => {
    lines.push('| ' + doc.id + ' | ' + doc.title + ' | ' + doc.version + ' | ' + doc.registered
      + ' | ' + doc.size + ' | ' + doc.sha256.slice(0, 16) + ' |');
  });
  return lines.join('\n') + '\n';
}

function changelogText(documents, version, skip) {
  const lines = ['# Changelog документов стека Perpl_onprem', ''];
  documents.forEach((doc) => {
    if (doc.id === skip) { return; }
    lines.push('[' + doc.id + ' ' + doc.version + '] - 2026-12-29');
    lines.push('Запись по документу.');
    lines.push('');
  });
  lines.push('[perpl-docs-index ' + (version || '2.0.0') + '] - 2026-12-29');
  lines.push('Запись по оглавлению.');
  lines.push('');
  return lines.join('\n');
}

function writeCycle(dir, reg, docs, opts) {
  const o = opts || {};
  put(dir, 'perpl-docs-registry.json', JSON.stringify(reg));
  put(dir, reg.index, o.index !== undefined ? o.index : indexText(docs, o.version));
  put(dir, reg.changelog, o.changelog !== undefined ? o.changelog : changelogText(docs, o.version, o.skipChangelog));
  return path.join(dir, 'perpl-docs-registry.json');
}

function codes(errors) {
  return errors.map((e) => e.code).sort();
}

test('loadRegistry reports a missing file as unreadable', () => {
  const out = C.loadRegistry(path.join(tree(), 'absent.json'));
  assert.equal(out.ok, false);
  assert.deepEqual(codes(out.errors), ['unreadable']);
});

test('loadRegistry reports broken json as bad_json', () => {
  const dir = tree();
  put(dir, 'reg.json', '{ not json');
  const out = C.loadRegistry(path.join(dir, 'reg.json'));
  assert.equal(out.ok, false);
  assert.deepEqual(codes(out.errors), ['bad_json']);
});

test('loadRegistry refuses a registry without a documents array', () => {
  const dir = tree();
  put(dir, 'reg.json', JSON.stringify({ documents: {} }));
  const out = C.loadRegistry(path.join(dir, 'reg.json'));
  assert.equal(out.ok, false);
  assert.deepEqual(codes(out.errors), ['bad_registry']);
});

test('checkFiles passes a record that matches its file', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  const errors = C.checkFiles(registry([doc]), dir, {});
  assert.deepEqual(errors, []);
});

test('checkFiles reports a missing file', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  fs.unlinkSync(path.join(dir, doc.file));
  const errors = C.checkFiles(registry([doc]), dir, {});
  assert.deepEqual(codes(errors), ['missing_file']);
});

test('checkFiles reports a size mismatch with both numbers', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  fs.writeFileSync(path.join(dir, doc.file), 'a longer body than recorded\n');
  const errors = C.checkFiles(registry([doc]), dir, {});
  assert.deepEqual(codes(errors), ['fingerprint_mismatch', 'size_mismatch']);
  const sizeError = errors.filter((e) => e.code === 'size_mismatch')[0];
  assert.match(sizeError.detail, /record [0-9]+, file [0-9]+/);
});

test('checkFiles reports an edit of the same length as a fingerprint mismatch', () => {
  const dir = tree();
  const doc = oneDocument(dir, { body: 'abcdef\n' });
  fs.writeFileSync(path.join(dir, doc.file), 'abcdeF\n');
  const errors = C.checkFiles(registry([doc]), dir, {});
  assert.deepEqual(codes(errors), ['fingerprint_mismatch']);
});

test('checkFiles reports a file that no record names', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  put(dir, 'draft.md', 'черновик\n');
  const errors = C.checkFiles(registry([doc]), dir, {});
  assert.deepEqual(codes(errors), ['unregistered_file']);
});

test('checkFiles does not report code that the caller allowed or the cycle files', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  put(dir, 'patch-pb3.ps1', '# code\n');
  put(dir, 'perpl-docs-index.md', 'index\n');
  put(dir, 'perpl-docs-changelog.md', 'changelog\n');
  put(dir, 'perpl-docs-registry.json', 'registry\n');
  const errors = C.checkFiles(registry([doc]), dir, {
    registryFile: 'perpl-docs-registry.json',
    allowUnregistered: ['patch-pb3.ps1']
  });
  assert.deepEqual(errors, []);
});

test('checkIndex passes when the row matches the record', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  assert.deepEqual(C.checkIndex(registry([doc]), indexText([doc])), []);
});

test('checkIndex reports a document without a row', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  const errors = C.checkIndex(registry([doc]), indexText([]));
  assert.deepEqual(codes(errors), ['index_missing']);
});

test('checkIndex reports a version, size, fingerprint and title mismatch', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  const broken = indexText([doc])
    .replace('| 1.0.0 |', '| 1.0.1 |')
    .replace('| ' + doc.size + ' |', '| ' + (doc.size + 1) + ' |')
    .replace(doc.sha256.slice(0, 16), '0000000000000000')
    .replace('Документ doc-one', 'Другое название');
  const errors = C.checkIndex(registry([doc]), broken);
  assert.deepEqual(codes(errors), [
    'index_fingerprint_mismatch',
    'index_size_mismatch',
    'index_title_mismatch',
    'index_version_mismatch'
  ]);
});

test('checkIndex reports a row for a document the registry does not list', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  const stranger = oneDocument(dir, { id: 'doc-two' });
  const errors = C.checkIndex(registry([doc]), indexText([doc, stranger]));
  assert.deepEqual(codes(errors), ['index_unknown_document']);
});

test('checkChangelog passes when every version has an entry', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  assert.deepEqual(C.checkChangelog(registry([doc]), changelogText([doc])), []);
});

test('checkChangelog reports the missing version and does not accept a longer version', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  const errors = C.checkChangelog(registry([doc]), changelogText([doc], '2.0.0', doc.id));
  assert.deepEqual(codes(errors), ['changelog_missing']);
  const trap = C.checkChangelog(registry([doc]), '[doc-one 1.0.01] - 2026-12-29\n');
  assert.deepEqual(codes(trap), ['changelog_missing']);
});

test('checkIndexChangelog requires an entry for the index version itself', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  const reg = registry([doc]);
  assert.deepEqual(C.checkIndexChangelog(reg, indexText([doc], '2.0.0'), changelogText([doc], '2.0.0')), []);
  const errors = C.checkIndexChangelog(reg, indexText([doc], '2.0.1'), changelogText([doc], '2.0.0'));
  assert.deepEqual(codes(errors), ['index_changelog_missing']);
  const noVersion = C.checkIndexChangelog(reg, 'без версии', changelogText([doc]));
  assert.deepEqual(codes(noVersion), ['index_version_missing']);
});

test('checkLinks passes a document link that matches the registered version', () => {
  const target = { id: 'doc-two', version: '2.1.0', links: [] };
  const holder = { id: 'doc-one', version: '1.0.0', links: ['link-one'] };
  const links = { version: 1, links: [{ id: 'link-one', document: 'doc-one', kind: 'document', target: 'doc-two', version: '2.1.0' }] };
  const errors = C.checkLinks(registry([holder, target]), links);
  assert.deepEqual(errors, []);
});

test('checkLinks reports a link identifier that does not resolve', () => {
  const holder = { id: 'doc-one', version: '1.0.0', links: ['link-one'] };
  const errors = C.checkLinks(registry([holder]), { version: 1, links: [] });
  assert.deepEqual(codes(errors), ['link_missing']);
});

test('checkLinks reports a link whose target is not registered', () => {
  const holder = { id: 'doc-one', version: '1.0.0', links: ['link-one'] };
  const links = { version: 1, links: [{ id: 'link-one', document: 'doc-one', kind: 'document', target: 'doc-nine', version: '1.0.0' }] };
  const errors = C.checkLinks(registry([holder]), links);
  assert.deepEqual(codes(errors), ['link_target_missing']);
});

test('checkLinks reports a link to another version of the target', () => {
  const holder = { id: 'doc-one', version: '1.0.0', links: ['link-one'] };
  const target = { id: 'doc-two', version: '2.1.0', links: [] };
  const links = { version: 1, links: [{ id: 'link-one', document: 'doc-one', kind: 'document', target: 'doc-two', version: '2.0.0' }] };
  const errors = C.checkLinks(registry([holder, target]), links);
  assert.deepEqual(codes(errors), ['link_version_mismatch']);
});

test('checkLinks reports a duplicate identifier and a link attached to the wrong document', () => {
  const holder = { id: 'doc-one', version: '1.0.0', links: ['link-one'] };
  const other = { id: 'doc-two', version: '1.0.0', links: [] };
  const links = {
    version: 1,
    links: [
      { id: 'link-one', document: 'doc-two', kind: 'url', target: 'https://example.com/a' },
      { id: 'link-one', document: 'doc-one', kind: 'url', target: 'https://example.com/b' }
    ]
  };
  const errors = C.checkLinks(registry([holder, other]), links);
  assert.deepEqual(codes(errors), ['duplicate_link', 'link_document_mismatch', 'link_not_listed']);
});

test('checkLinks reports a link the holder does not list back', () => {
  const holder = { id: 'doc-one', version: '1.0.0', links: [] };
  const links = { version: 1, links: [{ id: 'link-one', document: 'doc-one', kind: 'url', target: 'https://example.com/a' }] };
  const errors = C.checkLinks(registry([holder]), links);
  assert.deepEqual(codes(errors), ['link_not_listed']);
});

test('checkLinks refuses a plain http address and an unknown kind', () => {
  const holder = { id: 'doc-one', version: '1.0.0', links: ['link-one', 'link-two'] };
  const links = {
    version: 1,
    links: [
      { id: 'link-one', document: 'doc-one', kind: 'url', target: 'http://example.com/a' },
      { id: 'link-two', document: 'doc-one', kind: 'file', target: 'a.txt' }
    ]
  };
  const errors = C.checkLinks(registry([holder]), links);
  assert.deepEqual(codes(errors), ['link_bad_kind', 'link_bad_url']);
});

test('checkLinks reports a missing links registry when a document references links', () => {
  const holder = { id: 'doc-one', version: '1.0.0', links: ['link-one'] };
  const errors = C.checkLinks(registry([holder]), null, { linksPath: 'perpl-links-registry.json' });
  assert.deepEqual(codes(errors), ['link_registry_missing']);
});

test('checkLinks stays silent when nothing references links and no registry exists', () => {
  const holder = { id: 'doc-one', version: '1.0.0', links: [] };
  assert.deepEqual(C.checkLinks(registry([holder]), null), []);
});

test('checkSources resolves a plan line that exists', () => {
  const dir = tree();
  const doc = oneDocument(dir, {
    fields: { source: { kind: 'plan', ref: 'docs/plan.md#L3' } }
  });
  put(dir, 'docs/plan.md', 'первая\nвторая\nтретья строка\n');
  assert.deepEqual(C.checkSources(registry([doc]), dir), []);
});

test('checkSources reports a plan line that is absent or empty', () => {
  const dir = tree();
  put(dir, 'docs/plan.md', 'первая\n\nтретья\n');
  const absent = oneDocument(dir, { fields: { source: { kind: 'plan', ref: 'docs/plan.md#L9' } } });
  assert.deepEqual(codes(C.checkSources(registry([absent]), dir)), ['source_plan_bad_line']);
  const empty = oneDocument(dir, { id: 'doc-two', fields: { source: { kind: 'plan', ref: 'docs/plan.md#L2' } } });
  assert.deepEqual(codes(C.checkSources(registry([empty]), dir)), ['source_plan_bad_line']);
});

test('checkSources reports a plan file that does not exist and a ref without a line', () => {
  const dir = tree();
  const missing = oneDocument(dir, { fields: { source: { kind: 'plan', ref: 'docs/absent.md#L1' } } });
  assert.deepEqual(codes(C.checkSources(registry([missing]), dir)), ['source_plan_missing_file']);
  const badRef = oneDocument(dir, { id: 'doc-two', fields: { source: { kind: 'plan', ref: 'docs/plan.md' } } });
  assert.deepEqual(codes(C.checkSources(registry([badRef]), dir)), ['source_bad_ref']);
});

test('checkSources requires a document source to be registered and leaves a node source alone', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  const known = oneDocument(dir, { id: 'doc-two', fields: { source: { kind: 'document', ref: doc.id } } });
  assert.deepEqual(C.checkSources(registry([doc, known]), dir), []);
  const unknown = oneDocument(dir, { id: 'doc-three', fields: { source: { kind: 'document', ref: 'doc-nine' } } });
  assert.deepEqual(codes(C.checkSources(registry([doc, unknown]), dir)), ['source_document_missing']);
  const node = oneDocument(dir, { id: 'doc-four', fields: { source: { kind: 'node', ref: 'state\\params\\baseline.json' } } });
  assert.deepEqual(C.checkSources(registry([node]), dir), []);
});

test('checkAcceptance passes a record for the current version and reports another version', () => {
  const dir = tree();
  const good = oneDocument(dir, {
    fields: { acceptance: { version: '1.0.0', date: '2026-12-29', accepted_by: 'andykrivenko', evidence: 'живая сверка' } }
  });
  assert.deepEqual(C.checkAcceptance(registry([good])), []);
  const stale = oneDocument(dir, {
    id: 'doc-two',
    fields: { acceptance: { version: '0.9.0', date: '2026-12-29', accepted_by: 'andykrivenko', evidence: 'живая сверка' } }
  });
  const errors = C.checkAcceptance(registry([stale]));
  assert.deepEqual(codes(errors), ['acceptance_version_mismatch']);
  assert.match(errors[0].detail, /accepted 0\.9\.0, document 1\.0\.0/);
});

test('checkAcceptance reports a record without acceptor or evidence', () => {
  const dir = tree();
  const doc = oneDocument(dir, {
    fields: { acceptance: { version: '1.0.0', date: '2026-12-29', accepted_by: '', evidence: '' } }
  });
  assert.deepEqual(codes(C.checkAcceptance(registry([doc]))), ['acceptance_without_acceptor', 'acceptance_without_evidence']);
});

test('verify passes a whole clean catalog', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  const reg = registry([doc]);
  put(dir, 'perpl-links-registry.json', JSON.stringify({ version: 1, links: [] }));
  const registryPath = writeCycle(dir, reg, [doc]);
  const out = C.verify({ root: dir, registryPath: registryPath, catalogDir: dir, linksPath: path.join(dir, 'perpl-links-registry.json') });
  assert.deepEqual(out.errors, []);
  assert.equal(out.ok, true);
  assert.equal(out.counts.documents, 1);
});

test('verify reports every defect in one pass instead of the first one', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  const reg = registry([doc]);
  fs.writeFileSync(path.join(dir, doc.file), 'другой текст\n');
  put(dir, 'draft.md', 'черновик\n');
  const registryPath = writeCycle(dir, reg, [doc], { skipChangelog: doc.id });
  const out = C.verify({ root: dir, registryPath: registryPath, catalogDir: dir });
  assert.equal(out.ok, false);
  assert.deepEqual(codes(out.errors), ['changelog_missing', 'fingerprint_mismatch', 'size_mismatch', 'unregistered_file']);
});

test('verify reports an unreadable index as a defect, not as a clean pass', () => {
  const dir = tree();
  const doc = oneDocument(dir);
  const reg = registry([doc]);
  const registryPath = writeCycle(dir, reg, [doc]);
  fs.unlinkSync(path.join(dir, reg.index));
  const out = C.verify({ root: dir, registryPath: registryPath, catalogDir: dir });
  assert.equal(out.ok, false);
  assert.deepEqual(codes(out.errors), ['index_unreadable']);
});
