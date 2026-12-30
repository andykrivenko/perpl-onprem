#requires -Version 5.1
# window-dryrun.ps1 - dry run of the window scripts of appendix A of
# docs/perpl-okno-zhivogo-progona-fok.md without touching a real node.
#
# What it does: reads the powershell blocks of sections A.1 to A.5 from the document,
# rewrites the node paths C:\ngrok-window and C:\Perpl_onprem into a sandbox under
# %TEMP%, writes the scripts there and runs them while every external dependency is
# replaced by a stub defined in this process: Get-CimInstance, Invoke-WebRequest,
# Start-Process, Stop-Process, Get-Service, Stop-Service, Start-Service, Start-Sleep.
# No installer, no uninstall, no nssm, no ngrok and no service is started: the real
# programs are never called, only the control flow of the scripts is checked.
#
# The sandbox brings its own stubs the scripts expect on disk: bootstrap/common.psm1
# with Stop-PerplService and bootstrap/uninstall-fok.ps1. The stub module is the only
# thing the import check of A.5 can see, so a broken import check shows up here.
#
# Exit code: 0 when every case passed, 1 when anything failed. Every case prints one
# line DRYRUN PASS <case> or DRYRUN FAIL <case>: <reason>.
#
# Usage on a Windows node with PowerShell 5.1:
#   powershell -ExecutionPolicy Bypass -File tools\window-dryrun.ps1
# The document path is resolved from the script location; the sandbox is removed at
# the end unless -Keep is given.

param(
    [string]$Doc = '',
    [switch]$Keep
)

$ErrorActionPreference = 'Stop'

if (-not $Doc) {
    $repoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
    $Doc = Join-Path (Join-Path $repoRoot 'docs') 'perpl-okno-zhivogo-progona-fok.md'
}
if (-not (Test-Path -LiteralPath $Doc)) { throw ('document not found: ' + $Doc) }

$global:dryFailures = 0
$global:dryRoot = Join-Path $env:TEMP ('perpl-window-dryrun-' + (Get-Date).ToString('yyyyMMddHHmmss'))
$global:dryWin = Join-Path $global:dryRoot 'ngrok-window'
$global:dryPerpl = Join-Path $global:dryRoot 'Perpl_onprem'
$global:dryAddr = 'dryrun.example.invalid:443'

function Write-Case([string]$Name, [bool]$Ok, [string]$Reason) {
    if ($Ok) { Write-Output ('DRYRUN PASS ' + $Name); return }
    $global:dryFailures = $global:dryFailures + 1
    Write-Output ('DRYRUN FAIL ' + $Name + ': ' + $Reason)
}

function Get-DocBlock([string]$DocPath, [string]$Name) {
    $lines = @(Get-Content -LiteralPath $DocPath)
    $start = -1
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -like ('### *' + $Name)) { $start = $i; break }
    }
    if ($start -lt 0) { throw ('section not found in the document: ' + $Name) }
    $open = -1
    for ($i = $start + 1; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -like '### *') { break }
        if ($lines[$i].Trim() -eq '```powershell') { $open = $i; break }
    }
    if ($open -lt 0) { throw ('powershell block not found in the section: ' + $Name) }
    $out = New-Object System.Collections.Generic.List[string]
    for ($i = $open + 1; $i -lt $lines.Count; $i++) {
        if ($lines[$i].Trim() -eq '```') { return ($out -join "`r`n") }
        $out.Add($lines[$i])
    }
    throw ('unterminated powershell block in the section: ' + $Name)
}

function Convert-ToSandbox([string]$Text) {
    $t = $Text.Replace('C:\ngrok-window', $global:dryWin)
    $t = $t.Replace('C:\Perpl_onprem', $global:dryPerpl)
    return $t
}

# Stubs of the external world. The scripts and the library call these names, and a
# function wins over a cmdlet, so the real host is never touched.
$global:fakeProcs = @()

function Get-CimInstance {
    param([string]$ClassName, [string]$Filter)
    return @()
}

