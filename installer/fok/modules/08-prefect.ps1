# 08-prefect.ps1 -- Prefect dispatcher and its worker.
#
# Design: docs/perpl-etap8-ustanovshchik-fok.md, section 4, item 7.
#
# Live facts of laptop_2 taken read-only with nssm get on 29.12.2026, reflected
# here verbatim in intent:
#   perpl-prefect  cmd.exe, /c C:\Perpl_onprem\bin\prefect-vault.cmd cmd.exe /c
#                  C:\Perpl_onprem\bin\start-prefect-server.cmd, LocalSystem,
#                  no environment variables, listens 127.0.0.1:4200
#   perpl-worker   cmd.exe, /c C:\Perpl_onprem\bin\prefect-vault.cmd
#                  C:\Perpl_onprem\releases\prefect-venv\Scripts\prefect.exe
#                  worker start --pool perpl-process, LocalSystem, environment
#                  PREFECT_API_URL, PREFECT_HOME, PYTHONUTF8, PYTHONIOENCODING
#
# The venv is never carried inside the package: a venv is not portable between
# paths. It is built here from requirements\prefect.txt, which was written from
# the live venv of laptop_2 and pins every version, and pip runs with
# --require-hashes: every pin in that file names the sha256 of the file pip may
# download, so a substituted or unpublished artifact stops the step instead of
# being installed. The pinned prefect version is not trusted from the file
# alone: the built CLI has to answer with it.
#
# The installer does not repeat that wrapper shape. Decision N5, variant B: both
# services run under the account the installer config names for them, perpl_svc,
# their command lines name the program directly, and their secrets reach them as vault markers
# resolved in this module. The wrapper stays in bin as a diagnostic tool of the
# operator, and no service depends on it: module 07 still installs it, and the
# check below stops only when a configured command line still mentions the
# wrapper while the file is absent.
#
# Report: names, statuses, counters, versions, file paths. Values are never read
# or printed, and secret values never reach the journal.

function Get-PerplPinnedVersion {
    # Exactly one pin per package in a requirements file, or a hard stop.
    param(
        [Parameter(Mandatory=$true)][string]$RequirementsPath,
        [Parameter(Mandatory=$true)][string]$Package
    )
    if (-not (Test-Path -LiteralPath $RequirementsPath)) {
        throw "requirements file is absent: $RequirementsPath"
    }
    $pattern = '^' + [regex]::Escape($Package) + '==([0-9][^\s;#\\]*)\s*\\?$'
    $hits = @()
    foreach ($line in (Get-Content -LiteralPath $RequirementsPath)) {
        $t = ([string]$line).Trim()
        if ($t.Length -eq 0) { continue }
        if ($t.StartsWith('#')) { continue }
        if ($t -match $pattern) { $hits += $Matches[1] }
    }
    if ($hits.Count -ne 1) {
        throw "requirements $RequirementsPath must pin $Package exactly once, found $($hits.Count)"
    }
    return $hits[0]
}

