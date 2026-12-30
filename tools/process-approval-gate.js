'use strict';
// Approval gate of the process catalog (plan stage 7.5). The library
// process-approval.js decides three pure questions, but until this gate it had
// no caller in production: its own test was the only caller, so the approval it
// decides never stood on the way of anything. This gate is that caller.
//
// The rule it holds: every process description in the catalog carries exactly
// one approval naming exactly its own version. The decision about whether an
// approval record really covers a version is not re-implemented here — the gate
// asks approve() of process-approval.js, taking the identity, the version and
// the moment out of the record itself, and reports the code and the reason the
// library returns. That is the binding: an owner mismatch, an approval of
// another version or an approval without a moment turns the gate red with the
// library code, not with a code of ours.
//
// What the gate does not do: it does not validate the shape of a description
// against config/process-schema.json, that is the python tests of stage 7.5, and
// it does not read the clock or touch the network. It reads two files and
// returns a result; the exit code belongs to the command line wrapper.
//
// A missing record is never a pass: a process without an approval is a defect, a
// catalog that cannot be read is a defect, and an approvals file that cannot be
// read is a defect too, not an absence of defects.
const fs = require('fs');
const path = require('path');

const APPROVAL = require('./process-approval.js');

const DEFAULT_CATALOG = path.join('config', 'process.example.json');
const DEFAULT_APPROVALS = path.join('config', 'process-approvals.example.json');

function problem(code, id, detail) {
  return { code: code, id: id, detail: detail || '' };
}

function readJson(filePath, unreadableCode) {
  let raw;
  try {
    raw = fs.readFileSync(filePath, 'utf8');
  } catch (e) {
    return { error: problem(unreadableCode, filePath, e.message) };
  }
  try {
    return { value: JSON.parse(raw) };
  } catch (e) {
    return { error: problem(unreadableCode, filePath, 'not valid JSON: ' + e.message) };
  }
}

// The catalog is the set of process descriptions, the shape of one record is
// held by the schema. Here only the container matters: without an array of
// descriptions there is nothing to check, and an empty array would make the gate
// green while it checked nothing at all, so both are defects.
function readCatalog(filePath) {
  const read = readJson(filePath, 'unreadable_catalog');
  if (read.error) { return read; }
  const catalog = read.value;
  if (!catalog || typeof catalog !== 'object' || Array.isArray(catalog) || !Array.isArray(catalog.processes)) {
    return { error: problem('bad_catalog', filePath, 'the catalog carries no processes array: refusing instead of checking nothing') };
  }
  if (catalog.processes.length === 0) {
    return { error: problem('empty_catalog', filePath, 'the catalog lists no processes: an empty catalog is not a checked catalog') };
  }
  return { value: catalog };
}

// An approvals file without an approvals array is a broken record, not an empty
// one: treating it as "nothing approved" would report a defect per process and
// hide the real cause.
function readApprovals(filePath) {
  const read = readJson(filePath, 'unreadable_approvals');
  if (read.error) { return read; }
  const approvals = read.value;
  if (!approvals || typeof approvals !== 'object' || Array.isArray(approvals) || !Array.isArray(approvals.approvals)) {
    return { error: problem('bad_approvals', filePath, 'the approvals file carries no approvals array: refusing instead of reading it as nothing approved') };
  }
  return { value: approvals };
}

function usableRecords(records, errors) {
  const usable = [];
  records.forEach((record, index) => {
    if (!record || typeof record !== 'object' || Array.isArray(record)) {
      errors.push(problem('bad_approval', String(index), 'the approval record is not an object: refusing instead of guessing what it approved'));
      return;
    }
    if (typeof record.process !== 'string' || record.process.length === 0) {
      errors.push(problem('bad_approval', String(index), 'the approval record names no process: refusing instead of guessing what it approved'));
      return;
    }
    usable.push(record);
  });
  return usable;
}

function verify(options) {
  const opts = options || {};
  const root = opts.root || '.';
  const catalogPath = opts.catalogPath || path.join(root, DEFAULT_CATALOG);
  const approvalsPath = opts.approvalsPath || path.join(root, DEFAULT_APPROVALS);
  const errors = [];
  const counts = { processes: 0, approvals: 0, approved: 0 };

  const catalog = readCatalog(catalogPath);
  const approvals = readApprovals(approvalsPath);
  if (catalog.error) { errors.push(catalog.error); }
  if (approvals.error) { errors.push(approvals.error); }
  if (catalog.error || approvals.error) {
    return { ok: false, counts: counts, errors: errors, catalog: catalogPath, approvals: approvalsPath };
  }

  counts.processes = catalog.value.processes.length;
  counts.approvals = approvals.value.approvals.length;
  const records = usableRecords(approvals.value.approvals, errors);

  const described = [];
  catalog.value.processes.forEach((process, index) => {
    const id = process && typeof process.id === 'string' && process.id.length > 0 ? process.id : String(index);
    if (process && typeof process.id === 'string' && process.id.length > 0) { described.push(process.id); }
    const bad = APPROVAL.checkProcess(process);
    if (bad) {
      errors.push(problem(bad.code, id, bad.reason));
      return;
    }
    const mine = records.filter((record) => record.process === process.id);
    if (mine.length === 0) {
      errors.push(problem('no_approval', id, 'process ' + process.id + ' version ' + process.version + ' carries no approval: a description goes nowhere without an approval of its own version'));
      return;
    }
    if (mine.length > 1) {
      errors.push(problem('duplicate_approval', id, mine.length + ' approvals name process ' + process.id + ': exactly one is required, otherwise an old record decides instead of the one in force'));
      return;
    }
    const record = mine[0];
    // The decision comes from the library: approve() takes the identity, the
    // version and the moment out of the record and holds the rule that the owner
    // at the author level approves the description as it stands. A record of
    // another version, of an identity that is not the owner, or without a moment
    // is refused here with the library code and reason.
    const decision = APPROVAL.approve(
      { identity: record.approved_by, level: 'author', version: record.version },
      process,
      record.approved_at
    );
    if (!decision.allow) {
      errors.push(problem(decision.code, id, decision.reason));
      return;
    }
    counts.approved += 1;
  });

  // An approval of a process the catalog does not describe is a record of
  // something that no longer exists or never did: the schema says a process that
  // is not listed is not described and cannot be approved.
  records.forEach((record) => {
    if (described.indexOf(record.process) < 0) {
      errors.push(problem('orphan_approval', record.process, 'the approval names process ' + record.process + ', which the catalog does not describe: an approval of an undescribed process is a defect, not a spare record'));
    }
  });

  return { ok: errors.length === 0, counts: counts, errors: errors, catalog: catalogPath, approvals: approvalsPath };
}

module.exports = {
  DEFAULT_CATALOG,
  DEFAULT_APPROVALS,
  problem,
  verify
};
