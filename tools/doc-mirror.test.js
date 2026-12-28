'use strict';
// Tests for tools/doc-mirror.js. Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const M = require('./doc-mirror.js');

const SESSION = 'session_0001';
const OTHER_SESSION = 'session_9999';

function libraryDoc(over) {
  return Object.assign({
    id: 'doc-one',
    scope: 'library',
    owner: 'andykrivenko',
    session: null,
    source: 'stack',
    version: '1.0.0',
    retention_days: 30,
    access: ['all']
  }, over || {});
}

function sessionDoc(over) {
  return Object.assign({
    id: 'doc-sess',
    scope: 'session',
    owner: 'andykrivenko',
    session: SESSION,
    source: 'stack',
    version: '1.0.0',
    retention_days: 30,
    access: ['andykrivenko']
  }, over || {});
}

function registryOf() {
  return { version: 1, documents: [libraryDoc(), sessionDoc(), libraryDoc({ id: 'doc-two', access: ['reader_one'] })] };
}

function request(over) {
  return Object.assign({ identity: 'reader_one', level: 'author', session: SESSION, document: 'doc-one' }, over || {});
}

function built() {
  const out = M.buildMirror({ registry: registryOf(), request: request(), fingerprint: 'ABC123' });
  assert.equal(out.allow, true, out.reason);
  return out.mirror;
}

test('buildMirror builds a mirror with the identifier, version and access of the canon', () => {
  const out = M.buildMirror({ registry: registryOf(), request: request(), fingerprint: 'ABC123' });
  assert.equal(out.allow, true);
  assert.equal(out.code, 'mirrored');
  assert.equal(out.mirror.id, 'doc-one');
  assert.equal(out.mirror.version, '1.0.0');
  assert.deepEqual(out.mirror.access, ['all']);
  assert.equal(out.mirror.fingerprint, 'ABC123');
  assert.deepEqual(out.mirror.layer, { owner: 'reader_one', notes: [] });
});

test('buildMirror copies the access list instead of sharing it with the canonical record', () => {
  const registry = registryOf();
  const out = M.buildMirror({ registry: registry, request: request(), fingerprint: 'ABC123' });
  out.mirror.access.push('intruder');
  assert.deepEqual(registry.documents[0].access, ['all']);
});

test('buildMirror refuses a session document even when the guard allows the read', () => {
  const out = M.buildMirror({
    registry: registryOf(),
    request: request({ identity: 'andykrivenko', document: 'doc-sess' }),
    fingerprint: 'ABC123'
  });
  assert.equal(out.allow, false);
  assert.equal(out.code, 'session_document');
});

test('buildMirror passes a foreign session refusal through unchanged', () => {
  const out = M.buildMirror({
    registry: registryOf(),
    request: request({ session: OTHER_SESSION, document: 'doc-sess' }),
    fingerprint: 'ABC123'
  });
  assert.equal(out.allow, false);
  assert.equal(out.code, 'foreign_session');
});

test('buildMirror refuses an identity outside the access list', () => {
  const out = M.buildMirror({
    registry: registryOf(),
    request: request({ identity: 'reader_two', document: 'doc-two' }),
    fingerprint: 'ABC123'
  });
  assert.equal(out.allow, false);
  assert.equal(out.code, 'not_in_access');
});

test('buildMirror refuses an unknown document and a request without level', () => {
  const unknown = M.buildMirror({ registry: registryOf(), request: request({ document: 'doc-nine' }), fingerprint: 'ABC123' });
  assert.equal(unknown.code, 'unknown_document');
  const noLevel = M.buildMirror({ registry: registryOf(), request: request({ level: 'owner' }), fingerprint: 'ABC123' });
  assert.equal(noLevel.code, 'bad_level');
});

test('buildMirror requires the fingerprint of the canon', () => {
  const out = M.buildMirror({ registry: registryOf(), request: request() });
  assert.equal(out.allow, false);
  assert.equal(out.code, 'bad_canon');
});

test('checkInheritance passes a mirror that carries exactly the access of the canon', () => {
  const out = M.checkInheritance(built(), libraryDoc());
  assert.equal(out.ok, true);
  assert.deepEqual(out.codes, []);
});

test('checkInheritance reports a wider access list as its own defect', () => {
  const mirror = built();
  mirror.access = ['all', 'intruder'];
  const out = M.checkInheritance(mirror, libraryDoc());
  assert.equal(out.ok, false);
  assert.deepEqual(out.codes, ['access_widened']);
  assert.deepEqual(out.widened, ['intruder']);
});

test('checkInheritance reports a narrower access list separately from a wider one', () => {
  const canon = libraryDoc({ access: ['reader_one', 'reader_two'] });
  const mirror = built();
  mirror.access = ['reader_one'];
  const out = M.checkInheritance(mirror, canon);
  assert.deepEqual(out.codes, ['access_narrowed']);
  assert.deepEqual(out.narrowed, ['reader_two']);
});

test('checkInheritance reports both directions at once', () => {
  const canon = libraryDoc({ access: ['reader_one', 'reader_two'] });
  const mirror = built();
  mirror.access = ['reader_one', 'intruder'];
  const out = M.checkInheritance(mirror, canon);
  assert.deepEqual(out.codes, ['access_widened', 'access_narrowed']);
});

test('checkInheritance refuses a mirror compared with another document and a broken mirror', () => {
  const out = M.checkInheritance(built(), libraryDoc({ id: 'doc-two' }));
  assert.deepEqual(out.codes, ['bad_canon']);
  const broken = built();
  delete broken.layer;
  assert.deepEqual(M.checkInheritance(broken, libraryDoc()).codes, ['bad_mirror']);
});