function Install-PerplCmdService {
    # NSSM service that runs its command line through the command interpreter,
    # the way every perpl-* service runs on laptop_2. The account is decided by
    # the installer config, not by this code: design section 4 keeps the two
    # Prefect services on perpl_svc, while the live laptop_2 runs them as
    # LocalSystem (nssm get, 29.12.2026). LocalSystem therefore has its own
    # branch without a password, so that a later decision is a config value.
    param(
        [Parameter(Mandatory=$true)][string]$NssmPath,
        [Parameter(Mandatory=$true)][string]$ServiceName,
        [Parameter(Mandatory=$true)][string]$Arguments,
        [Parameter(Mandatory=$true)][string]$AppDirectory,
        [Parameter(Mandatory=$true)][string]$Account,
        [string]$StdoutLog,
        [string]$StderrLog
    )
    if ([string]::IsNullOrWhiteSpace($Arguments)) { throw "service $ServiceName has no command line" }
    $program = Join-Path $env:SystemRoot 'System32\cmd.exe'
    if (-not (Test-Path -LiteralPath $program)) { throw "command interpreter is absent: $program" }
    if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
        return @{ name = $ServiceName; created = $false; reason = 'already-exists' }
    }
    & $NssmPath install $ServiceName $program $Arguments | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "nssm install $ServiceName returned $LASTEXITCODE" }
    $systemAccounts = @('LocalSystem', 'SYSTEM', 'NT AUTHORITY\SYSTEM')
    if ($systemAccounts -contains $Account) {
        $sets = @(
            @('AppDirectory', $AppDirectory),
            @('AppExit', 'Default', 'Restart'),
            @('ObjectName', 'LocalSystem'),
            @('Start', 'SERVICE_AUTO_START')
        )
        $expectObject = 'LocalSystem'
    } else {
        $pw = Get-PerplAccountPassword -Name $Account
        $sets = @(
            @('AppDirectory', $AppDirectory),
            @('AppExit', 'Default', 'Restart'),
            @('ObjectName', (('.\' + $Account)), $pw),
            @('Start', 'SERVICE_AUTO_START')
        )
        $expectObject = '.\' + $Account
    }
    foreach ($s in $sets) {
        & $NssmPath set $ServiceName @($s) | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "nssm set $($s[0]) for $ServiceName returned $LASTEXITCODE" }
    }
    if (-not [string]::IsNullOrWhiteSpace($StdoutLog)) {
        & $NssmPath set $ServiceName AppStdout $StdoutLog | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "nssm set AppStdout for $ServiceName returned $LASTEXITCODE" }
    }
    if (-not [string]::IsNullOrWhiteSpace($StderrLog)) {
        & $NssmPath set $ServiceName AppStderr $StderrLog | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "nssm set AppStderr for $ServiceName returned $LASTEXITCODE" }
    }
    & $NssmPath set $ServiceName AppRotateFiles 1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "nssm set AppRotateFiles for $ServiceName returned $LASTEXITCODE" }
    # Rollback of this class of service (D62, the same pattern as D43 in common.psm1):
    # a running service is stopped before its registration is removed, and the
    # exit code of nssm remove is checked instead of being dropped. Without the
    # stop the removal leaves a service that the next attempt cannot create and
    # cannot remove; without the check a failed removal looked like a clean
    # rollback. Every perpl-* service of this module family (prefect, worker,
    # engine, bridge) is created here, so the pattern covers all four.
    Register-PerplRollback -Undo { param($np, $sn) Stop-PerplServiceForRemoval -Name $sn | Out-Null; & $np remove $sn confirm | Out-Null; if ($LASTEXITCODE -ne 0) { throw "nssm remove $sn confirm returned exit code $LASTEXITCODE" } } -UndoArgs @($NssmPath, $ServiceName)
    $svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if (-not $svc) { throw "service $ServiceName was not created (read-back is empty)" }
    $rbDir = Get-PerplNssmValue -NssmPath $NssmPath -ServiceName $ServiceName -Parameter 'AppDirectory'
    $rbObj = Get-PerplNssmValue -NssmPath $NssmPath -ServiceName $ServiceName -Parameter 'ObjectName'
    $rbStart = (Get-CimInstance Win32_Service -Filter "Name='$ServiceName'").StartMode
    $rbParams = Get-PerplNssmValue -NssmPath $NssmPath -ServiceName $ServiceName -Parameter 'AppParameters'
    if ($rbDir -ne $AppDirectory) { throw "read-back AppDirectory: '$rbDir' instead of '$AppDirectory'" }
    if ($rbObj -notmatch [regex]::Escape($expectObject)) { throw "read-back ObjectName did not match '$expectObject': '$rbObj'" }
    if ($rbStart -ne 'Auto') { throw "read-back StartMode: $rbStart instead of Auto" }
    if ($rbParams -ne $Arguments) { throw "read-back AppParameters: '$rbParams' instead of '$Arguments'" }
    return @{ name = $ServiceName; created = $true; status = $svc.Status.ToString() }
}

function Get-PerplPrefectClientEnv {
    # Environment of a Prefect client call against the permanent server.
    # The auth value is read from the vault here and travels only as the
    # environment of the child process: it is never put on a command line and
    # never printed, and -Secret masks it in any failure text.
    param(
        [Parameter(Mandatory=$true)][string]$ApiUrl,
        # Parameter name is not $Home: $HOME is a protected automatic
        # PowerShell variable, and param($Home) is rejected with "Cannot
        # overwrite variable Home because it is read-only or constant". Step 08
        # failed on exactly that during a clean install (P4E audit blocker,
        # 01.01.2027). This module stays pure ASCII by test.
        [Parameter(Mandatory=$true)][string]$PrefectHome
    )
    $auth = Read-PerplSecretValue -Name 'PREFECT_API_AUTH_STRING'
    if ([string]::IsNullOrWhiteSpace($auth)) {
        throw 'vault secret PREFECT_API_AUTH_STRING has no value: module 07 creates it, and a client call without it answers 401'
    }
    return @{
        variables = @{
            'PREFECT_API_URL' = $ApiUrl
            'PREFECT_HOME' = $PrefectHome
            'PREFECT_API_AUTH_STRING' = $auth
            'PYTHONUTF8' = '1'
            'PYTHONIOENCODING' = 'utf-8'
        }
        secret = @($auth)
    }
}

