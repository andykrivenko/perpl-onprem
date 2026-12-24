<#
.SYNOPSIS
    Perpl_onprem - temporary SSH/SFTP access bootstrap for laptop_2 (Windows PS 5.1 x64).
.DESCRIPTION
    Modes (idempotent):
      default      diagnose (read-only, NO changes)
      -Apply       fail-closed setup with a window-independent teardown (Scheduled Task
                   running -Disable at expiry), verified BEFORE sshd starts. Requires an
                   elevated PowerShell. Journals state BEFORE each mutation so a failure
                   at any stage is rolled back.
      -Disable     controlled teardown; removes only artifacts this tool created; always
                   unregisters our uniquely-named teardown task (handles orphaned tasks).
      -SelfTest    in-process assertions (no system changes); exit 0/1.

    Lifetime: enforced by a Scheduled Task (SYSTEM, survives window close + reboot, with
    StartWhenAvailable for a missed expiry). Teardown stops sshd (drops active sessions),
    stops our ngrok (by a unique config-file marker, not a PID file), unregisters the task,
    then removes key/account/config, reporting anything it could not clean.

    Security: key-only, non-admin account, loopback sshd on a dedicated port, no SSH
    forwarding, no firewall rule, host-key verification never disabled, fail-closed on an
    ACTIVE foreign sshd (a fresh stopped install is not foreign). The teardown task runs a
    COPY of this script placed under the protected state dir, not the user's transfer dir.
#>
[CmdletBinding()]
param(
    [string]$Root = "C:\Perpl_onprem",
    [string]$Account = "perpl_svc_access",
    [int]$Port = 2222,
    [int]$LifetimeMinutes = 60,
    [string]$InstallPublicKey = "",
    [switch]$Apply,
    [switch]$Disable,
    [switch]$SelfTest,
    [switch]$Yes,
    [switch]$WithNgrok
)

$ErrorActionPreference = 'Stop'
$stateDir = Join-Path $Root 'state\access'
$stateFile = Join-Path $stateDir 'access-state.json'
$markerStart = '# === Perpl_onprem access managed block (start) ==='
$markerEnd = '# === Perpl_onprem access managed block (end) ==='
$sshdConfig = Join-Path $env:ProgramData 'ssh\sshd_config'
$taskName = 'Perpl_onprem_access_teardown'
$scriptPath = $PSCommandPath

# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

function Get-Elevated {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($id.User.Value -eq 'S-1-5-18') { return $true }
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    return $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# Run a native command without letting its stderr become a terminating
# NativeCommandError under $ErrorActionPreference='Stop' (PS 5.1 behavior).
function Invoke-Native {
    param([scriptblock]$Command)
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $Command *> $null
        return $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
}

function Read-State {
    if (Test-Path $stateFile) {
        try { return (Get-Content -Raw $stateFile | ConvertFrom-Json) } catch { return $null }
    }
    return $null
}

function Write-State($obj) {
    New-Item -ItemType Directory -Force -Path $stateDir | Out-Null
    $obj | ConvertTo-Json -Depth 5 | Set-Content -Path $stateFile -Encoding utf8
    Set-StateAcl
}

function Set-StateAcl {
    if (-not (Test-Path $stateDir)) { New-Item -ItemType Directory -Force -Path $stateDir | Out-Null }
    Invoke-Native { & icacls.exe $stateDir /inheritance:r /grant '*S-1-5-32-544:(OI)(CI)F' /grant '*S-1-5-18:(OI)(CI)F' } | Out-Null
    if (Test-Path $stateFile) {
        Invoke-Native { & icacls.exe $stateFile /inheritance:r /grant '*S-1-5-32-544:F' /grant '*S-1-5-18:F' } | Out-Null
    }
}

function Get-HostFingerprint {
    $pub = Join-Path $env:ProgramData 'ssh\ssh_host_ed25519_key.pub'
    if (-not (Test-Path $pub)) { $pub = Join-Path $env:ProgramData 'ssh\ssh_host_ecdsa_key.pub' }
    if (-not (Test-Path $pub)) { return $null }
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $out = (& ssh-keygen -lf $pub 2>$null)
        if ($LASTEXITCODE -eq 0 -and $out) { return ($out -join ' ') }
    } finally {
        $ErrorActionPreference = $prevEap
    }
    return $null
}

function Get-AceSid($ref) {
    if ($ref -is [System.Security.Principal.SecurityIdentifier]) { return $ref.Value }
    try { return $ref.Translate([System.Security.Principal.SecurityIdentifier]).Value } catch { return $null }
}

