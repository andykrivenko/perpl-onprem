# 09-limit.ps1 -- Perpl rate limiter service perpl-limit.
#
# Design: docs/perpl-etap8-ustanovshchik-fok.md, section 4 item 10a. The limiter
# stands in front of the bridge, so every call from the public entry passes it
# first: the tunnel publishes 127.0.0.1:8099 (module 11), the limiter owns 8099
# and forwards to the bridge, and the bridge moves to 8100 by its own config
# value (services.perpl-bridge.port, read by module 09-bridge into
# PERPL_MCP_PROXY_PORT). This is the order of the donor node laptop_2, where the
# limiter holds 8099 and the bridge holds the wrapper default 8100.
#
# The live shape of laptop_2 was taken read-only with nssm get on 29.12.2026:
#   perpl-limit   node.exe releases\node\node-v22.24.0-win-x64\node.exe with the
#                 script path as its only parameter, account LocalSystem,
#                 AppDirectory C:\Perpl_onprem, logs logs\nssm-limit.out.log and
#                 logs\nssm-limit.err.log, environment LIMIT_LISTEN,
#                 LIMIT_UPSTREAM_PORT, LIMIT_JOURNAL and LIMIT_PARAMS.
# The account is decided by the installer config, not copied from the donor: FOK
# keeps our services on perpl_svc (design section 4). The environment is wider
# than the donor's four names on purpose: every journal and state file of the
# limiter gets an explicit path under state\, so a file can never land in the
# directory the service starts in.
#
# The limiter file itself is our own tools\mcp-limit.js, carried by the package.
# Its parameters come from state\params\baseline.json, laid down once from the
# package example config\limit-params.example.json and never overwritten after
# that: the file is the operator's, not the installer's.
#
# Readiness is a living answer from the health endpoint of the limiter, not the
# service status: a silent service is not a ready one.

