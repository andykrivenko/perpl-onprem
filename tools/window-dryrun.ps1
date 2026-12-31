#requires -Version 5.1
# window-dryrun.ps1 - dry run of the window scripts of appendix A of
# docs/perpl-okno-zhivogo-progona-fok.md without touching a real node.
#
# What it does: reads the powershell blocks of sections A.1 to A.5 from the document,
# rewrites the node paths C:\ngrok-window and C:\Perpl_onprem into a sandbox under
# %TEMP%, writes the scripts there and runs them while every external dependency is
# replaced by a stub defined in this process: Get-CimInstance, Invoke-WebRequest,
# Start-Process, Stop-Process, Get-Service, Stop-Service, Start-Service, Start-Sleep, and
# taskkill, which is an alias of a stub here: the process ids of the dry run are invented
# numbers, so the real taskkill must never receive them.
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
$global:dryMgmt = Join-Path $global:dryRoot 'ngrok-mgmt'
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
    # The previous agent binary of the management directory takes part in the return scenario, so
    # its path moves into the sandbox too and an empty file stands for the binary itself.
    $t = $t.Replace('C:\ngrok-mgmt', $global:dryMgmt)
    return $t
}

# Stubs of the external world. The scripts and the library call these names, and a
# function wins over a cmdlet, so the real host is never touched.
$global:fakeProcs = @()
# The world of processes for the service tree case: id, parent, name and path of every fake
# process, the process id of the tunnel service, and every tree kill as it was asked for.
$global:dryProcs = @()
$global:drySvcPid = 0
$global:dryKills = @()
# The failure modes of the scenarios below are switched by these flags. A script started by name runs
# in its own scope, so a stub redefined on the fly does not reach it; a flag in the global scope does,
# and every case sets its flag back to the normal value at its end.
$global:dryApiMode = 'ok'
$global:dryApiMiss = $false
$global:dryWaitMode = 'ok'
$null = New-Item -ItemType Directory -Path $global:dryMgmt -Force
$null = New-Item -ItemType File -Path (Join-Path $global:dryMgmt 'ngrok.exe') -Force

function Get-CimInstance {
    param([string]$ClassName, [string]$Filter)
    # Empty by default, as before: a node with no process to show. The service tree case fills the
    # lists below, so the tree of a service and its child is walked for real.
    if ($ClassName -eq 'Win32_Service') {
        if ($global:drySvcPid -le 0) { return @() }
        if ($Filter -notlike '*perpl-ngrok-fok*') { return @() }
        return @([pscustomobject]@{ Name = 'perpl-ngrok-fok'; ProcessId = $global:drySvcPid })
    }
    if ($ClassName -eq 'Win32_Process') {
        return @($global:dryProcs | ForEach-Object {
            [pscustomobject]@{ ProcessId = $_.Id; ParentProcessId = $_.Parent; Name = $_.Name; ExecutablePath = $_.Path }
        })
    }
    return @()
}

function Invoke-WebRequest {
    param([string]$Uri, [switch]$UseBasicParsing, [int]$TimeoutSec)
    if ($global:dryApiMode -eq 'dead') { throw 'api 4040 is not answering' }
    if ($global:dryApiMode -eq 'miss-once' -and $global:dryApiMiss -and $Uri -like '*4040*') {
        $global:dryApiMiss = $false
        throw 'api 4040 missed one answer'
    }
    if ($global:dryApiMode -eq 'window-only' -and $Uri -like '*4046*') { throw 'api 4046 is not answering' }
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
    $obj | Add-Member ScriptMethod WaitForExit { param($ms) if ($global:dryWaitMode -eq 'timeout') { return $false } return $true }
    return $obj
}

function Stop-Process {
    [CmdletBinding()]
    param([int]$Id, [switch]$Force)
}

