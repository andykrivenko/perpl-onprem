# 06-agentsecrets.ps1 -- AgentSecrets: Postgres and Keychain.
#
# Design: docs/perpl-etap8-ustanovshchik-fok.md, section 4, item 6.
# Decisions of the architect, 29.12.2026:
#   * service name, arguments and environment come from the installer config;
#   * 06 installs and configures Postgres and Keychain only. Api and Opaque are
#     created by module 07, after it builds releases\as-venv from the shipped
#     sources and the Api database role, so their program and data exist;
#   * 06 starts what it installs, Postgres and Keychain;
#   * initdb runs here, as the service account, idempotently while
#     state\pgsql-data is empty;
#   * environment is set by Set-PerplNssmEnvironment; a value written as a
#     vault:NAME marker is not set here, module 07 resolves it after the vault
#     exists. Only marker names are reported, never values.
#
# Vendor binaries of the vault are published by nobody: they cannot be fetched
# from GitHub or from the vendor. They travel inside the FOK package as
# agentsecrets-svc\<file> together with an inventory agentsecrets-svc\files.json
# written by tools/build-fok-package.ps1 from the very same files. A clean
# install from the repository alone therefore cannot provision them; the
# package is the carrier. The inventory is the fingerprint source: a mismatch
# is a hard stop, not a warning.
#
# Report: names, statuses, counters, file names. Values are never read or
# printed, and secret values never reach the journal.

function Get-PerplVaultPackageInventory {
    # Inventory of the vault binaries inside the FOK package: name, size, sha256.
    # Single source function: a different carrier later changes only this body.
    param([Parameter(Mandatory=$true)][string]$PackageDir)
    $path = Join-Path $PackageDir 'files.json'
    if (-not (Test-Path -LiteralPath $path)) {
        throw "package has no vault inventory: $path"
    }
    $doc = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
    if (-not $doc.PSObject.Properties['files']) {
        throw "vault inventory has no 'files' array: $path"
    }
    return @($doc.files)
}

function Get-PerplVaultBinary {
    # Places one vault binary into the stack bin directory after verifying it
    # against the package inventory. Every mismatch stops the step.
    param(
        [Parameter(Mandatory=$true)][string]$PackageDir,
        [Parameter(Mandatory=$true)][object]$InventoryItem,
        [Parameter(Mandatory=$true)][string]$TargetDir
    )
    $name = [string]$InventoryItem.name
    if ([string]::IsNullOrWhiteSpace($name)) { throw 'vault inventory entry without a file name' }
    $src = Join-Path $PackageDir $name
    if (-not (Test-Path -LiteralPath $src)) { throw "vault binary is missing from the package: $src" }
    $wantSize = [long]$InventoryItem.size
    $wantHash = ([string]$InventoryItem.sha256).ToUpper()
    $gotSize = (Get-Item -LiteralPath $src).Length
    $gotHash = Get-PerplFileHash -Path $src
    if ($gotSize -ne $wantSize -or $gotHash -ne $wantHash) {
        throw "vault binary $name does not match the package inventory: size $gotSize vs $wantSize, sha256 $gotHash vs $wantHash"
    }
    if (-not (Test-Path -LiteralPath $TargetDir)) {
        New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
    }
    $dst = Join-Path $TargetDir $name
    $copied = $false
    if (Test-Path -LiteralPath $dst) {
        $curSize = (Get-Item -LiteralPath $dst).Length
        $curHash = Get-PerplFileHash -Path $dst
        if ($curSize -eq $wantSize -and $curHash -eq $wantHash) {
            return @{ name = $name; action = 'unchanged' }
        }
        Copy-Item -LiteralPath $src -Destination $dst -Force
        $copied = $true
    } else {
        Copy-Item -LiteralPath $src -Destination $dst -Force
        $copied = $true
    }
    # read-back: the placed file is the verified package file, byte for byte.
    $rbSize = (Get-Item -LiteralPath $dst).Length
    $rbHash = Get-PerplFileHash -Path $dst
    if ($rbSize -ne $wantSize -or $rbHash -ne $wantHash) {
        throw "read-back of $name failed: size $rbSize vs $wantSize, sha256 $rbHash vs $wantHash"
    }
    if ($copied) {
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force } } -UndoArgs @($dst)
    }
    return @{ name = $name; action = 'placed' }
}

