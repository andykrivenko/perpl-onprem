'use strict';
// Addresses of live nodes (П9). Documents and code of the product must not carry
// the addresses and ports of real nodes: an address in a document is a copy that
// rots, and an address in code is a hard-wired dependency on one site. The
// addresses were removed from the documents by hand once; a hand removal is not a
// guarantee, because the next paragraph or the next test brings one back. This
// gate keeps the rule from the sources instead of from memory:
//
//   1. a live address outside the whitelist is a defect;
//   2. a whitelist entry without a category or a reason is a defect;
//   3. a whitelist entry whose address is not in its file is a defect: the list
//      keeps no memory of the past and a dead entry hides a real one.
//
// What counts as a live address: an IPv4 address with or without a port, and a
// public ngrok host name (ngrok.io, ngrok-free.app, ngrok-free.dev, ngrok.app and
// their subdomains). A port outside 1-65535 is not a port, and an octet above 255
// is not an address, so those forms are not findings. An address written without a
// port is the same defect as one with a port: the port is what made the address
// look like a target, not what made it the address of a site, and a document that
// names the node without its port names it just as well. The form with a port is
// reported once, with the port; the bare form does not report it a second time.
//
// Loopback and the all-zero address are excluded by rule rather than by the
// whitelist: 127.0.0.1 and 0.0.0.0 name no site, and listing every local port of
// every test would turn the whitelist into noise that hides a real entry. The
// whitelist is for real-looking values that are examples, samples or test data,
// and every entry has to say so.
//
// The manifest itself is not scanned: it is the list of allowed addresses, so
// scanning it would refuse the list by its own content.
const fs = require('fs');
const path = require('path');

const SOURCE_FILE = 'manifests/netaddr-scan.json';

// GROUPS is the scanned scope: the documents and the code of the product. Build
// output, caches and the working copy of git are not the product, so they stay
// out; an address there is regenerated from the sources that are scanned.
const GROUPS = ['docs', 'tools', 'catalog', 'installer', 'server', 'bootstrap', 'bin', 'config', 'tests', 'manifests', '.github', 'instructions'];
const ROOT_FILES = ['.md', '.json', '.yml', '.yaml', '.ps1', '.py', '.js'];
const EXTS = ['.md', '.py', '.js', '.mjs', '.ps1', '.psm1', '.cmd', '.sh', '.json', '.yml', '.yaml', '.txt', '.template', '.cfg', '.ini'];
const SKIP_DIRS = new Set(['.git', 'node_modules', '__pycache__', '.pytest_cache', 'dist', 'releases', 'state', '.venv', 'venv']);

// The ngrok domains are the public ones a tunnel address is made of. A reserved
// address, a dev domain and a static domain all end with one of them.
const NGROK_DOMAINS = ['ngrok-free.app', 'ngrok-free.dev', 'ngrok.app', 'ngrok.io'];
const NGROK_RE = new RegExp('(?<![\\w.-])((?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\\.)+(?:'
  + NGROK_DOMAINS.map((d) => d.replace(/\./g, '\\.')).join('|') + '))(?!\\w|-)', 'gi');
const IP_PORT_RE = /(?<![\w.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3}):(\d{1,5})(?!\w)/g;
// IP_BARE_RE keeps an address that carries no port. The lookahead refuses the form
// with a port, which IP_PORT_RE already reports, and a fifth dotted number, which
// is not an IPv4 address; a letter or a digit right after the last octet means the
// numbers are part of a longer name. A sentence period after the address is not a
// reason to miss it, so a dot is refused only when a digit follows it.
const IP_BARE_RE = /(?<![\w.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\w:])(?!\.\d)/g;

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

// collect() returns every scanned file of the product, sorted by path so that the
// report does not depend on the file system order, and skips the manifest itself.
function collect(root) {
  const found = [];
  const visit = (rel) => {
    let entries;
    try {
      entries = fs.readdirSync(path.join(root, rel), { withFileTypes: true });
    } catch (e) {
      return;
    }
    entries.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
    for (const entry of entries) {
      const child = rel === '' ? entry.name : rel + '/' + entry.name;
      if (entry.isDirectory()) {
        if (SKIP_DIRS.has(entry.name)) { continue; }
        if (rel === '' && !GROUPS.includes(entry.name)) { continue; }
        visit(child);
        continue;
      }
      if (!entry.isFile()) { continue; }
      if (child === SOURCE_FILE) { continue; }
      if (rel === '' && !ROOT_FILES.some((ext) => entry.name.endsWith(ext))) { continue; }
      if (!EXTS.some((ext) => entry.name.endsWith(ext))) { continue; }
      found.push(child);
    }
  };
  visit('');
  found.sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
  return found;
}

// octetsAreValid keeps a value whose octet is above 255 out of the findings: such
// an octet does not name an address. Four numbers with a valid port are kept as a
// finding even when they were meant as a version, because on paper that form is
// an address and the gate cannot read the intent.
function octetsAreValid(octets) {
  return octets.every((o) => Number(o) <= 255);
}

function isLoopback(octets) {
  return Number(octets[0]) === 127;
}

function isAllZero(octets) {
  return octets.every((o) => Number(o) === 0);
}

function portIsValid(port) {
  const n = Number(port);
  return n >= 1 && n <= 65535;
}