function Invoke-WebRequest {
    param([string]$Uri, [switch]$UseBasicParsing, [int]$TimeoutSec)
    $content = '{"tunnels":[{"public_url":"tcp://' + $global:dryAddr + '"}]}'
    return [pscustomobject]@{ Content = $content; StatusCode = 200 }
}

function Start-Process {
    param(
        [string]$FilePath,
        $ArgumentList,
        [string]$WindowStyle,
        [string]$RedirectStandardOutput,
        [string]$RedirectStandardError,
        [switch]$PassThru,
        [switch]$NoNewWindow
    )
    $global:fakeProcs += $FilePath
    $obj = New-Object psobject
    $obj | Add-Member NoteProperty Id (4242 + $global:fakeProcs.Count)
    $obj | Add-Member NoteProperty Handle 1
    $obj | Add-Member NoteProperty ExitCode 0
    $obj | Add-Member ScriptMethod WaitForExit { param($ms) return $true }
    return $obj
}

function Stop-Process {
    [CmdletBinding()]
    param([int]$Id, [switch]$Force)
}

function Get-Service {
    [CmdletBinding()]
    param([string]$Name)
    return [pscustomobject]@{ Name = $Name; Status = 'Running' }
}

function Stop-Service {
    [CmdletBinding()]
    param([string]$Name, [switch]$Force)
}

function Start-Service {
    [CmdletBinding()]
    param([string]$Name)
}

function Start-Sleep {
    param([int]$Seconds, [int]$Milliseconds)
}

function Get-Journal([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return '' }
    return (Get-Content -LiteralPath $Path -Raw)
}

function Test-JournalHas([string]$Journal, [string]$Text) {
    return $Journal.Contains($Text)
}

# The sandbox: node config, the scripts of appendix A, the two bootstrap stubs.
New-Item -ItemType Directory -Path $global:dryWin -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $global:dryWin 'bootstrap') -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $global:dryPerpl 'config') -Force | Out-Null
$global:dryNodeConfig = Join-Path (Join-Path $global:dryPerpl 'config') 'node.json'
$cfg = '{"tunnel":{"tcp_remote_addr":"' + $global:dryAddr + '"}}'
Set-Content -LiteralPath $global:dryNodeConfig -Value $cfg -Encoding ASCII

$stubModule = Join-Path (Join-Path $global:dryWin 'bootstrap') 'common.psm1'
Set-Content -LiteralPath $stubModule -Value '# dry run stub of the delivered common.psm1: only the function the scripts check for.' -Encoding ASCII
Add-Content -LiteralPath $stubModule -Value 'function Stop-PerplService { param([string]$Name, [switch]$Force) }' -Encoding ASCII
$stubUninstall = Join-Path (Join-Path $global:dryWin 'bootstrap') 'uninstall-fok.ps1'
Set-Content -LiteralPath $stubUninstall -Value '# dry run stub: the real uninstall script is never started here.' -Encoding ASCII
$stubBootstrap = Join-Path (Join-Path $global:dryWin 'bootstrap') 'run-bootstrap.cmd'
Set-Content -LiteralPath $stubBootstrap -Value '@echo off' -Encoding ASCII
Add-Content -LiteralPath $stubBootstrap -Value 'exit /b 0' -Encoding ASCII

$sections = @(
    @{ Name = 'perpl-window-lib.ps1'; File = 'perpl-window-lib.ps1' },
    @{ Name = 'perpl-window-move.ps1'; File = 'perpl-window-move.ps1' },
    @{ Name = 'perpl-window-install.ps1'; File = 'perpl-window-install.ps1' },
    @{ Name = 'perpl-window-restore.ps1'; File = 'perpl-window-restore.ps1' },
    @{ Name = 'perpl-window-uninstall.ps1'; File = 'perpl-window-uninstall.ps1' }
)
foreach ($s in $sections) {
    $text = Convert-ToSandbox (Get-DocBlock -DocPath $Doc -Name $s.Name)
    $target = Join-Path $global:dryWin $s.File
    Set-Content -LiteralPath $target -Value $text -Encoding ASCII
}

