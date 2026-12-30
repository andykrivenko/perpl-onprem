'use strict';
// Command line wrapper for the approval gate of the process catalog (plan stage
// 7.5). The module process-approval-gate.js stays a library: it returns a result
// and never decides the fate of a process. The gate needs the opposite property:
// a description without an approval of its own version must stop the change, so
// this wrapper turns a failed check into a non-zero exit code. A refusal that
// leaves the exit code at zero is not a refusal.
//
// Usage:
//   node tools/process-approval-gate-cli.js [--root DIR] [--catalog FILE]
//        [--approvals FILE]
// Defaults: the catalog config/process.example.json and the approvals file
// config/process-approvals.example.json under the root, the same pair the tests
// read. Every option repeats safely.
const path = require('path');
const gate = require('./process-approval-gate.js');

function parseArgs(argv) {
  const opts = { root: '.', catalog: null, approvals: null };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    const next = argv[i + 1];
    if (arg === '--root' && next) { opts.root = next; i += 1; }
    else if (arg === '--catalog' && next) { opts.catalog = next; i += 1; }
    else if (arg === '--approvals' && next) { opts.approvals = next; i += 1; }
  }
  if (!opts.catalog) { opts.catalog = path.join(opts.root, gate.DEFAULT_CATALOG); }
  if (!opts.approvals) { opts.approvals = path.join(opts.root, gate.DEFAULT_APPROVALS); }
  return opts;
}

function main(argv) {
  const opts = parseArgs(argv);
  const result = gate.verify({
    catalogPath: opts.catalog,
    approvalsPath: opts.approvals
  });
  if (result.ok) {
    process.stdout.write('process-approval-gate: ok, processes ' + result.counts.processes
      + ', approvals ' + result.counts.approvals + ', approved ' + result.counts.approved + '\n');
    return 0;
  }
  process.stderr.write('process-approval-gate: refused, processes ' + result.counts.processes
    + ', approvals ' + result.counts.approvals + ', defects ' + result.errors.length + '\n');
  result.errors.forEach((e) => {
    process.stderr.write('  ' + e.code + ' ' + e.id + ' ' + e.detail + '\n');
  });
  return 1;
}

if (require.main === module) {
  process.exitCode = main(process.argv.slice(2));
}

module.exports = { parseArgs, main };
