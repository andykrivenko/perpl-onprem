'use strict';
// Command line wrapper for the stack documents check (plan stage 7.7, step 5).
// The module docs-registry-check.js stays a library: it returns a result and
// never decides the fate of a process. The gate needs the opposite property: a
// release must stop, so this wrapper turns a failed check into a non-zero exit
// code. The plan says a release without a changelog entry is refused, and a
// refusal that leaves the exit code at zero is not a refusal.
//
// Usage:
//   node tools/docs-registry-check-cli.js [--root DIR] [--registry FILE]
//        [--catalog DIR] [--links FILE] [--allow NAME]...
// Every option repeats safely; --allow names a file in the catalog that is code
// rather than a document and therefore stays outside the registry.
const path = require('path');
const check = require('./docs-registry-check.js');

function parseArgs(argv) {
  const opts = { root: '.', registry: null, catalog: null, links: null, allow: [] };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    const next = argv[i + 1];
    if (arg === '--root' && next) { opts.root = next; i += 1; }
    else if (arg === '--registry' && next) { opts.registry = next; i += 1; }
    else if (arg === '--catalog' && next) { opts.catalog = next; i += 1; }
    else if (arg === '--links' && next) { opts.links = next; i += 1; }
    else if (arg === '--allow' && next) { opts.allow.push(next); i += 1; }
  }
  if (!opts.registry) { opts.registry = path.join(opts.root, 'docs', 'perpl-docs-registry.json'); }
  if (!opts.catalog) { opts.catalog = path.dirname(opts.registry); }
  return opts;
}

function main(argv) {
  const opts = parseArgs(argv);
  const result = check.verify({
    root: opts.root,
    registryPath: opts.registry,
    catalogDir: opts.catalog,
    linksPath: opts.links || undefined,
    allowUnregistered: opts.allow
  });
  if (result.ok) {
    process.stdout.write('docs-registry: ok, documents ' + result.counts.documents + '\n');
    return 0;
  }
  process.stderr.write('docs-registry: refused, documents ' + result.counts.documents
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
