<#
.SYNOPSIS
    Perpl_onprem - AgentSecrets init command for the service profile of the node.
.DESCRIPTION
    Creates the vault account and the vault session that the installer steps and
    the key probe of the window acceptance need. The session belongs to the owner:
    its key is derived from the owner password, so the installer cannot create it
    and only the operator can type it at the CLI prompts.

    Why init and not login: on a clean base the vault has no account yet, and
    'agentsecrets init' is the command that creates it (account, workspace and
    session), while 'agentsecrets login' only restores a session for an account
    that already exists. The same command serves the second login after a removal,
    when the operator creates the account again.

    What the command does, step by step:
      0. checks elevation, resolves the service profile of the vault by SID from
         the node map state\perpl-profil-uzla.json and from ProfileList, finds the
         CLI in <Root>\bin and the flow directory state\ascli;
      1. backs up config.json of the service profile;
      2. deletes ONLY config.json. Reason: an old config.json makes the CLI think
         the account exists, and 'init' then skips the whole account phase, so a
         clean base never reaches the signup prompts. token.json and every other
         file of the profile stay;
      3. runs 'agentsecrets init --server <Server> --storage-mode 1' with the
         service profile as home of that process and state\ascli as its working
         directory. The operator chooses 'Create a new account' and enters first
         name, last name, email, password and confirmation; the password is not
         displayed and is not written to any log;
      4. verifies that config.json was rewritten and carries the account email.
         The email field is the proof of a finished signup: the CLI writes the
         server URL into config.json before the prompts, so a cancelled signup
         leaves a fresh file without an email;
      5. prints the final line INIT OK or INIT FAIL <step>.

    Why the launch goes through cmd.exe: the CLI file name ends with .0
    (agentsecrets.exe_3.4.0), and PowerShell does not execute such a name - it
    opens the file association dialog instead. cmd.exe keeps the path unchanged,
    which the keychain-auth daemon needs because it authorizes binaries by path.

    Why --server is given without /api: the CLI normalizes the address itself and
    appends the standard /api route prefix (checked against the CLI sources and
    their server tests). The value http://127.0.0.1:8000 is therefore the whole
    address of the local vault API.

    Why storage-mode 1: keychain only. Values of secrets live in the OS keychain
    behind the keychain-auth daemon and are never written to a .env file or to any
    file of the project, which is what the node requires.

    No secret is stored in this script and no password is written to the log.
    Requires an elevated PowerShell: the service profile belongs to another
    account, and the ACL step of the installer grants the flow account read access
    to the vault home before this command runs.
.PARAMETER Root
    Install root of the node. The CLI is taken from its bin directory.
.PARAMETER Server
    Address of the local AgentSecrets API. The CLI appends the /api route prefix.
.PARAMETER Service
    Name of the vault service whose account owns the profile to use as home.
#>
[CmdletBinding()]
param(
    [string]$Root = 'C:\Perpl_onprem',
    [string]$Server = 'http://127.0.0.1:8000',
    [string]$Service = 'AgentSecretsApi',
    [string]$NodeProfile = '',
    [string]$BackupDir = '',
    [string]$LogPath = ''
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($NodeProfile)) { $NodeProfile = Join-Path $Root 'state\perpl-profil-uzla.json' }
if ([string]::IsNullOrWhiteSpace($BackupDir)) { $BackupDir = Join-Path $Root 'state\backup' }
if ([string]::IsNullOrWhiteSpace($LogPath)) { $LogPath = Join-Path $Root 'logs\as-init.log' }

function Say([string]$m) {
    $line = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss') + ' ' + $m
    Write-Host $m
    try { Add-Content -Path $LogPath -Value $line -Encoding UTF8 } catch { }
}

function Fail([string]$m, [int]$c) {
    Say ('INIT FAIL ' + $m)
    exit $c
}

Say 'step 0 checks'
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Fail 'elevation-required' 5
}

# The profile is resolved by SID from the node map and ProfileList, never built as
# C:\Users\<name>: a reinstall gives the account a suffixed profile folder, and a
# built path then points at the previous profile (D9).
if (-not (Test-Path -LiteralPath $NodeProfile)) { Fail 'profile-map-missing' 2 }
$sid = ''
try {
    $doc = Get-Content -LiteralPath $NodeProfile -Raw | ConvertFrom-Json
    foreach ($row in @($doc.service_map)) {
        if ([string]$row.service_name -eq $Service) { $sid = [string]$row.account_sid; break }
    }
} catch {
    Fail 'profile-map-unreadable' 2
}
if ([string]::IsNullOrWhiteSpace($sid)) { Fail 'service-not-in-profile-map' 2 }
Say ('service sid ' + $sid)
$profile = ''
try {
    $key = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\' + $sid
    $raw = [string](Get-ItemProperty -LiteralPath $key -Name 'ProfileImagePath' -ErrorAction Stop).ProfileImagePath
    if (-not [string]::IsNullOrWhiteSpace($raw)) { $profile = [Environment]::ExpandEnvironmentVariables($raw) }
} catch {
    $profile = ''
}
if ([string]::IsNullOrWhiteSpace($profile)) { Fail 'profile-unresolved' 2 }
Say ('service profile ' + $profile)

