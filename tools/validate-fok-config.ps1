# validate-fok-config.ps1 -- standalone check of the FOK installer configuration.
# Prints a key=value protocol, the same style as the node queue script: what was checked,
# the result, and every warning. Exit codes: 0 clean, 1 red, 2 environment problem.
# The validation rules live in installer\fok\config-validate.ps1 and are shared with
# install-fok.ps1, so a green check here means the installer will accept the same file.
# powershell -ExecutionPolicy Bypass -File tools\validate-fok-config.ps1 [-Config <path>] [-Schema <path>]

param(
    [string]$Config,
    [string]$Schema
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (-not $Config) { $Config = Join-Path (Join-Path $repoRoot 'config') 'example.json' }
if (-not $Schema) { $Schema = Join-Path (Join-Path $repoRoot 'config') 'schema.json' }
$lib = Join-Path (Join-Path (Join-Path $repoRoot 'installer') 'fok') 'config-validate.ps1'
if (-not (Test-Path $lib)) {
    Write-Host ('CHECK lib=absent path=' + $lib)
    exit 2
}
. $lib
Write-Host ('CHECK config=' + $Config)
Write-Host ('CHECK schema=' + $Schema)
try {
    $cfg = Read-PerplFokConfig -Path $Config -SchemaPath $Schema
} catch {
    Write-Host ('RESULT red reason=' + $_.Exception.Message)
    exit 1
}
$svcCount = @($cfg.doc.services).Count
$portCount = @($cfg.doc.ports_check).Count
Write-Host ('RESULT green services=' + $svcCount + ' ports=' + $portCount + ' warnings=' + $cfg.warnings.Count)
foreach ($w in $cfg.warnings) { Write-Host ('WARN ' + $w) }
exit 0
