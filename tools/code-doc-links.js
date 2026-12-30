'use strict';
// Links between the code and the documents (КОНТУР 2.0.0, principle 17). The
// module map knows which files the product has; the document registry knows which
// documents exist. Neither knows whether a file is described anywhere, and a
// document that no file points at may be an orphan. This gate closes both
// directions:
//
//   1. module -> document: every collected module has at least one link to a
//      product document or an exception with a reason;
//   2. document -> module: every registered document is classified, either as a
//      product document with at least one incoming link or as a service document
//      with a category and a reason.
//
// A link is proved deterministically, never by a human claim: the document text
// carries the full module path, or the module file name is unique and longer than
// eight characters (without extension) and appears on word boundaries, or the
// module lives in a task catalog directory and the document names that directory.
// A link written in the manifest is stronger than an automatic match: it exists
// precisely where the automatic rules cannot see a real description. An exception
// is the honest declaration of a gap and must name its reason.
//
// Service documents (the changelog, the index, the registry, the maps, snapshots,
// КОНТУР and process texts) are not evidence: a mention of a file name in a
// journal is not a description, so they are excluded from the search instead of
// being counted as proof.
//
// The gate refuses when a module has neither a link nor an exception, when an
// exception has no reason, when an exception covers nothing or overlaps an
// explicit link, when a link points at a missing file, when a document is
// unclassified, when a service document is used as evidence, and when the
// artifact differs from the rebuild. A map that cannot be read is a defect, not an
// absence of defects.
const fs = require('fs');
const path = require('path');
const moduleMap = require('./module-map.js');

// Forward slashes on purpose: these strings double as identifiers in the gate
// report, and a platform separator made the same defect read differently on
// Windows and on Linux (see tools/module-map.js).
const SOURCE_FILE = 'manifests/code-doc-links.json';
const ARTIFACT_FILE = 'docs/code-doc-links.md';
const DOCS_REGISTRY = 'docs/perpl-docs-registry.json';
const MODULE_MAP_SOURCE = moduleMap.SOURCE_FILE;

// MIN_STEM is the shortest file name (without extension) that may prove a link by
// itself. A short name such as 'state' or 'watchdog' is an ordinary word and
// would match prose that has nothing to do with the file, so a short name needs
// the full path or an explicit link in the manifest.
const MIN_STEM = 8;

// BOUNDARY keeps a file name from matching inside a longer identifier: 'flow.py'
// must not be proved by 'workflow.py'. A dot after the name is allowed when it
// ends the sentence, but not when it opens another extension ('x.js.bak'), and a
// dot before the name is not a boundary. The stem length is measured without the
// extension, because a short stem such as 'state' is an ordinary word.
const BEFORE = '(?<![\\p{L}\\p{N}_.-])';
const AFTER = '(?![\\p{L}\\p{N}_-]|\\.[\\p{L}\\p{N}_])';

function problem(code, id, detail) {
  return { code: code, id: id, detail: detail || '' };
}

function readJson(root, rel) {
  let raw;
  try {
    raw = fs.readFileSync(path.join(root, rel), 'utf8');
  } catch (e) {
    return { ok: false, errors: [problem('unreadable', rel, e.message)] };
  }
  try {
    return { ok: true, value: JSON.parse(raw) };
  } catch (e) {
    return { ok: false, errors: [problem('bad_json', rel, e.message)] };
  }
}

// globToRegExp turns the patterns of the manifest into one regular expression.
// '*' stays inside a path segment, '**/' crosses segments, '**' alone matches
// anything. The pattern is an identifier in the report, so it keeps its spelling.
function globToRegExp(pattern) {
  let out = '';
  for (let i = 0; i < pattern.length; i += 1) {
    const ch = pattern[i];
    if (ch === '*') {
      if (pattern[i + 1] === '*') {
        if (pattern[i + 2] === '/') { out += '(?:[^/]+/)*'; i += 2; }
        else { out += '.*'; i += 1; }
      } else {
        out += '[^/]*';
      }
    } else if (ch === '?') {
      out += '[^/]';
    } else {
      out += ch.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    }
  }
  return new RegExp('^' + out + '$');
}

function stemOf(name) {
  const base = name.split('/').pop();
  const dot = base.lastIndexOf('.');
  return dot > 0 ? base.slice(0, dot) : base;
}

