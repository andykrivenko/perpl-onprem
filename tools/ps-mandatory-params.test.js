'use strict';
// Guards the class of defect that stopped the П44 window: installer/fok/bootstrap-fok.ps1
// called Join-Path without its mandatory ChildPath, the window task runs PowerShell
// without -NonInteractive, so the parameter was asked interactively and the loader
// waited for input for 140 minutes until the outer limit killed it. Facts of that run
// are in the defect record of docs/perpl-okno-zhivogo-progona-fok.md.
// Run: node --test tools/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const ROOT = path.join(__dirname, '..');

// Static scan: every Join-Path call in every tracked .ps1 and .psm1 must carry both
// Path and ChildPath, either as named parameters or as two positional arguments.
// PowerShell itself parses the files, so the check sees real commands, not text.
// The list of files comes from git: walking the whole work tree costs minutes on a
// Windows runner and would dive into .git as well.
const SCAN = `
$ErrorActionPreference = 'Stop'
$listPath = $args[0]
$root = $args[1]
$files = @([System.IO.File]::ReadAllLines($listPath) | Where-Object { $_.Trim().Length -gt 0 })
$violations = @()
foreach ($rel in $files) {
    $full = [System.IO.Path]::Combine($root, ($rel -replace '/', [System.IO.Path]::DirectorySeparatorChar))
    if (-not (Test-Path -LiteralPath $full)) { continue }
    $tokens = $null; $errors = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($full, [ref]$tokens, [ref]$errors)
    $cmds = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.CommandAst] -and $n.GetCommandName() -eq 'Join-Path' }, $true)
    foreach ($c in $cmds) {
        $positional = 0
        $named = @()
        $seenCommand = $false
        foreach ($e in $c.CommandElements) {
            if (-not $seenCommand) { $seenCommand = $true; continue }
            if ($e -is [System.Management.Automation.Language.CommandParameterAst]) { $named += $e.ParameterName } else { $positional++ }
        }
        $child = @($named | Where-Object { $_ -like 'Child*' }).Count -gt 0
        if ((-not $child) -and $positional -lt 2) {
            $violations += [pscustomobject]@{
                file = $rel
                line = $c.Extent.StartLineNumber
                text = $c.Extent.Text
            }
        }
    }
}
[pscustomobject]@{ scanned = $files.Count; violations = @($violations) } | ConvertTo-Json -Depth 5 -Compress
`;

// Behaviour probe: the broken line and its fixed twin, each run under -NonInteractive
// with a time limit. The broken one must refuse fast with the mandatory parameter
// named, instead of waiting for input; the fixed one must produce the path.
const BROKEN = `$root = [System.IO.Path]::GetTempPath()
$instBase = Join-Path (Join-Path $root 'releases\\installer')
Write-Output ('GOT:' + $instBase)
`;
const FIXED = `$root = [System.IO.Path]::GetTempPath()
$instBase = Join-Path $root 'releases\\installer'
Write-Output ('GOT:' + $instBase)
`;

function findPowerShell() {
  for (const exe of ['powershell', 'pwsh']) {
    const probe = spawnSync(exe, ['-NoProfile', '-NonInteractive', '-Command', '$PSVersionTable.PSVersion.Major'], { encoding: 'utf8' });
    if (probe.status === 0) { return exe; }
  }
  assert.fail('PowerShell не найден: статический разбор и проба невозможны');
}

const PS = findPowerShell();

// PowerShell colours and wraps its errors, so the text is compared after the
// escape sequences are removed and the runs of whitespace are collapsed.
function clean(text) {
  return String(text)
    .replace(/\u001b\[[0-9;]*m/g, '')
    .replace(/\s\|\s/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function tmpDir(prefix) {
  return fs.mkdtempSync(path.join(os.tmpdir(), prefix));
}

function runScript(text, timeoutMs) {
  const dir = tmpDir('ps-probe-');
  const file = path.join(dir, 'probe.ps1');
  fs.writeFileSync(file, text, 'utf8');
  const started = Date.now();
  const r = spawnSync(PS, ['-NoProfile', '-NonInteractive', '-File', file], { encoding: 'utf8', timeout: timeoutMs });
  return { status: r.status, signal: r.signal, stdout: r.stdout || '', stderr: r.stderr || '', elapsed: Date.now() - started };
}

test('every Join-Path in the PowerShell sources carries Path and ChildPath', () => {
  const listed = spawnSync('git', ['-C', ROOT, 'ls-files', '*.ps1', '*.psm1'], { encoding: 'utf8' });
  assert.strictEqual(listed.status, 0, 'перечень исходников получен из git: ' + clean(listed.stderr).slice(0, 200));
  const files = listed.stdout.split(/\r?\n/).filter((line) => line.trim().length > 0);
  assert.ok(files.length > 50, 'исходников PowerShell в перечне: ' + files.length);
  const dir = tmpDir('ps-scan-');
  const script = path.join(dir, 'scan.ps1');
  const listPath = path.join(dir, 'files.txt');
  fs.writeFileSync(script, SCAN, 'utf8');
  fs.writeFileSync(listPath, files.join('\n') + '\n', 'utf8');
  const r = spawnSync(PS, ['-NoProfile', '-NonInteractive', '-File', script, listPath, ROOT], { encoding: 'utf8', timeout: 180000 });
  assert.strictEqual(r.status, 0, 'разбор исходников завершился без отказа: ' + clean(r.stderr).slice(0, 300));
  const result = JSON.parse(r.stdout.trim());
  assert.strictEqual(result.scanned, files.length, 'разобраны все файлы перечня');
  const bad = (result.violations || []).map((v) => v.file + ':' + v.line + ' ' + v.text);
  assert.deepStrictEqual(bad, [], 'у вызова Join-Path не хватает обязательного ChildPath: ' + bad.join(' | '));
});

test('a missing mandatory parameter refuses fast under -NonInteractive instead of waiting for input', () => {
  const broken = runScript(BROKEN, 20000);
  assert.strictEqual(broken.signal, null, 'проба не снята по времени: значит PowerShell ждал ввода');
  assert.ok(broken.elapsed < 20000, 'отказ получен за ' + broken.elapsed + ' мс');
  const refusal = clean(broken.stderr);
  assert.match(refusal, /missing mandatory parameters: ChildPath/i, 'отказ называет недостающий параметр: ' + refusal.slice(0, 300));
  assert.match(broken.stdout, /GOT:\s*$/m, 'путь не собран, потому что вызов отказал');
  const fixed = runScript(FIXED, 20000);
  assert.strictEqual(fixed.status, 0, 'исправленная строка выполняется без отказа: ' + clean(fixed.stderr).slice(0, 300));
  assert.match(fixed.stdout, /releases[\\/]installer/, 'исправленная строка собирает путь целиком: ' + fixed.stdout.trim());
});

test('the bootstrap launcher asks PowerShell for a non-interactive run', () => {
  const launcher = fs.readFileSync(path.join(ROOT, 'installer', 'fok', 'run-bootstrap.cmd'), 'utf8');
  assert.match(launcher, /powershell\s+-NoProfile\s+-NonInteractive\s+-ExecutionPolicy\s+Bypass\s+-File/i, 'запускатор загрузчика несёт -NonInteractive');
});
