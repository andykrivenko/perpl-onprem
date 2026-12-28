'use strict';
// Stack documents check (plan stage 7.7): the rules that a JSON schema cannot
// express, because they compare the registry with other files instead of
// checking one document in shape.
//
// The schema boundary is the same as in stage 7.6: config/docs-registry-schema.json
// and config/doc-links-schema.json are held by the python tests of step 2, the
// schema checks the shape of one record, and this module holds what needs the
// repository around it: the file against its record, the index against the
// registry, the changelog against the versions, links against the documents they
// point at, a plan source against the line it names, and an acceptance record
// against the version it claims to accept.
//
// The check is the release gate: a non-zero exit of the caller blocks a release,
// because the plan says a release without a changelog entry is refused. A
// missing record is never a pass: a document that cannot be found is a defect,
// not an absence of defects.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const FP_PREFIX = 16;
const INDEX_HEADER_CELL = 'Идентификатор';
const INDEX_VERSION_RE = /Версия оглавления:\s*([0-9]+\.[0-9]+\.[0-9]+)/;

function problem(code, id, detail) {
  return { code: code, id: id, detail: detail || '' };
}

function sha256(buffer) {
  return crypto.createHash('sha256').update(buffer).digest('hex').toUpperCase();
}

function loadRegistry(registryPath) {
  let raw;
  try {
    raw = fs.readFileSync(registryPath, 'utf8');
  } catch (e) {
    return { ok: false, errors: [problem('unreadable', registryPath, e.message)] };
  }
  let registry;
  try {
    registry = JSON.parse(raw);
  } catch (e) {
    return { ok: false, errors: [problem('bad_json', registryPath, e.message)] };
  }
  if (!registry || typeof registry !== 'object' || Array.isArray(registry)
      || !Array.isArray(registry.documents)) {
    return { ok: false, errors: [problem('bad_registry', registryPath, 'documents is not an array')] };
  }
  return { ok: true, registry: registry };
}

// checkFiles() compares every record with the file it names. Size and
// fingerprint are both checked on purpose: a size alone misses an edit of the
// same length, and a fingerprint alone cannot say what part changed, so a
// mismatch reports both numbers and lets a reader see which one broke.
// A file in the catalog that no record names is reported too: an unregistered
// document is invisible to the index and to the gate, which is exactly how a
// document falls out of the version cycle. Code files that are not documents
// are listed by the caller in allowUnregistered, and the cycle files of the
// registry itself are always allowed.
function checkFiles(registry, catalogDir, opts) {
  const o = opts || {};
  const errors = [];
  const allowed = new Set([registry.index, registry.changelog, o.registryFile].concat(o.allowUnregistered || []));
  const named = new Set();
  (registry.documents || []).forEach((doc) => {
    named.add(doc.file);
    const full = path.join(catalogDir, doc.file);
    let data;
    try {
      data = fs.readFileSync(full);
    } catch (e) {
      errors.push(problem('missing_file', doc.id, doc.file));
      return;
    }
    if (data.length !== doc.size) {
      errors.push(problem('size_mismatch', doc.id, doc.file + ': record ' + doc.size + ', file ' + data.length));
    }
    const digest = sha256(data);
    if (digest !== doc.sha256) {
      errors.push(problem('fingerprint_mismatch', doc.id, doc.file + ': record ' + doc.sha256 + ', file ' + digest));
    }
  });
  let names = [];
  try {
    names = fs.readdirSync(catalogDir);
  } catch (e) {
    errors.push(problem('unreadable_catalog', catalogDir, e.message));
    return errors;
  }
  names.forEach((name) => {
    const full = path.join(catalogDir, name);
    let stat;
    try {
      stat = fs.statSync(full);
    } catch (e) {
      return;
    }
    if (!stat.isFile() || named.has(name) || allowed.has(name)) { return; }
    errors.push(problem('unregistered_file', name, 'a file in the catalog that no record names'));
  });
  return errors;
}