function boundary(source) {
  const escaped = source.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return new RegExp(BEFORE + escaped + AFTER, 'u');
}

// loadDocuments reads every registered document. Only the file name is stored in
// the registry, so the path is built here; building it with path.join would put a
// backslash into the identifier of the link.
function loadDocuments(root) {
  const registry = readJson(root, DOCS_REGISTRY);
  if (!registry.ok) { return registry; }
  const value = registry.value;
  if (!value || typeof value !== 'object' || !Array.isArray(value.documents)) {
    return { ok: false, errors: [problem('docs_unreadable', DOCS_REGISTRY, 'documents is not an array')] };
  }
  const docs = [];
  for (const record of value.documents) {
    if (!record || typeof record.file !== 'string' || record.file.trim() === '') { continue; }
    const rel = 'docs/' + record.file;
    let text = '';
    try {
      text = fs.readFileSync(path.join(root, rel), 'utf8');
    } catch (e) {
      return { ok: false, errors: [problem('unreadable', rel, e.message)] };
    }
    docs.push({ path: rel, text: text });
  }
  docs.sort((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0));
  return { ok: true, documents: docs };
}

function loadSource(root) {
  const loaded = readJson(root, SOURCE_FILE);
  if (!loaded.ok) { return loaded; }
  const source = loaded.value;
  if (!source || typeof source !== 'object' || Array.isArray(source)) {
    return { ok: false, errors: [problem('bad_source', SOURCE_FILE, 'источник не объект')] };
  }
  for (const field of ['service_documents', 'module_exceptions', 'links']) {
    if (source[field] !== undefined && !Array.isArray(source[field])) {
      return { ok: false, errors: [problem('bad_source', SOURCE_FILE, field + ' is not an array')] };
    }
  }
  return { ok: true, source: source };
}

function serviceMap(source) {
  const map = new Map();
  for (const entry of source.service_documents || []) {
    if (entry && typeof entry.file === 'string') { map.set(entry.file, entry); }
  }
  return map;
}

function exceptionList(source) {
  const list = [];
  for (const entry of source.module_exceptions || []) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) { continue; }
    list.push({
      pattern: typeof entry.pattern === 'string' ? entry.pattern : '',
      category: typeof entry.category === 'string' ? entry.category.trim() : '',
      reason: typeof entry.reason === 'string' ? entry.reason.trim() : '',
      regex: typeof entry.pattern === 'string' && entry.pattern !== '' ? globToRegExp(entry.pattern) : null
    });
  }
  return list;
}

function explicitLinks(source) {
  const list = [];
  for (const entry of source.links || []) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) { continue; }
    list.push({
      module: typeof entry.module === 'string' ? entry.module.trim() : '',
      document: typeof entry.document === 'string' ? entry.document.trim() : '',
      reason: typeof entry.reason === 'string' ? entry.reason.trim() : ''
    });
  }
  return list;
}

// automaticLinks proves links by text. A document that is declared service never
// becomes evidence, so it is skipped before any matching.
function automaticLinks(modules, documents, service) {
  const products = documents.filter((doc) => !service.has(doc.path));
  const nameCount = new Map();
  for (const module of modules) {
    const name = module.path.split('/').pop();
    if (stemOf(name).length > MIN_STEM) { nameCount.set(name, (nameCount.get(name) || 0) + 1); }
  }
  const result = new Map();
  for (const module of modules) {
    const found = [];
    const segments = module.path.split('/');
    const name = segments[segments.length - 1];
    const fullSlash = boundary(module.path);
    const fullBack = boundary(segments.join('\\'));
    const nameRe = stemOf(name).length > MIN_STEM && nameCount.get(name) === 1 ? boundary(name) : null;
    const isCatalogTask = segments.length === 3 && segments[0] === 'catalog';
    const taskRe = isCatalogTask ? boundary(segments[1]) : null;
    for (const doc of products) {
      let how = '';
      if (fullSlash.test(doc.text) || fullBack.test(doc.text)) { how = 'полный путь'; }
      else if (nameRe && nameRe.test(doc.text)) { how = 'уникальное имя файла'; }
      else if (taskRe && taskRe.test(doc.text)) { how = 'каталог задачи'; }
      if (how !== '') { found.push({ document: doc.path, how: how }); }
    }
    found.sort((a, b) => (a.document < b.document ? -1 : a.document > b.document ? 1 : 0));
    result.set(module.path, found);
  }
  return result;
}