function Get-PerplApiSourceInventory {
    # Inventory of the vault API sources inside the FOK package: name, size,
    # sha256. The builder writes it next to the tree as as-server-src\files.json.
    param([Parameter(Mandatory=$true)][string]$PackageDir)
    $path = Join-Path $PackageDir 'as-server-src\files.json'
    if (-not (Test-Path -LiteralPath $path)) {
        throw "package has no API source inventory: $path"
    }
    $doc = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
    if (-not $doc.PSObject.Properties['files']) {
        throw "API source inventory has no 'files' array: $path"
    }
    return @($doc.files)
}

function Add-PerplApiSourceTree {
    # Places the vault API sources into releases\as-server-src after verifying
    # every file against the package inventory. Module 07 builds the Api venv
    # from these sources, so a mismatch stops the step here, before services.
    # A failure inside the loop removes what this call placed: no mixed state.
    param(
        [Parameter(Mandatory=$true)][string]$PackageDir,
        [Parameter(Mandatory=$true)][string]$TargetDir,
        [Parameter(Mandatory=$true)][object[]]$Inventory
    )
    $srcRoot = Join-Path $PackageDir 'as-server-src'
    $placed = @()
    $madeDirs = @()
    $unchanged = 0
    try {
        foreach ($item in $Inventory) {
            $name = [string]$item.name
            if ([string]::IsNullOrWhiteSpace($name)) { throw 'API source inventory entry without a file name' }
            if ($name -match '(^|[\\/])\.\.([\\/]|$)') { throw "API source inventory entry escapes the tree: $name" }
            $src = Join-Path $srcRoot $name
            if (-not (Test-Path -LiteralPath $src)) { throw "API source is missing from the package: $src" }
            $wantSize = [long]$item.size
            $wantHash = ([string]$item.sha256).ToUpper()
            $gotSize = (Get-Item -LiteralPath $src).Length
            $gotHash = Get-PerplFileHash -Path $src
            if ($gotSize -ne $wantSize -or $gotHash -ne $wantHash) {
                throw "API source $name does not match the package inventory: size $gotSize vs $wantSize, sha256 $gotHash vs $wantHash"
            }
            $dst = Join-Path $TargetDir $name
            $dstDir = Split-Path -Parent $dst
            if (-not (Test-Path -LiteralPath $dstDir)) {
                New-Item -ItemType Directory -Path $dstDir -Force | Out-Null
                $madeDirs += $dstDir
            }
            if (Test-Path -LiteralPath $dst) {
                if ((Get-Item -LiteralPath $dst).Length -eq $wantSize -and (Get-PerplFileHash -Path $dst) -eq $wantHash) {
                    $unchanged++
                    continue
                }
            }
            Copy-Item -LiteralPath $src -Destination $dst -Force
            # read-back: the placed source is the verified package file.
            $rbSize = (Get-Item -LiteralPath $dst).Length
            $rbHash = Get-PerplFileHash -Path $dst
            if ($rbSize -ne $wantSize -or $rbHash -ne $wantHash) {
                throw "read-back of API source $name failed: size $rbSize vs $wantSize, sha256 $rbHash vs $wantHash"
            }
            $placed += $dst
        }
    } catch {
        foreach ($f in $placed) { if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force } }
        foreach ($d in ($madeDirs | Sort-Object { $_.Length } -Descending)) {
            # -Recurse: an empty directory with empty subdirectories passes the
            # "no files" test, and Remove-Item without -Recurse asks for a
            # confirmation that a non-interactive run cannot give, so cleanup
            # failed live and left 27 empty directories behind (defect rollback#16,
            # releases\as-server-src). The guard stays: files still block removal.
            if ((Test-Path -LiteralPath $d) -and -not (Get-ChildItem -LiteralPath $d -Recurse -File)) { Remove-Item -LiteralPath $d -Recurse -Force }
        }
        throw
    }
    if ($placed.Count -gt 0 -or $madeDirs.Count -gt 0) {
        $filesLocal = @($placed)
        $dirsLocal = @($madeDirs | Sort-Object { $_.Length } -Descending)
        Register-PerplRollback -Undo {
            param($payload)
            foreach ($f in $payload.files) { if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force } }
            # Same -Recurse as the cleanup path above: an empty directory tree
            # must go without a prompt, files still block removal.
            foreach ($d in $payload.dirs) { if ((Test-Path -LiteralPath $d) -and -not (Get-ChildItem -LiteralPath $d -Recurse -File)) { Remove-Item -LiteralPath $d -Recurse -Force } }
        } -UndoArgs @(@{ files = $filesLocal; dirs = $dirsLocal })
    }
    return @{ placed = @($placed); unchanged = $unchanged; dirs = @($madeDirs) }
}

