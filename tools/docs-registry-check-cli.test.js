'use strict';
// Tests for the command line wrapper of the stack documents check. The point of
// the wrapper is the exit code: a library that returns ok false leaves the
// caller free to ignore it, and a gate that ignores its own check is not a gate.
// Every test therefore runs the real process and reads its real status.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const { spawnSync } = require('child_process');

const CLI = path.join(__dirname, 'docs-registry-check-cli.js');
const BODY = '# Sample document\n\nText of the sample document.\n';

function sha256(buffer) {
  return crypto.createHash('sha256').update(buffer).digest('hex').toUpperCase();
}

function makeTree() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'docs-cli-'));
  const docs = path.join(root, 'docs');
  fs.mkdirSync(docs);
  const body = Buffer.from(BODY, 'utf8');
  const registry = {
    registry_version: '1.0.0',
    generated: '2026-12-29T00:00:00Z',
    catalog: docs,
    index: 'perpl-docs-index.md',
    changelog: 'perpl-docs-changelog.md',
    rule: 'any change of a registered document ships with a raised version and a changelog entry',
    documents: [{
      id: 'sample-doc',
      file: 'sample-doc.md',
      title: 'Sample document',
      version: '1.0.0',
      registered: '2026-12-29',
      revised: null,
      size: body.length,
      sha256: sha256(body),
      owner: 'andykrivenko',
      access: 'all',
      retention: null,
      links: [],
      acceptance: null
    }]
  };
  fs.writeFileSync(path.join(docs, 'perpl-docs-registry.json'), JSON.stringify(registry, null, 2) + '\n');
  fs.writeFileSync(path.join(docs, 'sample-doc.md'), body);
  const index = [
    '# Index',
    '',
    'Версия оглавления: 1.0.0. Дата обновления: 2026-12-29.',
    '',
    '| Идентификатор | Название | Версия | Дата | Байт | Отпечаток SHA-256, первые 16 |',
    '|---|---|---|---|---|---|',
    '| sample-doc | Sample document | 1.0.0 | 2026-12-29 | ' + body.length + ' | ' + sha256(body).slice(0, 16) + ' |',
    ''
  ].join('\n');
  fs.writeFileSync(path.join(docs, 'perpl-docs-index.md'), index);
  fs.writeFileSync(path.join(docs, 'perpl-docs-changelog.md'),
    '# Changelog\n\n[sample-doc 1.0.0] - 2026-12-29\nAdded.\n\n[perpl-docs-index 1.0.0] - 2026-12-29\nRow added.\n\n');
  return root;
}

function run(args) {
  const res = spawnSync(process.execPath, [CLI].concat(args), { encoding: 'utf8' });
  return { status: res.status, stdout: res.stdout, stderr: res.stderr };
}

test('a clean tree passes with exit code zero', () => {
  const root = makeTree();
  const out = run(['--root', root]);
  assert.equal(out.status, 0);
  assert.match(out.stdout, /docs-registry: ok, documents 1/);
  assert.equal(out.stderr, '');
});

test('a file that no longer matches its record exits non-zero', () => {
  const root = makeTree();
  fs.writeFileSync(path.join(root, 'docs', 'sample-doc.md'), BODY + 'Edited.\n');
  const out = run(['--root', root]);
  assert.equal(out.status, 1);
  assert.match(out.stderr, /docs-registry: refused/);
  assert.match(out.stderr, /size_mismatch sample-doc/);
  assert.match(out.stderr, /fingerprint_mismatch sample-doc/);
  assert.equal(out.stdout, '');
});

test('a missing changelog entry exits non-zero', () => {
  const root = makeTree();
  const changelog = path.join(root, 'docs', 'perpl-docs-changelog.md');
  fs.writeFileSync(changelog, '# Changelog\n\n[perpl-docs-index 1.0.0] - 2026-12-29\nRow added.\n\n');
  const out = run(['--root', root]);
  assert.equal(out.status, 1);
  assert.match(out.stderr, /changelog_missing sample-doc/);
});

test('a code file stays out of the catalog defects when allowed by name', () => {
  const root = makeTree();
  fs.writeFileSync(path.join(root, 'docs', 'patch.ps1'), 'Write-Output "code"\n');
  const refused = run(['--root', root]);
  assert.equal(refused.status, 1);
  assert.match(refused.stderr, /unregistered_file patch.ps1/);
  const allowed = run(['--root', root, '--allow', 'patch.ps1']);
  assert.equal(allowed.status, 0);
  assert.match(allowed.stdout, /documents 1/);
});

test('options parse with defaults and repeated allow names', () => {
  const cli = require('./docs-registry-check-cli.js');
  const opts = cli.parseArgs(['--root', '/tmp/x', '--allow', 'a.ps1', '--allow', 'b.ps1']);
  assert.equal(opts.root, '/tmp/x');
  assert.equal(opts.registry, path.join('/tmp/x', 'docs', 'perpl-docs-registry.json'));
  assert.equal(opts.catalog, path.join('/tmp/x', 'docs'));
  assert.deepEqual(opts.allow, ['a.ps1', 'b.ps1']);
  const own = cli.parseArgs(['--registry', '/r/reg.json', '--catalog', '/c', '--links', '/l.json']);
  assert.equal(own.registry, '/r/reg.json');
  assert.equal(own.catalog, '/c');
  assert.equal(own.links, '/l.json');
});
