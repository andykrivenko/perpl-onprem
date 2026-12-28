'use strict';
// Process verification: decides whether a process description may be used for a
// run, before anything is launched. Two things are checked here and nothing
// else: the description carries a usable version that equals the version of its
// deployment in the dispatcher, and step identifiers are unique inside the
// process. Uniqueness lives here because draft-07 cannot compare one property
// across array items: uniqueItems compares whole objects. The schema leaves
// that check to this guard on purpose, and the schema test says so.
// Pure decision logic: no file system, no clock, no environment. The caller
// supplies the description and the deployment record read from the dispatcher.
const VERSION_RE = /^[0-9]+(\.[0-9]+){0,2}$/;
const ID_RE = /^[a-z0-9][a-z0-9-]{2,63}$/;

function refuse(code, reason, extra) {
  return Object.assign({ allow: false, code: code, reason: reason }, extra || {});
}

// duplicateStepIds() reports identifiers that occur more than once, in the
// order of their second occurrence. It never mutates the description.
function duplicateStepIds(description) {
  const steps = description && Array.isArray(description.steps) ? description.steps : [];
  const seen = {};
  const repeated = [];
  for (const step of steps) {
    const id = step && typeof step.id === 'string' ? step.id : '';
    if (!id) { continue; }
    if (seen[id]) {
      if (repeated.indexOf(id) < 0) { repeated.push(id); }
      continue;
    }
    seen[id] = true;
  }
  return repeated;
}

// verify() is pure: it compares what it was given and decides. Versions are
// compared as written, without normalisation: 1.0 and 1.0.0 are different
// writings, and treating them as one version would let an edited description
// pass as the approved one.
function verify(description, deployment) {
  if (!description || typeof description !== 'object' || Array.isArray(description)) {
    return refuse('bad_description', 'process description is not an object: refusing instead of passing silently');
  }
  const id = typeof description.id === 'string' ? description.id : '';
  if (!id || !ID_RE.test(id)) {
    return refuse('bad_description', 'process description carries no usable identifier', { process: id });
  }
  if (!Array.isArray(description.steps) || description.steps.length === 0) {
    return refuse('bad_description', 'process ' + id + ' carries no steps', { process: id });
  }
  const repeated = duplicateStepIds(description);
  if (repeated.length > 0) {
    return refuse(
      'duplicate_step_id',
      'process ' + id + ' repeats step identifiers: ' + repeated.join(', ') + '; a run cannot tell these steps apart',
      { process: id, steps: repeated.slice() }
    );
  }
  if (typeof description.version !== 'string' || !VERSION_RE.test(description.version)) {
    return refuse('bad_version', 'process ' + id + ' carries no numeric dotted version', { process: id });
  }
  if (!deployment || typeof deployment !== 'object' || Array.isArray(deployment)) {
    return refuse('bad_deployment', 'deployment record is not an object', { process: id, version: description.version });
  }
  const name = typeof deployment.name === 'string' ? deployment.name : '';
  if (!name) {
    return refuse('bad_deployment', 'deployment record names no deployment', { process: id, version: description.version });
  }
  if (typeof deployment.version !== 'string' || deployment.version.length === 0) {
    return refuse(
      'no_deployment_version',
      'deployment ' + name + ' carries no version: nothing to compare, refusing',
      { process: id, version: description.version, deployment: name }
    );
  }
  if (!VERSION_RE.test(deployment.version)) {
    return refuse(
      'bad_deployment_version',
      'deployment ' + name + ' carries a version that is not numeric and dotted',
      { process: id, version: description.version, deployment: name }
    );
  }
  if (deployment.version !== description.version) {
    return refuse(
      'version_mismatch',
      'description ' + id + ' is version ' + description.version + ' while deployment ' + name +
        ' is version ' + deployment.version + ': the two must be equal',
      { process: id, version: description.version, deployment: name, deployment_version: deployment.version }
    );
  }
  return {
    allow: true,
    code: 'allowed',
    reason: 'description ' + id + ' version ' + description.version + ' equals deployment ' + name + ' version ' + deployment.version,
    process: id,
    version: description.version,
    deployment: name,
    steps: description.steps.length
  };
}

module.exports = {
  VERSION_RE,
  duplicateStepIds,
  verify
};
