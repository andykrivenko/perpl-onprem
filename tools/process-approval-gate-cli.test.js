'use strict';
// Tests for the command line wrapper of the approval gate of the process catalog.
// The point of the wrapper is the exit code: a library that returns ok false
// leaves the caller free to ignore it, and a gate that ignores its own check is
// not a gate. Every test therefore runs the real process and reads its real
// status, its real stdout and its real stderr.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const CLI = path.join(__dirname, 'process-approval-gate-cli.js');
const REPO = path.join(__dirname, '..');

function readExample() {
  return JSON.parse(fs.readFileSync(path.join(REPO, 'config', 'process.example.json'), 'utf8'));
}

function approval(over) {
  return Object.assign(
    { process: 'example-process', version: '1.0.0', approved_by: 'owner_placeholder', approved_at: 'example approval moment' },
    over || {}
  );
}

function makeTree(approvals) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'process-gate-cli-'));
  const dir = path.join(root, 'config');
  fs.mkdirSync(dir);
  fs.writeFileSync(path.join(dir, 'process.example.json'), JSON.stringify(readExample(), null, 2) + '\n');
  if (approvals !== null) {
    fs.writeFileSync(path.join(dir, 'process-approvals.example.json'), JSON.stringify({ version: 1, approvals: approvals }, null, 2) + '\n');
  }
  return root;
}

function run(args) {
  return spawnSync(process.execPath, [CLI].concat(args), { encoding: 'utf8' });
}

test('a tree whose description carries an approval of its version passes with exit code 0', () => {
  const root = makeTree([approval()]);
  const result = run(['--root', root]);
  assert.strictEqual(result.status, 0);
  assert.match(result.stdout, /^process-approval-gate: ok, processes 1, approvals 1, approved 1$/m);
  assert.strictEqual(result.stderr, '');
});

test('a description without an approval gives a non-zero exit code and names the defect', () => {
  const root = makeTree([]);
  const result = run(['--root', root]);
  assert.strictEqual(result.status, 1);
  assert.match(result.stderr, /^process-approval-gate: refused, processes 1, approvals 0, defects 1$/m);
  assert.match(result.stderr, /no_approval example-process/);
  assert.strictEqual(result.stdout, '');
});

test('an approval of another version gives a non-zero exit code with the library code', () => {
  const root = makeTree([approval({ version: '2.0.0' })]);
  const result = run(['--root', root]);
  assert.strictEqual(result.status, 1);
  assert.match(result.stderr, /version_not_current example-process/);
});

test('a missing approvals file gives a non-zero exit code instead of passing silently', () => {
  const root = makeTree(null);
  const result = run(['--root', root]);
  assert.strictEqual(result.status, 1);
  assert.match(result.stderr, /unreadable_approvals/);
});

test('explicit paths win over the default pair, and a broken explicit path is refused', () => {
  const root = makeTree([approval()]);
  const catalog = path.join(root, 'config', 'process.example.json');
  const good = path.join(root, 'config', 'process-approvals.example.json');
  const ok = run(['--root', root, '--catalog', catalog, '--approvals', good]);
  assert.strictEqual(ok.status, 0);

  const missing = run(['--root', root, '--catalog', catalog, '--approvals', path.join(root, 'config', 'absent.json')]);
  assert.strictEqual(missing.status, 1);
  assert.match(missing.stderr, /unreadable_approvals/);
});

test('the repository pair itself passes, so the gate is green on the committed data', () => {
  const result = run(['--root', REPO]);
  assert.strictEqual(result.status, 0);
  assert.match(result.stdout, /^process-approval-gate: ok, processes 1, approvals 1, approved 1$/m);
});
