'use strict';
// Command line wrapper for the code-doc links gate (КОНТУР 2.0.0, principle 17).
// The library tools/code-doc-links.js returns a result and never decides the fate
// of a process; the gate needs the opposite property, so this wrapper turns a
// failed check into a non-zero exit code. A refusal that leaves the exit code at
// zero is not a refusal.
//
// Usage:
//   node tools/code-doc-links-cli.js [--root DIR]        check the map
//   node tools/code-doc-links-cli.js [--root DIR] --write rebuild docs/code-doc-links.md
const links = require('./code-doc-links.js');

function parseArgs(argv) {
  const opts = { root: '.', write: false };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    const next = argv[i + 1];
    if (arg === '--root' && next) { opts.root = next; i += 1; }
    else if (arg === '--write') { opts.write = true; }
  }
  return opts;
}

function main(argv) {
  const opts = parseArgs(argv);
  const result = opts.write ? links.write({ root: opts.root }) : links.verify({ root: opts.root });
  if (result.ok) {
    process.stdout.write('code-doc-links: ok, modules ' + result.counts.modules
      + ', linked ' + result.counts.linked
      + ', exceptions ' + result.counts.unlinked
      + ', documents ' + result.counts.documents
      + ', product ' + result.counts.product
      + ', service ' + result.counts.service + '\n');
    return 0;
  }
  process.stderr.write('code-doc-links: refused, modules ' + result.counts.modules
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