function Test-HostKeyAclClean([string]$path) {
    $acl = Get-Acl -LiteralPath $path -ErrorAction SilentlyContinue
    if (-not $acl -or -not $acl.Access -or $acl.Access.Count -eq 0) { return $false }
    foreach ($rule in $acl.Access) {
        $sid = Get-AceSid $rule.IdentityReference
        if (-not $sid -or ($sid -ne 'S-1-5-18' -and $sid -ne 'S-1-5-32-544')) { return $false }
    }
    return $true
}

# false = block; a fresh install (stopped sshd, commented config) is NOT foreign
function Test-FailClosedDecision([bool]$configForeignActive, [bool]$ours, [bool]$sshdRunning) {
    if ($ours) { return $true }
    if ($configForeignActive) { return $false }
    if ($sshdRunning) { return $false }
    return $true
}

function Get-ConfigForeignActive([string]$configPath, [string]$marker) {
    if (-not (Test-Path $configPath)) { return $false }
    $txt = Get-Content $configPath -ErrorAction SilentlyContinue
    if (-not $txt) { return $false }
    if ($txt -match [regex]::Escape($marker)) { return $false }
    $activeLines = @($txt | Where-Object { $_.Trim() -and -not $_.Trim().StartsWith('#') })
    return ($activeLines.Count -gt 0)
}

function Get-ExpiryIso([int]$minutes) {
    return (Get-Date).ToUniversalTime().AddMinutes($minutes).ToString('o')
}

# cleanup order (fixed sequence, filtered by flags); task unregistered early to
# prevent re-entry during teardown
function Get-CleanupOrder($state) {
    $order = @()
    if ($state.ngrok_tunnel)             { $order += 'stop_ngrok' }
    if ($state.started_sshd)             { $order += 'stop_sshd' }
    if ($state.teardown_task)            { $order += 'unregister_task' }
    if ($state.created_sshd_block)       { $order += 'remove_sshd_block' }
    if ($state.created_authorized_keys)  { $order += 'remove_authorized_keys' }
    if ($state.created_account)          { $order += 'remove_account' }
    $order += 'remove_state'
    return $order
}