$lib = Join-Path $global:dryWin 'perpl-window-lib.ps1'
$move = Join-Path $global:dryWin 'perpl-window-move.ps1'
$install = Join-Path $global:dryWin 'perpl-window-install.ps1'
$restore = Join-Path $global:dryWin 'perpl-window-restore.ps1'
$uninstall = Join-Path $global:dryWin 'perpl-window-uninstall.ps1'
$journal = Join-Path $global:dryWin 'window.log'
$installLock = Join-Path $global:dryWin 'window-install.lock'
$uninstallLock = Join-Path $global:dryWin 'window-uninstall.lock'

# 1. The library loads and reads the reserved address from the node config.
$addr = ''
try {
    . $lib
    $addr = Get-WindowAddr
    Write-Case 'lib' ($addr -eq $global:dryAddr) ('address read as ' + $addr)
} catch {
    Write-Case 'lib' $false $_.Exception.Message
}

# 2. The move script takes the address with the window agent.
try {
    & $move
    $j = Get-Journal $journal
    Write-Case 'move' (Test-JournalHas $j 'move: window agent took the address') 'journal has no move success line'
} catch {
    Write-Case 'move' $false $_.Exception.Message
}

# 3. The installation script: lock made and removed, bootstrap exit read, channel check ran.
try {
    & $install
    $j = Get-Journal $journal
    $okExit = Test-JournalHas $j 'install: bootstrap exit=0'
    $okLock = (Test-JournalHas $j ('lock: ' + $installLock + ' created')) -and (-not (Test-Path -LiteralPath $installLock))
    Write-Case 'install' ($okExit -and $okLock) ('exit line ' + $okExit + ', lock line and removal ' + $okLock)
} catch {
    Write-Case 'install' $false $_.Exception.Message
}

# 4. The restore script: a fresh lock means the work is running and nothing is done.
try {
    Set-Content -LiteralPath $installLock -Value '' -Encoding ASCII
    & $restore
    $code = $LASTEXITCODE
    $j = Get-Journal $journal
    $okNoAction = Test-JournalHas $j 'installation or uninstall is running, no action'
    Write-Case 'restore-fresh-lock' ($okNoAction -and ($code -eq 0)) ('no action line ' + $okNoAction + ', exit ' + $code)
    Remove-Item -LiteralPath $installLock -Force -ErrorAction SilentlyContinue
} catch {
    Write-Case 'restore-fresh-lock' $false $_.Exception.Message
}

# 5. The restore script: a lock left after a hard crash is stale, logged and does not block.
try {
    Set-Content -LiteralPath $installLock -Value '' -Encoding ASCII
    (Get-Item -LiteralPath $installLock).LastWriteTime = (Get-Date).AddHours(-3)
    & $restore
    $j = Get-Journal $journal
    $okStale = Test-JournalHas $j 'stale after a hard crash, ignored'
    $okLive = Test-JournalHas $j 'restore: live channel check'
    Write-Case 'restore-stale-lock' ($okStale -and $okLive) ('stale line ' + $okStale + ', live check ' + $okLive)
    Remove-Item -LiteralPath $installLock -Force -ErrorAction SilentlyContinue
} catch {
    Write-Case 'restore-stale-lock' $false $_.Exception.Message
}

# 6. The uninstall script: the delivered module imports, Stop-PerplService is found,
#    the lock is made and removed, the channel check runs.
try {
    & $uninstall
    $j = Get-Journal $journal
    $okImport = Test-JournalHas $j 'uninstall: common.psm1 imported, Stop-PerplService is present'
    $okExit = Test-JournalHas $j 'uninstall: exit=0'
    $okLock = -not (Test-Path -LiteralPath $uninstallLock)
    Write-Case 'uninstall' ($okImport -and $okExit -and $okLock) ('import line ' + $okImport + ', exit line ' + $okExit + ', lock removed ' + $okLock)
} catch {
    Write-Case 'uninstall' $false $_.Exception.Message
}

if (-not $Keep) { Remove-Item -LiteralPath $global:dryRoot -Recurse -Force -ErrorAction SilentlyContinue }
if ($global:dryFailures -gt 0) {
    Write-Output ('DRYRUN RESULT fail cases=' + $global:dryFailures)
    exit 1
}
Write-Output 'DRYRUN RESULT ok cases=6'
exit 0
