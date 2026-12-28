'use strict';
// User mirrors of stack documents (plan stage 7.7). A canonical document is one;
// a mirror is a derived copy with the same identifier and the same version plus a
// separate layer of personal notes. Only the canon is edited, and the mirror is
// rebuilt when the canon gets a new version.
//
// Access is not re-implemented here. The mirror asks the document guard of stage
// 7.4, which decides before any file is opened, and a refusal comes back
// unchanged: a mirror must not be a way around the access check of stage 7.1, so
// this module never turns a refusal into an allow and never widens an access
// list. The access of the mirror is the access of the canon, copied; the personal
// layer belongs to its owner.
//
// Mirrors do not apply to session documents: a session document belongs to its
// session and is not copied to other users, so the scope is refused before the
// access question is asked. Journaling is delegated to the access journal of
// stage 7.4, which writes every access, allowed and refused alike: one journal,
// one parser.
//
// No file system access and no clock: the caller supplies the fingerprint of the
// canon and the moment is added by the journal.
const guard = require('./document-guard');
const accessLog = require('./document-access-log');

const MIRROR_FIELDS = ['id', 'version', 'owner', 'source', 'access', 'fingerprint', 'layer'];
const LAYER_FIELDS = ['owner', 'notes'];

function refuse(code, reason, extra) {
  return Object.assign({ allow: false, code: code, reason: reason }, extra || {});
}

