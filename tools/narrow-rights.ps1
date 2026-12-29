# narrow-rights.ps1 - narrow rights for debt D06, debt D33 and the two findings
# found by the 29.12 rights reading: the database credential and the engine
# config file.
#
# Rules of this script:
#   - SIDs only. Group and account names are localized on this node, so a name
#     in a grant is a bug; every principal is written as *S-1-5-...
#   - plan by default. Without -Apply nothing is changed, the script only says
#     what it would do.
#   - backup before change. The current security descriptor of every target is
#     saved as SDDL to a timestamped folder before the first change, and
#     -Restore puts it back.
#   - self check after change. Every target is read back and reported as one
#     CHECK line; a red target means the result is not what was asked for.
#
# Targets:
#   params       state\params            inheritance off, SYSTEM and
#                                        Administrators write, Users read (D33)
#   pg_cred      state\pg_postgres.cred  inheritance off, SYSTEM and
#                                        Administrators full, pplx_svc read
#   opencode_cfg config\opencode.jsonc   inheritance off, owner Administrators,
#                                        perpl_eng, perpl_svc, pplx_svc and
#                                        SYSTEM read only
#   d06          local group S-1-5-32-544 remove perpl_eng from Administrators
#
# Exit codes: 0 all checks green, 1 a check is red, 2 configuration error.
#
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\narrow-rights.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\narrow-rights.ps1 -Apply -Targets params,pg_cred,opencode_cfg
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\narrow-rights.ps1 -Restore

param(
    [string[]]$Targets = @('params', 'pg_cred', 'opencode_cfg', 'd06'),
    [switch]$Apply,
    [switch]$Restore,
    [string]$Root = '',
    [string]$BackupDir = ''
)

$ErrorActionPreference = 'Stop'

$SID_SYSTEM = 'S-1-5-18'
$SID_ADMINS = 'S-1-5-32-544'
$SID_USERS = 'S-1-5-32-545'

if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
if (-not (Test-Path $Root)) { Write-Output ('CONFIG root_absent=' + $Root); exit 2 }
if (-not $BackupDir) { $BackupDir = Join-Path $Root 'state\ops\acl-backup' }

$KNOWN = @('params', 'pg_cred', 'opencode_cfg', 'd06')
foreach ($t in $Targets) {
    if ($KNOWN -notcontains $t) { Write-Output ('CONFIG unknown_target=' + $t); exit 2 }
}

function Get-AccountSid {
    param([string]$Name)
    $u = Get-LocalUser -Name $Name -ErrorAction SilentlyContinue
    if (-not $u) { Write-Output ('CONFIG account_absent=' + $Name); exit 2 }
    return $u.SID.Value
}

$sidEng = Get-AccountSid 'perpl_eng'
$sidSvc = Get-AccountSid 'perpl_svc'
$sidPplx = Get-AccountSid 'pplx_svc'

# Every rule is principal SID plus icacls rights plus inheritance suffix.
# Files get no inheritance suffix, folders carry (OI)(CI).
$PLAN = @{}

$PLAN['params'] = @{
    Kind  = 'dir'
    Path  = Join-Path $Root 'state\params'
    Rules = @(
        @{ Sid = $SID_SYSTEM; Rights = '(OI)(CI)F' },
        @{ Sid = $SID_ADMINS; Rights = '(OI)(CI)F' },
        @{ Sid = $SID_USERS;  Rights = '(OI)(CI)RX' }
    )
    Owner = ''
}

$PLAN['pg_cred'] = @{
    Kind  = 'file'
    Path  = Join-Path $Root 'state\pg_postgres.cred'
    Rules = @(
        @{ Sid = $SID_SYSTEM; Rights = '(F)' },
        @{ Sid = $SID_ADMINS; Rights = '(F)' },
        @{ Sid = $sidPplx;    Rights = '(R)' }
    )
    Owner = ''
}