function Initialize-PerplPostgresData {
    # initdb as the service account. PostgreSQL refuses to run with
    # administrative privileges, so the elevated installer cannot call initdb
    # directly. A one-shot scheduled task runs it under the service account and
    # is removed right after, whatever the outcome.
    param(
        [Parameter(Mandatory=$true)][string]$PgBin,
        [Parameter(Mandatory=$true)][string]$DataDir,
        [Parameter(Mandatory=$true)][string]$Account,
        [Parameter(Mandatory=$true)][string]$Password,
        [Parameter(Mandatory=$true)][string]$LogFile
    )
    $initdb = Join-Path $PgBin 'initdb.exe'
    if (-not (Test-Path -LiteralPath $initdb)) { throw "initdb.exe is absent: $initdb" }
    $cmd = Join-Path $env:SystemRoot 'System32\cmd.exe'
    # cmd.exe needs the doubled quotes around the whole payload.
    $argLine = '/c ""' + $initdb + '" -D "' + $DataDir + '" > "' + $LogFile + '" 2>&1"'
    $taskName = 'PerplInitdb'
    $action = New-ScheduledTaskAction -Execute $cmd -Argument $argLine
    $code = $null
    try {
        # The one-shot task runs as $Account, so that account needs the batch
        # logon right: without it the scheduler refuses with 0x80070569 before
        # the task ever starts (same note in 91-acceptance-82.ps1, live FOK
        # 31.12.2026, and that script checks the right the same way). The SID is
        # taken from the account, never from a name: a localized name proves
        # nothing on the node. The grant registers its own rollback.
        # Set-PerplBatchLogonRight lives in module 01, which install-fok.ps1
        # loads before 06, so the function is in scope here.
        $taskUser = Get-LocalUser -Name $Account -ErrorAction SilentlyContinue
        if (-not $taskUser) { throw "account of the initdb task is not found: $Account" }
        $null = Set-PerplBatchLogonRight -Sid ([string]$taskUser.SID.Value) -Mode add
        # The bare account name, not '.\' + account: the qualified form makes
        # Register-ScheduledTask fail 0x80070534 (live 8r4, 01.01.2027, journal
        # 13:39:53), and NTAccount(''.\perpl_eng'') does not resolve while
        # 'LAPTOP_02\perpl_eng' does (laptop_2). The bare name is the form
        # proven live for exactly this kind of one-shot task on a domain-joined
        # node: 91-acceptance-82.ps1 registers task W82-11 with -User $UserName
        # (FOK, 31.12.2026) and it resolves the local account, not a domain
        # account of the same name.
        Register-ScheduledTask -TaskName $taskName -Action $action -User $Account -Password $Password -RunLevel Limited -Force | Out-Null
        Start-ScheduledTask -TaskName $taskName
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        do {
            Start-Sleep -Milliseconds 500
            $task = Get-ScheduledTask -TaskName $taskName -ErrorAction Stop
        } while ($task.State -eq 'Running' -and $sw.Elapsed.TotalSeconds -lt 300)
        if ($task.State -eq 'Running') { throw "initdb did not finish within 300 s (task $taskName)" }
        $code = (Get-ScheduledTaskInfo -TaskName $taskName).LastTaskResult
    } finally {
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    }
    if ($code -ne 0) { throw "initdb returned $code, log: $LogFile" }
    return $code
}

