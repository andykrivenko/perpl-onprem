'use strict';
// Process step guard: the deterministic step rule, decided outside the model.
// A calculation or a formal check is executed by code or by an IT system
// operation; the value model is refused for those kinds. The schema already
// breaks such a description at validation time, and this guard is the second
// line: it refuses the same thing for a caller that brings steps without
// running the schema first, so the rule holds on the path that launches a run
// and not only on the path that saves a description.
// Pure decision logic: no file system, no clock, no environment.
const STEP_KINDS = ['calculation', 'formal_check', 'regular'];
const EXECUTIONS = ['code', 'it_system', 'model'];
const DETERMINISTIC_KINDS = ['calculation', 'formal_check'];
const ID_RE = /^[a-z0-9][a-z0-9-]{2,63}$/;

function refuse(code, reason, extra) {
  return Object.assign({ allow: false, code: code, reason: reason }, extra || {});
}

// checkStep() reports every problem of one step. An unknown kind or execution
// is a problem, not a pass: a value outside the closed sets cannot be told to
// be deterministic or not, and guessing would be worse than refusing.
function checkStep(step, index) {
  const problems = [];
  const where = 'step ' + (typeof index === 'number' ? String(index) : '?');
  if (!step || typeof step !== 'object' || Array.isArray(step)) {
    return [where + ' is not an object'];
  }
  const id = typeof step.id === 'string' ? step.id : '';
  if (!id || !ID_RE.test(id)) {
    problems.push(where + ' carries no usable identifier');
  }
  const label = id || where;
  if (STEP_KINDS.indexOf(step.kind) < 0) {
    problems.push('step ' + label + ' has no known kind: ' + String(step.kind));
  }
  if (EXECUTIONS.indexOf(step.execution) < 0) {
    problems.push('step ' + label + ' has no known execution: ' + String(step.execution));
  }
  if (DETERMINISTIC_KINDS.indexOf(step.kind) >= 0 && step.execution === 'model') {
    problems.push('step ' + label + ' is a ' + step.kind + ' executed by a model');
  }
  return problems;
}

// decideSteps() is the guard decision for a whole description. The rule has its
// own code so that a refusal by the deterministic rule is never mixed up with a
// malformed step: the first is a policy answer, the second is a broken record.
function decideSteps(process) {
  if (!process || typeof process !== 'object' || Array.isArray(process)) {
    return refuse('bad_process', 'process description is not an object: refusing instead of passing silently');
  }
  const processId = typeof process.id === 'string' ? process.id : '';
  if (!Array.isArray(process.steps) || process.steps.length === 0) {
    return refuse('bad_process', 'process ' + processId + ' carries no steps', { process: processId });
  }
  const structural = [];
  const rule = [];
  for (let i = 0; i < process.steps.length; i += 1) {
    const problems = checkStep(process.steps[i], i);
    for (const problem of problems) {
      if (problem.indexOf('executed by a model') >= 0) { rule.push(problem); } else { structural.push(problem); }
    }
  }
  if (structural.length > 0) {
    return refuse('bad_step', 'process ' + processId + ' carries unusable steps: ' + structural.join('; '), { process: processId });
  }
  if (rule.length > 0) {
    return refuse(
      'model_on_deterministic_step',
      'process ' + processId + ' lets a model execute a deterministic step: ' + rule.join('; ') +
        '; a calculation and a formal check are executed by code or by an IT system operation, whatever the model temperature',
      { process: processId }
    );
  }
  return {
    allow: true,
    code: 'allowed',
    reason: 'process ' + processId + ' keeps deterministic steps out of the model in all ' + String(process.steps.length) + ' steps',
    process: processId,
    steps: process.steps.length
  };
}

module.exports = {
  STEP_KINDS,
  EXECUTIONS,
  DETERMINISTIC_KINDS,
  checkStep,
  decideSteps
};