function counts(modules, linksByModule, documents, service) {
  const linked = modules.filter((m) => (linksByModule.get(m.path) || []).length > 0).length;
  const products = documents.filter((doc) => !service.has(doc.path));
  return {
    modules: modules.length,
    linked: linked,
    unlinked: modules.length - linked,
    documents: documents.length,
    product: products.length,
    service: documents.length - products.length
  };
}

// build() is the single source of truth for the check and for the render: the
// check compares the artifact with render(build()) and the artifact is written
// with the same function, so the artifact and the gate cannot drift apart.
function build(options) {
  const o = options || {};
  const root = o.root || '.';
  const modules = moduleMap.collect(root).map((file) => ({ path: file.path }));
  const loaded = loadDocuments(root);
  if (!loaded.ok) { return { ok: false, errors: loaded.errors, counts: { modules: modules.length, linked: 0, unlinked: modules.length, documents: 0, product: 0, service: 0 } }; }
  const source = loadSource(root);
  if (!source.ok) { return { ok: false, errors: source.errors, counts: { modules: modules.length, linked: 0, unlinked: modules.length, documents: loaded.documents.length, product: 0, service: 0 } }; }
  const service = serviceMap(source.source);
  const exceptions = exceptionList(source.source);
  const explicit = explicitLinks(source.source);
  const auto = automaticLinks(modules, loaded.documents, service);
  const byModule = new Map();
  const errors = [];
  const modulePaths = new Set(modules.map((m) => m.path));
  const documentPaths = new Set(loaded.documents.map((d) => d.path));

  // Explicit links first: they are stronger than an automatic match and they are
  // the only kind that may not be hidden by an exception.
  const explicitByModule = new Map();
  for (const link of explicit) {
    if (link.module === '' || link.document === '') {
      errors.push(problem('bad_entry', link.module || link.document || SOURCE_FILE, 'у связи нет модуля или документа'));
      continue;
    }
    if (link.reason === '') {
      errors.push(problem('link_without_reason', link.module + ' -> ' + link.document, 'нет причины явной связи'));
    }
    if (!modulePaths.has(link.module)) {
      errors.push(problem('link_to_missing', link.module, 'модуля нет в карте'));
      continue;
    }
    if (!documentPaths.has(link.document)) {
      errors.push(problem('link_to_missing', link.document, 'документа нет в реестре'));
      continue;
    }
    if (service.has(link.document)) {
      errors.push(problem('service_document_in_evidence', link.module + ' -> ' + link.document, 'служебный документ не доказывает связь'));
      continue;
    }
    const list = explicitByModule.get(link.module) || [];
    list.push({ document: link.document, how: 'явная запись', reason: link.reason });
    explicitByModule.set(link.module, list);
  }

  for (const module of modules) {
    const merged = (explicitByModule.get(module.path) || []).slice();
    for (const hit of auto.get(module.path) || []) {
      if (!merged.some((item) => item.document === hit.document)) {
        merged.push({ document: hit.document, how: hit.how, reason: '' });
      }
    }
    merged.sort((a, b) => (a.document < b.document ? -1 : a.document > b.document ? 1 : 0));
    byModule.set(module.path, merged);
    if (merged.length === 0) {
      const covering = exceptions.filter((e) => e.regex && e.regex.test(module.path));
      if (covering.length === 0) {
        errors.push(problem('module_unlinked', module.path, 'нет связи с документом и нет исключения'));
      }
    }
  }

  // Every exception must name a category and a reason, must cover at least one
  // collected module, and must not hide an explicit link.
  for (const entry of exceptions) {
    const id = entry.pattern || '(без шаблона)';
    if (entry.regex === null) {
      errors.push(problem('exception_without_pattern', id, 'шаблон не задан'));
      continue;
    }
    if (entry.reason === '') {
      errors.push(problem('exception_without_reason', id, 'нет причины исключения'));
    }
    if (entry.category === '') {
      errors.push(problem('exception_without_category', id, 'нет категории исключения'));
    }
    const covered = modules.filter((m) => entry.regex.test(m.path));
    if (covered.length === 0) {
      errors.push(problem('stale_module_exception', id, 'шаблон не покрывает ни одного модуля'));
    }
    for (const module of covered) {
      if (explicitByModule.has(module.path)) {
        errors.push(problem('exception_overlaps_link', id + ' / ' + module.path, 'исключение пересекается с явной связью'));
      }
    }
  }

  // Direction two: a registered document is either a product document with an
  // incoming link or a declared service document. Anything else is a gap.
  const incoming = new Map();
  for (const [modulePath, links] of byModule) {
    for (const link of links) {
      const list = incoming.get(link.document) || [];
      list.push(modulePath);
      incoming.set(link.document, list);
    }
  }
  for (const doc of loaded.documents) {
    if (service.has(doc.path)) { continue; }
    if ((incoming.get(doc.path) || []).length === 0) {
      errors.push(problem('document_unclassified', doc.path, 'документ не отнесён ни к продукту, ни к служебным'));
    }
  }
  for (const entry of source.source.service_documents || []) {
    const id = entry && typeof entry.file === 'string' ? entry.file : '(без файла)';
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) { continue; }
    if (typeof entry.reason !== 'string' || entry.reason.trim() === '') {
      errors.push(problem('service_without_reason', id, 'нет причины служебного документа'));
    }
    if (typeof entry.category !== 'string' || entry.category.trim() === '') {
      errors.push(problem('service_without_category', id, 'нет категории служебного документа'));
    }
    if (typeof entry.file === 'string' && !documentPaths.has(entry.file)) {
      errors.push(problem('service_missing', entry.file, 'служебного документа нет в реестре'));
    }
  }

  const data = {
    modules: modules,
    byModule: byModule,
    documents: loaded.documents,
    incoming: incoming,
    service: service,
    exceptions: exceptions,
    stats: counts(modules, byModule, loaded.documents, service)
  };
  // The rebuild does not compare the artifact with itself: write() renders the
  // same function the gate compares against, so the comparison belongs to the
  // check only.
  if (!o.skipArtifact) {
    const artifactPath = path.join(root, ARTIFACT_FILE);
    const expected = render(data);
    let actual = null;
    try {
      actual = fs.readFileSync(artifactPath, 'utf8');
    } catch (e) {
      errors.push(problem('artifact_missing', ARTIFACT_FILE, e.message));
    }
    if (actual !== null && actual !== expected) {
      errors.push(problem('artifact_stale', ARTIFACT_FILE, 'карта связей не совпадает с пересборкой'));
    }
  }
  return { ok: errors.length === 0, errors: errors, counts: data.stats, data: data };
}