function Assert-PerplPostgresRuntime {
    # Precondition for the vendor binaries: PostgreSQL 17.2 from the archive is
    # an MSVC build and links against the Visual C++ runtime. On a host without
    # that runtime pg_ctl.exe exits 0xC0000135 (STATUS_DLL_NOT_FOUND) before it
    # prints anything, and the step would report a bare exit code instead of a
    # cause. The check looks where the Windows loader looks: next to the binary
    # and in System32. Only the core pair is required: the rest of the runtime
    # set (vcruntime140_1, msvcp140_1, msvcp140_2, concrt140, vccorlib140) ships
    # with the same redistributable, and demanding it separately would fail a
    # host whose runtime is complete for this build.
    param(
        [Parameter(Mandatory=$true)][string]$PgBin
    )
    $core = @('vcruntime140.dll', 'msvcp140.dll')
    $system32 = Join-Path $env:SystemRoot 'System32'
    $missing = @()
    foreach ($name in $core) {
        if (Test-Path -LiteralPath (Join-Path $PgBin $name)) { continue }
        if (Test-Path -LiteralPath (Join-Path $system32 $name)) { continue }
        $missing += $name
    }
    if ($missing.Count -eq 0) { return }
    $list = $missing -join ', '
    throw ("Visual C++ x64 runtime is missing: $list not found in $PgBin or in $system32. " +
        "PostgreSQL 17.2 from the vendor archive is an MSVC build; without this runtime pg_ctl.exe exits " +
        "0xC0000135 (STATUS_DLL_NOT_FOUND) before it prints anything. Fix: install Microsoft Visual C++ " +
        "Redistributable x64 (vc_redist.x64.exe) on the host, or place $list next to pg_ctl.exe in $PgBin, " +
        "then rerun module 06-agentsecrets.")
}

function Get-PerplPostgresVersion {
    # First call to a vendor binary of the archive, and the place where a missing
    # Visual C++ runtime must become a named cause instead of a bare exit code
    # (FOK window, 01.01.2027). The precondition names the missing library; the
    # second arm covers a runtime that is present but incomplete, where the
    # loader fails anyway and pg_ctl exits 0xC0000135 (STATUS_DLL_NOT_FOUND)
    # before printing anything.
    param(
        [Parameter(Mandatory=$true)][string]$PgCtl,
        [Parameter(Mandatory=$true)][string]$PgBin
    )
    Assert-PerplPostgresRuntime -PgBin $PgBin
    try {
        return (Invoke-PerplProcess -FilePath $PgCtl -Arguments '--version' -WorkingDirectory $PgBin -TimeoutSec 60).stdout.Trim()
    } catch {
        # 0xC0000135 as a signed exit code: the loader could not resolve a
        # runtime DLL. The core pair is in place (checked above), so a companion
        # library of the same set is missing; the cause is still the runtime,
        # not the vendor archive.
        if ([string]$_.Exception.Message -match '-1073741515') {
            throw ("pg_ctl.exe exited 0xC0000135 (STATUS_DLL_NOT_FOUND): the Visual C++ x64 runtime is " +
                "incomplete, vcruntime140.dll and msvcp140.dll are present but the build needs another library " +
                "of the same set. Fix: install Microsoft Visual C++ Redistributable x64 (vc_redist.x64.exe) as " +
                "a whole instead of copying single DLLs, then rerun module 06-agentsecrets. Original failure: " +
                $_.Exception.Message)
        }
        throw
    }
}

