'use strict';
// Module map of the product (КОНТУР 2.0.0, artifact 7 of section 4, principles
// 16 and 17). The inventory itself is collected by machine: the list of files
// comes from the directories and extensions below, never from a hand-written
// list, otherwise a new file would silently stay outside the map. What a machine
// cannot know is the purpose, so the purpose and the architectural role of every
// file live in the map source manifests/module-map.json and are written by a
// human or an agent. The artifact docs/module-map.md is rendered from both, so it
// is rebuilt with one command instead of being edited by hand.
//
// The check is the gate: a collected file without an entry is a defect, an entry
// without a purpose or with a role outside the four allowed ones is a defect, an
// entry for a file that is gone or lies outside the collected scope is a defect
// too, and an artifact that differs from the render is a defect. A missing map
// is never a pass: a map that cannot be read is a defect, not an absence of
// defects.
const fs = require('fs');
const path = require('path');

// The two paths are written with forward slashes and are not built with
// path.join on purpose: they double as identifiers in the gate report. Built with
// path.join they carried the platform separator, and the same defect was reported
// as 'docs\module-map.md' on Windows against 'docs/module-map.md' on Linux, so the
// negative scenarios of the gate went red on the Windows CI leg only. fs accepts
// forward slashes on Windows, so one spelling serves both the file system and the
// report.
const SOURCE_FILE = 'manifests/module-map.json';
const ARTIFACT_FILE = 'docs/module-map.md';
const ROLES = ['установка', 'исполнение', 'контроль', 'документ'];

// GROUPS is the collected scope. A directory that is not listed here stays
// outside the map on purpose: tests/ holds the checks of the product rather than
// the product, docs/ is the document catalog with its own registry, and
// config/, state/, releases/, dist/ are data and build output.
const GROUPS = [
  { id: 'tools', dir: 'tools', title: 'Инструменты, мосты и проверки',
    exts: ['.ps1', '.py', '.js', '.cmd', '.sh'] },
  { id: 'catalog', dir: 'catalog', title: 'Задачи каталога Prefect',
    exts: ['.py', '.md'] },
  { id: 'installer', dir: 'installer', title: 'Установщик',
    exts: ['.py', '.ps1', '.cmd', '.md'] },
  { id: 'bin', dir: 'bin', title: 'Пусковые обёртки узла',
    exts: ['.ps1', '.cmd', '.md'] },
  { id: 'bootstrap', dir: 'bootstrap', title: 'Загрузчик и доступ',
    exts: ['.ps1', '.md'] },
  { id: 'server', dir: 'server', title: 'Серверная часть подключения',
    exts: ['.ps1', '.md'] }
];

const SKIP_DIRS = new Set(['__pycache__', '.git', 'node_modules']);

function problem(code, id, detail) {
  return { code: code, id: id, detail: detail || '' };
}

function walk(root, group, out) {
  const base = path.join(root, group.dir);
  let entries;
  try {
    entries = fs.readdirSync(base, { withFileTypes: true });
  } catch (e) {
    return;
  }
  entries.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  for (const entry of entries) {
    const full = path.join(base, entry.name);
    if (entry.isDirectory()) {
      if (SKIP_DIRS.has(entry.name)) { continue; }
      walk(root, { id: group.id, exts: group.exts, dir: path.join(group.dir, entry.name) }, out);
      continue;
    }
    if (!entry.isFile()) { continue; }
    if (SKIP_DIRS.has(path.basename(entry.name))) { continue; }
    if (!group.exts.some((ext) => entry.name.endsWith(ext))) { continue; }
    out.push({
      path: path.relative(root, full).split(path.sep).join('/'),
      group: group.id,
      dir: group.dir.split(path.sep)[0]
    });
  }
}

// collect() returns every product file of the collected scope, sorted by path so
// that the render and the report do not depend on the file system order.
function collect(root) {
  const found = [];
  for (const group of GROUPS) {
    walk(root, group, found);
  }
  found.sort((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0));
  return found;
}