function parseIndexRows(indexText) {
  const rows = new Map();
  String(indexText || '').split('\n').forEach((line) => {
    if (line.indexOf('| ') !== 0) { return; }
    const cells = line.replace(/\|\s*$/, '').split('|').slice(1).map((cell) => cell.trim());
    if (cells.length !== 6 || cells[0] === INDEX_HEADER_CELL) { return; }
    rows.set(cells[0], { title: cells[1], version: cells[2], size: cells[4], fingerprint: cells[5] });
  });
  return rows;
}

// checkIndex() compares the human-readable index with the registry field by
// field. The index is the file a developer actually opens, so an index that
// disagrees with the registry is worse than a missing index: it sends a reader
// to a version that does not exist.
function checkIndex(registry, indexText) {
  const errors = [];
  const rows = parseIndexRows(indexText);
  (registry.documents || []).forEach((doc) => {
    const row = rows.get(doc.id);
    if (!row) {
      errors.push(problem('index_missing', doc.id, 'no row in the index'));
      return;
    }
    if (row.version !== doc.version) {
      errors.push(problem('index_version_mismatch', doc.id, 'index ' + row.version + ', registry ' + doc.version));
    }
    if (row.size !== String(doc.size)) {
      errors.push(problem('index_size_mismatch', doc.id, 'index ' + row.size + ', registry ' + doc.size));
    }
    if (row.fingerprint !== doc.sha256.slice(0, FP_PREFIX)) {
      errors.push(problem('index_fingerprint_mismatch', doc.id, 'index ' + row.fingerprint + ', registry ' + doc.sha256.slice(0, FP_PREFIX)));
    }
    if (row.title !== doc.title) {
      errors.push(problem('index_title_mismatch', doc.id, 'title differs from the registry'));
    }
  });
  const known = new Set((registry.documents || []).map((doc) => doc.id));
  rows.forEach((row, id) => {
    if (!known.has(id)) {
      errors.push(problem('index_unknown_document', id, 'a row for a document the registry does not list'));
    }
  });
  return errors;
}

// checkChangelog() enforces the blocking rule of the plan: a version is
// released only with an entry that names that version. The entry is searched as
// the exact tag, not as a substring of a longer version, because "1.0.0" is
// inside "1.0.01" and inside a note that merely mentions it.
function checkChangelog(registry, changelogText) {
  const errors = [];
  const text = String(changelogText || '');
  (registry.documents || []).forEach((doc) => {
    const tag = '[' + doc.id + ' ' + doc.version + ']';
    if (text.indexOf(tag) < 0) {
      errors.push(problem('changelog_missing', doc.id, tag));
    }
  });
  return errors;
}

// The index carries its own version and is changed with the same discipline as
// a document, so its entry is checked too: the index is the one file every
// reader opens first, and an unrecorded change to it would be the quietest
// change of all.
function checkIndexChangelog(registry, indexText, changelogText) {
  const match = INDEX_VERSION_RE.exec(String(indexText || ''));
  if (!match) {
    return [problem('index_version_missing', registry.index || 'index', 'no index version line')];
  }
  const id = String(registry.index || '').replace(/\.md$/, '');
  const tag = '[' + id + ' ' + match[1] + ']';
  if (String(changelogText || '').indexOf(tag) < 0) {
    return [problem('index_changelog_missing', id, tag)];
  }
  return [];
}