$PLAN['opencode_cfg'] = @{
    Kind  = 'file'
    Path  = Join-Path $Root 'config\opencode.jsonc'
    Rules = @(
        @{ Sid = $SID_ADMINS; Rights = '(F)' },
        @{ Sid = $SID_SYSTEM; Rights = '(R)' },
        @{ Sid = $sidEng;     Rights = '(R)' },
        @{ Sid = $sidSvc;     Rights = '(R)' },
        @{ Sid = $sidPplx;    Rights = '(R)' }
    )
    Owner = $SID_ADMINS
}

function Save-Sddl {
    param([string]$Name, [string]$Path, [string]$Dir)
    $acl = Get-Acl -Path $Path
    Set-Content -Path (Join-Path $Dir ($Name + '.sddl')) -Value $acl.Sddl -Encoding ASCII
    Set-Content -Path (Join-Path $Dir ($Name + '.path')) -Value $Path -Encoding ASCII
}

function Set-NarrowAcl {
    param([string]$Name)
    $spec = $PLAN[$Name]
    $keep = @()
    foreach ($rule in $spec.Rules) { $keep += $rule.Sid }
    $keep += $SID_SYSTEM
    $keep += $SID_ADMINS
    $current = Get-Acl -Path $spec.Path
    foreach ($ace in $current.Access) {
        if ($ace.AccessControlType -ne 'Allow') { continue }
        $sid = ''
        try { $sid = $ace.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value } catch { continue }
        if ($keep -contains $sid) { continue }
        if (-not (Test-WriteRight -Rights ([string]$ace.FileSystemRights))) { continue }
        & icacls.exe $spec.Path /remove:g ('*' + $sid) | Out-Null
        Write-Output ('REMOVE ' + $Name + ' sid=' + $sid + ' rights=' + [string]$ace.FileSystemRights)
    }
    $icaclsArgs = @($spec.Path, '/inheritance:r')
    foreach ($rule in $spec.Rules) {
        $icaclsArgs += '/grant:r'
        $icaclsArgs += ('*' + $rule.Sid + ':' + $rule.Rights)
    }
    $out = & icacls.exe @icaclsArgs 2>&1 | Out-String
    Write-Output ('ICACLS ' + $Name + ' ' + $out.Trim())
    if ($spec.Owner) {
        $acl = Get-Acl -Path $spec.Path
        $owner = New-Object System.Security.Principal.SecurityIdentifier($spec.Owner)
        $acl.SetOwner($owner)
        Set-Acl -Path $spec.Path -AclObject $acl
        Write-Output ('OWNER ' + $Name + ' ' + $spec.Owner)
    }
}

function Get-SddlAcl {
    param([string]$Name)
    return (Get-Acl -Path $PLAN[$Name].Path)
}

# Write rights are the ones a target must not hand to anyone outside
# SYSTEM and Administrators: the value is the right, not the name of a group.
function Test-WriteRight {
    param([string]$Rights)
    foreach ($w in @('Write', 'Modify', 'FullControl', 'CreateFiles', 'AppendData', 'Delete', 'TakeOwnership', 'ChangePermissions')) {
        if ($Rights -like ('*' + $w + '*')) { return $true }
    }
    return $false
}

