'use strict';
// Tests for tools/process-approval-gate.js. Run: node --test tools/
// Every case builds its own tree in a temporary directory except the two that
// read the repository pair on purpose: the gate must be shown green on the real
// catalog and approvals files, otherwise a red gate would be discovered only in
// CI. The binding cases are the ones that matter most: a record of another
// version, of an identity that is not the owner and without a moment must turn
// the gate red with the code of process-approval.js, which proves the gate asks
// the library instead of re-implementing the decision.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const G = require('./process-approval-gate.js');

const REPO = path.join(__dirname, '..');

function exampleProcess(over) {
  const catalog = JSON.parse(fs.readFileSync(path.join(REPO, 'config', 'process.example.json'), 'utf8'));
  return Object.assign(catalog.processes[0], over || {});
}

function approval(over) {
  return Object.assign(
    { process: 'example-process', version: '1.0.0', approved_by: 'owner_placeholder', approved_at: 'example approval moment' },
    over || {}
  );
}

function makeTree(catalog, approvals) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'process-gate-'));
  const dir = path.join(root, 'config');
  fs.mkdirSync(dir);
  const catalogPath = path.join(dir, 'process.example.json');
  const approvalsPath = path.join(dir, 'process-approvals.example.json');
  if (catalog !== null) {
    const body = typeof catalog === 'string' ? catalog : JSON.stringify(catalog, null, 2) + '\n';
    fs.writeFileSync(catalogPath, body);
  }
  if (approvals !== null) {
    const body = typeof approvals === 'string' ? approvals : JSON.stringify(approvals, null, 2) + '\n';
    fs.writeFileSync(approvalsPath, body);
  }
  return { root: root, catalogPath: catalogPath, approvalsPath: approvalsPath };
}

function catalogOf(processes) {
  return { version: 1, processes: processes };
}

function approvalsOf(records) {
  return { version: 1, approvals: records };
}

function codes(result) {
  return result.errors.map((e) => e.code);
}

test('the repository catalog and approvals pair passes the gate', () => {
  const result = G.verify({ root: REPO });
  assert.deepStrictEqual(codes(result), []);
  assert.strictEqual(result.ok, true);
  assert.strictEqual(result.counts.processes, 1);
  assert.strictEqual(result.counts.approvals, 1);
  assert.strictEqual(result.counts.approved, 1);
});

test('a description without an approval is refused by code no_approval', () => {
  const tree = makeTree(catalogOf([exampleProcess()]), approvalsOf([]));
  const result = G.verify(tree);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['no_approval']);
  assert.match(result.errors[0].detail, /carries no approval/);
  assert.strictEqual(result.counts.approved, 0);
});

test('an approval of another version is refused with the library code and reason', () => {
  const tree = makeTree(catalogOf([exampleProcess()]), approvalsOf([approval({ version: '2.0.0' })]));
  const result = G.verify(tree);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['version_not_current']);
  assert.match(result.errors[0].detail, /approval names version 2\.0\.0 while process example-process is version 1\.0\.0/);
});

test('an approval by somebody who is not the owner is refused with the library code', () => {
  const tree = makeTree(catalogOf([exampleProcess()]), approvalsOf([approval({ approved_by: 'other_author' })]));
  const result = G.verify(tree);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['not_owner']);
  assert.match(result.errors[0].detail, /is not the owner of process example-process/);
});

test('an approval without a moment is refused, and the clock is not read here', () => {
  const tree = makeTree(catalogOf([exampleProcess()]), approvalsOf([approval({ approved_at: undefined })]));
  const result = G.verify(tree);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['bad_time']);
  assert.match(result.errors[0].detail, /the clock is not read here/);
});

test('two approvals of one process are refused: exactly one is required', () => {
  const tree = makeTree(catalogOf([exampleProcess()]), approvalsOf([approval(), approval({ approved_by: 'second_author' })]));
  const result = G.verify(tree);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['duplicate_approval']);
  assert.match(result.errors[0].detail, /exactly one is required/);
  assert.strictEqual(result.counts.approved, 0);
});