function Get-PerplWorkPoolState {
    # The pool is read as JSON by tools\prefect-deployments.py, never as the text
    # table of the CLI pool listing (defect D58). The table is formatted for the
    # terminal width: at 80 columns the name column is cut to 'perpl-proc...', the
    # name match fails on an existing pool and the step goes red before the worker.
    # Absence of the pool comes back as exists=false, so the caller decides.
    param(
        [Parameter(Mandatory=$true)][string]$PythonExe,
        [Parameter(Mandatory=$true)][string]$ToolPath,
        [Parameter(Mandatory=$true)][string]$PoolName,
        [Parameter(Mandatory=$true)][string]$WorkingDirectory,
        [Parameter(Mandatory=$true)][hashtable]$Client
    )
    $run = Invoke-PerplProcess -FilePath $PythonExe -Arguments ('"' + $ToolPath + '" pool ' + $PoolName) -WorkingDirectory $WorkingDirectory -TimeoutSec 300 -Environment $Client.variables -Secret $Client.secret
    if ($run.exit -ne 0) {
        throw ('work pool ' + $PoolName + ' is not readable by the JSON reader ' + $ToolPath + ' (exit ' + $run.exit + '): ' + [string]$run.stdout + [string]$run.stderr)
    }
    try {
        return ($run.stdout | ConvertFrom-Json)
    } catch {
        throw ('work pool ' + $PoolName + ': the JSON reader returned no readable report: ' + [string]$run.stdout)
    }
}

function Ensure-PerplWorkPool {
    # Idempotent work pool. The worker is started with --pool after this call,
    # and a worker started against a missing pool exits at once, so the pool is
    # created here and proven by a read-back, not by the create exit code alone.
    # The read-back is the same JSON reader as the first read (defect D58), so a
    # truncated terminal table cannot make an existing pool look absent.
    param(
        [Parameter(Mandatory=$true)][string]$PrefectExe,
        [Parameter(Mandatory=$true)][string]$PythonExe,
        [Parameter(Mandatory=$true)][string]$ToolPath,
        [Parameter(Mandatory=$true)][string]$PoolName,
        [Parameter(Mandatory=$true)][string]$WorkingDirectory,
        [Parameter(Mandatory=$true)][hashtable]$Client
    )
    $state = Get-PerplWorkPoolState -PythonExe $PythonExe -ToolPath $ToolPath -PoolName $PoolName -WorkingDirectory $WorkingDirectory -Client $Client
    if ([bool]$state.exists) { return @{ name = [string]$state.name; created = $false; type = [string]$state.type } }
    $null = Invoke-PerplProcess -FilePath $PrefectExe -Arguments ('--no-prompt work-pool create --type process ' + $PoolName) -WorkingDirectory $WorkingDirectory -TimeoutSec 300 -Environment $Client.variables -Secret $Client.secret
    $again = Get-PerplWorkPoolState -PythonExe $PythonExe -ToolPath $ToolPath -PoolName $PoolName -WorkingDirectory $WorkingDirectory -Client $Client
    if (-not [bool]$again.exists) {
        throw "work pool $PoolName did not appear after create: the read-back list has no such name"
    }
    return @{ name = [string]$again.name; created = $true; type = [string]$again.type }
}