function Test-AclTarget {
    param([string]$Name)
    $acl = Get-SddlAcl -Name $Name
    $inherited = $false
    foreach ($rule in $acl.Access) { if ($rule.IsInherited) { $inherited = $true } }
    $bad = @()
    foreach ($rule in $acl.Access) {
        if ($rule.AccessControlType -ne 'Allow') { continue }
        $sid = ''
        try { $sid = $rule.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value } catch { $sid = 'unknown' }
        if ($sid -eq $SID_SYSTEM -or $sid -eq $SID_ADMINS) { continue }
        if (Test-WriteRight -Rights ([string]$rule.FileSystemRights)) { $bad += $sid }
    }
    $ownerOk = $true
    if ($PLAN[$Name].Owner) {
        $ownerSid = ''
        try { $ownerSid = (New-Object System.Security.Principal.NTAccount($acl.Owner)).Translate([System.Security.Principal.SecurityIdentifier]).Value } catch { $ownerSid = 'unknown' }
        if ($ownerSid -ne $PLAN[$Name].Owner) { $ownerOk = $false }
    }
    $state = 'green'
    if ($bad.Count -gt 0 -or $inherited -or (-not $ownerOk)) { $state = 'red' }
    $detail = 'inherited=' + $inherited + ' write_outside=' + $bad.Count + ' owner_ok=' + $ownerOk
    if ($bad.Count -gt 0) { $detail = $detail + ' sids=' + (($bad | Sort-Object -Unique) -join ',') }
    Write-Output ('CHECK ' + $Name + ' ' + $state + ' ' + $detail)
    return ($state -eq 'green')
}

function Test-D06 {
    $group = Get-LocalGroup -SID $SID_ADMINS -ErrorAction SilentlyContinue
    if (-not $group) { Write-Output 'CHECK d06 red group_absent'; return $false }
    $member = @(Get-LocalGroupMember -Group $group -ErrorAction SilentlyContinue | Where-Object { $_.SID.Value -eq $sidEng })
    $state = 'green'
    if ($member.Count -gt 0) { $state = 'red' }
    Write-Output ('CHECK d06 ' + $state + ' perpl_eng_member=' + ($member.Count -gt 0))
    return ($state -eq 'green')
}

function Invoke-Target {
    param([string]$Name)
    $spec = $PLAN[$Name]
    $exists = Test-Path $spec.Path
    $kind = 'present'
    if (-not $exists) { $kind = 'absent' }
    Write-Output ('PLAN ' + $Name + ' path=' + $spec.Path + ' ' + $kind)
    foreach ($rule in $spec.Rules) {
        Write-Output ('PLAN ' + $Name + ' grant=' + $rule.Sid + ':' + $rule.Rights)
    }
    if ($spec.Owner) { Write-Output ('PLAN ' + $Name + ' owner=' + $spec.Owner) }
}

# Restore path: newest backup folder by name, each Sddl file has its path next
# to it, so a rollback does not depend on the plan above.
if ($Restore) {
    if (-not (Test-Path $BackupDir)) { Write-Output ('CONFIG backup_absent=' + $BackupDir); exit 2 }
    $dir = Get-ChildItem -Path $BackupDir -Directory | Sort-Object Name | Select-Object -Last 1
    if (-not $dir) { Write-Output ('CONFIG backup_empty=' + $BackupDir); exit 2 }
    Write-Output ('RESTORE dir=' + $dir.FullName)
    $restoreOk = $true
    foreach ($f in (Get-ChildItem -Path $dir.FullName -Filter '*.sddl')) {
        $name = $f.BaseName
        $pathFile = Join-Path $dir.FullName ($name + '.path')
        if (-not (Test-Path $pathFile)) { Write-Output ('RESTORE skip=' + $name + ' path_file_absent'); continue }
        $path = (Get-Content $pathFile -Raw).Trim()
        if (-not (Test-Path $path)) { Write-Output ('RESTORE skip=' + $name + ' target_absent'); continue }
        $sddl = (Get-Content $f.FullName -Raw).Trim()
        if (Test-Path $path -PathType Container) {
            $acl = New-Object System.Security.AccessControl.DirectorySecurity
        } else {
            $acl = New-Object System.Security.AccessControl.FileSecurity
        }
        $acl.SetSecurityDescriptorSddlForm($sddl)
        try {
            Set-Acl -Path $path -AclObject $acl
        } catch {
            Write-Output ('RESTORE ' + $name + ' failed=' + $_.Exception.Message)
            $restoreOk = $false
            continue
        }
        $back = (Get-Acl -Path $path).Sddl
        $same = 'diff'
        if ($back -eq $sddl) { $same = 'ok' }
        if ($same -ne 'ok') { $restoreOk = $false }
        Write-Output ('RESTORE ' + $name + ' verify=' + $same)
    }
    $d06State = Join-Path $dir.FullName 'd06.state'
    if (Test-Path $d06State) {
        $d06Sid = (Get-Content $d06State -Raw).Trim()
        $group = Get-LocalGroup -SID $SID_ADMINS -ErrorAction SilentlyContinue
        if ($group) {
            $have = @(Get-LocalGroupMember -Group $group -ErrorAction SilentlyContinue | Where-Object { $_.SID.Value -eq $d06Sid })
            if ($have.Count -eq 0) {
                $acct = $d06Sid
                try { $acct = (New-Object System.Security.Principal.SecurityIdentifier($d06Sid)).Translate([System.Security.Principal.NTAccount]).Value } catch { }
                Add-LocalGroupMember -Group $group -Member $acct
                Write-Output ('RESTORE d06 added=' + $d06Sid)
            } else {
                Write-Output ('RESTORE d06 already_present=' + $d06Sid)
            }
        }
    }
    if ($restoreOk) { Write-Output 'NARROW summary green=1'; exit 0 }
    Write-Output 'NARROW summary green=0';
    exit 1
}

