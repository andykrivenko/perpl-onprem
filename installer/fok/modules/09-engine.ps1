# 09-engine.ps1 -- OpenCode engine perpl-engine.
#
# Design: docs/perpl-etap8-ustanovshchik-fok.md, section 4, items 3 and 10.
#
# The live shape of laptop_2 was taken read-only with nssm get on 29.12.2026 and
# is mirrored here as is:
#   perpl-engine  cmd.exe, /c C:\Perpl_onprem\bin\start-opencode.cmd,
#                 account .\perpl_eng, logs logs\nssm-engine.out.log and
#                 logs\nssm-engine.err.log, listens 127.0.0.1:4096, environment
#                 USERPROFILE, HOME, APPDATA, LOCALAPPDATA, XDG_CONFIG_HOME
#                 pointing at the profile of pplx_svc.
# The profile mismatch with the account perpl_eng is the known quirk of design
# section 4 item 10: parity is kept on purpose, the installer does not repair it.
#
# Two runtime parts of the wrapper are supplied here, because the wrapper cannot
# start without them and the package does not carry either: releases\opencode
# \opencode.exe from the pinned vendor archive, and releases\agentsecrets-cli
# from the pinned npm package. Both are built at place the way a venv is built
# from requirements: the pinned input is verified by its own fingerprint before
# anything runs, and the result is proven afterwards. A package that carried the
# binary would freeze one vendor build inside the repository; a step that only
# checked presence would leave an install that looks finished without an engine.
#
# Readiness is a living answer from the port, not the service state. The engine
# of the live stack answers 200, 401, 403 and 405 (design section 6); any HTTP
# answer here proves the listener, and the code is reported.