function Get-TaskAction([string]$script, [string]$root) {
    return "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -Disable -Root `"$root`""
}

# --------------------------------------------------------------------------- #
# scheduled task + protected teardown script
# --------------------------------------------------------------------------- #

function Copy-TeardownScript {
    $dest = Join-Path $stateDir 'teardown.ps1'
    Copy-Item -Path $scriptPath -Destination $dest -Force
    Invoke-Native { & icacls.exe $dest /inheritance:r /grant '*S-1-5-32-544:F' /grant '*S-1-5-18:F' } | Out-Null
    return $dest
}

function Register-TeardownTask([string]$script, [string]$root, [string]$expiry) {
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument (Get-TaskAction $script $root)
    $trigger = New-ScheduledTaskTrigger -Once -At ([datetime]$expiry)
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
}

function Test-TeardownTask {
    $t = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if (-not $t) { return $false }
    if ($t.State -eq 'Disabled') { return $false }
    return $true
}

function Unregister-TeardownTask {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
}

# --------------------------------------------------------------------------- #
# ngrok: identify our process by a unique config-file marker (not a PID file)
# --------------------------------------------------------------------------- #

function Stop-OwnNgrok([string]$marker) {
    if (-not $marker) { return }
    $procs = Get-CimInstance Win32_Process -Filter "Name='ngrok.exe'" -ErrorAction SilentlyContinue
    foreach ($p in $procs) {
        if ($p.CommandLine -like "*$marker*") {
            Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
        }
    }
}

# --------------------------------------------------------------------------- #
# ngrok build detection: refuse the Microsoft Store (MSIX) packaged build
# --------------------------------------------------------------------------- #

function Get-NgrokVersionString {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        return (& ngrok version 2>&1 | Out-String)
    } finally {
        $ErrorActionPreference = $prevEap
    }
}

function Resolve-NgrokBuildKind([string]$VersionString, [string]$SourcePath) {
    # The Store (MSIX) build is a packaged app that Windows suspends/terminates in
    # the background, so the tunnel dies silently after a few minutes. Its version
    # string carries "-msix-" and its app alias lives under ...\WindowsApps.
    if ($VersionString -match 'msix') { return 'msix' }
    if ($SourcePath -and ($SourcePath -like '*WindowsApps*')) { return 'msix' }
    if ($VersionString -match 'ngrok') { return 'standalone' }
    return 'unknown'
}

function Test-NgrokBuildKind {
    $cmd = Get-Command ngrok -ErrorAction SilentlyContinue
    if (-not $cmd) { return 'missing' }
    $src = ''
    if ($cmd.Source) { $src = [string]$cmd.Source }
    return (Resolve-NgrokBuildKind (Get-NgrokVersionString) $src)
}

# --------------------------------------------------------------------------- #
# ngrok watchdog: detached process that (re)starts the tunnel and survives the
# calling PowerShell window; teardown is signalled via a stop-marker file.
# --------------------------------------------------------------------------- #

function Stop-OwnWatchdog([string]$marker) {
    if (-not $marker) { return }
    $procs = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction SilentlyContinue
    foreach ($p in $procs) {
        if ($p.CommandLine -like "*$marker*") {
            Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
        }
    }
}

# --------------------------------------------------------------------------- #
# DIAGNOSE
# --------------------------------------------------------------------------- #

function Invoke-Diagnose {
    $sshdSvc = Get-Service -Name sshd -ErrorAction SilentlyContinue
    $configForeignActive = Get-ConfigForeignActive $sshdConfig $markerStart
    $configOurs = $false
    if (Test-Path $sshdConfig) {
        $txt = Get-Content -Raw $sshdConfig -ErrorAction SilentlyContinue
        $configOurs = ($txt -match [regex]::Escape($markerStart))
    }
    $sshdRunning = (($sshdSvc) -and ($sshdSvc.Status -eq 'Running'))
    $acct = Get-LocalUser -Name $Account -ErrorAction SilentlyContinue
    [pscustomobject]@{
        elevated            = (Get-Elevated)
        os                  = (Get-CimInstance Win32_OperatingSystem).Caption
        arch                = (Get-CimInstance Win32_ComputerSystem).SystemType
        powershell          = $PSVersionTable.PSVersion.ToString()
        sshd_present        = [bool]$sshdSvc
        sshd_running        = $sshdRunning
        sshd_config_foreign_active = $configForeignActive
        sshd_config_ours     = $configOurs
        account_exists      = [bool]$acct
        host_key_fingerprint = (Get-HostFingerprint)
        hostname            = $env:COMPUTERNAME
        port_target         = $Port
        ngrok_on_path       = [bool](Get-Command ngrok -ErrorAction SilentlyContinue)
        teardown_task_exists = (Test-TeardownTask)
        state               = (Read-State)
    }
}

# --------------------------------------------------------------------------- #
# CLEANUP (reusable; returns incomplete list; does not exit)
# --------------------------------------------------------------------------- #

function Invoke-Cleanup($state) {
    $incomplete = @()
    if ($state.ngrok_tunnel) {
        if ($state.ngrok_stop_marker) {
            try { New-Item -ItemType File -Path ([string]$state.ngrok_stop_marker) -Force -ErrorAction SilentlyContinue | Out-Null } catch { $incomplete += 'ngrok_stop_marker' }
        }
        try { Stop-OwnWatchdog 'ngrok-watchdog.ps1' } catch { $incomplete += 'ngrok_watchdog' }
        try { Stop-OwnNgrok ([string]$state.ngrok_marker) } catch { $incomplete += 'ngrok_process' }
    }
    if ($state.started_sshd) {
        Stop-Service -Name sshd -ErrorAction SilentlyContinue
        Set-Service -Name sshd -StartupType Manual -ErrorAction SilentlyContinue
        if ((Get-Service sshd -ErrorAction SilentlyContinue).Status -eq 'Running') { $incomplete += 'sshd_still_running' }
    }
    if ($state.teardown_task) {
        Unregister-TeardownTask
        if (Test-TeardownTask) { $incomplete += 'teardown_task' }
    }
    if ($state.created_sshd_block) {
        if (Test-Path $sshdConfig) {
            $txt = Get-Content -Raw $sshdConfig
            $pattern = '(?ms)^' + [regex]::Escape($markerStart) + '.*?' + [regex]::Escape($markerEnd)
            $new = [regex]::Replace($txt, $pattern, '')
            Set-Content -Path $sshdConfig -Value $new -Encoding ascii
        }
    }
    if ($state.created_authorized_keys) {
        $authKeys = Join-Path "C:\Users\$($state.account)" '.ssh\authorized_keys'
        if (Test-Path $authKeys) {
            Remove-Item -Path $authKeys -Force -ErrorAction SilentlyContinue
            if (Test-Path $authKeys) { $incomplete += 'authorized_keys' }
        }
    }
    if ($state.created_ssh_dir) {
        $sshDir = Join-Path "C:\Users\$($state.account)" '.ssh'
        if (Test-Path $sshDir) {
            Invoke-Native { & takeown.exe /f $sshDir /r /d Y } | Out-Null
            Invoke-Native { & icacls.exe $sshDir /reset /t /c } | Out-Null
            Remove-Item -Path $sshDir -Recurse -Force -ErrorAction SilentlyContinue
            if (Test-Path $sshDir) { $incomplete += 'ssh_dir' }
        }
    }
    if ($state.created_account) {
        try { Remove-LocalUser -Name $state.account -ErrorAction SilentlyContinue } catch { $incomplete += 'account' }
        if (Get-LocalUser -Name $state.account -ErrorAction SilentlyContinue) { $incomplete += 'account' }
    }
    if ($state.created_profile) {
        $profileDir = Join-Path "C:\Users" $state.account
        if (Test-Path $profileDir) {
            Invoke-Native { & takeown.exe /f $profileDir /r /d Y } | Out-Null
            Invoke-Native { & icacls.exe $profileDir /reset /t /c } | Out-Null
            Remove-Item -Path $profileDir -Recurse -Force -ErrorAction SilentlyContinue
            if (Test-Path $profileDir) { $incomplete += 'profile' }
        }
    }
    Get-ChildItem $stateDir -Filter 'ngrok-*.yml' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
    if ($state.ngrok_log) {
        Remove-Item -Path ([string]$state.ngrok_log) -Force -ErrorAction SilentlyContinue
    }
    Remove-Item -Path (Join-Path $stateDir 'ngrok-watchdog.ps1') -Force -ErrorAction SilentlyContinue
    Remove-Item -Path (Join-Path $stateDir 'ngrok-watchdog.log') -Force -ErrorAction SilentlyContinue
    Remove-Item -Path (Join-Path $stateDir 'ngrok-stop.marker') -Force -ErrorAction SilentlyContinue
    Remove-Item -Path $stateFile -Force -ErrorAction SilentlyContinue
    return $incomplete
}

# --------------------------------------------------------------------------- #
# APPLY (fail-closed + early journaling + rollback)
# --------------------------------------------------------------------------- #

function Invoke-Apply {
    if (-not (Get-Elevated)) {
        Write-Error "Apply requires an elevated PowerShell (run 'as Administrator'). Elevation is a separate local step."
        exit 5
    }

    $sshdSvc = Get-Service -Name sshd -ErrorAction SilentlyContinue
    $configForeignActive = Get-ConfigForeignActive $sshdConfig $markerStart
    $configOurs = $false
    if (Test-Path $sshdConfig) {
        $txt = Get-Content -Raw $sshdConfig -ErrorAction SilentlyContinue
        $configOurs = ($txt -match [regex]::Escape($markerStart))
    }
    $sshdRunning = (($sshdSvc) -and ($sshdSvc.Status -eq 'Running'))
    if (-not (Test-FailClosedDecision $configForeignActive $configOurs $sshdRunning)) {
        Write-Error "FAIL-CLOSED: an ACTIVE sshd configuration exists that is not managed by this tool (running sshd or non-comment sshd_config). Refusing to modify/replace it. A fresh stopped OpenSSH install is not treated as foreign."
        exit 6
    }
    if (-not $InstallPublicKey -or -not (Test-Path $InstallPublicKey)) {
        Write-Error "FAIL-CLOSED: no install public key provided. Pass -InstallPublicKey with the generated .pub."
        exit 7
    }
    $pubKey = (Get-Content -Raw $InstallPublicKey).Trim()

    $ngrokKind = 'standalone'
    if ($WithNgrok) {
        $ngrokKind = Test-NgrokBuildKind
        if ($ngrokKind -eq 'msix') {
            Write-Error "ngrok MSIX (Microsoft Store) build detected. Windows suspends packaged apps in the background, so the tunnel dies silently. Install a standalone ngrok.exe (zip archive) on PATH and ensure 'ngrok' resolves to it, then re-run. Refusing to open access with the MSIX build."
            exit 9
        }
    }

    if (-not $Yes) {
        $ans = Read-Host "Type YES to apply temporary access (anything else aborts)"
        if ($ans -ne 'YES') { Write-Host 'Aborted by user.'; exit 4 }
    }

    # protect the state dir BEFORE any sensitive writes
    Set-StateAcl
    # teardown task runs a COPY of this script under the protected state dir
    $teardownScript = Copy-TeardownScript

    # window-independent teardown: register + VERIFY before opening access
    $expiry = Get-ExpiryIso $LifetimeMinutes
    try {
        Register-TeardownTask $teardownScript $Root $expiry
    } catch {
        Write-Error "FAIL-CLOSED: could not register the teardown Scheduled Task: $($_.Exception.Message). Access not opened."
        exit 10
    }
    if (-not (Test-TeardownTask)) {
        Write-Error "FAIL-CLOSED: teardown Scheduled Task was not verified as enabled. Access not opened."
        exit 10
    }

    # journal the task BEFORE any account/config mutation, so a failure can be rolled back
    $state = [ordered]@{
        account = $Account
        port = $Port
        teardown_task = $taskName
        created_account = $false
        created_profile = $false
        created_ssh_dir = $false
        created_authorized_keys = $false
        created_sshd_block = $false
        started_sshd = $false
        host_key_fingerprint = $null
        hostname = $env:COMPUTERNAME
        expiry_utc = $expiry
        created_utc = (Get-Date).ToUniversalTime().ToString('o')
    }
    Write-State $state

    try {
        # 1) clean leftovers from previous runs, then create/reuse the non-admin account.
        #    A previous run may have locked .ssh to account+SYSTEM, removing admin access;
        #    restore access (takeown + icacls /reset) and remove the stale .ssh.
        $profileDir = Join-Path 'C:\Users' $Account
        $sshDir = Join-Path $profileDir '.ssh'
        $profileExisted = Test-Path $profileDir
        if (Test-Path $sshDir) {
            Invoke-Native { & takeown.exe /f $sshDir /r /d Y } | Out-Null
            Invoke-Native { & icacls.exe $sshDir /reset /t /c } | Out-Null
            Remove-Item -Path $sshDir -Recurse -Force -ErrorAction SilentlyContinue
        }
        $acct = Get-LocalUser -Name $Account -ErrorAction SilentlyContinue
        $createdAccount = $false
        if (-not $acct) {
            $rng = New-Object System.Security.Cryptography.RNGCryptoServiceProvider
            $bytes = New-Object byte[] 36
            $rng.GetBytes($bytes)
            $plainPw = [Convert]::ToBase64String($bytes)   # 48 random chars, never saved/printed
            $secPw = ConvertTo-SecureString -String $plainPw -AsPlainText -Force
            New-LocalUser -Name $Account -Password $secPw -PasswordNeverExpires -Description 'Perpl_onprem temporary access' | Out-Null
            $createdAccount = $true
            $plainPw = $null
        }
        try { Remove-LocalGroupMember -Group Administrators -Member $Account -ErrorAction SilentlyContinue } catch {}
        $state.created_account = $createdAccount
        $state.created_profile = (-not $profileExisted)
        $state.created_ssh_dir = $false
        Write-State $state

        # 2) authorized_keys with narrow ACL
        New-Item -ItemType Directory -Force -Path $sshDir | Out-Null
        $state.created_ssh_dir = $true
        $authKeys = Join-Path $sshDir 'authorized_keys'
        Set-Content -Path $authKeys -Value $pubKey -Encoding ascii
        Invoke-Native { & icacls.exe $authKeys /inheritance:r /grant "${Account}:(F)" /grant "SYSTEM:(F)" } | Out-Null
        Invoke-Native { & icacls.exe $sshDir /inheritance:r /grant "${Account}:(F)" /grant "SYSTEM:(F)" } | Out-Null
        $state.created_authorized_keys = $true
        Write-State $state

        # 3) sshd managed block
        $snippet = @"
$markerStart
ListenAddress 127.0.0.1
Port $Port
PasswordAuthentication no
PermitEmptyPasswords no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
AllowTcpForwarding no
AllowAgentForwarding no
AllowUsers $Account
AuthorizedKeysFile C:/Users/$Account/.ssh/authorized_keys
DenyGroups administrators
Subsystem sftp sftp-server.exe
SyslogFacility LOCAL0
$markerEnd
"@
        if ($configOurs) {
            $cfgTxt = Get-Content -Raw $sshdConfig
            $pattern = '(?ms)^' + [regex]::Escape($markerStart) + '.*?' + [regex]::Escape($markerEnd)
            $cfgTxt = [regex]::Replace($cfgTxt, $pattern, $snippet.TrimEnd())
            Set-Content -Path $sshdConfig -Value $cfgTxt -Encoding ascii
        } else {
            Add-Content -Path $sshdConfig -Value $snippet -Encoding ascii
        }
        $state.created_sshd_block = $true
        Write-State $state

        # 4) locate ssh-keygen/sshd, ensure host keys exist BEFORE sshd -t, then verify config
        $sshKeygenExe = Join-Path $env:WINDIR 'System32\OpenSSH\ssh-keygen.exe'
        if (-not (Test-Path $sshKeygenExe)) {
            $kgCmd = Get-Command ssh-keygen.exe -ErrorAction SilentlyContinue
            if ($kgCmd) { $sshKeygenExe = $kgCmd.Source }
        }
        $sshdExe = Join-Path $env:WINDIR 'System32\OpenSSH\sshd.exe'
        if (-not (Test-Path $sshdExe)) {
            $sshdCmd = Get-Command sshd.exe -ErrorAction SilentlyContinue
            if ($sshdCmd) { $sshdExe = $sshdCmd.Source }
        }
        if (-not (Test-Path $sshdExe)) {
            throw "sshd.exe not found (checked $env:WINDIR\System32\OpenSSH and PATH). OpenSSH Server appears not installed. Access not opened."
        }
        $hostKey = Join-Path $env:ProgramData 'ssh\ssh_host_ed25519_key'
        if (-not (Test-Path $hostKey)) {
            if ($sshKeygenExe) {
                Invoke-Native { & $sshKeygenExe -A } | Out-Null
            }
            if (-not (Test-Path $hostKey) -and $sshKeygenExe) {
                $kgArgs = @('-t', 'ed25519', '-f', $hostKey, '-N', '')
                Invoke-Native { & $sshKeygenExe @kgArgs } | Out-Null
            }
        }
        if (-not (Test-Path $hostKey)) {
            throw "could not generate sshd host key at $hostKey; access not opened"
        }
        # normalize ACL on host private keys: ssh-keygen -A under an admin account
        # leaves a user ACE that LocalSystem rejects ("permissions too open"). Grant
        # only SYSTEM + Administrators using SID form (localization-safe).
        $hostKeyFiles = @(Get-ChildItem -LiteralPath (Join-Path $env:ProgramData 'ssh') -Filter 'ssh_host_*_key' -File -ErrorAction SilentlyContinue)
        foreach ($hk in $hostKeyFiles) {
            Invoke-Native { & icacls.exe $hk.FullName /inheritance:r /grant '*S-1-5-18:(F)' /grant '*S-1-5-32-544:(F)' } | Out-Null
        }
        foreach ($hk in $hostKeyFiles) {
            if (-not (Test-HostKeyAclClean $hk.FullName)) {
                throw "host key $($hk.FullName) still has extraneous ACL entries (sshd under LocalSystem rejects them); access not opened"
            }
        }
        $tExit = Invoke-Native { & $sshdExe -t }
        if ($tExit -ne 0) {
            throw "sshd config check failed (sshd -t exit $tExit); access not opened"
        }
        if (-not $sshdSvc) {
            $cap = Get-WindowsCapability -Online -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'OpenSSH.Server*' }
            if (-not $cap -or $cap.State -ne 'Installed') {
                throw "OpenSSH Server is not installed. Installing it is a separate elevated local step."
            }
        }
        Set-Service -Name sshd -StartupType Manual -ErrorAction SilentlyContinue
        Start-Service -Name sshd -ErrorAction SilentlyContinue
        if ((Get-Service sshd -ErrorAction SilentlyContinue).Status -ne 'Running') {
            throw "sshd did not start; access not opened"
        }
        $state.started_sshd = $true
        Write-State $state

        # 5) host identity + fingerprint
        $state.host_key_fingerprint = Get-HostFingerprint
        Write-State $state

        # 6) optional ngrok TCP (gated; secure token; unique marker; v3; verified endpoint;
        #    detached watchdog restart; MSIX build already refused before any mutation)
        if ($WithNgrok) {
            if ($ngrokKind -eq 'missing') {
                Write-Warning "ngrok not found on PATH. Provide a standalone ngrok.exe and re-run; ngrok step skipped."
            } else {
                $ngrokCmd = Get-Command ngrok -ErrorAction SilentlyContinue
                $ngrokExe = 'ngrok'
                if ($ngrokCmd -and $ngrokCmd.Source) { $ngrokExe = [string]$ngrokCmd.Source }
                $tok = Read-Host -AsSecureString -Prompt 'ngrok authtoken (secure input)'
                $guid = [guid]::NewGuid().ToString('N')
                $markerCfg = Join-Path $stateDir ("ngrok-{0}.yml" -f $guid)
                $ngrokLog = Join-Path $stateDir ("ngrok-{0}.log" -f $guid)
                $watchdogScript = Join-Path $stateDir 'ngrok-watchdog.ps1'
                $watchLog = Join-Path $stateDir 'ngrok-watchdog.log'
                $stopMarker = Join-Path $stateDir 'ngrok-stop.marker'
                # allocate a free loopback port for ngrok's local web API (avoid 4040 conflicts)
                $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, 0)
                $listener.Start()
                $apiPort = $listener.LocalEndpoint.Port
                $listener.Stop()
                $plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($tok))
                try {
                    $ngrokCfg = "version: `"3`"`nagent:`n  authtoken: $plain`n  web_addr: 127.0.0.1:$apiPort`n"
                    Set-Content -Path $markerCfg -Value $ngrokCfg -Encoding ascii
                    Invoke-Native { & icacls.exe $markerCfg /inheritance:r /grant '*S-1-5-32-544:F' /grant '*S-1-5-18:F' } | Out-Null

                    # watchdog script (no secrets; survives console close; restarts ngrok)
                    $watchdog = @'
param(
    [string]$Exe,
    [int]$Port,
    [string]$Config,
    [string]$Log,
    [string]$WatchLog,
    [string]$StopMarker
)
$ErrorActionPreference = 'SilentlyContinue'
function Write-Watch([string]$m) {
    try { Add-Content -Path $WatchLog -Value (('{0} {1}' -f (Get-Date -Format o), $m)) -Encoding ascii } catch {}
}
while (-not (Test-Path $StopMarker)) {
    $p = Start-Process -FilePath $Exe -ArgumentList @('tcp', "$Port", '--config', $Config, '--log', $Log, '--log-level', 'info') -WindowStyle Hidden -PassThru
    Write-Watch ('ngrok started pid=' + $p.Id)
    while (-not $p.HasExited) {
        Start-Sleep -Seconds 2
        if (Test-Path $StopMarker) { break }
    }
    if (Test-Path $StopMarker) { break }
    Write-Watch ('ngrok exited code=' + $p.ExitCode + '; restarting')
    Start-Sleep -Seconds 2
}
Write-Watch 'stop marker seen; watchdog exiting'
'@
                    Set-Content -Path $watchdogScript -Value $watchdog -Encoding ascii
                    Invoke-Native { & icacls.exe $watchdogScript /inheritance:r /grant '*S-1-5-32-544:F' /grant '*S-1-5-18:F' } | Out-Null

                    # launch detached so it survives the calling window; watchdog restarts on exit
                    Start-Process -FilePath 'powershell.exe' -ArgumentList @(
                        '-NoProfile','-ExecutionPolicy','Bypass','-File',('"'+$watchdogScript+'"'),
                        '-Exe',('"'+$ngrokExe+'"'),'-Port',"$Port",
                        '-Config',('"'+$markerCfg+'"'),'-Log',('"'+$ngrokLog+'"'),
                        '-WatchLog',('"'+$watchLog+'"'),'-StopMarker',('"'+$stopMarker+'"')
                    ) -WindowStyle Hidden

                    # mark ngrok started so rollback can stop it even if the tunnel never appears
                    $state.ngrok_tunnel = $true
                    $state.ngrok_marker = $markerCfg
                    $state.ngrok_api_port = $apiPort
                    $state.ngrok_log = $ngrokLog
                    $state.ngrok_watchdog = $true
                    $state.ngrok_stop_marker = $stopMarker
                    Write-State $state

                    # poll the local ngrok API for the tcp tunnel (up to 45 seconds)
                    $deadline = (Get-Date).AddSeconds(45)
                    $ngrokPublic = $null
                    while ((Get-Date) -lt $deadline) {
                        Start-Sleep -Seconds 1
                        try {
                            $resp = Invoke-RestMethod -Uri "http://127.0.0.1:$apiPort/api/tunnels" -TimeoutSec 2 -ErrorAction Stop
                            $tcpTunnel = $resp.tunnels | Where-Object { $_.proto -eq 'tcp' } | Select-Object -First 1
                            if ($tcpTunnel) { $ngrokPublic = $tcpTunnel.public_url; break }
                        } catch {}
                    }
                    if (-not $ngrokPublic) {
                        $mask = [regex]::Escape($plain)
                        Get-Content -Path $ngrokLog -Tail 20 -ErrorAction SilentlyContinue |
                            ForEach-Object { $_ -replace $mask, '***' } |
                            ForEach-Object { Write-Host $_ }
                        throw "ngrok tcp tunnel did not appear within 45 seconds; see masked log above"
                    }
                    $state.ngrok_public = ($ngrokPublic -replace '^tcp://', '')
                    Write-State $state
                } finally {
                    if ($plain) { [Array]::Clear($plain.ToCharArray(), 0, $plain.Length) }
                }
            }
        }
    } catch {
        Write-Error "Apply failed: $($_.Exception.Message). Rolling back partial changes."
        $inc = Invoke-Cleanup $state
        if ($inc.Count -gt 0) { Write-Warning ("ROLLBACK INCOMPLETE: " + ($inc -join ', ')) }
        exit 12
    }

    Write-Host ("NGROK_ENDPOINT={0}" -f $state.ngrok_public)
    Write-Host ("HOST_KEY_FINGERPRINT={0}" -f $state.host_key_fingerprint)
    Write-Host ("HOSTNAME={0}" -f $env:COMPUTERNAME)
}