Write-Output ('NARROW mode=' + (& { if ($Apply) { 'apply' } else { 'plan' } }))
Write-Output ('NARROW root=' + $Root)

foreach ($name in $Targets) {
    if ($name -ne 'd06') { Invoke-Target -Name $name }
}
foreach ($name in $Targets) {
    if ($name -eq 'd06') {
        Write-Output ('PLAN d06 remove=' + $sidEng + ' from=' + $SID_ADMINS)
    }
}

if (-not $Apply) {
    Write-Output 'NARROW plan_only no changes made'
    exit 0
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$dir = Join-Path $BackupDir $stamp
New-Item -ItemType Directory -Path $dir -Force | Out-Null
Write-Output ('BACKUP dir=' + $dir)

$ok = $true

foreach ($name in $Targets) {
    if ($name -eq 'd06') { continue }
    $spec = $PLAN[$name]
    if (-not (Test-Path $spec.Path)) {
        Write-Output ('APPLY skip=' + $name + ' target_absent')
        $ok = $false
        continue
    }
    Save-Sddl -Name $name -Path $spec.Path -Dir $dir
    Write-Output ('BACKUP saved=' + $name)
    Set-NarrowAcl -Name $name
}

foreach ($name in $Targets) {
    if ($name -eq 'd06') { continue }
    if (Test-Path $PLAN[$name].Path) {
        if (-not (Test-AclTarget -Name $name)) { $ok = $false }
    }
}

if ($Targets -contains 'd06') {
    $group = Get-LocalGroup -SID $SID_ADMINS -ErrorAction SilentlyContinue
    if (-not $group) {
        Write-Output 'APPLY skip=d06 group_absent'
        $ok = $false
    } else {
        $member = @(Get-LocalGroupMember -Group $group -ErrorAction SilentlyContinue | Where-Object { $_.SID.Value -eq $sidEng })
        if ($member.Count -gt 0) {
            Set-Content -Path (Join-Path $dir 'd06.state') -Value $sidEng -Encoding ASCII
            Write-Output ('BACKUP saved=d06')
            Remove-LocalGroupMember -Group $group -Member $member[0]
            Write-Output ('APPLY d06 removed=' + $sidEng)
        } else {
            Write-Output ('APPLY d06 already_absent=' + $sidEng)
        }
        if (-not (Test-D06)) { $ok = $false }
    }
}

if ($ok) {
    Write-Output 'NARROW summary green=1'
    exit 0
}
Write-Output 'NARROW summary green=0'
exit 1