Invoke-PerplStep -Name 'engine' -Body {
    $root = $script:Root
    $result = @{}
    $name = 'perpl-engine'
    $svc = $null
    foreach ($s in @($cfg.services)) { if ([string]$s.name -eq $name) { $svc = $s } }
    if (-not $svc) { throw "installer config has no service $name" }
    $acct = [string]$svc.account
    if ([string]::IsNullOrWhiteSpace($acct)) { throw "installer config has no account for $name" }
    $port = [int]$svc.port
    if ($port -lt 1) { throw "installer config has no port for $name" }
    $bind = [string]$svc.bind
    if ([string]::IsNullOrWhiteSpace($bind)) { $bind = '127.0.0.1' }

    # 1) The command line is the live one, not a guess: the engine runs through
    #    the wrapper of bin, exactly as on laptop_2. A missing wrapper is a
    #    provisioning fault named by its full path, not a reason to skip.
    $wrapper = Join-Path $root 'bin\start-opencode.cmd'
    if (-not (Test-Path -LiteralPath $wrapper)) {
        throw "engine wrapper is absent: $wrapper. The live command line of the service is cmd.exe /c that wrapper, so the step stops with the file instead of creating a service that cannot start."
    }
    $result.wrapper = $wrapper

    # 2) AgentSecrets CLI, which the wrapper runs the engine under: the npm
    #    package is installed at place into releases\agentsecrets-cli from the
    #    pin of requirements\package.json, and the tarball is proven against the
    #    registry integrity before it is installed. A node tree of another
    #    version is moved aside into state\backup and comes back on rollback.
    $nodeEntry = $m.manifest.entries.node
    Assert-PerplManifestEntry -Entry $nodeEntry -Name 'node'
    $nodeDir = Join-Path $root ('releases\node\' + [string]$nodeEntry.dist)
    $nodeExe = Join-Path $nodeDir 'node.exe'
    if (-not (Test-Path -LiteralPath $nodeExe)) {
        throw "node is absent: $nodeExe. Module 03 provisions it; this is a step order fault, not a reason to skip."
    }
    $cliEntry = $m.manifest.entries.'agentsecrets-cli'
    Assert-PerplPinEntry -Entry $cliEntry -Name 'agentsecrets-cli'
    $cliPins = Assert-PerplPinnedInput -Root $root -Entry $cliEntry -Name 'agentsecrets-cli'
    $cliPin = Get-PerplJsonPin -Path $cliPins -Package ([string]$cliEntry.npm_package)
    if ($cliPin -ne [string]$cliEntry.version) {
        throw "pinned input $cliPins gives $($cliEntry.npm_package) $cliPin, the manifest entry says $($cliEntry.version)"
    }
    $cliDir = Join-Path $root 'releases\agentsecrets-cli'
    $cliMarker = Join-Path $cliDir 'node_modules\@the-17\agentsecrets\bin\agentsecrets.js'
    $cliPkg = Join-Path $cliDir 'node_modules\@the-17\agentsecrets\package.json'
    $cliState = 'absent'
    if (Test-Path -LiteralPath $cliMarker) {
        $have = ''
        if (Test-Path -LiteralPath $cliPkg) { $have = [string]((Get-Content -LiteralPath $cliPkg -Raw | ConvertFrom-Json).version) }
        if ($have -eq [string]$cliEntry.version) {
            $cliState = 'present'
        } else {
            $bak = Join-Path (Join-Path $root 'state\backup') ('agentsecrets-cli-' + (Get-Date -Format 'yyyyMMddTHHmmss'))
            New-Item -ItemType Directory -Path $bak -Force | Out-Null
            Move-Item -LiteralPath $cliDir -Destination $bak -Force
            Register-PerplRollback -Undo {
                param($target, $backup)
                if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Recurse -Force }
                if ($backup -and (Test-Path -LiteralPath $backup)) { Move-Item -LiteralPath $backup -Destination $target -Force }
            } -UndoArgs @($cliDir, $bak)
            $cliState = 'replaced'
        }
    }
    if ($cliState -ne 'present') {
        $r = Install-PerplNpmTree -NodeExe $nodeExe -Prefix $cliDir -Package ([string]$cliEntry.npm_package) -Version ([string]$cliEntry.version) -Integrity ([string]$cliEntry.npm_integrity) -MarkerPath $cliMarker -WorkingDirectory $root
        $result.agentsecrets_cli = @{ state = $cliState; version = $r.version; tarball = $r.tarball }
    } else {
        $result.agentsecrets_cli = @{ state = $cliState; version = [string]$cliEntry.version }
    }

    # 3) The engine binary from the pinned vendor archive. The version in the
    #    manifest is the living answer of opencode.exe --version taken on
    #    laptop_2 on 29.12.2026, not the file property: the previous value was
    #    read from file metadata and was wrong. Both the archive and the packed
    #    exe carry their own size and sha256, so a swapped archive stops here.
    $e = $m.manifest.entries.opencode
    Assert-PerplArchiveEntry -Entry $e -Name 'opencode'
    Assert-PerplManifestEntry -Entry $e -Name 'opencode'
    $exe = Join-Path $root 'releases\opencode\opencode.exe'
    $exeDir = Split-Path -Parent $exe
    $wantSize = [long]$e.size_bytes
    $wantSha = ([string]$e.sha256).ToUpper()
    $binaryState = 'present'
    $matches_now = $false
    if (Test-Path -LiteralPath $exe) {
        if ((Get-Item -LiteralPath $exe).Length -eq $wantSize -and (Get-PerplFileHash -Path $exe) -eq $wantSha) { $matches_now = $true }
    }
    if (-not $matches_now) {
        $zip = Join-Path $env:TEMP ('opencode-' + [string]$e.version + '.zip')
        Invoke-PerplDownload -Url $e.archive_url -OutFile $zip -ExpectedSize ([long]$e.archive_size_bytes) -ExpectedSha256 ([string]$e.archive_sha256)
        $unpack = Join-Path $env:TEMP ('opencode-' + [Guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $unpack -Force | Out-Null
        try {
            Expand-Archive -Path $zip -DestinationPath $unpack -Force
            $found = Join-Path $unpack 'opencode.exe'
            if (-not (Test-Path -LiteralPath $found)) {
                throw "opencode.exe is absent in the archive: $($e.archive_url). The pinned archive must carry the binary at its root."
            }
            if ((Get-Item -LiteralPath $found).Length -ne $wantSize -or (Get-PerplFileHash -Path $found) -ne $wantSha) {
                throw "opencode.exe from the archive does not match the manifest: $found size or sha256"
            }
            New-Item -ItemType Directory -Path $exeDir -Force | Out-Null
            $bak = $null
            if (Test-Path -LiteralPath $exe) {
                $bak = Join-Path (Join-Path $root 'state\backup') ('opencode-' + (Get-Date -Format 'yyyyMMddTHHmmss') + '.exe')
                New-Item -ItemType Directory -Path (Split-Path -Parent $bak) -Force | Out-Null
                Move-Item -LiteralPath $exe -Destination $bak -Force
            }
            Move-Item -LiteralPath $found -Destination $exe -Force
            Register-PerplRollback -Undo {
                param($target, $backup)
                if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Force }
                if ($backup -and (Test-Path -LiteralPath $backup)) { Move-Item -LiteralPath $backup -Destination $target -Force }
            } -UndoArgs @($exe, $bak)
            $binaryState = 'downloaded'
        } finally {
            if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue }
            if (Test-Path -LiteralPath $unpack) { Remove-Item -LiteralPath $unpack -Recurse -Force -ErrorAction SilentlyContinue }
        }
    }
    if (-not (Test-Path -LiteralPath $exe)) {
        throw "engine binary is absent: $exe. The manifest entry opencode carries a pinned archive, so the installer supplies the binary from it; an absent file after the download means the step is wrong, not the site."
    }
    if ((Get-Item -LiteralPath $exe).Length -ne $wantSize -or (Get-PerplFileHash -Path $exe) -ne $wantSha) {
        throw "engine binary does not match manifest: $exe size or sha256"
    }
    $result.opencode_source = $binaryState
    $result.opencode_version = $e.version
    $result.opencode_path = $exe

    # 4) Start order of design section 4 item 10: the engine starts after
    #    AgentSecretsKeychain. Missing or stopped keychain is a step order fault
    #    with its name, not a silent skip.
    $kc = Get-Service -Name 'AgentSecretsKeychain' -ErrorAction SilentlyContinue
    if (-not $kc) { throw 'AgentSecretsKeychain is absent: the engine starts after it (design section 4 item 10), module 07 creates that service' }
    if ($kc.Status -ne 'Running') { throw "AgentSecretsKeychain is $($kc.Status): the engine starts after it (design section 4 item 10)" }
    $result.keychain = $kc.Status.ToString()

    # 5) The service in the live shape: cmd.exe, the wrapper, restart on exit,
    #    logs under logs\. Install-PerplCmdService is defined by module 08 and
    #    dot-sourced into the same scope, so one implementation covers both.
    $nssm = Get-PerplNssm -NssmPath (Join-Path $root 'releases\nssm\nssm.exe')
    $logDir = Join-Path $root 'logs'
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    $arguments = '/c ' + $wrapper
    $r = Install-PerplCmdService -NssmPath $nssm -ServiceName $name -Arguments $arguments -AppDirectory $root -Account $acct -StdoutLog (Join-Path $logDir 'nssm-engine.out.log') -StderrLog (Join-Path $logDir 'nssm-engine.err.log')
    $result.service_created = [bool]$r.created

    # 6) Environment in the live shape: the five profile variables point at the
    #    pplx_svc profile (design section 4 item 10, read back from laptop_2 on
    #    29.12.2026). Literal values only, no vault marker here.
    $profile = 'C:\Users\pplx_svc'
    $vars = @{
        USERPROFILE = $profile
        HOME = $profile
        APPDATA = ($profile + '\AppData\Roaming')
        LOCALAPPDATA = ($profile + '\AppData\Local')
        XDG_CONFIG_HOME = ($profile + '\.config')
    }
    $result.environment_records = (Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName $name -Variables $vars).total

    # 7) Started, then proven alive on its port.
    $result.started = (Start-PerplService -Name $name -TimeoutSec 240).started
    $probe = 'http://' + $bind + ':' + $port + '/'
    $answer = Wait-PerplHttpAnswer -Url $probe -TimeoutSec 120
    $result.readiness = $probe
    $result.readiness_status = $answer.code
    return $result
}
