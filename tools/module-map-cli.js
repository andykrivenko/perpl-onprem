'use strict';
// Command line wrapper for the module map (КОНТУР 2.0.0, artifact 7, principle 17).
// The module tools/module-map.js stays a library: it returns a result and never
// decides the fate of a process. The gate needs the opposite property: a change
// that leaves a product file without a description must stop, so this wrapper
// turns a failed check into a non-zero exit code. A refusal that leaves the exit
// code at zero is not a refusal.
//
// Usage:
//   node tools/module-map-cli.js [--root DIR]        check the map
//   node tools/module-map-cli.js [--root DIR] --write rebuild docs/module-map.md
const path = require('path');
const map = require('./module-map.js');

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
  const result = opts.write ? map.write({ root: opts.root }) : map.verify({ root: opts.root });
  if (result.ok) {
    process.stdout.write('module-map: ok, files ' + result.counts.files
      + ', described ' + result.counts.described + '\n');
    return 0;
  }
  process.stderr.write('module-map: refused, files ' + result.counts.files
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