function Register-PerplPostgresService {
    # Native vendor registration of AgentSecretsPostgres: parity with laptop_2
    # and the documented exception to the NSSM rule. The resulting image path is
    # "<pg_ctl.exe>" runservice -N "<name>" -D "<data>" -w
    # pg_ctl runservice declares no dependency on RPCSS, so the dependency is
    # set here explicitly and read back.
    param(
        [Parameter(Mandatory=$true)][string]$PgHome,
        [Parameter(Mandatory=$true)][string]$DataDir,
        [Parameter(Mandatory=$true)][string]$Account,
        [Parameter(Mandatory=$true)][string]$Password
    )
    $pgBin = Join-Path $PgHome 'bin'
    $pgCtl = Join-Path $pgBin 'pg_ctl.exe'
    $svcName = 'AgentSecretsPostgres'
    $runAs = '.\' + $Account
    $exists = [bool](Get-Service -Name $svcName -ErrorAction SilentlyContinue)
    if (-not $exists) {
        $regArgs = 'register -N "' + $svcName + '" -D "' + $DataDir + '" -S auto -U "' + $runAs + '" -P "' + $Password + '"'
        # pg_ctl register has no environment or stdin path for the account
        # password: -P is the only non-interactive option (PostgreSQL docs).
        # The value therefore stays on the command line, and -Secret is what
        # keeps it out of the installer journal on a timeout or a refusal.
        Invoke-PerplProcess -FilePath $pgCtl -Arguments $regArgs -WorkingDirectory $pgBin -TimeoutSec 180 -Secret @($Password) | Out-Null
        Register-PerplRollback -Undo { param($h, $n) Stop-PerplServiceForRemoval -Name $n | Out-Null; & (Join-Path (Join-Path $h 'bin') 'pg_ctl.exe') unregister -N $n | Out-Null; if ($LASTEXITCODE -ne 0) { throw "pg_ctl unregister -N $n returned exit code $LASTEXITCODE" } } -UndoArgs @($PgHome, $svcName)
    }
    $svc = Get-Service -Name $svcName -ErrorAction SilentlyContinue
    if (-not $svc) { throw "service $svcName is absent after pg_ctl register" }
    & sc.exe config $svcName depend= RPCSS | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "sc.exe config depend= for $svcName returned $LASTEXITCODE" }
    $qc = (& sc.exe qc $svcName | Out-String)
    if ($qc -notmatch 'RPCSS') { throw "read-back of sc.exe qc for $svcName does not show the RPCSS dependency" }
    return @{ name = $svcName; created = (-not $exists); dependency = 'RPCSS' }
}