// findingsOf() returns the live addresses of one text with their line numbers.
// All three matchers are applied to the same text, so an ngrok address written
// with a port is reported once, as its host name: the host is the part that names
// the node, and the port of a tunnel address is assigned by the service. An IPv4
// address with a port is likewise reported once, with its port.
function findingsOf(text) {
  const out = [];
  const lineAt = (index) => text.slice(0, index).split('\n').length;
  let m;
  IP_PORT_RE.lastIndex = 0;
  while ((m = IP_PORT_RE.exec(text)) !== null) {
    const octets = [m[1], m[2], m[3], m[4]];
    if (!octetsAreValid(octets) || isLoopback(octets) || isAllZero(octets)) { continue; }
    if (!portIsValid(m[5])) { continue; }
    out.push({ address: m[0], line: lineAt(m.index) });
  }
  IP_BARE_RE.lastIndex = 0;
  while ((m = IP_BARE_RE.exec(text)) !== null) {
    const octets = [m[1], m[2], m[3], m[4]];
    if (!octetsAreValid(octets) || isLoopback(octets) || isAllZero(octets)) { continue; }
    out.push({ address: m[0], line: lineAt(m.index) });
  }
  NGROK_RE.lastIndex = 0;
  while ((m = NGROK_RE.exec(text)) !== null) {
    out.push({ address: m[1].toLowerCase(), line: lineAt(m.index) });
  }
  return out;
}

function entryKey(file, address) {
  return file + '\u0000' + address;
}

// normalizeAddress() gives one spelling to an address from the text and from the
// whitelist: ngrok host names are lower case by definition, an IPv4 address with a
// port has no other spelling.
function normalizeAddress(address) {
  return String(address).trim().toLowerCase();
}

function loadAllowlist(root) {
  const read = readJson(root, SOURCE_FILE);
  if (!read.ok) { return read; }
  const value = read.value || {};
  const entries = Array.isArray(value.allowlist) ? value.allowlist : null;
  if (entries === null) {
    return { ok: false, errors: [problem('no_allowlist', SOURCE_FILE, 'поле allowlist отсутствует или не массив')] };
  }
  return { ok: true, value: value, entries: entries };
}

function build(options) {
  const o = options || {};
  const root = o.root || '.';
  const loaded = loadAllowlist(root);
  if (!loaded.ok) { return { ok: false, errors: loaded.errors, counts: { files: 0, findings: 0, listed: 0 } }; }

  const errors = [];
  const files = collect(root);
  const texts = new Map();
  for (const file of files) {
    try {
      texts.set(file, fs.readFileSync(path.join(root, file), 'utf8'));
    } catch (e) {
      errors.push(problem('unreadable', file, e.message));
    }
  }

  const allowed = new Map();
  for (const entry of loaded.entries) {
    const file = typeof entry.file === 'string' ? entry.file.split(path.sep).join('/') : '';
    const address = typeof entry.address === 'string' ? normalizeAddress(entry.address) : '';
    const category = typeof entry.category === 'string' ? entry.category.trim() : '';
    const reason = typeof entry.reason === 'string' ? entry.reason.trim() : '';
    const id = (file || '?') + ' ' + (address || '?');
    if (!file || !address) {
      errors.push(problem('entry_incomplete', id, 'запись без файла или без адреса'));
      continue;
    }
    if (!category || !reason) {
      errors.push(problem('entry_without_reason', id, 'запись без категории или без причины'));
      continue;
    }
    const key = entryKey(file, address);
    if (allowed.has(key)) {
      errors.push(problem('duplicate_entry', id, 'адрес указан в этом файле дважды'));
      continue;
    }
    allowed.set(key, entry);
  }

  const findings = [];
  for (const file of files) {
    const text = texts.get(file);
    if (text === undefined) { continue; }
    for (const found of findingsOf(text)) {
      findings.push({ file: file, address: found.address, line: found.line });
    }
  }
  findings.sort((a, b) => (a.file < b.file ? -1 : a.file > b.file ? 1
    : a.line - b.line !== 0 ? a.line - b.line : (a.address < b.address ? -1 : a.address > b.address ? 1 : 0)));

  const seen = new Set();
  for (const finding of findings) {
    const key = entryKey(finding.file, finding.address);
    seen.add(key);
    if (!allowed.has(key)) {
      errors.push(problem('address_not_listed', finding.file + ' ' + finding.address,
        'строка ' + finding.line));
    }
  }

  for (const [key, entry] of allowed) {
    if (!seen.has(key)) {
      const file = key.split('\u0000')[0];
      const address = key.split('\u0000')[1];
      errors.push(problem('dead_entry', file + ' ' + address,
        texts.has(file) ? 'адреса нет в файле' : 'файла нет в дереве'));
    }
  }

  return {
    ok: errors.length === 0,
    errors: errors,
    counts: { files: files.length, findings: findings.length, listed: allowed.size }
  };
}

function verify(options) {
  return build(options);
}

module.exports = {
  verify: verify,
  build: build,
  collect: collect,
  findingsOf: findingsOf,
  SOURCE_FILE: SOURCE_FILE,
  GROUPS: GROUPS,
  EXTS: EXTS,
  NGROK_DOMAINS: NGROK_DOMAINS
};