# The tree kill of a service. An alias wins over a function and over an executable of the same
# name, so this fake runs and no process of this machine is touched. It records the call and
# removes the killed process and, with /T, its children from the fake list: the script that
# checks afterwards sees what the real taskkill would have left.
function Invoke-DryTaskkill {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arg)
    $global:dryKills += ($Arg -join ' ')
    $killed = 0
    for ($i = 0; $i -lt $Arg.Count; $i++) {
        if ($Arg[$i] -eq '/PID' -and ($i + 1) -lt $Arg.Count) { $killed = [int]$Arg[$i + 1] }
    }
    if ($killed -le 0) { return 'ERROR: no process id' }
    $drop = @($killed)
    if ($Arg -contains '/T') {
        $more = $true
        while ($more) {
            $more = $false
            foreach ($p in $global:dryProcs) {
                if (($drop -notcontains $p.Id) -and ($drop -contains $p.Parent)) { $drop += $p.Id; $more = $true }
            }
        }
    }
    $global:dryProcs = @($global:dryProcs | Where-Object { $drop -notcontains $_.Id })
    if ($global:drySvcPid -eq $killed) { $global:drySvcPid = 0 }
    return ('SUCCESS: The process with PID ' + $killed + ' has been terminated.')
}
Set-Alias -Name taskkill -Value Invoke-DryTaskkill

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

# 7. The restore script: the tunnel service does not stop and the API gives no tunnel. The stop call
#    must sit in try, the state is waited for, the process kill is tried, and the repair goes on with
#    the window agent instead of dying on the stop (finding P4E of window 1.5.22).
$global:dryApiMode = 'dead'
$before = Get-Journal $journal
try {
    & $restore
    $threw = $false
    $message = ''
} catch {
    $threw = $true
    $message = $_.Exception.Message
}
$fresh = (Get-Journal $journal).Substring($before.Length)
$okStop = $fresh.Contains('service perpl-ngrok-fok stop requested from state Running')
$okGoOn = $fresh.Contains('service perpl-ngrok-fok is not stopped, the repair goes on without it')
$okFail = $threw -and ($message -like '*did not take the reserved address*')
Write-Case 'restore-service-not-stopped' ($okStop -and $okGoOn -and $okFail) ('stop in try ' + $okStop + ', go-on line ' + $okGoOn + ', repair failure ' + $okFail + ': ' + $message)
$global:dryApiMode = 'ok'

# 8. The restore script: one missed answer of API 4040 must not declare a healthy channel dead and
#    must not stop the service (finding P4E of window 1.5.22).
$global:dryApiMode = 'miss-once'
$global:dryApiMiss = $true
$before = Get-Journal $journal
& $restore
$fresh = (Get-Journal $journal).Substring($before.Length)
$okMiss = $fresh.Contains('live channel: API 4040 gave no tunnel on the reserved address, check 1 of 3')
$okAlive = $fresh.Contains('channel alive')
$okNoStop = -not $fresh.Contains('service perpl-ngrok-fok stop requested')
Write-Case 'restore-one-missed-answer' ($okMiss -and $okAlive -and $okNoStop) ('missed answer line ' + $okMiss + ', alive line ' + $okAlive + ', no stop ' + $okNoStop)
$global:dryApiMode = 'ok'

# 9. The installation script: the bootstrap hits the outer limit. The timeout must be logged, the kill
#    is best effort, and the channel check of the finally block still runs.
$global:dryWaitMode = 'timeout'
$before = Get-Journal $journal
& $install
$fresh = (Get-Journal $journal).Substring($before.Length)
$okLimit = $fresh.Contains('bootstrap did not finish in 140 minutes')
$okTimeout = $fresh.Contains('install: timeout, exit code unknown')
$okDone = $fresh.Contains('install: done')
Write-Case 'install-timeout' ($okLimit -and $okTimeout -and $okDone) ('limit line ' + $okLimit + ', timeout line ' + $okTimeout + ', done line ' + $okDone)
$global:dryWaitMode = 'ok'

# 10. The move script: the window agent does not take the address, so the previous agent must come
#     back on the same address and the script must fail with that reason.
$global:dryApiMode = 'window-only'
$before = Get-Journal $journal
try {
    & $move
    $threw = $false
    $message = ''
} catch {
    $threw = $true
    $message = $_.Exception.Message
}
$fresh = (Get-Journal $journal).Substring($before.Length)
$okBack = $fresh.Contains('previous agent returned on the same address, attempt 1')
$okFail = $threw -and ($message -like '*previous agent returned*')
Write-Case 'move-previous-agent-return' ($okBack -and $okFail) ('return line ' + $okBack + ', move failure ' + $okFail + ': ' + $message)
$global:dryApiMode = 'ok'