Invoke-PerplStep -Name 'prefect' -Body {
    $root = $script:Root
    $result = @{}
    $names = @('perpl-prefect', 'perpl-worker')

    $svc = @{}
    foreach ($s in @($cfg.services)) { $svc[[string]$s.name] = $s }
    foreach ($n in $names) {
        if (-not $svc.ContainsKey($n)) { throw "installer config has no service $n" }
        if ([string]::IsNullOrWhiteSpace([string]$svc[$n].arguments)) { throw "installer config has no arguments for service $n" }
    }

    # 1) Pinned prefect version from the requirements file taken from the live
    #    venv of laptop_2, then the venv itself, built here.
    $reqRel = [string]$cfg.prefect.requirements_path
    if ([string]::IsNullOrWhiteSpace($reqRel)) { throw 'installer config has no prefect.requirements_path' }
    $requirements = Join-Path $root $reqRel
    $pinned = Get-PerplPinnedVersion -RequirementsPath $requirements -Package 'prefect'
    $result.prefect_pinned = $pinned

    #    The hashes are checked before pip runs. With --require-hashes pip
    #    refuses a tree where any requirement lacks a hash, and that refusal on
    #    the node would come after the venv was created; here it comes first and
    #    names the file. Every pin in a hashed file ends with a backslash and
    #    continues with --hash lines, so a pin without one is a file that lost
    #    its hashes, not a tree to install.
    $reqLines = @(Get-Content -LiteralPath $requirements)
    $unhashed = @($reqLines | Where-Object { $_ -match '^[A-Za-z0-9]' -and -not ([string]$_).TrimEnd().EndsWith('\') })
    if ($unhashed.Count -gt 0) {
        throw "requirements $requirements has $($unhashed.Count) pin lines without hashes, first: $($unhashed[0]). pip --require-hashes would refuse this tree; regenerate the file with tools/gen-prefect-hashes.py and review the diff."
    }
    $hashLines = @($reqLines | Where-Object { $_ -match '^\s+--hash=sha256:[0-9a-f]{64}\s*\\?$' })
    if ($hashLines.Count -lt 1) {
        throw "requirements $requirements carries no --hash=sha256 lines. pip --require-hashes would refuse this tree; regenerate the file with tools/gen-prefect-hashes.py and review the diff."
    }
    $result.prefect_hashes = $hashLines.Count

    $venvRel = [string]$cfg.prefect.venv_dir
    if ([string]::IsNullOrWhiteSpace($venvRel)) { throw 'installer config has no prefect.venv_dir' }
    $venv = Join-Path $root $venvRel
    $venvPy = Join-Path $venv 'Scripts\python.exe'
    $prefectExe = Join-Path $venv 'Scripts\prefect.exe'
    if (Test-Path -LiteralPath $prefectExe) {
        $result.venv = 'present'
    } else {
        $basePy = Join-Path $root 'releases\python\python.exe'
        if (-not (Test-Path -LiteralPath $basePy)) {
            throw "base interpreter is absent: $basePy. Module 02 provisions releases\python; this is a step order fault, not a reason to skip."
        }
        $null = Invoke-PerplProcess -FilePath $basePy -Arguments ('-m venv "' + $venv + '"') -WorkingDirectory $root -TimeoutSec 900
        if (-not (Test-Path -LiteralPath $venvPy)) { throw "venv was not created: $venvPy" }
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force } } -UndoArgs @($venv)
        $pipArgs = '-m pip install --no-input --disable-pip-version-check --requirement "' + $requirements + '" --require-hashes'
        $null = Invoke-PerplProcess -FilePath $venvPy -Arguments $pipArgs -WorkingDirectory $root -TimeoutSec 3600
        if (-not (Test-Path -LiteralPath $prefectExe)) { throw "prefect.exe did not appear after pip install: $prefectExe" }
        $result.venv = 'created'
    }

    # 2) The pin is proven by the living CLI, not by the file alone.
    $ver = (Invoke-PerplProcess -FilePath $prefectExe -Arguments '--version' -WorkingDirectory $root -TimeoutSec 120).stdout.Trim()
    if ($ver -notmatch [regex]::Escape($pinned)) {
        throw "prefect version mismatch: CLI reports '$ver', requirements pin $pinned"
    }
    $result.prefect_version = $ver

    # 3) The vault wrapper is a live part of bin and every prefect command line
    #    of the stack goes through it. Module 07 creates it from the template in
    #    the repository, so its absence here is a wrong step order, a hard stop
    #    that names the file.
    $wrapper = Join-Path $root 'bin\prefect-vault.cmd'
    foreach ($n in $names) {
        if (([string]$svc[$n].arguments) -match 'prefect-vault\.cmd' -and -not (Test-Path -LiteralPath $wrapper)) {
            throw "prefect vault wrapper is absent: $wrapper. Service $n goes through it; module 07 creates this wrapper from the repository template, so its absence at this step is a wrong step order."
        }
    }
    $result.vault_wrapper = (Test-Path -LiteralPath $wrapper)

    # 4) Services, in the live shape: cmd.exe as the program, the command line
    #    from the installer config, restart on exit, logs under logs\.
    $nssm = Get-PerplNssm -NssmPath (Join-Path $root 'releases\nssm\nssm.exe')
    $logDir = Join-Path $root 'logs'
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    $created = @{}
    # The log directory is created by the elevated installer, and such a
    # directory hands write access to nobody by itself; nssm opens its stdout and
    # stderr files there under the account of the service at start. Without the
    # right the service starts with no log or does not start at all, and the
    # refusal the operator reads points at a file nobody can write (D93, the same
    # class as the Api log of step 07). LocalSystem needs no grant: the system
    # account is already covered by the inherited entries of the drive.
    $logAcl = @{}
    foreach ($n in $names) {
        $acct = [string]$svc[$n].account
        if ([string]::IsNullOrWhiteSpace($acct)) { throw "installer config has no account for $n" }
        if (@('LocalSystem', 'SYSTEM', 'NT AUTHORITY\SYSTEM') -notcontains $acct) {
            $logAcl[$n] = (Grant-PerplAclSid -Path $logDir -Account $acct -Rights 'Modify').state
        }
        $short = $n -replace '^perpl-', ''
        $r = Install-PerplCmdService -NssmPath $nssm -ServiceName $n -Arguments ([string]$svc[$n].arguments) -AppDirectory $root -Account $acct -StdoutLog (Join-Path $logDir ('nssm-' + $short + '.out.log')) -StderrLog (Join-Path $logDir ('nssm-' + $short + '.err.log'))
        $created[$n] = [bool]$r.created
    }
    $result.services_created = $created
    $result.log_dir_acl = $logAcl

    # 5) Environment: literals, required vault markers and optional ones. The
    #    services exist only now, so this module is the one that resolves their
    #    markers from the store: module 07 runs earlier and could only report a
    #    marker of a service that did not exist yet. A required marker without a
    #    value stops the step, because a service started without it would break
    #    silently. An optional marker (config field optional_markers) without a
    #    value does not stop the step: the absence goes to the journal and to the
    #    step report with the wording of Get-PerplOptionalMarkerAbsentText,
    #    so a missing optional value is visible in every install report instead
    #    of passing silently. Only names go to the report, never values.
    $envRecords = @{}
    $resolvedMarkers = @{}
    $absentOptional = @()
    foreach ($n in $names) {
        $literal = @{}
        $pending = @()
        $envCfg = $svc[$n].environment
        if ($envCfg) {
            foreach ($p in $envCfg.PSObject.Properties) {
                $value = [string]$p.Value
                if ($value -like 'vault:*') {
                    $pending += @{ name = [string]$p.Name; secret = $value.Substring(6); optional = $false }
                    continue
                }
                $literal[$p.Name] = $value
            }
        }
        $optCfg = $svc[$n].optional_markers
        if ($optCfg) {
            foreach ($entry in @($optCfg)) {
                $line = [string]$entry
                $sep = $line.IndexOf('=vault:')
                if ($sep -lt 1 -or $sep + 7 -ge $line.Length) {
                    throw "optional marker '$line' of service $n must have the form ENV_NAME=vault:SECRET_NAME"
                }
                $pending += @{ name = $line.Substring(0, $sep); secret = $line.Substring($sep + 7); optional = $true }
            }
        }
        $hit = @()
        foreach ($m in $pending) {
            $secretValue = Read-PerplSecretValue -Name $m.secret
            if (-not $secretValue) {
                if ($m.optional) {
                    $absentOptional += ($n + ':' + $m.name)
                    Write-PerplJournal -Event info -Step 'prefect' -Data @{ marker = $m.name; secret = $m.secret; optional = $true; state = (Get-PerplOptionalMarkerAbsentText) }
                    continue
                }
                throw "vault marker $($m.name) of service $n has no value: secret $($m.secret) is absent from the store. Starting the service without it would break it silently."
            }
            $literal[$m.name] = $secretValue
            $hit += ($m.name + '<-' + $m.secret)
        }
        if ($literal.Count -gt 0) {
            $envRecords[$n] = (Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName $n -Variables $literal).total
        }
        if ($hit.Count -gt 0) { $resolvedMarkers[$n] = $hit }
    }
    $result.environment_records = $envRecords
    $result.vault_markers_resolved = $resolvedMarkers
    $result.optional_markers_absent = $absentOptional
    $script:PerplOptionalMarkersAbsent = $absentOptional
    # The list is also written to the journal as one event: on a resume this step
    # is skipped as already green, the run variable is empty, and the final report
    # must still name the values the owner has to deliver (D64).
    Write-PerplJournal -Event info -Step 'prefect' -Data @{ absent_optional = @($absentOptional) }

    # 6) Dispatcher first. The worker waits for its turn: it is started only
    #    after the API answers and the work pool exists. A worker started
    #    earlier polls a pool nobody created, exits, and nssm restarts it in a
    #    loop while the install report shows a service that never took work.
    $port = [int]$svc['perpl-prefect'].port
    if ($port -lt 1) { throw 'installer config has no port for perpl-prefect' }
    $bind = [string]$svc['perpl-prefect'].bind
    if ([string]::IsNullOrWhiteSpace($bind)) { $bind = '127.0.0.1' }
    $started = @{}
    $started['perpl-prefect'] = (Start-PerplService -Name 'perpl-prefect' -TimeoutSec 240).started
    $result.started = $started

    # 7) Readiness is measured on the protected API, not on the health page:
    #    /api/health answers 200 without credentials by design, so it proves
    #    nothing about authentication (lesson L38). A protected endpoint that
    #    answers 401 to an anonymous call proves both that the dispatcher is up
    #    and that the auth requirement is on; an anonymous 200 means the
    #    requirement is off and stops the step.
    $probe = 'http://' + $bind + ':' + $port + '/api/flow_runs?limit=1'
    $state = 'none'
    for ($i = 0; $i -lt 30; $i++) {
        try {
            $null = Invoke-WebRequest -Uri $probe -Method Get -TimeoutSec 10 -UseBasicParsing
            $state = 'anonymous'
            break
        } catch {
            $code = 0
            if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
            if ($code -eq 401) { $state = 'protected'; break }
            Start-Sleep -Seconds 2
        }
    }
    if ($state -eq 'anonymous') {
        throw "prefect dispatcher answers $probe without credentials; the auth requirement is off"
    }
    if ($state -ne 'protected') {
        throw "prefect dispatcher did not answer $probe with 401 within 60 seconds"
    }
    $result.readiness = $probe
    $result.readiness_status = 401

    # 7b) Scheduler database schema, read from the database file and not from
    #     the service answer. Prefect creates its own schema at start, which is
    #     why no separate migration step is added here (principle 12 of KONTUR:
    #     an existing mechanism counts as execution): prefect\server\api\
    #     server.py lines 1038-1044 call run_migrations while the setting is on,
    #     prefect\settings\models\server\database.py lines 253-261 default
    #     migrate_on_start to true, prefect\server\database\interface.py lines
    #     75-77 make create_db run the Alembic upgrade. This step proves the
    #     result. A service that answers 401 proves that the dispatcher is up and
    #     that auth is on; it proves nothing about the tables. An empty base or a
    #     half-migrated one answers the same way, and the first deployment then
    #     writes into a schema that is not there.
    $dbProbe = Join-Path $root 'tools\prefect-db-schema.py'
    if (-not (Test-Path -LiteralPath $dbProbe)) {
        throw "scheduler database probe is absent: $dbProbe. The package carries tools\prefect-db-schema.py; without it the scheduler schema cannot be proven."
    }
    $prefectPy = Join-Path $root 'releases\prefect-venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $prefectPy)) {
        throw "prefect interpreter is absent: $prefectPy. Module 08 builds the venv earlier; its absence at this step is a wrong step order."
    }
    $schedDb = Join-Path (Join-Path $root 'state\prefect-home') 'prefect.db'
    $probeRun = Invoke-PerplProcess -FilePath $prefectPy -Arguments ('"' + $dbProbe + '" "' + $schedDb + '"') -WorkingDirectory $root -TimeoutSec 300
    $schema = $null
    try { $schema = $probeRun.stdout | ConvertFrom-Json } catch { $schema = $null }
    if (-not $schema) {
        throw ('scheduler database probe returned no readable report for ' + $schedDb + ': ' + $probeRun.stdout)
    }
    if (-not [bool]$schema.exists) {
        throw ('scheduler database file is absent after the dispatcher answered: ' + $schedDb + '. The probe says: ' + [string]$schema.error)
    }
    if ($schema.PSObject.Properties['error']) {
        throw ('scheduler database file is not readable: ' + $schedDb + '. The probe says: ' + [string]$schema.error)
    }
    # The required list is the stable core of the schema: the whole clean base
    # of the pinned Prefect 3.9.8 carries 37 tables (live probe 30.12.2026), and
    # these fifteen are the ones a deployment, a schedule and a log entry cannot
    # live without. The revision is the Alembic head of the same probe: a
    # different value means the base was not migrated by this product version,
    # so the pin and this constant are reviewed together, deliberately.
    $expectedTables = @('alembic_version', 'flow', 'flow_run', 'flow_run_state', 'task_run', 'task_run_state', 'deployment', 'deployment_version', 'work_pool', 'work_queue', 'block_document', 'log', 'artifact', 'variable', 'configuration')
    $seenTables = @($schema.tables | ForEach-Object { [string]$_ })
    $missingTables = @($expectedTables | Where-Object { $seenTables -notcontains $_ })
    if ($missingTables.Count -gt 0) {
        throw ('scheduler database schema is incomplete: missing ' + ($missingTables -join ', ') + ' of ' + $expectedTables.Count + ' required tables. The answer of the service is not proof of the schema.')
    }
    $expectedRevision = '80b8c25269b8'
    $revision = [string]$schema.alembic_version
    if ($revision -ne $expectedRevision) {
        throw ("scheduler database is at schema revision '$revision', expected '$expectedRevision' of the pinned prefect 3.9.8 (requirements\prefect.txt). A different revision means the base was not migrated by this product version; review the pin and this constant together.")
    }
    $result.scheduler_schema = @{
        tables = $seenTables.Count
        required = $expectedTables.Count
        revision = $revision
    }

    # 8) Work pool of the worker. The pool is the contract between the pool
    #    name in prefect.yaml, the worker command line from the installer
    #    config and the deployments the next step registers; it is created
    #    here, before the worker, and proven by a read-back list.
    $apiUrl = 'http://' + $bind + ':' + $port + '/api'
    $prefectHome = Join-Path $root 'state\prefect-home'
    $client = Get-PerplPrefectClientEnv -ApiUrl $apiUrl -PrefectHome $prefectHome
    $poolTool = Join-Path $root 'tools\prefect-deployments.py'
    if (-not (Test-Path -LiteralPath $poolTool)) {
        throw "work pool reader is absent: $poolTool. The package carries tools\prefect-deployments.py; without it the pool cannot be read as JSON, and the CLI table cuts the name at 80 columns."
    }
    $pool = Ensure-PerplWorkPool -PrefectExe $prefectExe -PythonExe $venvPy -ToolPath $poolTool -PoolName 'perpl-process' -WorkingDirectory $root -Client $client
    $result.work_pool = $pool.name
    $result.work_pool_type = $pool.type
    $result.work_pool_created = $pool.created

    # 9) Worker last: it polls a pool that exists behind a protected API that
    #    answers. Its command line comes from the installer config, so the pool
    #    named there and the pool created here must be the same, or the worker
    #    takes no work from the deployments of this node while the report looks
    #    green.
    $wc = [string]$svc['perpl-worker'].arguments
    if ($wc -notmatch [regex]::Escape('--pool ' + $pool.name)) {
        throw "perpl-worker command line does not poll work pool $($pool.name): a worker on another pool takes no work from the deployments of this node"
    }
    $started['perpl-worker'] = (Start-PerplService -Name 'perpl-worker' -TimeoutSec 240).started
    $result.started = $started
    return $result
}

