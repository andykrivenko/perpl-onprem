'use strict';
// Command line wrapper for the live address gate (П9). The library
// tools/netaddr-scan.js returns a result and never decides the fate of a process;
// the gate needs the opposite property, so this wrapper turns a failed check into
// a non-zero exit code. A refusal that leaves the exit code at zero is not a
// refusal.
//
// Usage:
//   node tools/netaddr-scan-cli.js [--root DIR]        check the tree and the whitelist
const scan = require('./netaddr-scan.js');

function parseArgs(argv) {
  const opts = { root: '.' };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    const next = argv[i + 1];
    if (arg === '--root' && next) { opts.root = next; i += 1; }
  }
  return opts;
}

function main(argv) {
  const opts = parseArgs(argv);
  const result = scan.verify({ root: opts.root });
  if (result.ok) {
    process.stdout.write('netaddr-scan: ok, files ' + result.counts.files
      + ', findings ' + result.counts.findings
      + ', listed ' + result.counts.listed + '\n');
    return 0;
  }
  process.stderr.write('netaddr-scan: refused, files ' + result.counts.files
    + ', findings ' + result.counts.findings
    + ', defects ' + result.errors.length + '\n');
  result.errors.forEach((e) => {
    process.stderr.write('  ' + e.code + ' ' + e.id + ' ' + e.detail + '\n');
  });
  return 1;
}

if (require.main === module) {
  process.exitCode = main(process.argv.slice(2));
}

module.exports = { parseArgs, main };