function render(data) {
  const lines = [];
  const exceptionsByCategory = new Map();
  for (const entry of data.exceptions) {
    const list = exceptionsByCategory.get(entry.category) || [];
    list.push(entry);
    exceptionsByCategory.set(entry.category, list);
  }
  const coveredByException = new Map();
  for (const entry of data.exceptions) {
    if (!entry.regex) { continue; }
    for (const module of data.modules) {
      if (entry.regex.test(module.path)) {
        const list = coveredByException.get(entry.pattern) || [];
        list.push(module.path);
        coveredByException.set(entry.pattern, list);
      }
    }
  }
  const serviceByCategory = new Map();
  for (const entry of data.service.values()) {
    const category = typeof entry.category === 'string' ? entry.category : '';
    const list = serviceByCategory.get(category) || [];
    list.push(entry);
    serviceByCategory.set(category, list);
  }
  lines.push('# Карта связей кода и документов Perpl_onprem');
  lines.push('');
  lines.push('Артефакт принципа 17 процесса КОНТУР 2.0.0: каждый модуль продукта описан документом или '
    + 'честно объявлен исключением, каждый документ отнесён к продукту или к служебным. '
    + 'Связь доказывается машиной, а не утверждением человека; исключение — объявление пробела с причиной.');
  lines.push('');
  lines.push('## Пересборка и проверка');
  lines.push('');
  lines.push('Карта не правится руками: она собирается из карты модулей, реестра документов и источника '
    + 'связей `manifests/code-doc-links.json`.');
  lines.push('');
  lines.push('- Пересобрать карту: `node tools/code-doc-links-cli.js --write`.');
  lines.push('- Проверить карту: `node tools/code-doc-links-cli.js` (эта же проверка стоит воротами в CI).');
  lines.push('');
  lines.push('## Состав');
  lines.push('');
  lines.push('Модулей в карте модулей: ' + data.stats.modules + '. Со связью: ' + data.stats.linked
    + '. Без связи, под исключением: ' + data.stats.unlinked + '.');
  lines.push('');
  lines.push('Документов в реестре: ' + data.stats.documents + '. Продуктовых: ' + data.stats.product
    + '. Служебных: ' + data.stats.service + '.');
  lines.push('');
  lines.push('## Правила связей');
  lines.push('');
  lines.push('1. Модуль без связи и без исключения — красный.');
  lines.push('2. Исключение без причины или без категории — красный.');
  lines.push('3. Исключение, не покрывающее ни одного модуля, — красный: карта не хранит память о прошлом.');
  lines.push('4. Исключение, пересекающееся с явной связью, — красный: явная связь сильнее исключения.');
  lines.push('5. Связь с несуществующим модулем или документом — красный.');
  lines.push('6. Документ, не отнесённый ни к продукту, ни к служебным, — красный.');
  lines.push('7. Служебный документ в доказательствах связи — красный: упоминание в журнале не описание.');
  lines.push('8. Карта, отличающаяся от пересборки, — красный.');
  lines.push('');
  lines.push('Связь доказывается одним из способов: полный путь модуля в тексте документа; уникальное имя '
    + 'файла длиннее ' + MIN_STEM + ' символов без расширения по границам слова; имя каталога задачи для '
    + 'модулей `catalog/<задача>/…`; явная запись в источнике. Явная запись сильнее автоматического '
    + 'сопоставления и нужна там, где правила не видят настоящего описания.');
  lines.push('');
  lines.push('## Связи по модулям');
  lines.push('');
  lines.push('| Модуль | Документ | Как доказана |');
  lines.push('| --- | --- | --- |');
  for (const module of data.modules) {
    const links = data.byModule.get(module.path) || [];
    if (links.length === 0) { continue; }
    for (const link of links) {
      lines.push('| `' + module.path + '` | `' + link.document + '` | ' + link.how + ' |');
    }
  }
  lines.push('');
  lines.push('## Исключения по модулям');
  lines.push('');
  const categories = Array.from(exceptionsByCategory.keys()).sort();
  for (const category of categories) {
    const entries = exceptionsByCategory.get(category);
    lines.push('### ' + category);
    lines.push('');
    for (const entry of entries) {
      const covered = coveredByException.get(entry.pattern) || [];
      lines.push('- `' + entry.pattern + '` — ' + entry.reason + ' Модулей: ' + covered.length + '.');
    }
    lines.push('');
  }
  lines.push('## Документы продукта');
  lines.push('');
  lines.push('| Документ | Входящих связей |');
  lines.push('| --- | --- |');
  for (const doc of data.documents) {
    if (data.service.has(doc.path)) { continue; }
    lines.push('| `' + doc.path + '` | ' + (data.incoming.get(doc.path) || []).length + ' |');
  }
  lines.push('');
  lines.push('## Служебные документы');
  lines.push('');
  const serviceCategories = Array.from(serviceByCategory.keys()).sort();
  for (const category of serviceCategories) {
    lines.push('### ' + category);
    lines.push('');
    for (const entry of serviceByCategory.get(category)) {
      lines.push('- `' + entry.file + '` — ' + entry.reason);
    }
    lines.push('');
  }
  lines.push('Служебные документы не участвуют в доказательствах связей: упоминание имени файла в журнале, '
    + 'оглавлении или карте не является описанием модуля.');
  lines.push('');
  return lines.join('\n');
}

function write(options) {
  const o = options || {};
  const root = o.root || '.';
  const built = build({ root: root, skipArtifact: true });
  if (!built.ok) { return built; }
  const target = path.join(root, ARTIFACT_FILE);
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.writeFileSync(target, render(built.data), 'utf8');
  return { ok: true, errors: [], counts: built.counts };
}

module.exports = {
  verify: build,
  build: build,
  render: render,
  write: write,
  globToRegExp: globToRegExp,
  stemOf: stemOf,
  SOURCE_FILE: SOURCE_FILE,
  ARTIFACT_FILE: ARTIFACT_FILE,
  DOCS_REGISTRY: DOCS_REGISTRY,
  MODULE_MAP_SOURCE: MODULE_MAP_SOURCE,
  MIN_STEM: MIN_STEM
};