test('refreshMirror leaves an unchanged mirror alone', () => {
  const mirror = built();
  const out = M.refreshMirror(mirror, libraryDoc(), 'ABC123');
  assert.equal(out.ok, true);
  assert.equal(out.changed, false);
  assert.equal(out.code, 'unchanged');
  assert.equal(out.mirror, mirror);
});

test('refreshMirror rebuilds on a new version and keeps the personal layer', () => {
  const mirror = built();
  mirror.layer.notes = ['моя пометка'];
  const canon = libraryDoc({ version: '1.1.0' });
  const out = M.refreshMirror(mirror, canon, 'DEF456');
  assert.equal(out.changed, true);
  assert.equal(out.code, 'refreshed');
  assert.equal(out.mirror.version, '1.1.0');
  assert.equal(out.mirror.fingerprint, 'DEF456');
  assert.deepEqual(out.mirror.layer.notes, ['моя пометка']);
  assert.deepEqual(out.previous, { version: '1.0.0', fingerprint: 'ABC123' });
});

test('refreshMirror takes the access of the canon, so a widened mirror is corrected', () => {
  const mirror = built();
  mirror.access = ['all', 'intruder'];
  const canon = libraryDoc({ version: '1.1.0', access: ['reader_one'] });
  const out = M.refreshMirror(mirror, canon, 'DEF456');
  assert.deepEqual(out.mirror.access, ['reader_one']);
  assert.deepEqual(M.checkInheritance(out.mirror, canon).codes, []);
});

test('refreshMirror rebuilds when the content changed at the same version', () => {
  const out = M.refreshMirror(built(), libraryDoc(), 'ZZZ999');
  assert.equal(out.changed, true);
  assert.equal(out.mirror.fingerprint, 'ZZZ999');
});

test('refreshMirror refuses a missing fingerprint or a canon of another document', () => {
  assert.equal(M.refreshMirror(built(), libraryDoc(), '').code, 'bad_canon');
  assert.equal(M.refreshMirror(built(), libraryDoc({ id: 'doc-two' }), 'ABC123').code, 'bad_canon');
});

test('divergence is clean when version and content match', () => {
  const out = M.divergence(built(), libraryDoc(), 'ABC123');
  assert.equal(out.diverged, false);
  assert.equal(out.code, 'in_sync');
});

test('divergence tells a moved canon apart from a quiet edit', () => {
  const moved = M.divergence(built(), libraryDoc({ version: '2.0.0' }), 'ABC123');
  assert.equal(moved.diverged, true);
  assert.equal(moved.code, 'version_diverged');
  const quiet = M.divergence(built(), libraryDoc(), 'OTHER');
  assert.equal(quiet.diverged, true);
  assert.equal(quiet.code, 'content_diverged');
});

test('editMirror lets the layer owner write notes and keeps the document fields', () => {
  const mirror = built();
  const out = M.editMirror(mirror, { notes: ['пометка'] }, 'reader_one');
  assert.equal(out.allow, true);
  assert.equal(out.code, 'layer_updated');
  assert.deepEqual(out.mirror.layer.notes, ['пометка']);
  assert.equal(out.mirror.version, mirror.version);
});

test('editMirror refuses another identity', () => {
  const out = M.editMirror(built(), { notes: ['пометка'] }, 'reader_two');
  assert.equal(out.allow, false);
  assert.equal(out.code, 'layer_foreign');
});

test('editMirror refuses any edit of the document fields, the owner included', () => {
  const mirror = built();
  const version = M.editMirror(mirror, { version: '9.9.9' }, 'reader_one');
  assert.equal(version.code, 'mirror_read_only');
  const access = M.editMirror(mirror, { access: ['all', 'intruder'] }, 'reader_one');
  assert.equal(access.code, 'mirror_read_only');
});

test('editMirror refuses an empty patch and an empty note', () => {
  assert.equal(M.editMirror(built(), {}, 'reader_one').code, 'bad_layer');
  assert.equal(M.editMirror(built(), { notes: ['  '] }, 'reader_one').code, 'bad_layer');
  assert.equal(M.editMirror(built(), { notes: 'строка' }, 'reader_one').code, 'bad_layer');
});

test('journalMirror writes allowed and refused decisions to one journal', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mirror-'));
  const file = path.join(dir, 'access.log');
  const allowed = M.buildMirror({ registry: registryOf(), request: request(), fingerprint: 'ABC123' });
  const deniedRequest = request({ identity: 'reader_two', document: 'doc-two' });
  const refused = M.buildMirror({ registry: registryOf(), request: deniedRequest, fingerprint: 'ABC123' });
  assert.equal(M.journalMirror(file, allowed, request()), true);
  assert.equal(M.journalMirror(file, refused, deniedRequest), true);
  const lines = fs.readFileSync(file, 'utf8').trim().split('\n').map((line) => JSON.parse(line));
  assert.equal(lines.length, 2);
  assert.equal(lines[0].result, 'allowed');
  assert.equal(lines[0].code, 'mirrored');
  assert.equal(lines[1].result, 'rejected');
  assert.equal(lines[1].code, 'not_in_access');
  assert.equal(lines[0].document, 'doc-one');
});

test('journalMirror without a path writes nothing and reports it', () => {
  assert.equal(M.journalMirror('', { allow: true, code: 'mirrored' }, request()), false);
});

test('the module carries no clock of its own', () => {
  const source = fs.readFileSync(path.join(__dirname, 'doc-mirror.js'), 'utf8');
  assert.equal(source.indexOf('new Date'), -1);
});