Invoke-PerplStep -Name 'agentsecrets' -Body {
    $root = $script:Root
    $result = @{}
    $names = @('AgentSecretsPostgres', 'AgentSecretsApi', 'AgentSecretsOpaque', 'AgentSecretsKeychain')

    $svc = @{}
    foreach ($s in @($cfg.services)) { $svc[[string]$s.name] = $s }
    foreach ($n in $names) {
        if (-not $svc.ContainsKey($n)) { throw "installer config has no service $n" }
        if ([string]::IsNullOrWhiteSpace([string]$svc[$n].arguments)) { throw "installer config has no arguments for service $n" }
    }

    $pgHome = Join-Path $root 'releases\pgsql'
    $pgBin = Join-Path $pgHome 'bin'
    $pgCtl = Join-Path $pgBin 'pg_ctl.exe'
    $dataDir = Join-Path $root 'state\pgsql-data'
    $binDir = Join-Path $root 'bin'
    $nssm = Get-PerplNssm -NssmPath (Join-Path $root 'releases\nssm\nssm.exe')

    # 1) PostgreSQL: the vendor archive, pinned by url, size and sha256.
    $pgEntry = $m.manifest.entries.pgsql
    Assert-PerplArchiveEntry -Entry $pgEntry -Name 'pgsql'
    if (-not (Test-Path -LiteralPath $pgCtl)) {
        New-Item -ItemType Directory -Path (Join-Path $root 'releases') -Force | Out-Null
        $zip = Join-Path $env:TEMP 'perpl-pgsql-17.2.zip'
        Invoke-PerplDownload -Url $pgEntry.archive_url -OutFile $zip -ExpectedSize ([long]$pgEntry.archive_size_bytes) -ExpectedSha256 ([string]$pgEntry.archive_sha256)
        try {
            # The vendor archive carries a single top directory pgsql, so
            # unpacking into releases yields exactly releases\pgsql.
            Expand-Archive -Path $zip -DestinationPath (Join-Path $root 'releases') -Force
        } finally {
            Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
        }
        if (-not (Test-Path -LiteralPath $pgCtl)) { throw "unpacked pgsql archive has no bin\pg_ctl.exe: $pgCtl" }
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force } } -UndoArgs @($pgHome)
        $result.pgsql = 'unpacked'
    } else {
        $result.pgsql = 'present'
    }
    $pgVersion = Get-PerplPostgresVersion -PgCtl $pgCtl -PgBin $pgBin
    if ($pgVersion -notmatch [regex]::Escape([string]$pgEntry.version)) {
        throw "pgsql version mismatch: pg_ctl reports '$pgVersion', manifest pins $($pgEntry.version)"
    }
    $result.pgsql_version = $pgVersion

    # 2) Vault binaries: inside the package, verified against its inventory.
    $pkgDir = Join-Path $env:PERPL_INSTALLER_DIR ([string]$cfg.package.agentsecrets_svc_dir)
    $inventory = Get-PerplVaultPackageInventory -PackageDir $pkgDir
    $placed = @()
    foreach ($item in $inventory) {
        $placed += (Get-PerplVaultBinary -PackageDir $pkgDir -InventoryItem $item -TargetDir $binDir)
    }
    $result.vault_files = @($placed | ForEach-Object { $_.name + '=' + $_.action })
    foreach ($need in @('opaque-sidecar.exe', 'keychain-auth.exe')) {
        if (-not (Test-Path -LiteralPath (Join-Path $binDir $need))) {
            throw "vault binary $need is absent from the package inventory: $pkgDir\files.json"
        }
    }

    # 3) Vault API sources. The package carries the tree with its inventory in
    # as-server-src\files.json; module 07 builds the Api venv from
    # releases\as-server-src\agentsecrets-server-main. Copying here keeps the
    # module order untouched: 06 runs before 07, verifies every file against
    # the inventory and registers its own rollback.
    $apiSrcTarget = Join-Path $root 'releases\as-server-src'
    $apiSrcPkg = Join-Path $env:PERPL_INSTALLER_DIR 'as-server-src'
    $apiSrcInventory = Get-PerplApiSourceInventory -PackageDir $env:PERPL_INSTALLER_DIR
    if (@($apiSrcInventory).Count -eq 0) { throw "API source inventory is empty: $apiSrcPkg\files.json" }
    $apiSrcResult = Add-PerplApiSourceTree -PackageDir $env:PERPL_INSTALLER_DIR -TargetDir $apiSrcTarget -Inventory @($apiSrcInventory)
    $result.api_sources = @{ placed = @($apiSrcResult.placed).Count; unchanged = $apiSrcResult.unchanged; source = $apiSrcPkg }
    if (-not (Test-Path -LiteralPath (Join-Path $apiSrcTarget 'agentsecrets-server-main\requirements.txt'))) {
        throw "API sources have no agentsecrets-server-main\requirements.txt: $apiSrcTarget"
    }

    # 4) initdb, idempotent while the data directory is empty.
    $pgAccount = [string]$svc['AgentSecretsPostgres'].account
    if ([string]::IsNullOrWhiteSpace($pgAccount)) { throw 'installer config has no account for AgentSecretsPostgres' }
    $pgPassword = Get-PerplAccountPassword -Name $pgAccount
    $versionFile = Join-Path $dataDir 'PG_VERSION'
    if (Test-Path -LiteralPath $versionFile) {
        $result.initdb = 'present'
    } else {
        if (Test-Path -LiteralPath $dataDir) {
            $left = @(Get-ChildItem -LiteralPath $dataDir -Force -ErrorAction SilentlyContinue)
            if ($left.Count -gt 0) {
                throw "data directory is not empty but has no PG_VERSION, refusing to initialise over it: $dataDir"
            }
        } else {
            New-Item -ItemType Directory -Path $dataDir -Force | Out-Null
        }
        $logFile = Join-Path $root ('state\ops\initdb-' + (Get-Date -Format 'yyyyMMddTHHmmss') + '.log')
        New-Item -ItemType Directory -Path (Split-Path $logFile) -Force | Out-Null
        # initdb and its log write run as the service account, not as the account
        # the installer runs under, so the rights are granted explicitly, in the
        # live shape of 91-acceptance-82.ps1:195-199: traverse (X) on the parent
        # directories and write on the target directory. Each grant is checked by
        # icacls exit code, so a silent refusal cannot pass as success.
        $icacls = Join-Path $env:SystemRoot 'System32\icacls.exe'
        foreach ($p in @($root, (Join-Path $root 'state'))) {
            $null = Invoke-PerplProcess -FilePath $icacls -Arguments ('"' + $p + '" /grant "' + $pgAccount + ':(X)"') -WorkingDirectory $env:SystemRoot -TimeoutSec 60
        }
        $null = Invoke-PerplProcess -FilePath $icacls -Arguments ('"' + $dataDir + '" /grant "' + $pgAccount + ':(OI)(CI)M"') -WorkingDirectory $env:SystemRoot -TimeoutSec 60
        $null = Invoke-PerplProcess -FilePath $icacls -Arguments ('"' + (Split-Path $logFile) + '" /grant "' + $pgAccount + ':M"') -WorkingDirectory $env:SystemRoot -TimeoutSec 60
        # The granted ACEs are registered for removal as well, and by SID through
        # .NET: a live 8r5 cleanup showed icacls /remove:g against an already
        # deleted account returns 1332 and removes nothing, while the .NET purge by
        # SID works. The rollback runs before the account rollback of module 01
        # (later registration runs earlier), so the SID is still resolvable; the
        # data directory ACE dies with the directory, the traversal and
        # log-directory ACEs do not.
        $pgSid = ''
        $pgUser = Get-LocalUser -Name $pgAccount -ErrorAction SilentlyContinue
        if ($pgUser -and $pgUser.SID) { $pgSid = [string]$pgUser.SID.Value }
        if ($pgSid) {
            $aclPaths = @($root, (Join-Path $root 'state'), $dataDir, (Split-Path $logFile))
            Register-PerplRollback -Undo { param($sid, $paths) foreach ($p in ($paths -split '\|')) { $null = Remove-PerplAclSid -Path $p -Sid $sid } } -UndoArgs @($pgSid, ($aclPaths -join '|'))
        }
        # Rollback of the data directory is registered before initdb runs, not
        # after it succeeds: a refused or interrupted initdb leaves a half-filled
        # directory behind, and a late registration would never remove it (defect
        # found reviewing the 8r4 run, 01.01.2027).
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force } } -UndoArgs @($dataDir)
        Initialize-PerplPostgresData -PgBin $pgBin -DataDir $dataDir -Account $pgAccount -Password $pgPassword -LogFile $logFile
        if (-not (Test-Path -LiteralPath $versionFile)) { throw "initdb finished but PG_VERSION is absent: $versionFile" }
        $result.initdb = 'created'
        $result.initdb_log = $logFile
    }
    $result.pg_data_version = (Get-Content -LiteralPath $versionFile -Raw).Trim()

    # 5) Services. Postgres by the vendor mechanism, Keychain by NSSM.
    $result.postgres = Register-PerplPostgresService -PgHome $pgHome -DataDir $dataDir -Account $pgAccount -Password $pgPassword

    $targets = @{
        'AgentSecretsKeychain' = @{ program = (Join-Path $binDir 'keychain-auth.exe'); dir = $root }
    }
    $created = @{}
    foreach ($n in $targets.Keys) {
        $acct = [string]$svc[$n].account
        if ([string]::IsNullOrWhiteSpace($acct)) { throw "installer config has no account for $n" }
        $pw = Get-PerplAccountPassword -Name $acct
        $r = Install-PerplNssmService -NssmPath $nssm -ServiceName $n -Program $targets[$n].program -Arguments ([string]$svc[$n].arguments) -AppDirectory $targets[$n].dir -AppExit 'Restart' -ObjectName (('.\' + $acct)) -ObjectPassword $pw
        $created[$n] = $r.created
    }
    $result.services_created = $created

    # 6) Environment of the services installed here: literals now, vault markers
    # are left to the step that resolves them.
    $envRecords = @{}
    $vaultMarkers = @{}
    foreach ($n in @('AgentSecretsPostgres', 'AgentSecretsKeychain')) {
        $literal = @{}
        $pending = @()
        $envCfg = $svc[$n].environment
        if ($envCfg) {
            foreach ($p in $envCfg.PSObject.Properties) {
                $value = [string]$p.Value
                if ($value -like 'vault:*') {
                    # Name only: the value is resolved by module 07, after the
                    # vault exists, and never appears here.
                    $pending += ($p.Name + '<-' + $value.Substring(6))
                    continue
                }
                $literal[$p.Name] = $value
            }
        }
        if ($n -eq 'AgentSecretsKeychain') {
            # The profile variables are not configuration values (defect D9 of the
            # 8r5 cleanup): Windows keeps the real profile folder in ProfileList by
            # SID, and a reinstall gives the account a new SID and a suffixed folder
            # (pplx_svc.FOK-AI by the perpl_probe.FOK-AI precedent of this node), so
            # a path from the configuration would point at the profile of the
            # previous run. The profile exists by now: the initdb job of step 4 runs
            # as this account and creates it. An absent record stops the step - the
            # vault resolves its store from this profile and refuses the service
            # with SEC-403 without it - and the installer does not guess with
            # C:\Users\<name>.
            # The resolved path overwrites a value of the configuration on purpose:
            # the fact of the node wins over a literal, and the configuration of
            # the current format does not carry these names at all.
            $prof = Get-PerplProfilePath -Account $acct
            if ([string]::IsNullOrWhiteSpace($prof)) {
                throw "profile of $acct is absent in ProfileList: AgentSecretsKeychain resolves its store from it and the initdb job of step 4 creates it. The installer does not guess with C:\Users\<name> (defect D9)"
            }
            $literal['USERPROFILE'] = $prof
            $literal['HOME'] = $prof
            $literal['APPDATA'] = ($prof + '\AppData\Roaming')
            $literal['LOCALAPPDATA'] = ($prof + '\AppData\Local')
            $result.profile = $prof
        }
        if ($literal.Count -gt 0) {
            $set = Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName $n -Variables $literal
            $envRecords[$n] = $set.total
        }
        if ($pending.Count -gt 0) { $vaultMarkers[$n] = $pending }
    }
    $result.environment_records = $envRecords
    $result.vault_markers = $vaultMarkers

    # 7) Start what this module installs.
    $started = @{}
    foreach ($n in @('AgentSecretsPostgres', 'AgentSecretsKeychain')) {
        $started[$n] = (Start-PerplService -Name $n -TimeoutSec 180).started
    }
    $result.started = $started
    $result.deferred_to_07 = @('AgentSecretsApi', 'AgentSecretsOpaque')
    return $result
}