# --------------------------------------------------------------------------- #
# DISABLE (idempotent; always unregisters our task)
# --------------------------------------------------------------------------- #

function Invoke-Disable {
    if (-not (Get-Elevated)) {
        Write-Error "Disable requires an elevated PowerShell."
        exit 5
    }
    # always remove our uniquely-named teardown task (handles an orphaned task)
    Unregister-TeardownTask
    if (Test-TeardownTask) { Write-Warning "teardown task still present" }

    $state = Read-State
    if (-not $state) {
        # no state: only provably-own artifacts are the task name and our temp configs
        Stop-OwnWatchdog 'ngrok-watchdog.ps1'
        Get-ChildItem $stateDir -Filter 'ngrok-*.yml' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
        Remove-Item -Path (Join-Path $stateDir 'ngrok-watchdog.ps1') -Force -ErrorAction SilentlyContinue
        Remove-Item -Path (Join-Path $stateDir 'ngrok-watchdog.log') -Force -ErrorAction SilentlyContinue
        Remove-Item -Path (Join-Path $stateDir 'ngrok-stop.marker') -Force -ErrorAction SilentlyContinue
        Remove-Item -Path $stateFile -Force -ErrorAction SilentlyContinue
        Write-Host "No access state found. Removed any orphaned teardown task; sshd/account left untouched (not provably ours)."
        return
    }
    $incomplete = Invoke-Cleanup $state
    if ($incomplete.Count -gt 0) {
        Write-Warning ("INCOMPLETE CLEANUP: " + ($incomplete -join ', '))
        exit 11
    }
    Write-Host "Access disabled. Only artifacts created by this tool were removed."
}

