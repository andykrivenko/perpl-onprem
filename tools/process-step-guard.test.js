'use strict';
// Tests for tools/process-step-guard.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const G = require('./process-step-guard.js');

const REPO = path.join(__dirname, '..');

function exampleProcess() {
  const registry = JSON.parse(fs.readFileSync(path.join(REPO, 'config', 'process.example.json'), 'utf8'));
  return registry.processes[0];
}

function step(over) {
  return Object.assign({ id: 'step-one', role: 'role_placeholder', tool: null, kind: 'calculation', execution: 'code' }, over || {});
}

test('the example process keeps deterministic steps out of the model', () => {
  const decision = G.decideSteps(exampleProcess());
  assert.strictEqual(decision.allow, true);
  assert.strictEqual(decision.code, 'allowed');
  assert.strictEqual(decision.process, 'example-process');
  assert.strictEqual(decision.steps, 3);
});

test('a calculation executed by a model is refused by the guard, not only by the schema', () => {
  const process = exampleProcess();
  process.steps[1].execution = 'model';
  const decision = G.decideSteps(process);
  assert.strictEqual(decision.allow, false);
  assert.strictEqual(decision.code, 'model_on_deterministic_step');
  assert.match(decision.reason, /step example-calc is a calculation executed by a model/);
  assert.match(decision.reason, /whatever the model temperature/);
});

test('a formal check executed by a model is refused too', () => {
  const process = exampleProcess();
  process.steps[2].execution = 'model';
  const decision = G.decideSteps(process);
  assert.strictEqual(decision.code, 'model_on_deterministic_step');
  assert.match(decision.reason, /step example-check is a formal_check executed by a model/);
});

test('a calculation executed by code or by an IT system operation passes', () => {
  assert.strictEqual(G.decideSteps({ id: 'p-one', steps: [step({ execution: 'code' })] }).allow, true);
  assert.strictEqual(G.decideSteps({ id: 'p-one', steps: [step({ execution: 'it_system' })] }).allow, true);
});

test('a regular step may be executed by a model', () => {
  const decision = G.decideSteps({ id: 'p-one', steps: [step({ kind: 'regular', execution: 'model' })] });
  assert.strictEqual(decision.allow, true);
});

test('every combination of kind and execution follows the rule', () => {
  const allowed = {
    'calculation|code': true,
    'calculation|it_system': true,
    'calculation|model': false,
    'formal_check|code': true,
    'formal_check|it_system': true,
    'formal_check|model': false,
    'regular|code': true,
    'regular|it_system': true,
    'regular|model': true
  };
  for (const key of Object.keys(allowed)) {
    const parts = key.split('|');
    const decision = G.decideSteps({ id: 'p-one', steps: [step({ kind: parts[0], execution: parts[1] })] });
    assert.strictEqual(decision.allow, allowed[key], key);
  }
});

test('an unknown kind or execution is a broken step, not a pass', () => {
  const badKind = G.decideSteps({ id: 'p-one', steps: [step({ kind: 'guess' })] });
  assert.strictEqual(badKind.allow, false);
  assert.strictEqual(badKind.code, 'bad_step');
  assert.match(badKind.reason, /has no known kind: guess/);
  const badExecution = G.decideSteps({ id: 'p-one', steps: [step({ execution: 'magic' })] });
  assert.strictEqual(badExecution.code, 'bad_step');
  assert.match(badExecution.reason, /has no known execution: magic/);
});

test('a step without a usable identifier or not an object is a broken step', () => {
  assert.strictEqual(G.decideSteps({ id: 'p-one', steps: [step({ id: '' })] }).code, 'bad_step');
  assert.strictEqual(G.decideSteps({ id: 'p-one', steps: [null] }).code, 'bad_step');
  assert.strictEqual(G.decideSteps({ id: 'p-one', steps: 'none' }).code, 'bad_process');
  assert.strictEqual(G.decideSteps(null).code, 'bad_process');
});

test('a broken step is reported before the deterministic rule', () => {
  const process = { id: 'p-one', steps: [step({ id: 'x', kind: 'calculation', execution: 'model' })] };
  const decision = G.decideSteps(process);
  assert.strictEqual(decision.code, 'bad_step');
  assert.match(decision.reason, /carries no usable identifier/);
});

test('only the offending step of several deterministic steps is named', () => {
  const process = {
    id: 'p-one',
    steps: [
      step({ id: 'calc-one', kind: 'calculation', execution: 'code' }),
      step({ id: 'check-one', kind: 'formal_check', execution: 'model' }),
      step({ id: 'calc-two', kind: 'calculation', execution: 'it_system' })
    ]
  };
  const decision = G.decideSteps(process);
  assert.strictEqual(decision.code, 'model_on_deterministic_step');
  assert.match(decision.reason, /check-one/);
  assert.doesNotMatch(decision.reason, /calc-one/);
  assert.doesNotMatch(decision.reason, /calc-two/);
});

test('checkStep reports the model problem for a deterministic step alone', () => {
  const problems = G.checkStep(step({ kind: 'formal_check', execution: 'model' }), 0);
  assert.strictEqual(problems.length, 1);
  assert.match(problems[0], /is a formal_check executed by a model/);
  assert.deepStrictEqual(G.checkStep(step(), 0), []);
});

test('the decision is pure: same input twice gives the same answer and no clock', () => {
  const first = G.decideSteps(exampleProcess());
  const second = G.decideSteps(exampleProcess());
  assert.deepStrictEqual(first, second);
  const source = fs.readFileSync(path.join(REPO, 'tools', 'process-step-guard.js'), 'utf8');
  assert.strictEqual(source.indexOf('new Date'), -1);
  assert.strictEqual(source.indexOf("require('fs')"), -1);
});