Invoke-PerplStep -Name 'deployments' -Body {
    # Registration of the process layer (architect task M, item b): every
    # deployment declared by prefect.yaml is registered on the permanent
    # server and proven by a read-back. The manifest is the single source: the
    # expected set is read from the same file the server is filled from, so a
    # hand edit of one side cannot pass as a match.
    $root = $script:Root
    $result = @{}
    $manifest = Join-Path $root 'prefect.yaml'
    if (-not (Test-Path -LiteralPath $manifest)) {
        throw "deployment manifest is absent: $manifest. Module 12 copies it from the package; its absence at this step is a wrong step order."
    }
    $svc = @{}
    foreach ($s in @($cfg.services)) { $svc[[string]$s.name] = $s }
    foreach ($n in @('perpl-prefect', 'perpl-worker')) {
        if (-not $svc.ContainsKey($n)) { throw "installer config has no service $n" }
    }
    $port = [int]$svc['perpl-prefect'].port
    if ($port -lt 1) { throw 'installer config has no port for perpl-prefect' }
    $bind = [string]$svc['perpl-prefect'].bind
    if ([string]::IsNullOrWhiteSpace($bind)) { $bind = '127.0.0.1' }
    $venvRel = [string]$cfg.prefect.venv_dir
    if ([string]::IsNullOrWhiteSpace($venvRel)) { throw 'installer config has no prefect.venv_dir' }
    $venv = Join-Path $root $venvRel
    $venvPy = Join-Path $venv 'Scripts\python.exe'
    $prefectExe = Join-Path $venv 'Scripts\prefect.exe'
    if (-not (Test-Path -LiteralPath $prefectExe)) {
        throw "prefect CLI is absent: $prefectExe. Module 08 builds the venv earlier; its absence at this step is a wrong step order."
    }
    $tool = Join-Path $root 'tools\prefect-deployments.py'
    if (-not (Test-Path -LiteralPath $tool)) {
        throw "deployment snapshot tool is absent: $tool. The package carries tools\prefect-deployments.py; without it the manifest cannot be checked against the server."
    }
    $apiUrl = 'http://' + $bind + ':' + $port + '/api'
    $prefectHome = Join-Path $root 'state\prefect-home'
    $client = Get-PerplPrefectClientEnv -ApiUrl $apiUrl -PrefectHome $prefectHome

    # 1) Expected set from the manifest, read by the same tool the acceptance
    #    uses, so both sides of the comparison come from one reader.
    $snap = Invoke-PerplProcess -FilePath $venvPy -Arguments ('"' + $tool + '" snapshot "' + $manifest + '"') -WorkingDirectory $root -TimeoutSec 300 -Secret $client.secret
    $expected = @(($snap.stdout | ConvertFrom-Json).deployments | ForEach-Object { [string]$_.name })
    if ($expected.Count -eq 0) { throw "deployment manifest names no deployments: $manifest" }
    $result.manifest_deployments = $expected.Count

    # 2) What the server holds before this step touches it. Rollback removes
    #    only what this step added: a deployment that lived here before the
    #    install is not ours to delete.
    $pre = Invoke-PerplProcess -FilePath $venvPy -Arguments ('"' + $tool + '" registered') -WorkingDirectory $root -TimeoutSec 300 -Environment $client.variables -Secret $client.secret
    $before = @(($pre.stdout | ConvertFrom-Json).deployments | ForEach-Object { [string]$_.name })
    $result.registered_before = $before.Count
    Register-PerplRollback -Undo {
        param($p)
        $env = Get-PerplPrefectClientEnv -ApiUrl $p.apiUrl -PrefectHome $p.home
        $arg = '"' + $p.tool + '" delete --names ' + ($p.names -join ',')
        if (@($p.before).Count -gt 0) { $arg += ' --except ' + (@($p.before) -join ',') }
        $null = Invoke-PerplProcess -FilePath $p.python -Arguments $arg -WorkingDirectory $p.root -TimeoutSec 900 -Environment $env.variables -Secret $env.secret
    } -UndoArgs @(@{ tool = $tool; python = $venvPy; root = $root; apiUrl = $apiUrl; home = $prefectHome; names = $expected; before = $before })

    # 3) Registration. --no-prompt is required: the command asks questions in
    #    an interactive terminal and the installer has none. The auth value
    #    reaches the child as environment only, never as an argument.
    $deploy = Invoke-PerplProcess -FilePath $prefectExe -Arguments '--no-prompt deploy --all' -WorkingDirectory $root -TimeoutSec 3600 -Environment $client.variables -Secret $client.secret
    $result.deploy_exit = $deploy.exit

    # 4) Read-back: the list on the server must be exactly the manifest. A
    #    missing name means the deployment does not exist and its schedule
    #    never fires; an extra name means the server drifted from the file.
    $reg = Invoke-PerplProcess -FilePath $venvPy -Arguments ('"' + $tool + '" registered') -WorkingDirectory $root -TimeoutSec 300 -Environment $client.variables -Secret $client.secret
    $rows = @(($reg.stdout | ConvertFrom-Json).deployments)
    $now = @($rows | ForEach-Object { [string]$_.name })
    $missing = @($expected | Where-Object { $now -notcontains $_ })
    $extra = @($now | Where-Object { $expected -notcontains $_ })
    if ($missing.Count -gt 0) {
        throw ("deployments are not registered: " + ($missing -join ', '))
    }
    if ($extra.Count -gt 0) {
        throw ("the server holds deployments outside the manifest: " + ($extra -join ', '))
    }
    $result.registered = $now.Count
    $result.registered_names = $now
    return $result
}
