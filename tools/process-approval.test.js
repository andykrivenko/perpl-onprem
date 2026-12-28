'use strict';
// Tests for tools/process-approval.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const A = require('./process-approval.js');

const REPO = path.join(__dirname, '..');
const AT = '2026-12-28T23:00:00Z';

function exampleProcess() {
  const registry = JSON.parse(fs.readFileSync(path.join(REPO, 'config', 'process.example.json'), 'utf8'));
  return registry.processes[0];
}

function approval(over) {
  return Object.assign({ process: 'example-process', version: '1.0.0', approved_by: 'owner_placeholder' }, over || {});
}

test('the owner at the author level approves the description as it stands', () => {
  const decision = A.approve({ identity: 'owner_placeholder', level: 'author', version: '1.0.0' }, exampleProcess(), AT);
  assert.strictEqual(decision.allow, true);
  assert.strictEqual(decision.code, 'approved');
  assert.strictEqual(decision.process, 'example-process');
  assert.strictEqual(decision.version, '1.0.0');
  assert.strictEqual(decision.approved_by, 'owner_placeholder');
  assert.strictEqual(decision.approved_at, AT);
});

test('approval by somebody who is not the owner is refused', () => {
  const decision = A.approve({ identity: 'other_author', level: 'author', version: '1.0.0' }, exampleProcess(), AT);
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'not_owner');
  assert.match(decision.reason, /is not the owner of process example-process/);
});

test('approval outside the author level is refused, even for the owner', () => {
  const product = A.approve({ identity: 'owner_placeholder', level: 'product', version: '1.0.0' }, exampleProcess(), AT);
  assert.strictEqual(product.code, 'not_author_level');
  const run = A.approve({ identity: 'owner_placeholder', level: 'run', version: '1.0.0' }, exampleProcess(), AT);
  assert.strictEqual(run.code, 'not_author_level');
});

test('approval of a version the description does not carry is refused', () => {
  const decision = A.approve({ identity: 'owner_placeholder', level: 'author', version: '2.0.0' }, exampleProcess(), AT);
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'version_not_current');
  assert.match(decision.reason, /approval names version 2\.0\.0 while process example-process is version 1\.0\.0/);
});

test('an approval without a moment is refused, and the clock is not read here', () => {
  const decision = A.approve({ identity: 'owner_placeholder', level: 'author', version: '1.0.0' }, exampleProcess());
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'bad_time');
  assert.match(decision.reason, /the clock is not read here/);
});

test('an approval request with a bad version, identity or level is refused', () => {
  const process = exampleProcess();
  assert.strictEqual(A.approve({ identity: 'owner_placeholder', level: 'author', version: 'one' }, process, AT).code, 'bad_version');
  assert.strictEqual(A.approve({ identity: '', level: 'author', version: '1.0.0' }, process, AT).code, 'bad_identity');
  assert.strictEqual(A.approve({ identity: 'owner_placeholder', level: 'admin', version: '1.0.0' }, process, AT).code, 'bad_level');
});

test('a broken description cannot be approved', () => {
  assert.strictEqual(A.approve({ identity: 'owner_placeholder', level: 'author', version: '1.0.0' }, null, AT).code, 'bad_process');
  const noOwner = exampleProcess();
  delete noOwner.owner;
  assert.strictEqual(A.approve({ identity: 'owner_placeholder', level: 'author', version: '1.0.0' }, noOwner, AT).code, 'bad_process');
});

test('the run level launches an approved version', () => {
  const decision = A.launch({ identity: 'runner_one', level: 'run' }, exampleProcess(), approval());
  assert.strictEqual(decision.allow, true);
  assert.strictEqual(decision.code, 'allowed');
  assert.strictEqual(decision.version, '1.0.0');
  assert.strictEqual(decision.approved_by, 'owner_placeholder');
  assert.strictEqual(decision.launched_by, 'runner_one');
});

test('launch outside the run level is refused', () => {
  const decision = A.launch({ identity: 'owner_placeholder', level: 'author' }, exampleProcess(), approval());
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'not_run_level');
});

test('an unapproved description is not launched', () => {
  const decision = A.launch({ identity: 'runner_one', level: 'run' }, exampleProcess(), null);
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'no_approval');
  assert.match(decision.reason, /an unapproved description is not launched/);
});

test('an approval of another version does not launch a changed description', () => {
  const decision = A.launch({ identity: 'runner_one', level: 'run' }, exampleProcess(), approval({ version: '0.9.0' }));
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'approval_other_version');
  assert.strictEqual(decision.approved_version, '0.9.0');
});

test('an approval of another process is refused', () => {
  const decision = A.launch({ identity: 'runner_one', level: 'run' }, exampleProcess(), approval({ process: 'other-process' }));
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'approval_other_process');
});

test('a malformed approval record is refused instead of guessed', () => {
  const decision = A.launch({ identity: 'runner_one', level: 'run' }, exampleProcess(), { process: 'example-process' });
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'bad_approval');
});

test('the run level cannot edit the description at all', () => {
  const decision = A.edit({ identity: 'runner_one', level: 'run', version: '1.0.1' }, exampleProcess(), approval({ version: '1.0.1' }));
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'run_cannot_edit');
  assert.match(decision.reason, /does not change it/);
});

test('an edit that keeps the version is refused', () => {
  const decision = A.edit({ identity: 'owner_placeholder', level: 'author', version: '1.0.0' }, exampleProcess(), approval());
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'version_not_new');
  assert.match(decision.reason, /cannot be told apart from the approved one/);
});

test('a new version with its own approval may be edited, and the previous version is kept', () => {
  const decision = A.edit({ identity: 'owner_placeholder', level: 'author', version: '1.0.1' }, exampleProcess(), approval({ version: '1.0.1' }));
  assert.strictEqual(decision.allow, true);
  assert.strictEqual(decision.code, 'allowed');
  assert.strictEqual(decision.version, '1.0.1');
  assert.strictEqual(decision.previous_version, '1.0.0');
  assert.strictEqual(decision.approved_by, 'owner_placeholder');
});

test('a new version without its own approval is refused', () => {
  const decision = A.edit({ identity: 'owner_placeholder', level: 'author', version: '1.0.1' }, exampleProcess(), approval());
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'approval_other_version');
});

test('an edit request without a usable new version is refused', () => {
  const decision = A.edit({ identity: 'owner_placeholder', level: 'author' }, exampleProcess(), approval());
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'bad_version');
});

test('the decisions are pure: same input twice gives the same answer and no clock', () => {
  const first = A.launch({ identity: 'runner_one', level: 'run' }, exampleProcess(), approval());
  const second = A.launch({ identity: 'runner_one', level: 'run' }, exampleProcess(), approval());
  assert.deepStrictEqual(first, second);
  assert.strictEqual(Object.prototype.hasOwnProperty.call(first, 'ts'), false);
  const source = fs.readFileSync(path.join(REPO, 'tools', 'process-approval.js'), 'utf8');
  assert.strictEqual(source.indexOf('new Date'), -1);
  assert.strictEqual(source.indexOf("require('fs')"), -1);
});
