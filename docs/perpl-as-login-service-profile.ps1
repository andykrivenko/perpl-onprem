<#
.SYNOPSIS
    Perpl_onprem - one-shot interactive AgentSecrets login into the service profile.
.DESCRIPTION
    Restores the AgentSecrets session so that the CLI used by the engine reads it.
    Steps:
      1. locate CLI in the service profile;
      2. back up config.json of the service profile;
      3. run 'agentsecrets login' with the service profile as home directory
         for the login process only; the operator types email and password
         at the CLI prompts (the password is not displayed and not logged).
         The CLI file name ends with .0, and PowerShell does not execute such
         a file directly: it opens the file-association dialog instead. So the
         login is launched through cmd.exe with the full path unchanged, because
         the daemon authorizes binaries by path.
      4. verify the config was rewritten;
      5. grant read/modify access on files created during login to SYSTEM and
         the engine account, so the daemon and the engine wrapper can use them;
      6. print final status line LOGIN OK / LOGIN FAIL <step>.
    No secret is stored in this script and no password is written to the log.
    Requires an elevated PowerShell (ACL step).
#>
[CmdletBinding()]
param(
    [string]$ServiceProfile = 'C:\Users\pplx_svc',
    [string]$Server = 'http://127.0.0.1:8000/api',
    [string]$BackupDir = 'C:\Perpl_onprem\state\backup',
    [string]$LogPath = 'C:\Perpl_onprem\logs\as-login.log',
    [string]$EngineAccount = 'perpl_eng'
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

Say 'step 0 checks'
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Fail 'elevation-required' 5
}

$cfgDir = Join-Path $ServiceProfile '.agentsecrets'
$cfg = Join-Path $cfgDir 'config.json'
$cli = Join-Path $cfgDir 'bin\agentsecrets.exe_3.4.0'
if (-not (Test-Path $cli)) { Fail 'cli-missing' 2 }
if (-not (Test-Path $cfgDir)) { Fail 'profile-missing' 2 }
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

$startTime = Get-Date

Say 'step 2 login with service profile home'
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

Say 'step 3 verify config rewritten'
if (-not (Test-Path $cfg)) { Fail 'config-missing-after-login' 4 }
$ci = Get-Item $cfg
Say ('config size ' + $ci.Length + ' written ' + $ci.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'))
if ($ci.LastWriteTime -lt $startTime) { Fail 'config-not-updated' 4 }

Say 'step 4 access rights for files created during login'
$engSid = $null
try {
    $engSid = (New-Object System.Security.Principal.NTAccount($env:COMPUTERNAME + '\' + $EngineAccount)).Translate([System.Security.Principal.SecurityIdentifier]).Value
    Say ('engine sid ' + $engSid)
} catch {
    Say 'engine sid unresolved, granting SYSTEM only'
}
$targets = @(Get-ChildItem -Path $cfgDir -Recurse -Force -ErrorAction SilentlyContinue |
    Where-Object { $_.LastWriteTime -ge $startTime } |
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

Say 'step 5 summary'
Say ('config path ' + $cfg)
if ($backup) { Say ('backup path ' + $backup) }
Say 'LOGIN OK'
exit 0
