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
# The engine binary is not carried by the package. The wrapper
# bin\start-opencode.cmd starts releases\opencode\opencode.exe through the
# agentsecrets CLI environment, so this step proves the wrapper and the binary
# with its manifest fingerprint before any service exists. An absent binary with
# no pinned vendor source stops the step with the full path: a silent skip would
# leave an install that looks finished without an engine.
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

    # 2) The binary the wrapper starts, verified against its manifest entry.
    #    opencode has no source_url and no archive in the manifest, so the
    #    installer cannot fetch it; the fingerprint still has to match.
    $e = $m.manifest.entries.opencode
    Assert-PerplManifestEntry -Entry $e -Name 'opencode'
    $exe = Join-Path $root 'releases\opencode\opencode.exe'
    if (-not (Test-Path -LiteralPath $exe)) {
        throw "engine binary is absent: $exe. Manifest entry opencode has no source_url and no archive, so the installer cannot fetch it; the vendor source must be pinned before a clean install can pass this step."
    }
    if ((Get-Item -LiteralPath $exe).Length -ne $e.size_bytes -or (Get-PerplFileHash -Path $exe) -ne $e.sha256.ToUpper()) {
        throw "engine binary does not match manifest: $exe size or sha256"
    }
    $result.opencode_version = $e.version
    $result.opencode_path = $exe

    # 3) Start order of design section 4 item 10: the engine starts after
    #    AgentSecretsKeychain. Missing or stopped keychain is a step order fault
    #    with its name, not a silent skip.
    $kc = Get-Service -Name 'AgentSecretsKeychain' -ErrorAction SilentlyContinue
    if (-not $kc) { throw 'AgentSecretsKeychain is absent: the engine starts after it (design section 4 item 10), module 07 creates that service' }
    if ($kc.Status -ne 'Running') { throw "AgentSecretsKeychain is $($kc.Status): the engine starts after it (design section 4 item 10)" }
    $result.keychain = $kc.Status.ToString()

    # 4) The service in the live shape: cmd.exe, the wrapper, restart on exit,
    #    logs under logs\. Install-PerplCmdService is defined by module 08 and
    #    dot-sourced into the same scope, so one implementation covers both.
    $nssm = Get-PerplNssm -NssmPath (Join-Path $root 'releases\nssm\nssm.exe')
    $logDir = Join-Path $root 'logs'
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    $arguments = '/c ' + $wrapper
    $r = Install-PerplCmdService -NssmPath $nssm -ServiceName $name -Arguments $arguments -AppDirectory $root -Account $acct -StdoutLog (Join-Path $logDir 'nssm-engine.out.log') -StderrLog (Join-Path $logDir 'nssm-engine.err.log')
    $result.service_created = [bool]$r.created

    # 5) Environment in the live shape: the five profile variables point at the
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

    # 6) Started, then proven alive on its port.
    $result.started = (Start-PerplService -Name $name -TimeoutSec 240).started
    $probe = 'http://' + $bind + ':' + $port + '/'
    $answer = Wait-PerplHttpAnswer -Url $probe -TimeoutSec 120
    $result.readiness = $probe
    $result.readiness_status = $answer.code
    return $result
}
