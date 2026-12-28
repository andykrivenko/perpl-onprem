<#
.SYNOPSIS
    Perpl_onprem - restore the AgentSecrets vault session for the engine process.
.DESCRIPTION
    Sequence:
      0. checks: elevation, CLI, service profile, service present;
      1. backup of the service profile config with a size check;
      2. doctor (unless skipped) - re-authorizes the CLI binary and restarts the
         daemon in a step that does not ask for secrets, so that the later login
         does not have to restart anything in the middle of its own work;
      3. gate: wait until exactly one keychain-auth daemon runs and it belongs to
         SYSTEM, and the service is Running. Any other daemon or any daemon owned
         by another account stops the script before login;
      4. interactive login launched through cmd.exe (the CLI file name ends with
         .0, PowerShell does not execute such a file directly); the operator types
         email and password at the CLI prompts, the password is not displayed and
         is not written to any log;
      5. post checks: exactly one daemon, owner SYSTEM; a fresh record in the
         system profile credential store, which is where the service daemon keeps
         its session; audit log times are reported for diagnosis;
      6. access rights for files created during login, for SYSTEM and the engine
         account;
      7. summary line LOGIN OK or LOGIN FAIL <reason>.
    No secret is stored in this script.
    Requires an elevated PowerShell.
#>
[CmdletBinding()]
param(
    [string]$ServiceProfile = 'C:\Users\pplx_svc',
    [string]$Server = 'http://127.0.0.1:8000/api',
    [string]$BackupDir = 'C:\Perpl_onprem\state\backup',
    [string]$LogPath = 'C:\Perpl_onprem\logs\as-restore-login.log',
    [string]$EngineAccount = 'perpl_eng',
    [string]$ServiceName = 'AgentSecretsKeychain',
    [string]$SystemStore = 'C:\Windows\System32\config\systemprofile\AppData\Local\Microsoft\Credentials',
    [switch]$SkipDoctor,
    [int]$DaemonWaitSeconds = 120
)

$ErrorActionPreference = 'Stop'

function Say([string]$m) {
    $line = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss') + ' ' + $m
    Write-Host $m
    try { Add-Content -Path $LogPath -Value $line -Encoding UTF8 } catch { }
}

function Fail([string]$m, [int]$c) {
    Say ('LOGIN FAIL ' + $m)
    exit $c
}

function Get-SidText([object]$p) {
    try {
        $osid = Invoke-CimMethod -InputObject $p -MethodName GetOwnerSid -ErrorAction Stop
        if ($osid.Sid) { return [string]$osid.Sid }
    } catch { }
    return 'unknown'
}