$cli = Join-Path $Root 'bin\agentsecrets.exe_3.4.0'
if (-not (Test-Path -LiteralPath $cli)) { Fail 'cli-missing' 2 }
$work = Join-Path $Root 'state\ascli'
if (-not (Test-Path -LiteralPath $work)) { Fail 'flow-dir-missing' 2 }
$cfgDir = Join-Path $profile '.agentsecrets'
$cfg = Join-Path $cfgDir 'config.json'
Say ('cli ' + $cli)
Say ('server ' + $Server)
Say ('working directory ' + $work)

Say 'step 1 backup config'
if (-not (Test-Path -LiteralPath $BackupDir)) { New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null }
$stamp = (Get-Date).ToString('yyyyMMdd-HHmmss')
if (Test-Path -LiteralPath $cfg) {
    $backup = Join-Path $BackupDir ('config.json.' + $stamp + '.bak')
    Copy-Item -LiteralPath $cfg -Destination $backup -Force
    if (-not (Test-Path -LiteralPath $backup)) { Fail 'backup-failed' 2 }
    $s1 = (Get-Item -LiteralPath $cfg).Length
    $s2 = (Get-Item -LiteralPath $backup).Length
    if ($s1 -ne $s2) { Fail 'backup-size-mismatch' 2 }
    Say ('backup written, size ' + $s2)
} else {
    Say 'no existing config.json, nothing to back up'
}

# Only config.json goes: an old config makes the CLI skip the account phase, while
# token.json and the rest of the profile are not what stops the signup prompts.
Say 'step 2 delete only config.json'
if (Test-Path -LiteralPath $cfg) {
    try {
        Remove-Item -LiteralPath $cfg -Force
    } catch {
        Fail 'config-delete-failed' 2
    }
    if (Test-Path -LiteralPath $cfg) { Fail 'config-delete-failed' 2 }
    Say 'config.json deleted, token.json and the rest of the profile kept'
} else {
    Say 'config.json already absent'
}

$startTime = Get-Date

Say 'step 3 init with the service profile as home'
Say 'choose Create a new account at the CLI menu'
Say 'enter first name, last name, email, password and confirmation at the CLI prompts'
Say 'the password is not displayed and is not written to any log'
$oldProfile = $env:USERPROFILE
$rc = 99
$inner = '"' + $cli + '" init --server ' + $Server + ' --storage-mode 1'
try {
    $env:USERPROFILE = $profile
    Say ('home for the init process only: ' + $env:USERPROFILE)
    Say ('launch via cmd.exe: ' + $inner)
    Push-Location -LiteralPath $work
    try {
        # $global: is required here (D98): cmd.exe writes the exit code into the
        # global variable, while a local $LASTEXITCODE in this scope shadows it.
        # Launched with & from a console, a successful login read as empty and was
        # falsely reported as not started (INIT FAIL init-not-launched, code 98).
        $global:LASTEXITCODE = $null
        & cmd.exe /c $inner
        if ($null -eq $global:LASTEXITCODE) {
            Say 'init did not start: no exit code returned, the CLI process was not launched'
            $rc = 98
        } else {
            $rc = [int]$global:LASTEXITCODE
        }
    } finally {
        Pop-Location
    }
} finally {
    $env:USERPROFILE = $oldProfile
    Say ('home restored to ' + $env:USERPROFILE)
}
Say ('init exit code ' + $rc)
if ($rc -eq 98) { Fail 'init-not-launched' 3 }
if ($rc -ne 0) { Fail ('init-exit-' + $rc) 3 }

Say 'step 4 verify config.json was rewritten'
if (-not (Test-Path -LiteralPath $cfg)) { Fail 'config-missing-after-init' 4 }
$ci = Get-Item -LiteralPath $cfg
Say ('config size ' + $ci.Length + ' written ' + $ci.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'))
if ($ci.LastWriteTime -lt $startTime) { Fail 'config-not-updated' 4 }
$email = ''
try { $email = [string]((Get-Content -LiteralPath $cfg -Raw | ConvertFrom-Json).email) } catch { $email = '' }
if ([string]::IsNullOrWhiteSpace($email)) { Fail 'config-without-email' 4 }
Say 'config.json rewritten and carries the account email'

Say 'INIT OK'
exit 0