// checkLinks() resolves both directions. A document lists link identifiers, and
// a link names the document that holds it; checking only one direction would
// let a link be attached to a document that never used it, and would let a
// document point at a link that does not exist. A document link must name the
// registered version of its target: a link to "the current document" leads
// somewhere unknown in a month, which is why the plan demands a version.
function checkLinks(registry, linksDoc, opts) {
  const o = opts || {};
  const errors = [];
  const byId = new Map();
  const links = linksDoc && Array.isArray(linksDoc.links) ? linksDoc.links : [];
  const referenced = [];
  (registry.documents || []).forEach((doc) => {
    (doc.links || []).forEach((linkId) => { referenced.push({ id: doc.id, linkId: linkId }); });
  });
  if (!linksDoc && referenced.length > 0) {
    return [problem('link_registry_missing', o.linksPath || 'links', 'documents reference links but no links registry was read')];
  }
  links.forEach((link) => {
    if (!link || typeof link.id !== 'string') {
      errors.push(problem('bad_link', o.linksPath || 'links', 'a link without an identifier'));
      return;
    }
    if (byId.has(link.id)) {
      errors.push(problem('duplicate_link', link.id, 'the identifier appears twice'));
      return;
    }
    byId.set(link.id, link);
  });
  const docsById = new Map((registry.documents || []).map((doc) => [doc.id, doc]));
  referenced.forEach((ref) => {
    const link = byId.get(ref.linkId);
    if (!link) {
      errors.push(problem('link_missing', ref.id, ref.linkId));
      return;
    }
    if (link.document !== ref.id) {
      errors.push(problem('link_document_mismatch', ref.linkId, 'link names ' + link.document + ', document is ' + ref.id));
    }
  });
  links.forEach((link) => {
    if (!link || typeof link.id !== 'string') { return; }
    const holder = docsById.get(link.document);
    if (!holder) {
      errors.push(problem('link_unknown_document', link.id, String(link.document)));
    } else if ((holder.links || []).indexOf(link.id) < 0) {
      errors.push(problem('link_not_listed', link.id, 'the document ' + link.document + ' does not list it'));
    }
    if (link.kind === 'document') {
      const target = docsById.get(link.target);
      if (!target) {
        errors.push(problem('link_target_missing', link.id, String(link.target)));
      } else if (link.version !== target.version) {
        errors.push(problem('link_version_mismatch', link.id, 'link ' + link.version + ', registered ' + target.version));
      }
    } else if (link.kind === 'url') {
      if (!/^https:\/\/[^ ]+$/.test(String(link.target || ''))) {
        errors.push(problem('link_bad_url', link.id, String(link.target)));
      }
    } else {
      errors.push(problem('link_bad_kind', link.id, String(link.kind)));
    }
  });
  return errors;
}

// checkSources() makes the conditional shape of a source mean something. A
// document source must be a registered identifier, and a plan source must name
// a file and a line that exist: the schema can require the form "#L548", but
// only a reader of the file can say that line 548 is there. A node source is a
// measurement note and is not resolvable from the repository, so it is left as
// written.
function checkSources(registry, root) {
  const errors = [];
  const known = new Set((registry.documents || []).map((doc) => doc.id));
  (registry.documents || []).forEach((doc) => {
    const source = doc.source;
    if (!source || typeof source !== 'object') { return; }
    if (source.kind === 'document') {
      if (!known.has(source.ref)) {
        errors.push(problem('source_document_missing', doc.id, String(source.ref)));
      }
      return;
    }
    if (source.kind === 'plan') {
      const parts = String(source.ref || '').split('#L');
      if (parts.length !== 2 || !/^[0-9]+$/.test(parts[1])) {
        errors.push(problem('source_bad_ref', doc.id, String(source.ref)));
        return;
      }
      let text;
      try {
        text = fs.readFileSync(path.join(root, parts[0]), 'utf8');
      } catch (e) {
        errors.push(problem('source_plan_missing_file', doc.id, parts[0]));
        return;
      }
      const lines = text.split('\n');
      const number = parseInt(parts[1], 10);
      if (number < 1 || number > lines.length) {
        errors.push(problem('source_plan_bad_line', doc.id, parts[0] + ' has ' + lines.length + ' lines, asked for ' + number));
        return;
      }
      if (lines[number - 1].trim() === '') {
        errors.push(problem('source_plan_bad_line', doc.id, parts[0] + ' line ' + number + ' is empty'));
      }
      return;
    }
    if (source.kind === 'node') {
      // A node source is a measurement note: the repository cannot prove that a
      // reading on a machine was taken, so the note is kept as written.
      return;
    }
    errors.push(problem('source_bad_kind', doc.id, String(source.kind)));
  });
  return errors;
}

