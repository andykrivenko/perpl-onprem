# 09-bridge.ps1 -- Perpl MCP bridge perpl-bridge.
#
# Design: docs/perpl-etap8-ustanovshchik-fok.md, section 4 item 10.
#
# The live shape of laptop_2 was taken read-only with nssm get on 29.12.2026 and
# is mirrored here as is:
#   perpl-bridge  cmd.exe, /c C:\Perpl_onprem\bin\start-mcp-bridge.cmd,
#                 account .\perpl_svc, logs logs\nssm-bridge.out.log and
#                 logs\nssm-bridge.err.log, listens 127.0.0.1:8099, environment
#                 USERPROFILE, HOME, APPDATA, LOCALAPPDATA, XDG_CONFIG_HOME.
#
# The wrapper bin\start-mcp-bridge.cmd is portable between sites on purpose: it
# takes the proxy port from the environment variable PERPL_MCP_PROXY_PORT and
# defaults to 8100, the laptop_2 value where 8099 belongs to the limiter
# perpl-limit. On FOK port 8099 belongs to the bridge, so this step sets the
# variable to the port of the installer config; the wrapper itself is not
# edited.
#
# The wrapper starts two runtime parts that the package does not carry and the
# manifest does not pin: mcp-proxy.exe of releases\mcp-proxy-venv and the
# opencode-mcp node package of releases\opencode-mcp. Both are proven present
# here by their full paths before the service exists, because a service created
# without them starts and dies, which reads as a broken install later.
#
# Readiness is a living HTTP answer from the bridge port, the same measure the
# acceptance checklist of the site uses.

Invoke-PerplStep -Name 'bridge' -Body {
    $root = $script:Root
    $result = @{}
    $name = 'perpl-bridge'
    $svc = $null
    foreach ($s in @($cfg.services)) { if ([string]$s.name -eq $name) { $svc = $s } }
    if (-not $svc) { throw "installer config has no service $name" }
    $acct = [string]$svc.account
    if ([string]::IsNullOrWhiteSpace($acct)) { throw "installer config has no account for $name" }
    $port = [int]$svc.port
    if ($port -lt 1) { throw "installer config has no port for $name" }
    $bind = [string]$svc.bind
    if ([string]::IsNullOrWhiteSpace($bind)) { $bind = '127.0.0.1' }
    $portVar = [string]$svc.proxy_port_env
    if ([string]::IsNullOrWhiteSpace($portVar)) { throw "installer config has no proxy_port_env for $name" }

    # 1) The wrapper of the live command line. Missing wrapper: provisioning
    #    fault named by its full path, not a silent skip.
    $wrapper = Join-Path $root 'bin\start-mcp-bridge.cmd'
    if (-not (Test-Path -LiteralPath $wrapper)) {
        throw "bridge wrapper is absent: $wrapper. The live command line of the service is cmd.exe /c that wrapper, so the step stops with the file instead of creating a service that cannot start."
    }
    $result.wrapper = $wrapper

    # 2) Runtime parts the wrapper starts, with their full paths.
    $proxy = Join-Path $root 'releases\mcp-proxy-venv\Scripts\mcp-proxy.exe'
    if (-not (Test-Path -LiteralPath $proxy)) {
        throw "bridge runtime part is absent: $proxy. The wrapper bin\start-mcp-bridge.cmd starts it, the package does not carry it and the manifest has no entry for it, so the step stops with the file instead of creating a service that cannot start."
    }
    $mcpIndex = Join-Path $root 'releases\opencode-mcp\node_modules\opencode-mcp\dist\index.js'
    if (-not (Test-Path -LiteralPath $mcpIndex)) {
        throw "bridge runtime part is absent: $mcpIndex. The wrapper bin\start-mcp-bridge.cmd starts it, the package does not carry it and the manifest has no entry for it, so the step stops with the file instead of creating a service that cannot start."
    }
    $result.mcp_proxy = $proxy
    $result.opencode_mcp = $mcpIndex

    # 3) Start order: the bridge talks to the engine on OPENCODE_BASE_URL, so the
    #    engine has to be running first. A missing or stopped engine is a step
    #    order fault named as such.
    $eng = Get-Service -Name 'perpl-engine' -ErrorAction SilentlyContinue
    if (-not $eng) { throw 'perpl-engine is absent: the bridge starts after the engine, which serves OPENCODE_BASE_URL 127.0.0.1:4096 (design section 4 item 10)' }
    if ($eng.Status -ne 'Running') { throw "perpl-engine is $($eng.Status): the bridge starts after the engine (design section 4 item 10)" }
    $result.engine = $eng.Status.ToString()

    # 4) The service in the live shape: cmd.exe, the wrapper, restart on exit,
    #    logs under logs\. Install-PerplCmdService is defined by module 08 and
    #    dot-sourced into the same scope, so one implementation covers both.
    $nssm = Get-PerplNssm -NssmPath (Join-Path $root 'releases\nssm\nssm.exe')
    $logDir = Join-Path $root 'logs'
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    $arguments = '/c ' + $wrapper
    $r = Install-PerplCmdService -NssmPath $nssm -ServiceName $name -Arguments $arguments -AppDirectory $root -Account $acct -StdoutLog (Join-Path $logDir 'nssm-bridge.out.log') -StderrLog (Join-Path $logDir 'nssm-bridge.err.log')
    $result.service_created = [bool]$r.created

    # 5) Environment: the five profile variables of the live service (read back
    #    from laptop_2 on 29.12.2026, the same values as on perpl-engine) and the
    #    proxy port of the site, which is what makes the wrapper portable
    #    without editing it (design section 4 item 10).
    $profile = 'C:\Users\pplx_svc'
    $vars = @{
        USERPROFILE = $profile
        HOME = $profile
        APPDATA = ($profile + '\AppData\Roaming')
        LOCALAPPDATA = ($profile + '\AppData\Local')
        XDG_CONFIG_HOME = ($profile + '\.config')
    }
    $vars[$portVar] = [string]$port
    $result.environment_records = (Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName $name -Variables $vars).total
    $result.proxy_port_env = $portVar
    $result.proxy_port = $port

    # 6) Started, then proven alive with a living HTTP answer on the bridge port.
    $result.started = (Start-PerplService -Name $name -TimeoutSec 240).started
    $probe = 'http://' + $bind + ':' + $port + '/mcp'
    $answer = Wait-PerplHttpAnswer -Url $probe -TimeoutSec 120
    $result.readiness = $probe
    $result.readiness_status = $answer.code
    return $result
}
