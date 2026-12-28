'use strict';
// Tests for tools/process-verify.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const V = require('./process-verify.js');

const REPO = path.join(__dirname, '..');

function exampleDescription() {
  const registry = JSON.parse(fs.readFileSync(path.join(REPO, 'config', 'process.example.json'), 'utf8'));
  return registry.processes[0];
}

function deployment(over) {
  return Object.assign({ name: 'example-process', version: '1.0.0' }, over || {});
}

test('example description equals its deployment version and is allowed', () => {
  const decision = V.verify(exampleDescription(), deployment());
  assert.strictEqual(decision.allow, true);
  assert.strictEqual(decision.code, 'allowed');
  assert.strictEqual(decision.process, 'example-process');
  assert.strictEqual(decision.version, '1.0.0');
  assert.strictEqual(decision.deployment, 'example-process');
  assert.strictEqual(decision.steps, 3);
  assert.match(decision.reason, /equals deployment example-process version 1\.0\.0/);
});

test('a version mismatch is refused and both versions are named', () => {
  const decision = V.verify(exampleDescription(), deployment({ version: '1.0.1' }));
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'version_mismatch');
  assert.match(decision.reason, /is version 1\.0\.0/);
  assert.match(decision.reason, /is version 1\.0\.1/);
  assert.strictEqual(decision.deployment_version, '1.0.1');
});

test('a deployment without a version is refused, not guessed', () => {
  const decision = V.verify(exampleDescription(), { name: 'example-process' });
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'no_deployment_version');
  assert.match(decision.reason, /nothing to compare/);
});

test('a deployment version that is not numeric and dotted is refused', () => {
  const decision = V.verify(exampleDescription(), deployment({ version: 'v1' }));
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'bad_deployment_version');
});

test('a deployment record without a name or not an object is refused', () => {
  assert.strictEqual(V.verify(exampleDescription(), { version: '1.0.0' }).code, 'bad_deployment');
  assert.strictEqual(V.verify(exampleDescription(), null).code, 'bad_deployment');
  assert.strictEqual(V.verify(exampleDescription(), []).code, 'bad_deployment');
});

test('a description that is not an object is refused', () => {
  assert.strictEqual(V.verify(null, deployment()).code, 'bad_description');
  assert.strictEqual(V.verify('process', deployment()).code, 'bad_description');
  assert.strictEqual(V.verify([], deployment()).code, 'bad_description');
});

test('a description without a usable identifier or without steps is refused', () => {
  const noId = exampleDescription();
  delete noId.id;
  assert.strictEqual(V.verify(noId, deployment()).code, 'bad_description');
  const noSteps = exampleDescription();
  noSteps.steps = [];
  assert.strictEqual(V.verify(noSteps, deployment()).code, 'bad_description');
});

test('a description without a numeric dotted version is refused', () => {
  const description = exampleDescription();
  description.version = 'one';
  const decision = V.verify(description, deployment());
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'bad_version');
});

test('repeated step identifiers are refused even when the versions are equal', () => {
  const description = exampleDescription();
  description.steps[2].id = description.steps[1].id;
  const decision = V.verify(description, deployment());
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'duplicate_step_id');
  assert.deepStrictEqual(decision.steps, [description.steps[1].id]);
  assert.match(decision.reason, /cannot tell these steps apart/);
});

test('duplicateStepIds reports each repeat once and does not mutate the input', () => {
  const description = {
    steps: [{ id: 'step-one' }, { id: 'step-two' }, { id: 'step-one' }, { id: 'step-one' }, { id: 'step-two' }]
  };
  const before = JSON.parse(JSON.stringify(description));
  assert.deepStrictEqual(V.duplicateStepIds(description), ['step-one', 'step-two']);
  assert.deepStrictEqual(description, before);
  assert.deepStrictEqual(V.duplicateStepIds(exampleDescription()), []);
  assert.deepStrictEqual(V.duplicateStepIds(null), []);
});

test('versions are compared as written, 1.0 is not 1.0.0', () => {
  const description = exampleDescription();
  description.version = '1.0';
  const decision = V.verify(description, deployment({ version: '1.0.0' }));
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'version_mismatch');
});

test('the decision is pure: same input twice gives the same answer and no clock', () => {
  const first = V.verify(exampleDescription(), deployment());
  const second = V.verify(exampleDescription(), deployment());
  assert.deepStrictEqual(first, second);
  assert.strictEqual(Object.prototype.hasOwnProperty.call(first, 'ts'), false);
  const source = fs.readFileSync(path.join(REPO, 'tools', 'process-verify.js'), 'utf8');
  assert.strictEqual(source.indexOf('new Date'), -1);
  assert.strictEqual(source.indexOf("require('fs')"), -1);
});