// checkAcceptance() holds the rule the schema states but cannot enforce: an
// acceptance record names the version it accepted, and a record for another
// version must not pass as an approval of this one. An acceptance of an older
// version is exactly what a quiet edit leaves behind, so the comparison is the
// point of the record, not a formality.
function checkAcceptance(registry) {
  const errors = [];
  (registry.documents || []).forEach((doc) => {
    const acceptance = doc.acceptance;
    if (!acceptance || typeof acceptance !== 'object') { return; }
    if (acceptance.version !== doc.version) {
      errors.push(problem('acceptance_version_mismatch', doc.id, 'accepted ' + acceptance.version + ', document ' + doc.version));
    }
    if (!acceptance.accepted_by) {
      errors.push(problem('acceptance_without_acceptor', doc.id, 'no acceptor'));
    }
    if (!acceptance.evidence) {
      errors.push(problem('acceptance_without_evidence', doc.id, 'no evidence'));
    }
  });
  return errors;
}

function compareProblems(a, b) {
  if (a.code !== b.code) { return a.code < b.code ? -1 : 1; }
  if (a.id !== b.id) { return a.id < b.id ? -1 : 1; }
  if (a.detail !== b.detail) { return a.detail < b.detail ? -1 : 1; }
  return 0;
}

function readText(full) {
  try {
    return { ok: true, text: fs.readFileSync(full, 'utf8') };
  } catch (e) {
    return { ok: false, error: e };
  }
}

// verify() is the whole gate in the order the plan lists it: files, index,
// changelog, links, acceptance, with sources checked together with files
// because both read the repository. Every check runs even when an earlier one
// failed: one pass must report every defect, otherwise a reader fixes one
// problem, runs again and finds the next, and the gate turns into a queue.
function verify(opts) {
  const o = opts || {};
  const errors = [];
  const loaded = loadRegistry(o.registryPath);
  if (!loaded.ok) {
    return { ok: false, errors: loaded.errors, counts: { documents: 0 } };
  }
  const registry = loaded.registry;
  const catalogDir = o.catalogDir || path.dirname(o.registryPath);
  // The links registry is a cycle file of the same kind as the index and the
  // changelog: it lives in the catalog but it is not a document, so it is
  // allowed by name whenever the caller reads it.
  const allowed = (o.allowUnregistered || []).slice();
  if (o.linksPath) { allowed.push(path.basename(o.linksPath)); }
  errors.push.apply(errors, checkFiles(registry, catalogDir, {
    registryFile: path.basename(o.registryPath),
    allowUnregistered: allowed
  }));
  const indexRead = readText(path.join(catalogDir, registry.index));
  const changelogRead = readText(path.join(catalogDir, registry.changelog));
  if (!indexRead.ok) {
    errors.push(problem('index_unreadable', registry.index, indexRead.error.message));
  }
  if (!changelogRead.ok) {
    errors.push(problem('changelog_unreadable', registry.changelog, changelogRead.error.message));
  }
  if (indexRead.ok) {
    errors.push.apply(errors, checkIndex(registry, indexRead.text));
  }
  if (changelogRead.ok) {
    errors.push.apply(errors, checkChangelog(registry, changelogRead.text));
    if (indexRead.ok) {
      errors.push.apply(errors, checkIndexChangelog(registry, indexRead.text, changelogRead.text));
    }
  }
  let linksDoc = null;
  let linksError = null;
  if (o.linksPath) {
    const linksRead = readText(o.linksPath);
    if (linksRead.ok) {
      try {
        linksDoc = JSON.parse(linksRead.text);
      } catch (e) {
        linksError = e;
      }
    } else {
      linksError = linksRead.error;
    }
  }
  if (linksError) {
    errors.push(problem('link_registry_unreadable', o.linksPath, linksError.message));
  }
  if (!linksError) {
    errors.push.apply(errors, checkLinks(registry, linksDoc, { linksPath: o.linksPath }));
  }
  errors.push.apply(errors, checkSources(registry, o.root || '.'));
  errors.push.apply(errors, checkAcceptance(registry));
  errors.sort(compareProblems);
  return { ok: errors.length === 0, errors: errors, counts: { documents: (registry.documents || []).length } };
}

module.exports = {
  loadRegistry,
  checkFiles,
  checkIndex,
  checkChangelog,
  checkIndexChangelog,
  checkLinks,
  checkSources,
  checkAcceptance,
  verify
};