function loadSource(root) {
  const file = path.join(root, SOURCE_FILE);
  let raw;
  try {
    raw = fs.readFileSync(file, 'utf8');
  } catch (e) {
    return { ok: false, errors: [problem('unreadable', SOURCE_FILE, e.message)] };
  }
  let source;
  try {
    source = JSON.parse(raw);
  } catch (e) {
    return { ok: false, errors: [problem('bad_json', SOURCE_FILE, e.message)] };
  }
  if (!source || typeof source !== 'object' || Array.isArray(source)
      || !Array.isArray(source.entries)) {
    return { ok: false, errors: [problem('bad_source', SOURCE_FILE, 'entries is not an array')] };
  }
  return { ok: true, source: source };
}

function byPath(entries) {
  const map = new Map();
  for (const entry of entries) {
    if (entry && typeof entry.path === 'string') { map.set(entry.path, entry); }
  }
  return map;
}

function roleCounts(files, described) {
  const counts = {};
  ROLES.forEach((role) => { counts[role] = 0; });
  for (const file of files) {
    const entry = described.get(file.path);
    if (entry && ROLES.includes(entry.role)) { counts[entry.role] += 1; }
  }
  return counts;
}

function render(root, files, described) {
  const counts = roleCounts(files, described);
  const lines = [];
  lines.push('# Карта модулей продукта Perpl_onprem');
  lines.push('');
  lines.push('Артефакт 7 раздела 4 процесса КОНТУР 2.0.0: инвентарь существующего. '
    + 'Перечень файлов собирается машиной, назначение и роль пишет человек или агент. '
    + 'Файл, отсутствующий в карте, — дефект; запись без описания — тоже (принципы 16 и 17).');
  lines.push('');
  lines.push('## Пересборка и проверка');
  lines.push('');
  lines.push('Карта не правится руками: она собирается из перечня файлов и источника описаний '
    + '`manifests/module-map.json`.');
  lines.push('');
  lines.push('- Пересобрать карту: `node tools/module-map-cli.js --write`.');
  lines.push('- Проверить карту: `node tools/module-map-cli.js` (эта же проверка стоит воротами в CI).');
  lines.push('- Добавить файл: описать его в источнике, затем пересобрать карту.');
  lines.push('');
  lines.push('## Состав');
  lines.push('');
  lines.push('Всего файлов в карте: ' + files.length + '.');
  lines.push('');
  lines.push('| Роль | Файлов |');
  lines.push('| --- | --- |');
  for (const role of ROLES) {
    lines.push('| ' + role + ' | ' + counts[role] + ' |');
  }
  lines.push('');
  lines.push('Что входит в карту: каталоги `tools/`, `catalog/`, `installer/`, `bin/`, `bootstrap/`, '
    + '`server/` и файлы расширений `.ps1`, `.py`, `.js`, `.cmd`, `.sh`, `.md`.');
  lines.push('');
  lines.push('Что не входит и почему: `tests/` — проверки продукта, а не продукт; `docs/` — каталог '
    + 'документов со своим реестром и своими воротами; `config/`, `state/`, `releases/`, `dist/`, '
    + '`build/` — данные площадки и вывод сборки; `__pycache__`, `node_modules` и двоичные файлы без '
    + 'расширения (например `tools/gitleaks`) — не модули продукта.');
  lines.push('');
  lines.push('## Правила карты');
  lines.push('');
  lines.push('1. Файл продукта из собранного перечня без записи в карте — красный.');
  lines.push('2. Запись без назначения или с ролью вне четырёх допустимых — красный.');
  lines.push('3. Запись для файла, которого нет или который вне перечня, — красный: карта не хранит память о прошлом.');
  lines.push('4. Карта, отличающаяся от пересборки, — красный: артефакт обязан совпадать с источником.');
  for (const group of GROUPS) {
    const rows = files.filter((file) => file.group === group.id);
    lines.push('');
    lines.push('## ' + group.title + ' (`' + group.dir + '/`)');
    lines.push('');
    lines.push('Файлов: ' + rows.length + '.');
    lines.push('');
    lines.push('| Файл | Роль | Назначение |');
    lines.push('| --- | --- | --- |');
    for (const file of rows) {
      const entry = described.get(file.path) || {};
      const purpose = typeof entry.purpose === 'string' ? entry.purpose.trim() : '';
      lines.push('| `' + file.path + '` | ' + (entry.role || '') + ' | ' + purpose + ' |');
    }
  }
  lines.push('');
  return lines.join('\n');
}