function isObject(value) {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

function recordOf(registry, id) {
  const documents = isObject(registry) && Array.isArray(registry.documents) ? registry.documents : [];
  for (const record of documents) {
    if (record && record.id === id) { return record; }
  }
  return null;
}

function checkMirrorShape(mirror) {
  if (!isObject(mirror)) { return 'mirror is not an object'; }
  for (const field of MIRROR_FIELDS) {
    if (!Object.prototype.hasOwnProperty.call(mirror, field)) { return 'mirror lacks ' + field; }
  }
  for (const key of Object.keys(mirror)) {
    if (MIRROR_FIELDS.indexOf(key) < 0) { return 'mirror carries an undeclared field: ' + key; }
  }
  if (typeof mirror.id !== 'string' || mirror.id === '') { return 'mirror has no identifier'; }
  if (typeof mirror.version !== 'string' || mirror.version === '') { return 'mirror has no version'; }
  if (!Array.isArray(mirror.access) || mirror.access.length === 0) { return 'mirror access is empty'; }
  if (typeof mirror.fingerprint !== 'string' || mirror.fingerprint === '') { return 'mirror has no fingerprint'; }
  if (!isObject(mirror.layer)) { return 'mirror has no layer'; }
  for (const field of LAYER_FIELDS) {
    if (!Object.prototype.hasOwnProperty.call(mirror.layer, field)) { return 'layer lacks ' + field; }
  }
  for (const key of Object.keys(mirror.layer)) {
    if (LAYER_FIELDS.indexOf(key) < 0) { return 'layer carries an undeclared field: ' + key; }
  }
  if (!Array.isArray(mirror.layer.notes)) { return 'layer notes is not a list'; }
  return '';
}

// buildMirror() answers one question: may this identity get a mirror of this
// document? The guard decides first, so an unknown document, a foreign session or
// an identity outside the access list is refused with the guard's own code: the
// mirror cannot be softer than the document itself. The fingerprint of the canon
// is required, because a mirror without it could not be told apart from a copy
// that quietly diverged.
function buildMirror(opts) {
  const o = opts || {};
  const request = o.request || {};
  const decision = guard.decide(request, o.registry);
  if (!decision.allow) { return decision; }
  if (decision.scope !== 'library') {
    return refuse(
      'session_document',
      'document ' + decision.document + ' belongs to a session: session documents are not mirrored, only the library and the stack catalog are',
      { document: decision.document, identity: decision.identity, level: decision.level, scope: decision.scope }
    );
  }
  const canon = recordOf(o.registry, decision.document);
  if (!canon) {
    return refuse('unknown_document', 'no record for ' + decision.document, { document: decision.document, identity: decision.identity });
  }
  if (typeof o.fingerprint !== 'string' || o.fingerprint === '') {
    return refuse(
      'bad_canon',
      'the fingerprint of the canon is required: without it a mirror cannot be checked for divergence later',
      { document: canon.id, identity: decision.identity, level: decision.level, scope: decision.scope }
    );
  }
  const mirror = {
    id: canon.id,
    version: canon.version,
    owner: canon.owner,
    source: canon.source,
    access: canon.access.slice(),
    fingerprint: o.fingerprint,
    layer: { owner: decision.identity, notes: [] }
  };
  return {
    allow: true,
    code: 'mirrored',
    reason: 'mirror of ' + canon.id + ' at version ' + canon.version + ' inherits the access of the canon',
    document: canon.id,
    identity: decision.identity,
    level: decision.level,
    scope: decision.scope,
    mirror: mirror
  };
}

// checkInheritance() is the anti-bypass check of the plan: the mirror must carry
// exactly the access of the canon. A wider list would let a mirror open a door
// the canon keeps closed, and a narrower one would silently take a right away,
// so both directions are reported separately instead of being called "differs".
function checkInheritance(mirror, canon) {
  const bad = checkMirrorShape(mirror);
  if (bad) { return { ok: false, codes: ['bad_mirror'], reason: bad, widened: [], narrowed: [] }; }
  if (!isObject(canon) || !Array.isArray(canon.access)) {
    return { ok: false, codes: ['bad_canon'], reason: 'canon carries no access list', widened: [], narrowed: [] };
  }
  if (mirror.id !== canon.id) {
    return { ok: false, codes: ['bad_canon'], reason: 'mirror of ' + mirror.id + ' is compared with ' + canon.id, widened: [], narrowed: [] };
  }
  const widened = mirror.access.filter((who) => canon.access.indexOf(who) < 0);
  const narrowed = canon.access.filter((who) => mirror.access.indexOf(who) < 0);
  const codes = [];
  if (widened.length > 0) { codes.push('access_widened'); }
  if (narrowed.length > 0) { codes.push('access_narrowed'); }
  return { ok: codes.length === 0, codes: codes, widened: widened, narrowed: narrowed, reason: '' };
}

// refreshMirror() rebuilds the mirror when the canon moved. The personal layer is
// carried over: the notes belong to the user and a new canon version must not
// delete them. The old version and fingerprint are reported back, so a rebuild is
// never silent: a reader sees what the mirror was before.
function refreshMirror(mirror, canon, fingerprint) {
  const bad = checkMirrorShape(mirror);
  if (bad) { return { ok: false, code: 'bad_mirror', reason: bad }; }
  if (!isObject(canon) || typeof canon.version !== 'string' || canon.version === '') {
    return { ok: false, code: 'bad_canon', reason: 'canon carries no version' };
  }
  if (canon.id !== mirror.id) {
    return { ok: false, code: 'bad_canon', reason: 'mirror of ' + mirror.id + ' is refreshed from ' + canon.id };
  }
  if (typeof fingerprint !== 'string' || fingerprint === '') {
    return { ok: false, code: 'bad_canon', reason: 'the fingerprint of the canon is required' };
  }
  if (canon.version === mirror.version && fingerprint === mirror.fingerprint) {
    return { ok: true, changed: false, code: 'unchanged', mirror: mirror };
  }
  const rebuilt = {
    id: canon.id,
    version: canon.version,
    owner: canon.owner,
    source: canon.source,
    access: canon.access.slice(),
    fingerprint: fingerprint,
    layer: { owner: mirror.layer.owner, notes: mirror.layer.notes.slice() }
  };
  return {
    ok: true,
    changed: true,
    code: 'refreshed',
    mirror: rebuilt,
    previous: { version: mirror.version, fingerprint: mirror.fingerprint }
  };
}

// divergence() answers the criterion of the plan: a mirror cannot silently differ
// from its canon. Two ways are told apart, because they mean different things: a
// version difference is a canon that moved and a mirror that was not rebuilt,
// while a content difference at the same version is a canon that changed without
// bumping its version, which the version cycle itself does not allow.
function divergence(mirror, canon, fingerprint) {
  const bad = checkMirrorShape(mirror);
  if (bad) { return { diverged: true, code: 'bad_mirror', reason: bad }; }
  if (!isObject(canon) || typeof canon.version !== 'string') {
    return { diverged: true, code: 'bad_canon', reason: 'canon carries no version' };
  }
  if (mirror.version !== canon.version) {
    return {
      diverged: true,
      code: 'version_diverged',
      reason: 'mirror ' + mirror.version + ', canon ' + canon.version
    };
  }
  if (typeof fingerprint === 'string' && fingerprint !== '' && mirror.fingerprint !== fingerprint) {
    return {
      diverged: true,
      code: 'content_diverged',
      reason: 'same version ' + mirror.version + ', different content'
    };
  }
  return { diverged: false, code: 'in_sync', reason: '' };
}

// editMirror() holds the rule that only the canon is edited. A patch that touches
// the document fields is refused for every identity, the owner included: a mirror
// that could be edited would become a second canon without a changelog entry. Only
// the notes of the personal layer are writable, and only by the owner of that
// layer.
function editMirror(mirror, patch, identity) {
  const bad = checkMirrorShape(mirror);
  if (bad) { return { allow: false, code: 'bad_mirror', reason: bad, document: '' }; }
  if (identity !== mirror.layer.owner) {
    return {
      allow: false,
      code: 'layer_foreign',
      reason: 'the layer of ' + mirror.id + ' belongs to ' + mirror.layer.owner + ', not to ' + String(identity),
      document: mirror.id,
      identity: String(identity || '')
    };
  }
  if (!isObject(patch) || Object.keys(patch).length === 0) {
    return { allow: false, code: 'bad_layer', reason: 'the patch names nothing', document: mirror.id, identity: identity };
  }
  const keys = Object.keys(patch);
  for (const key of keys) {
    if (key !== 'notes') {
      return {
        allow: false,
        code: 'mirror_read_only',
        reason: 'only the canon is edited: ' + key + ' is a document field of the mirror',
        document: mirror.id,
        identity: identity
      };
    }
  }
  if (!Array.isArray(patch.notes)) {
    return { allow: false, code: 'bad_layer', reason: 'notes is not a list', document: mirror.id, identity: identity };
  }
  for (const note of patch.notes) {
    if (typeof note !== 'string' || note.trim() === '') {
      return { allow: false, code: 'bad_layer', reason: 'a note is empty or not a string', document: mirror.id, identity: identity };
    }
  }
  const updated = {
    id: mirror.id,
    version: mirror.version,
    owner: mirror.owner,
    source: mirror.source,
    access: mirror.access.slice(),
    fingerprint: mirror.fingerprint,
    layer: { owner: mirror.layer.owner, notes: patch.notes.slice() }
  };
  return { allow: true, code: 'layer_updated', reason: 'personal layer of ' + mirror.id + ' updated', document: mirror.id, identity: identity, mirror: updated };
}

// journalMirror() writes the decision to the access journal of stage 7.4. Both
// outcomes are written, allowed and refused: a mirror that was built leaves a
// trace as important as a refused one, and one journal is read by one parser.
function journalMirror(path, decision, request, opts) {
  return accessLog.journalAccess(path, decision, request, opts);
}

module.exports = {
  buildMirror,
  checkInheritance,
  refreshMirror,
  divergence,
  editMirror,
  journalMirror
};