Invoke-PerplStep -Name 'limit' -Body {
    $root = $script:Root
    $result = @{}
    $name = 'perpl-limit'
    $svc = $null
    foreach ($s in @($cfg.services)) { if ([string]$s.name -eq $name) { $svc = $s } }
    if (-not $svc) { throw "installer config has no service $name" }
    $acct = [string]$svc.account
    if ([string]::IsNullOrWhiteSpace($acct)) { throw "installer config has no account for $name" }
    $port = [int]$svc.port
    if ($port -lt 1) { throw "installer config has no port for $name" }
    $bind = [string]$svc.bind
    if ([string]::IsNullOrWhiteSpace($bind)) { $bind = '127.0.0.1' }

    # The upstream port is the port of the bridge, taken from the same config the
    # bridge step reads, so the two services cannot drift apart silently.
    $upPort = 0
    foreach ($s in @($cfg.services)) { if ([string]$s.name -eq 'perpl-bridge' -and $s.port) { $upPort = [int]$s.port } }
    if ($upPort -lt 1) { throw 'installer config has no port for perpl-bridge: the limiter forwards to it' }
    if ($upPort -eq $port) {
        throw ("limiter port $port equals bridge port ${upPort}: the limiter stands in front of the bridge, so the two ports differ")
    }
    $result.listen = ('{0}:{1}' -f $bind, $port)
    $result.upstream = ('{0}:{1}' -f $bind, $upPort)

    # 1) The limiter file. The package carries it; a missing file is a
    #    provisioning fault named by its full path, not a silent skip.
    $limitScript = Join-Path $root 'tools\mcp-limit.js'
    if (-not (Test-Path -LiteralPath $limitScript)) {
        throw "limiter file is absent: $limitScript. The package carries tools\mcp-limit.js; the step stops with the file instead of creating a service that cannot start."
    }
    $result.limiter = $limitScript
    $result.limiter_size = (Get-Item -LiteralPath $limitScript).Length

    # 2) Node runtime of the pinned version, proven by its full path before the
    #    service exists.
    $nodeEntry = $m.manifest.entries.node
    Assert-PerplManifestEntry -Entry $nodeEntry -Name 'node'
    $nodeExe = Join-Path $root ('releases\node\' + [string]$nodeEntry.dist + '\node.exe')
    if (-not (Test-Path -LiteralPath $nodeExe)) {
        throw "node is absent: $nodeExe. Module 03 provisions it; this is a step order fault, not a reason to skip."
    }
    # Identity of the runtime: the same pair of size and sha256 that module 03
    # proved right after unpacking. The service is created on this file, so a
    # replaced or truncated node.exe is refused here by name instead of dying
    # later as an unexplained service start failure.
    $nodeItem = Get-Item -LiteralPath $nodeExe
    if ($nodeItem.Length -ne $nodeEntry.size_bytes -or (Get-PerplFileHash -Path $nodeExe) -ne $nodeEntry.sha256.ToUpper()) {
        throw "node.exe does not match the manifest: size or sha256 ($nodeExe)"
    }
    $result.node = $nodeExe

    # 3) Start order: the limiter forwards to the bridge, so the bridge has to be
    #    running first. A missing or stopped bridge is a step order fault named
    #    as such.
    $br = Get-Service -Name 'perpl-bridge' -ErrorAction SilentlyContinue
    if (-not $br) { throw 'perpl-bridge is absent: the limiter starts after the bridge, which it forwards to (design section 4 item 10a)' }
    if ($br.Status -ne 'Running') { throw "perpl-bridge is $($br.Status): the limiter starts after the bridge (design section 4 item 10a)" }
    $result.bridge = $br.Status.ToString()

    # 4) State tree and the parameter file. The example is laid down once; an
    #    existing file is the operator's and is never overwritten.
    $stateDir = Join-Path $root 'state'
    $paramsDir = Join-Path $stateDir 'params'
    foreach ($d in @($stateDir, $paramsDir, (Join-Path $stateDir 'sessions'), (Join-Path $stateDir 'delivery-attempts'))) {
        New-Item -ItemType Directory -Path $d -Force | Out-Null
    }
    $paramsPath = Join-Path $paramsDir 'baseline.json'
    if (Test-Path -LiteralPath $paramsPath) {
        $result.params_created = $false
    } else {
        $paramsExample = Join-Path $root 'config\limit-params.example.json'
        if (-not (Test-Path -LiteralPath $paramsExample)) {
            throw "limiter params example is absent: $paramsExample. The package carries config\limit-params.example.json."
        }
        Copy-Item -LiteralPath $paramsExample -Destination $paramsPath
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force } } -UndoArgs @($paramsPath)
        $result.params_created = $true
    }
    $result.params = $paramsPath

    # 4a) The access rules file. Fail-closed now refuses every call when the file
    #     is absent or corrupt, so the installer lays the file down instead of
    #     leaving the limiter without one. The example starts in observation
    #     (mode none): decisions are written, calls pass. Enforce is the owner's
    #     separate documented step after the live window, not an installer
    #     decision, because it needs real identities. An existing file is the
    #     operator's and is never overwritten.
    $policyPath = Join-Path $paramsDir 'access-policy.json'
    if (Test-Path -LiteralPath $policyPath) {
        $result.access_policy_created = $false
    } else {
        $policyExample = Join-Path $root 'config\limit-policy.example.json'
        if (-not (Test-Path -LiteralPath $policyExample)) {
            throw "limiter access policy example is absent: $policyExample. The package carries config\limit-policy.example.json."
        }
        Copy-Item -LiteralPath $policyExample -Destination $policyPath
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force } } -UndoArgs @($policyPath)
        $result.access_policy_created = $true
    }
    $result.access_policy = $policyPath

    # 4b) The watchdog manifest. The limiter watchdog flow refuses the cycle when
    #     the manifest is absent, so the installer lays it down once from the
    #     package example instead of leaving the watchdog without its input. The
    #     example starts with restore disabled: an automatic restore needs copies
    #     proven by a live run in the last-good record, and a fresh install has
    #     none, so enabling the right is the owner's step after a live proof, not
    #     an installer decision. An existing manifest is the operator's.
    $manPath = Join-Path $paramsDir 'limiter-watchdog-manifest.json'
    if (Test-Path -LiteralPath $manPath) {
        $result.watchdog_manifest_created = $false
    } else {
        $manExample = Join-Path $root 'config\limiter-watchdog-manifest.example.json'
        if (-not (Test-Path -LiteralPath $manExample)) {
            throw "limiter watchdog manifest example is absent: $manExample. The package carries config\limiter-watchdog-manifest.example.json."
        }
        Copy-Item -LiteralPath $manExample -Destination $manPath
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force } } -UndoArgs @($manPath)
        $result.watchdog_manifest_created = $true
    }
    $result.watchdog_manifest = $manPath

    # 5) The service: node.exe with the script path, restart on exit, logs under
    #    logs\ in the donor names.
    $nssm = Get-PerplNssm -NssmPath (Join-Path $root 'releases\nssm\nssm.exe')
    $logDir = Join-Path $root 'logs'
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    # The log directory is created by the elevated installer and hands write
    # access to nobody by itself, while nssm opens its stdout and stderr files
    # there under the service account at start: without the right the service
    # starts with no log or does not start at all (D93, the same class as the Api
    # log of step 07). LocalSystem needs no grant.
    if (@('LocalSystem', 'SYSTEM', 'NT AUTHORITY\SYSTEM') -notcontains $acct) {
        $result.log_dir_acl = (Grant-PerplAclSid -Path $logDir -Account $acct -Rights 'Modify').state
    }
    $pw = Get-PerplAccountPassword -Name $acct
    $r = Install-PerplNssmService -NssmPath $nssm -ServiceName $name -Program $nodeExe -Arguments ('"' + $limitScript + '"') -AppDirectory $root -AppExit 'Restart' -ObjectName (('.\' + $acct)) -ObjectPassword $pw
    $result.service_created = [bool]$r.created
    $logOut = Join-Path $logDir 'nssm-limit.out.log'
    $logErr = Join-Path $logDir 'nssm-limit.err.log'
    foreach ($pair in @(@('AppStdout', $logOut), @('AppStderr', $logErr), @('AppRotateFiles', '1'))) {
        & $nssm set $name @($pair) | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "nssm set $($pair[0]) for $name returned $LASTEXITCODE" }
    }
    $rbOut = Get-PerplNssmValue -NssmPath $nssm -ServiceName $name -Parameter 'AppStdout'
    if ($rbOut -ne $logOut) { throw "read-back AppStdout: '$rbOut' instead of '$logOut'" }
    $result.stdout = $logOut
    $result.stderr = $logErr

    # 6) Environment: the listen and upstream ports of the site, and one explicit
    #    path for every journal and state file of the limiter. No secret is set
    #    here: the limiter does not read the vault.
    $vars = @{
        LIMIT_LISTEN = [string]$port
        LIMIT_UPSTREAM_HOST = $bind
        LIMIT_UPSTREAM_PORT = [string]$upPort
        LIMIT_PARAMS = $paramsPath
        LIMIT_POLICY = (Join-Path $paramsDir 'access-policy.json')
        LIMIT_STATE = (Join-Path $stateDir 'limit-state.json')
        LIMIT_JOURNAL = (Join-Path $stateDir 'limitguard.jsonl')
        LIMIT_MARK_JOURNAL = (Join-Path $stateDir 'limitguard-mark.jsonl')
        LIMIT_ACCESS_JOURNAL = (Join-Path $stateDir 'access-decisions.jsonl')
        LIMIT_REG = (Join-Path $stateDir 'sessions')
        LIMIT_DELIVERY_ATTEMPTS_DIR = (Join-Path $stateDir 'delivery-attempts')
    }
    $result.environment_records = (Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName $name -Variables $vars).total

    # 7) Started, then proven alive with a living answer from the health endpoint.
    $result.started = (Start-PerplService -Name $name -TimeoutSec 240).started
    $probe = 'http://' + $bind + ':' + $port + '/__limit/health'
    $answer = Wait-PerplHttpAnswer -Url $probe -TimeoutSec 120
    $result.readiness = $probe
    $result.readiness_status = $answer.code

    # 7a) Closedness, proven live. A request without a token through the limiter
    #     has to be refused: the limiter refuses with 403 by policy, the bridge
    #     refuses with 401 by its token check. Any other answer, a 200 above all,
    #     means the entry is open, and that is a defect of the step, not a policy
    #     setting. This holds in observation mode too: the rules file exists and
    #     the bridge still checks its token, so a pass-through answer is never
    #     the expected one. Architecture decision of 30.12.2026: closedness is
    #     proven by a refusal, not by one particular code.
    $probeClosed = 'http://' + $bind + ':' + $port + '/mcp'
    $closedCode = 0
    try {
        $null = Invoke-WebRequest -Uri $probeClosed -Method Post -Body '{"jsonrpc":"2.0","id":1,"method":"ping"}' -ContentType 'application/json' -UseBasicParsing -TimeoutSec 30 -ErrorAction Stop
        $closedCode = 200
    } catch {
        $resp = $_.Exception.Response
        if ($resp -and $resp.StatusCode) { $closedCode = [int]$resp.StatusCode }
    }
    $result.closed_probe = $probeClosed
    $result.closed_status = $closedCode
    if ($closedCode -ne 401 -and $closedCode -ne 403) {
        throw ("limiter entry is not closed: a request without a token answered $closedCode at $probeClosed instead of 401 or 403. A pass-through answer means the entry accepts callers without a token; the limiter refuses with 403 by policy and the bridge refuses with 401 by token, so neither code is a pass.")
    }

    # 8) The last-good reference of the limiter watchdog. The watchdog restores
    #    the limiter from a separate copy kept in state\ops, not from the working
    #    file: if the reference pointed at tools\mcp-limit.js, a damaged working
    #    file would fail its own hash check and the restore would never happen
    #    (yellow F, P33). The copy is taken from the installed limiter after the
    #    live closedness proof above, so it is the first copy known to work, not a
    #    copy that merely lies in the package, and the record carries the hash of
    #    the copy itself. An existing record belongs to the operator and is never
    #    overwritten; new files are rolled back with the other files of the step.
    #    Both files are written without a BOM, because the watchdog reads the
    #    record as UTF-8 JSON and a BOM breaks the parse.
    $lastGoodPath = Join-Path $paramsDir 'limiter-last-good.json'
    $lastGoodCopyDir = Join-Path $stateDir 'ops'
    $lastGoodCopyPath = Join-Path $lastGoodCopyDir 'mcp-limit.last-good.js'
    if (Test-Path -LiteralPath $lastGoodPath) {
        $result.last_good_created = $false
    } else {
        New-Item -ItemType Directory -Path $lastGoodCopyDir -Force | Out-Null
        Copy-Item -LiteralPath $limitScript -Destination $lastGoodCopyPath
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force } } -UndoArgs @($lastGoodCopyPath)
        $limitSha = (Get-FileHash -LiteralPath $lastGoodCopyPath -Algorithm SHA256).Hash
        $lastGood = [ordered]@{ records = @([ordered]@{ source = 'state/ops/mcp-limit.last-good.js'; sha256 = $limitSha }) }
        $lastGoodText = $lastGood | ConvertTo-Json -Depth 6
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($lastGoodPath, $lastGoodText, $utf8NoBom)
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force } } -UndoArgs @($lastGoodPath)
        $result.last_good_created = $true
        $result.last_good_sha256 = $limitSha
    }
    return $result
}