# 11. The restore script: the tunnel service does not stop and its agent child is alive, so the tree
#     kill must take the wrapper together with the child that holds the address, and the repair must
#     go on. Finding P4E of window 1.5.24, blocker 3: the old code killed the wrapper alone and left
#     the child alive, so the case said nothing about the address.
$global:dryApiMode = 'dead'
$global:drySvcPid = 5001
$global:dryKills = @()
$global:dryProcs = @(
    @{ Id = 5001; Parent = 1; Name = 'nssm.exe'; Path = 'C:\Perpl_onprem\bin\nssm.exe' },
    @{ Id = 5002; Parent = 5001; Name = 'ngrok.exe'; Path = (Join-Path $global:dryPerpl 'ngrok\ngrok.exe') }
)
$before = Get-Journal $journal
try { & $restore } catch { }
$fresh = (Get-Journal $journal).Substring($before.Length)
$okTree = $fresh.Contains('killing its process tree 5001 of 2 processes')
$okKill = (@($global:dryKills) -join ';') -like '*/PID 5001 /T /F*'
$okChildGone = -not $fresh.Contains('was killed after the tree kill missed it')
$okNotHeld = -not $fresh.Contains('is still running, the address stays held by it')
$okGoOn = $fresh.Contains('is not stopped, the repair goes on without it')
Write-Case 'restore-service-tree-kill' ($okTree -and $okKill -and $okChildGone -and $okNotHeld -and $okGoOn) ('tree line ' + $okTree + ', kill ' + $okKill + ', child gone with the tree ' + $okChildGone + ', address not held ' + $okNotHeld + ', go-on line ' + $okGoOn + ', kills: ' + (@($global:dryKills) -join ';'))
$global:drySvcPid = 0
$global:dryProcs = @()
$global:dryApiMode = 'ok'

# 12. The window journal must carry timestamps on the two lines that bound an installation run, and the
#     run label of A.11.1 must be readable from them. The precheck binds the acceptance report to its own
#     run by the time between install: starting as and install: bootstrap exit=N, so the format of those
#     lines is pinned here: a line without a timestamp makes the comparison meaningless. The run is
#     repeated inside this case, so the checked segment holds exactly one pair of lines. The comparison
#     itself is checked on the parsed pair: the dry run stubs finish inside one second, so both lines
#     carry the same second and the upper bound is widened by a minute on purpose.
$before = Get-Journal $journal
& $install
$fresh = (Get-Journal $journal).Substring($before.Length)
$startLines = @($fresh -split "`r?`n" | Where-Object { $_ -match '^WINDOW (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}) install: starting as ' })
$exitLines = @($fresh -split "`r?`n" | Where-Object { $_ -match '^WINDOW (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}) install: bootstrap exit=-?[0-9]+$' })
$okFormat = ($startLines.Count -eq 1) -and ($exitLines.Count -eq 1)
$t0 = $null
$t1 = $null
if ($okFormat) {
    $null = $startLines[0] -match '^WINDOW (\S+) '
    $t0 = [datetime]::ParseExact($Matches[1], 's', $null)
    $null = $exitLines[0] -match '^WINDOW (\S+) '
    $t1 = [datetime]::ParseExact($Matches[1], 's', $null)
}
$okOrder = $okFormat -and ($t1 -ge $t0) -and ($fresh.IndexOf($startLines[0]) -lt $fresh.IndexOf($exitLines[0]))
$okInside = $false
$okOutside = $false
if ($okOrder) {
    $upper = $t0.AddMinutes(1)
    $inside = $t0.AddSeconds(30).ToUniversalTime().ToString('o')
    $outside = $t0.AddMinutes(-5).ToUniversalTime().ToString('o')
    $insideLocal = [datetime]::Parse($inside, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::RoundtripKind).ToLocalTime()
    $outsideLocal = [datetime]::Parse($outside, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::RoundtripKind).ToLocalTime()
    $okInside = ($insideLocal -gt $t0) -and ($insideLocal -le $upper)
    $okOutside = -not (($outsideLocal -gt $t0) -and ($outsideLocal -le $upper))
}
Write-Case 'window-run-bounds' ($okOrder -and $okInside -and $okOutside) ('timestamped lines ' + $okFormat + ', bounds ordered ' + $okOrder + ', report inside accepted ' + $okInside + ', report outside rejected ' + $okOutside + ', lines: ' + ((@($startLines) + @($exitLines)) -join ' | '))

if (-not $Keep) { Remove-Item -LiteralPath $global:dryRoot -Recurse -Force -ErrorAction SilentlyContinue }
if ($global:dryFailures -gt 0) {
    Write-Output ('DRYRUN RESULT fail cases=' + $global:dryFailures)
    exit 1
}
Write-Output 'DRYRUN RESULT ok cases=12'
exit 0