// verify() is the gate. It reports every defect it finds instead of stopping at
// the first one, because a builder needs the whole list to fix a change once.
function verify(options) {
  const o = options || {};
  const root = o.root || '.';
  const files = collect(root);
  const source = loadSource(root);
  if (!source.ok) {
    return { ok: false, errors: source.errors, counts: { files: files.length, described: 0 } };
  }
  const errors = [];
  const seen = new Set();
  const described = new Map();
  for (const entry of source.source.entries) {
    const id = entry && typeof entry.path === 'string' ? entry.path : '(без пути)';
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) {
      errors.push(problem('bad_entry', id, 'запись не объект'));
      continue;
    }
    if (typeof entry.path !== 'string' || entry.path.trim() === '') {
      errors.push(problem('bad_entry', id, 'у записи нет пути'));
      continue;
    }
    if (seen.has(entry.path)) {
      errors.push(problem('duplicate_entry', entry.path, 'путь описан дважды'));
      continue;
    }
    seen.add(entry.path);
    const purpose = typeof entry.purpose === 'string' ? entry.purpose.trim() : '';
    if (purpose === '') {
      errors.push(problem('entry_without_purpose', entry.path, 'нет назначения'));
    }
    if (!ROLES.includes(entry.role)) {
      errors.push(problem('role_invalid', entry.path, 'роль: ' + String(entry.role)));
    }
    described.set(entry.path, entry);
  }
  const collected = new Set(files.map((file) => file.path));
  for (const file of files) {
    if (!seen.has(file.path)) {
      errors.push(problem('missing_entry', file.path, 'файл продукта без записи в карте'));
    }
  }
  for (const entryPath of seen) {
    if (!collected.has(entryPath)) {
      errors.push(problem('stale_entry', entryPath, 'запись для файла вне собранного перечня'));
    }
  }
  const artifactPath = path.join(root, ARTIFACT_FILE);
  const expected = render(root, files, described);
  let actual = null;
  try {
    actual = fs.readFileSync(artifactPath, 'utf8');
  } catch (e) {
    errors.push(problem('artifact_missing', ARTIFACT_FILE, e.message));
  }
  if (actual !== null && actual !== expected) {
    errors.push(problem('artifact_stale', ARTIFACT_FILE, 'карта не совпадает с пересборкой'));
  }
  return {
    ok: errors.length === 0,
    errors: errors,
    counts: { files: files.length, described: described.size }
  };
}

function write(options) {
  const o = options || {};
  const root = o.root || '.';
  const files = collect(root);
  const source = loadSource(root);
  if (!source.ok) {
    return { ok: false, errors: source.errors, counts: { files: files.length, described: 0 } };
  }
  const described = byPath(source.source.entries);
  const artifactPath = path.join(root, ARTIFACT_FILE);
  fs.mkdirSync(path.dirname(artifactPath), { recursive: true });
  fs.writeFileSync(artifactPath, render(root, files, described), 'utf8');
  return { ok: true, errors: [], counts: { files: files.length, described: described.size } };
}

module.exports = { collect, render, verify, write, ROLES, GROUPS, SOURCE_FILE, ARTIFACT_FILE };