test('an approval of a process the catalog does not describe is refused by orphan_approval', () => {
  const tree = makeTree(catalogOf([exampleProcess()]), approvalsOf([approval(), approval({ process: 'missing-process' })]));
  const result = G.verify(tree);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['orphan_approval']);
  assert.strictEqual(result.errors[0].id, 'missing-process');
  assert.strictEqual(result.counts.approved, 1);
});

test('a broken approval record is a defect, not a pass', () => {
  const tree = makeTree(catalogOf([exampleProcess()]), approvalsOf(['approved', { version: '1.0.0' }]));
  const result = G.verify(tree);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['bad_approval', 'bad_approval', 'no_approval']);
});

test('a description the library refuses is reported with the library code', () => {
  const broken = exampleProcess();
  broken.version = 'one';
  const tree = makeTree(catalogOf([broken]), approvalsOf([]));
  const result = G.verify(tree);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['bad_process']);
  assert.match(result.errors[0].detail, /carries no numeric dotted version/);
});

test('an empty catalog is refused instead of passing while checking nothing', () => {
  const tree = makeTree(catalogOf([]), approvalsOf([]));
  const result = G.verify(tree);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['empty_catalog']);
});

test('a catalog without a processes array is refused', () => {
  const tree = makeTree({ version: 1 }, approvalsOf([]));
  const result = G.verify(tree);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['bad_catalog']);
});

test('an approvals file without an approvals array is refused', () => {
  const tree = makeTree(catalogOf([exampleProcess()]), { version: 1 });
  const result = G.verify(tree);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['bad_approvals']);
});

test('a missing catalog and a missing approvals file are defects, not empty sets', () => {
  const missingCatalog = makeTree(null, approvalsOf([approval()]));
  const first = G.verify(missingCatalog);
  assert.strictEqual(first.ok, false);
  assert.deepStrictEqual(codes(first), ['unreadable_catalog']);

  const missingApprovals = makeTree(catalogOf([exampleProcess()]), null);
  const second = G.verify(missingApprovals);
  assert.strictEqual(second.ok, false);
  assert.deepStrictEqual(codes(second), ['unreadable_approvals']);
});

test('a file that is not JSON is unreadable, not a pass', () => {
  const tree = makeTree('not json at all', approvalsOf([approval()]));
  const result = G.verify(tree);
  assert.strictEqual(result.ok, false);
  assert.deepStrictEqual(codes(result), ['unreadable_catalog']);
});

test('the gate reads its inputs and does not change them', () => {
  const catalog = catalogOf([exampleProcess()]);
  const approvals = approvalsOf([approval()]);
  const tree = makeTree(catalog, approvals);
  const before = [fs.readFileSync(tree.catalogPath, 'utf8'), fs.readFileSync(tree.approvalsPath, 'utf8')];
  const result = G.verify(tree);
  assert.strictEqual(result.ok, true);
  const after = [fs.readFileSync(tree.catalogPath, 'utf8'), fs.readFileSync(tree.approvalsPath, 'utf8')];
  assert.deepStrictEqual(after, before);
  assert.deepStrictEqual(catalog, catalogOf([exampleProcess()]));
  assert.deepStrictEqual(approvals, approvalsOf([approval()]));
});

test('the gate names the files it read and counts every record once', () => {
  const tree = makeTree(catalogOf([exampleProcess(), exampleProcess({ id: 'second-process', version: '2.0.0' })]), approvalsOf([
    approval(),
    approval({ process: 'second-process', version: '2.0.0' })
  ]));
  const result = G.verify(tree);
  assert.strictEqual(result.ok, true);
  assert.strictEqual(result.counts.processes, 2);
  assert.strictEqual(result.counts.approvals, 2);
  assert.strictEqual(result.counts.approved, 2);
  assert.strictEqual(result.catalog, tree.catalogPath);
  assert.strictEqual(result.approvals, tree.approvalsPath);
});