# --------------------------------------------------------------------------- #
# SELFTEST (in-process assertions; no system changes)
# --------------------------------------------------------------------------- #

function Invoke-SelfTest {
    $failures = @()

    if (Test-FailClosedDecision $true $false $false) { $failures += 'fail-closed-blocks-foreign-active-config' }
    if (Test-FailClosedDecision $false $false $true) { $failures += 'fail-closed-blocks-running-sshd' }
    if (-not (Test-FailClosedDecision $false $false $false)) { $failures += 'fail-closed-allows-fresh-install' }
    if (-not (Test-FailClosedDecision $true $true $true)) { $failures += 'fail-closed-allows-own' }

    $exp = Get-ExpiryIso 30
    if (-not ([datetime]$exp -gt (Get-Date).ToUniversalTime())) { $failures += 'expiry-not-future' }

    $full = [ordered]@{ ngrok_tunnel=$true; started_sshd=$true; teardown_task=$true;
                        created_sshd_block=$true; created_authorized_keys=$true; created_account=$true }
    $oFull = Get-CleanupOrder $full
    if ($oFull[0] -ne 'stop_ngrok') { $failures += 'cleanup-ngrok-first' }
    if (-not ($oFull -contains 'unregister_task')) { $failures += 'cleanup-unregister-task' }
    if ($oFull -contains 'remove_foreign') { $failures += 'cleanup-foreign' }

    # partial rollback: failure after account creation cleans account + task, NOT later stages
    $partial = [ordered]@{ ngrok_tunnel=$false; started_sshd=$false; teardown_task=$true;
                           created_sshd_block=$false; created_authorized_keys=$false; created_account=$true }
    $oPartial = Get-CleanupOrder $partial
    if (-not ($oPartial -contains 'remove_account')) { $failures += 'partial-cleanup-account' }
    if (-not ($oPartial -contains 'unregister_task')) { $failures += 'partial-cleanup-task' }
    if ($oPartial -contains 'stop_sshd') { $failures += 'partial-cleanup-should-not-stop-sshd' }
    if ($oPartial -contains 'remove_authorized_keys') { $failures += 'partial-cleanup-should-not-remove-keys' }

    $act = Get-TaskAction 'C:\x\teardown.ps1' 'C:\Perpl_onprem'
    if ($act -notmatch '-Disable') { $failures += 'task-no-disable' }
    if ($act -notmatch '-Root') { $failures += 'task-no-root' }

    if ((Resolve-NgrokBuildKind 'ngrok version 3.39.11-msix-stable' '') -ne 'msix') { $failures += 'ngrok-msix-by-version' }
    if ((Resolve-NgrokBuildKind 'ngrok version 3.39.11' 'C:\Users\x\AppData\Local\Microsoft\WindowsApps\ngrok.exe') -ne 'msix') { $failures += 'ngrok-msix-by-alias' }
    if ((Resolve-NgrokBuildKind 'ngrok version 3.39.11' 'C:\tools\ngrok.exe') -ne 'standalone') { $failures += 'ngrok-standalone-ok' }
    if ((Resolve-NgrokBuildKind '' '') -ne 'unknown') { $failures += 'ngrok-unknown' }

    if ($failures.Count -eq 0) {
        Write-Host 'SELFTEST OK'
        return 0
    }
    Write-Host ('SELFTEST FAIL: ' + ($failures -join ','))
    return 1
}

# --------------------------------------------------------------------------- #
# Entry
# --------------------------------------------------------------------------- #
if ($SelfTest) {
    $rc = Invoke-SelfTest
    exit $rc
}
if ($Disable) {
    Invoke-Disable
    exit 0
}
if ($Apply) {
    Invoke-Apply
    exit 0
}
Invoke-Diagnose | Format-List
Write-Host "No changes made (diagnose only). Use -Apply or -Disable."