function Get-Daemons {
    $res = @()
    foreach ($p in Get-CimInstance Win32_Process -Filter "Name='keychain-auth.exe'") {
        $owner = 'unknown'
        try {
            $o = Invoke-CimMethod -InputObject $p -MethodName GetOwner
            if ($o.User) { $owner = $o.Domain + '\' + $o.User }
        } catch { }
        $res += [pscustomobject]@{ Pid = [int]$p.ProcessId; Owner = $owner; Sid = (Get-SidText $p); Path = [string]$p.ExecutablePath }
    }
    return $res
}

function Say-Daemons([string]$tag) {
    $d = @(Get-Daemons)
    Say ($tag + ' daemon count ' + $d.Count)
    foreach ($x in $d) { Say ($tag + ' pid ' + $x.Pid + ' owner ' + $x.Owner + ' path ' + $x.Path) }
    return $d
}

function Test-SoleSystem([object[]]$d) {
    if ($d.Count -ne 1) { return $false }
    if ($d[0].Sid -ne 'S-1-5-18') { return $false }
    return $true
}

function Say-FileTime([string]$tag, [string]$path) {
    if (Test-Path $path) {
        $i = Get-Item $path
        Say ($tag + ' ' + $i.Length + ' bytes ' + $i.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'))
    } else {
        Say ($tag + ' absent')
    }
}

Say 'step 0 checks'
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Fail 'elevation-required' 5
}

$cfgDir = Join-Path $ServiceProfile '.agentsecrets'
$cfg = Join-Path $cfgDir 'config.json'
$cli = Join-Path $cfgDir 'bin\agentsecrets.exe_3.4.0'
if (-not (Test-Path $cfgDir)) { Fail 'profile-missing' 2 }
if (-not (Test-Path $cli)) { Fail 'cli-missing' 2 }
$svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if (-not $svc) { Fail 'service-missing' 2 }
Say ('service status ' + $svc.Status)
Say ('cli ' + $cli)
Say ('server ' + $Server)

Say 'step 1 backup config'
if (-not (Test-Path $BackupDir)) { New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null }
$stamp = (Get-Date).ToString('yyyyMMdd-HHmmss')
if (Test-Path $cfg) {
    $backup = Join-Path $BackupDir ('config.json.' + $stamp + '.bak')
    Copy-Item -Path $cfg -Destination $backup -Force
    if (-not (Test-Path $backup)) { Fail 'backup-failed' 2 }
    $s1 = (Get-Item $cfg).Length
    $s2 = (Get-Item $backup).Length
    if ($s1 -ne $s2) { Fail 'backup-size-mismatch' 2 }
    Say ('backup ' + $backup + ' size ' + $s2)
} else {
    $backup = $null
    Say 'no existing config, nothing to back up'
}

if (-not $SkipDoctor) {
    Say 'step 2 doctor re-authorizes the binary and restarts the daemon'
    $inner = $cli + ' doctor'
    if ($cli -match '\s') { $inner = '"' + $cli + '" doctor' }
    Say ('launch via cmd.exe: ' + $inner)
    $LASTEXITCODE = $null
    & cmd.exe /c $inner
    if ($null -eq $LASTEXITCODE) { Fail 'doctor-not-launched' 6 }
    $drc = [int]$LASTEXITCODE
    Say ('doctor exit code ' + $drc)
    if ($drc -ne 0) { Fail ('doctor-exit-' + $drc) 6 }
} else {
    Say 'step 2 doctor skipped by parameter'
}

Say 'step 3 gate: one daemon, owner SYSTEM; foreign daemons are removed'
$deadline = (Get-Date).AddSeconds($DaemonWaitSeconds)
$gate = $false
$killCount = 0
$lastState = ''
while ((Get-Date) -lt $deadline) {
    $d = @(Get-Daemons)
    $state = (($d | Sort-Object Pid | ForEach-Object { $_.Pid.ToString() + ':' + $_.Owner }) -join ';')
    if ($state -ne $lastState) {
        Say ('gate daemon count ' + $d.Count + ' state ' + $state)
        $lastState = $state
    }
    $st = (Get-Service -Name $ServiceName).Status
    if ($st -eq 'Running' -and (Test-SoleSystem $d)) { $gate = $true; break }
    $foreign = @($d | Where-Object { $_.Sid -ne 'S-1-5-18' })
    if ($foreign.Count -gt 0) {
        foreach ($f in $foreign) {
            Say ('gate removing foreign daemon pid ' + $f.Pid + ' owner ' + $f.Owner)
            & taskkill.exe /F /PID $f.Pid | Out-Null
        }
        $killCount += $foreign.Count
        Say ('gate removed ' + $foreign.Count + ' foreign daemon, total removed ' + $killCount)
        if ($killCount -gt 6) { Fail 'foreign-daemon-too-many' 7 }
        Say 'gate waiting 10 seconds to see whether a foreign daemon comes back'
        Start-Sleep -Seconds 10
        $again = @(Get-Daemons | Where-Object { $_.Sid -ne 'S-1-5-18' })
        if ($again.Count -gt 0) { Fail 'foreign-daemon-respawn' 7 }
        continue
    }
    Start-Sleep -Seconds 3
}
$snow = (Get-Service -Name $ServiceName).Status
Say ('service status at gate end ' + $snow)
if (-not $gate) { Fail 'daemon-not-sole-before-login' 7 }
$null = Say-Daemons 'gate final'
Say 'gate passed: one daemon, owner SYSTEM, service Running'

$startTime = Get-Date

$drc = 0
Say 'step 4 probe: doctor check-only before login'
$g = $cli + ' doctor --check-only'
if ($cli -match '\s') { $g = '"' + $cli + '" doctor --check-only' }
Say ('launch via cmd.exe: ' + $g)
$LASTEXITCODE = $null
& cmd.exe /c $g
if ($null -ne $LASTEXITCODE) { $drc = [int]$LASTEXITCODE }
Say ('doctor check-only exit code ' + $drc)
if ($drc -eq 0) {
    Say 'step 4 login skipped: doctor check-only clean'
    Say 'step 4 live probe: secrets list from the same context'
    $g = $cli + ' secrets list'
    if ($cli -match '\s') { $g = '"' + $cli + '" secrets list' }
    $plog = 'C:\Perpl_onprem\logs\as-secrets-probe.log'
    $oldP = $env:USERPROFILE
    try {
        $env:USERPROFILE = $ServiceProfile
        $LASTEXITCODE = $null
        & cmd.exe /c ($g + ' 1> "' + $plog + '" 2>&1')
        if ($null -eq $LASTEXITCODE) { $lrc = 98 } else { $lrc = [int]$LASTEXITCODE }
    } finally {
        $env:USERPROFILE = $oldP
    }
    Say ('secrets list exit code ' + $lrc)
    if ($lrc -ne 0) { Fail ('secrets-list-exit-' + $lrc) 3 }
    $ltxt = ''
    if (Test-Path $plog) { $ltxt = ([IO.File]::ReadAllText($plog)).ToLower() }
    if ($ltxt.Contains('keychain') -or $ltxt.Contains('authoriz') -or $ltxt.Contains('authoris')) { Fail 'secrets-list-keychain-text' 3 }
    Say 'step 4 live probe passed: secrets list works without login'
} else {
    if ($env:PERPL_ALLOW_INTERACTIVE_LOGIN -ne '1') { Fail 'login-required-interactive-forbidden' 3 }
    Say 'step 4 interactive login allowed by environment'Say 'step 4 login with service profile home'
Say 'enter your AgentSecrets email and password at the CLI prompts'
Say 'the password is not displayed and is not written to any log'
$oldProfile = $env:USERPROFILE
$rc = 99
$inner = $cli + ' login --server ' + $Server
if ($cli -match '\s') { $inner = '"' + $cli + '" login --server ' + $Server }
try {
    $env:USERPROFILE = $ServiceProfile
    Say ('home for the login process only: ' + $env:USERPROFILE)
    Say ('launch via cmd.exe: ' + $inner)
    $LASTEXITCODE = $null
    & cmd.exe /c $inner
    if ($null -eq $LASTEXITCODE) {
        Say 'login did not start: no exit code returned, the CLI process was not launched'
        $rc = 98
    } else {
        $rc = [int]$LASTEXITCODE
    }
} finally {
    $env:USERPROFILE = $oldProfile
    Say ('home restored to ' + $env:USERPROFILE)
}
Say ('login exit code ' + $rc)
if ($rc -eq 98) { Fail 'login-not-launched' 3 }
if ($rc -ne 0) { Fail ('login-exit-' + $rc) 3 }

}
Say 'step 5 post checks'
$d = Say-Daemons 'after'
if (-not (Test-SoleSystem $d)) {
    $side = @($d | Where-Object { $_.Sid -ne 'S-1-5-18' })
    foreach ($s in $side) {
        Say ('post removing side daemon pid ' + $s.Pid + ' owner ' + $s.Owner)
        Stop-Process -Id $s.Pid -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 3
    $d = Say-Daemons 'after-cleanup'
    $left = @($d | Where-Object { $_.Sid -ne 'S-1-5-18' })
    if ($left.Count -gt 0) { Fail 'side-daemon-respawned' 8 }
}
if (-not (Test-SoleSystem $d)) { Fail 'daemon-after-not-sole' 8 }
if (-not (Test-Path $cfg)) { Fail 'config-missing-after-login' 4 }
$ci = Get-Item $cfg
Say ('config size ' + $ci.Length + ' written ' + $ci.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'))
if ($ci.LastWriteTime -lt $startTime) { Fail 'config-not-updated' 4 }

Say-FileTime 'service profile audit' (Join-Path $ServiceProfile 'AppData\Local\keychain-auth\audit.log')
Say-FileTime 'system profile audit' 'C:\Windows\System32\config\systemprofile\AppData\Local\keychain-auth\audit.log'

$fresh = $null
if (Test-Path $SystemStore) {
    $fresh = Get-ChildItem -Path $SystemStore -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
}
if ($null -eq $fresh) {
    Fail 'system-store-empty' 8
}
Say ('system store newest ' + $fresh.Name + ' ' + $fresh.Length + ' bytes ' + $fresh.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'))
if ($fresh.LastWriteTime -lt $startTime) { Fail 'system-store-not-written' 8 }
Say 'post check passed: session record is in the system profile store'

Say 'step 6 access rights for files created during login'
$engSid = $null
try {
    $engSid = (New-Object System.Security.Principal.NTAccount($env:COMPUTERNAME + '\' + $EngineAccount)).Translate([System.Security.Principal.SecurityIdentifier]).Value
    Say ('engine sid ' + $engSid)
} catch {
    Say 'engine sid unresolved, granting SYSTEM only'
}
Say 'audit.log is excluded from the grants: the engine does not need the audit journal'
$targets = @(Get-ChildItem -Path $cfgDir -Recurse -Force -ErrorAction SilentlyContinue |
    Where-Object { $_.LastWriteTime -ge $startTime } |
    Where-Object { $_.Name -ne 'audit.log' } |
    Select-Object -First 60)
Say ('files and folders to fix ' + $targets.Count)
$aclFail = 0
foreach ($t in $targets) {
    $grants = @('*S-1-5-18:(M)')
    if ($engSid) { $grants += ('*' + $engSid + ':(M)') }
    $out = & icacls.exe $t.FullName /grant $grants 2>&1
    if ($LASTEXITCODE -ne 0) {
        $aclFail++
        Say ('acl-fail ' + $t.FullName)
    } else {
        Say ('acl-ok ' + $t.FullName)
    }
}
if ($aclFail -gt 0) { Fail ('acl-' + $aclFail + '-failed') 4 }

Say 'step 7 summary'
Say ('config path ' + $cfg)
if ($backup) { Say ('backup path ' + $backup) }
Say 'LOGIN OK'
exit 0
