'use strict';
// Process approval and launch: three pure decisions around one approved
// version of a process description.
//   approve()  - the owner approves the description as it stands, at the
//                author level: the levels table gives the author the approval
//                of a process description, and the plan says the owner approves.
//   launch()   - an identity of the run level launches only a description whose
//                version carries an approval for exactly that version.
//   edit()     - the run level has no right to edit at all; an edit needs a new
//                version and an approval for that new version, otherwise a
//                changed description would pass as the approved one.
// No file system, no clock, no environment: the caller supplies the identities,
// the description, the approval record and the moment when it stores one.
const { LEVELS } = require('./bridge-policy');

const ID_RE = /^[a-z0-9][a-z0-9-]{2,63}$/;
const OWNER_RE = /^[a-z][a-z0-9_-]{1,31}$/;
const VERSION_RE = /^[0-9]+(\.[0-9]+){0,2}$/;

function refuse(code, reason, extra) {
  return Object.assign({ allow: false, code: code, reason: reason }, extra || {});
}

// checkProcess() is the shared precondition of all three decisions: a
// description without a usable identifier, owner and version cannot be
// approved, launched or edited, and guessing one of them would be worse.
function checkProcess(process) {
  if (!process || typeof process !== 'object' || Array.isArray(process)) {
    return refuse('bad_process', 'process description is not an object: refusing instead of passing silently');
  }
  const id = typeof process.id === 'string' ? process.id : '';
  if (!id || !ID_RE.test(id)) {
    return refuse('bad_process', 'process description carries no usable identifier');
  }
  if (typeof process.owner !== 'string' || !OWNER_RE.test(process.owner)) {
    return refuse('bad_process', 'process ' + id + ' carries no usable owner', { process: id });
  }
  if (typeof process.version !== 'string' || !VERSION_RE.test(process.version)) {
    return refuse('bad_process', 'process ' + id + ' carries no numeric dotted version', { process: id });
  }
  return null;
}

function readIdentity(request, process) {
  const req = request || {};
  const processId = process && typeof process.id === 'string' ? process.id : '';
  const identity = typeof req.identity === 'string' ? req.identity : '';
  if (!identity || !OWNER_RE.test(identity)) {
    return { error: refuse('bad_identity', 'the request names no usable identity', { process: processId }) };
  }
  if (LEVELS.indexOf(req.level) < 0) {
    return { error: refuse('bad_level', 'identity ' + identity + ' comes with no valid level', { process: processId, identity: identity }) };
  }
  return { identity: identity, level: req.level };
}

// approve() lets the owner approve the description as it stands. A request for
// another version than the one in the description is refused: an approval of a
// version nobody holds is not an approval of this process.
function approve(request, process, at) {
  const bad = checkProcess(process);
  if (bad) { return bad; }
  const who = readIdentity(request, process);
  if (who.error) { return who.error; }
  const base = { process: process.id, identity: who.identity, level: who.level };
  if (who.level !== 'author') {
    return refuse('not_author_level', 'identity ' + who.identity + ' is not at the author level: the approval of a process description belongs to the author level', base);
  }
  if (who.identity !== process.owner) {
    return refuse('not_owner', 'identity ' + who.identity + ' is not the owner of process ' + process.id + ': the owner approves its description', base);
  }
  const version = request && typeof request.version === 'string' ? request.version : '';
  if (!version || !VERSION_RE.test(version)) {
    return refuse('bad_version', 'the approval names no numeric dotted version', base);
  }
  if (version !== process.version) {
    return refuse(
      'version_not_current',
      'approval names version ' + version + ' while process ' + process.id + ' is version ' + process.version,
      Object.assign({}, base, { version: version })
    );
  }
  if (typeof at !== 'string' || at.length === 0) {
    return refuse('bad_time', 'the approval carries no moment: the caller supplies it, the clock is not read here', Object.assign({}, base, { version: version }));
  }
  return {
    allow: true,
    code: 'approved',
    reason: 'owner ' + who.identity + ' approved process ' + process.id + ' version ' + version,
    process: process.id,
    version: version,
    approved_by: who.identity,
    approved_at: at
  };
}

function checkApproval(approval, process) {
  const base = { process: process.id, version: process.version };
  if (!approval || typeof approval !== 'object' || Array.isArray(approval)) {
    return refuse('no_approval', 'process ' + process.id + ' version ' + process.version + ' carries no approval: an unapproved description is not launched', base);
  }
  if (typeof approval.process !== 'string' || typeof approval.version !== 'string' || typeof approval.approved_by !== 'string') {
    return refuse('bad_approval', 'the approval record is malformed: refusing instead of guessing what it approved', base);
  }
  if (approval.process !== process.id) {
    return refuse(
      'approval_other_process',
      'the approval belongs to process ' + approval.process + ', not to ' + process.id,
      Object.assign({}, base, { approved_process: approval.process })
    );
  }
  if (approval.version !== process.version) {
    return refuse(
      'approval_other_version',
      'the approval covers version ' + approval.version + ' while the description is version ' + process.version + ': a changed description has no approval',
      Object.assign({}, base, { approved_version: approval.version })
    );
  }
  return null;
}

// launch() is the run level: it starts an approved version and nothing else.
function launch(request, process, approval) {
  const bad = checkProcess(process);
  if (bad) { return bad; }
  const who = readIdentity(request, process);
  if (who.error) { return who.error; }
  const base = { process: process.id, identity: who.identity, level: who.level, version: process.version };
  if (who.level !== 'run') {
    return refuse('not_run_level', 'identity ' + who.identity + ' is not at the run level: a run is started by the run level', base);
  }
  const missing = checkApproval(approval, process);
  if (missing) { return missing; }
  return {
    allow: true,
    code: 'allowed',
    reason: 'process ' + process.id + ' version ' + process.version + ' is approved by ' + approval.approved_by + ' and started by ' + who.identity,
    process: process.id,
    version: process.version,
    approved_by: approval.approved_by,
    launched_by: who.identity
  };
}

// edit() refuses the run level outright, as the levels table does, and lets a
// change through only as a new version with its own approval.
function edit(request, process, approval) {
  const bad = checkProcess(process);
  if (bad) { return bad; }
  const who = readIdentity(request, process);
  if (who.error) { return who.error; }
  const base = { process: process.id, identity: who.identity, level: who.level };
  if (who.level === 'run') {
    return refuse('run_cannot_edit', 'identity ' + who.identity + ' is at the run level: the run level starts an approved process and does not change it', base);
  }
  if (who.identity !== process.owner) {
    return refuse('not_owner', 'identity ' + who.identity + ' is not the owner of process ' + process.id + ': the owner changes its description', base);
  }
  const version = request && typeof request.version === 'string' ? request.version : '';
  if (!version || !VERSION_RE.test(version)) {
    return refuse('bad_version', 'the edit names no numeric dotted new version', Object.assign({}, base, { version: process.version }));
  }
  if (version === process.version) {
    return refuse(
      'version_not_new',
      'the edit keeps version ' + version + ': without a new version a changed description cannot be told apart from the approved one',
      Object.assign({}, base, { version: version })
    );
  }
  const target = { id: process.id, version: version };
  const missing = checkApproval(approval, target);
  if (missing) { return missing; }
  return {
    allow: true,
    code: 'allowed',
    reason: 'owner ' + who.identity + ' changes process ' + process.id + ' to version ' + version + ', approved by ' + approval.approved_by,
    process: process.id,
    version: version,
    previous_version: process.version,
    approved_by: approval.approved_by,
    changed_by: who.identity
  };
}

module.exports = {
  VERSION_RE,
  checkProcess,
  approve,
  launch,
  edit
};
