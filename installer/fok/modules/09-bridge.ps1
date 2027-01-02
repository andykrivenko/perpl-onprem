# 09-bridge.ps1 -- Perpl MCP bridge perpl-bridge.
#
# Design: docs/perpl-etap8-ustanovshchik-fok.md, section 4 item 10.
#
# The live shape of laptop_2 was taken read-only with nssm get on 29.12.2026 and
# is mirrored here as is:
#   perpl-bridge  cmd.exe, /c C:\Perpl_onprem\bin\start-mcp-bridge.cmd,
#                 account .\perpl_svc, logs logs\nssm-bridge.out.log and
#                 logs\nssm-bridge.err.log, listens 127.0.0.1:8100, environment
#                 USERPROFILE, HOME, APPDATA, LOCALAPPDATA, XDG_CONFIG_HOME.
#                 Port 8100 is the donor record: the capture of 29.12.2026 in
#                 installer\fok\stack-services-lock.json gives the bridge 8100
#                 and perpl-limit 8099. The 8099 written here before 30.12.2026
#                 was the limiter port, not the bridge one, and is corrected.
#
# The five profile variables are live-shape parity, not a vault path: the wrapper
# bin\start-mcp-bridge.cmd carries no agentsecrets call (grep on 30.12.2026 gives
# zero matches), so the bridge never reads the vault. The values stay exactly as
# the live node has them, and no code depends on them beyond that parity. The one
# secret this step does read is the bridge token from the node store, given to the
# service as MCP_PROXY_AUTH_TOKEN, so the proxy answers 401 to a token-less probe
# instead of 406 and the watchdog does not restart a healthy bridge.
#
# The wrapper bin\start-mcp-bridge.cmd is portable between sites on purpose: it
# takes the proxy port from the environment variable PERPL_MCP_PROXY_PORT and
# defaults to 8100, the laptop_2 value where 8099 belongs to the limiter
# perpl-limit. FOK now has the same order as the donor: module 09-limit puts the
# limiter on 8099 and this step sets the bridge to 8100 from the installer
# config (services.perpl-bridge.port); the wrapper itself is not edited.
#
# The wrapper starts two runtime parts that the package does not carry: mcp-proxy.exe
# of releases\mcp-proxy-venv and the opencode-mcp node package of releases\opencode-mcp.
# This step builds both at place from the pinned inputs of the manifest (steps 2 and 3
# below), so these parts come from the pins and not from the package. Both are proven
# present by their full paths before the service is started, because a service started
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

    # 2) mcp-proxy venv, built at place from the pinned requirements the way the
    #    prefect venv is built: a venv is not portable between paths, so the
    #    package carries none. The pin file is proven by its own fingerprint
    #    before pip runs, and the built venv is then proven to carry the pinned
    #    version, so a requirement that silently resolved elsewhere stops here.
    $proxyEntry = $m.manifest.entries.'mcp-proxy'
    Assert-PerplPinEntry -Entry $proxyEntry -Name 'mcp-proxy'
    $proxyReq = Assert-PerplPinnedInput -Root $root -Entry $proxyEntry -Name 'mcp-proxy'
    $proxyPin = Get-PerplPinnedVersion -RequirementsPath $proxyReq -Package 'mcp-proxy'
    if ($proxyPin -ne [string]$proxyEntry.version) {
        throw "pinned input $proxyReq gives mcp-proxy $proxyPin, the manifest entry says $($proxyEntry.version)"
    }
    $proxyVenv = Join-Path $root 'releases\mcp-proxy-venv'
    $proxy = Join-Path $proxyVenv 'Scripts\mcp-proxy.exe'
    $proxyState = 'present'
    if (-not (Test-Path -LiteralPath $proxy)) {
        $basePy = Join-Path $root 'releases\python\python.exe'
        if (-not (Test-Path -LiteralPath $basePy)) {
            throw "base interpreter is absent: $basePy. Module 02 provisions releases\python; this is a step order fault, not a reason to skip."
        }
        $null = Invoke-PerplProcess -FilePath $basePy -Arguments ('-m venv "' + $proxyVenv + '"') -WorkingDirectory $root -TimeoutSec 900
        $venvPy = Join-Path $proxyVenv 'Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $venvPy)) { throw "venv was not created: $venvPy" }
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force } } -UndoArgs @($proxyVenv)
        $pipArgs = '-m pip install --no-input --disable-pip-version-check --require-hashes --requirement "' + $proxyReq + '"'
        $null = Invoke-PerplProcess -FilePath $venvPy -Arguments $pipArgs -WorkingDirectory $root -TimeoutSec 3600
        if (-not (Test-Path -LiteralPath $proxy)) { throw "mcp-proxy.exe did not appear after pip install: $proxy" }
        $proxyState = 'created'
    }
    $proxyDist = Join-Path $proxyVenv ('Lib\site-packages\mcp_proxy-' + [string]$proxyEntry.version + '.dist-info')
    if (-not (Test-Path -LiteralPath $proxyDist)) {
        throw "mcp-proxy venv does not carry the pinned version $($proxyEntry.version): $proxyDist is absent"
    }
    $result.mcp_proxy_state = $proxyState

    # 3) opencode-mcp node package, installed at place from the pin of
    #    requirements\package.json with the registry integrity proven on the
    #    tarball before install. A package tree of another version is moved
    #    aside into state\backup and comes back on rollback.
    $mcpEntry = $m.manifest.entries.'opencode-mcp'
    Assert-PerplPinEntry -Entry $mcpEntry -Name 'opencode-mcp'
    $mcpPins = Assert-PerplPinnedInput -Root $root -Entry $mcpEntry -Name 'opencode-mcp'
    $mcpPin = Get-PerplJsonPin -Path $mcpPins -Package ([string]$mcpEntry.npm_package)
    if ($mcpPin -ne [string]$mcpEntry.version) {
        throw "pinned input $mcpPins gives $($mcpEntry.npm_package) $mcpPin, the manifest entry says $($mcpEntry.version)"
    }
    $mcpDir = Join-Path $root 'releases\opencode-mcp'
    $mcpIndex = Join-Path $mcpDir 'node_modules\opencode-mcp\dist\index.js'
    $mcpPkg = Join-Path $mcpDir 'node_modules\opencode-mcp\package.json'
    $mcpState = 'absent'
    if (Test-Path -LiteralPath $mcpIndex) {
        $have = ''
        if (Test-Path -LiteralPath $mcpPkg) { $have = [string]((Get-Content -LiteralPath $mcpPkg -Raw | ConvertFrom-Json).version) }
        if ($have -eq [string]$mcpEntry.version) {
            $mcpState = 'present'
        } else {
            $bak = Join-Path (Join-Path $root 'state\backup') ('opencode-mcp-' + (Get-Date -Format 'yyyyMMddTHHmmss'))
            New-Item -ItemType Directory -Path $bak -Force | Out-Null
            Move-Item -LiteralPath $mcpDir -Destination $bak -Force
            Register-PerplRollback -Undo {
                param($target, $backup)
                if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Recurse -Force }
                if ($backup -and (Test-Path -LiteralPath $backup)) { Move-Item -LiteralPath $backup -Destination $target -Force }
            } -UndoArgs @($mcpDir, $bak)
            $mcpState = 'replaced'
        }
    }
    if ($mcpState -ne 'present') {
        $nodeEntry = $m.manifest.entries.node
        Assert-PerplManifestEntry -Entry $nodeEntry -Name 'node'
        $nodeExe = Join-Path $root ('releases\node\' + [string]$nodeEntry.dist + '\node.exe')
        if (-not (Test-Path -LiteralPath $nodeExe)) {
            throw "node is absent: $nodeExe. Module 03 provisions it; this is a step order fault, not a reason to skip."
        }
        $r = Install-PerplNpmTree -NodeExe $nodeExe -Prefix $mcpDir -Package ([string]$mcpEntry.npm_package) -Version ([string]$mcpEntry.version) -Integrity ([string]$mcpEntry.npm_integrity) -MarkerPath $mcpIndex -WorkingDirectory $root
        $result.opencode_mcp_state = $mcpState
        $result.opencode_mcp_tarball = $r.tarball
    } else {
        $result.opencode_mcp_state = $mcpState
    }

    # 2) Runtime parts the wrapper starts, with their full paths.
    $proxy = Join-Path $root 'releases\mcp-proxy-venv\Scripts\mcp-proxy.exe'
    if (-not (Test-Path -LiteralPath $proxy)) {
        throw "bridge runtime part is absent: $proxy. The wrapper bin\start-mcp-bridge.cmd starts it, and step 2 of this module installs it at place from the pinned input of the manifest, so the step stops with the file instead of starting a service that cannot start."
    }
    $mcpIndex = Join-Path $root 'releases\opencode-mcp\node_modules\opencode-mcp\dist\index.js'
    if (-not (Test-Path -LiteralPath $mcpIndex)) {
        throw "bridge runtime part is absent: $mcpIndex. The wrapper bin\start-mcp-bridge.cmd starts it, and step 3 of this module installs it at place from the pinned input of the manifest, so the step stops with the file instead of starting a service that cannot start."
    }
    $result.mcp_proxy = $proxy
    $result.opencode_mcp = $mcpIndex

    # 4) Start order: the bridge talks to the engine on OPENCODE_BASE_URL, so the
    #    engine has to be running first. A missing or stopped engine is a step
    #    order fault named as such.
    $eng = Get-Service -Name 'perpl-engine' -ErrorAction SilentlyContinue
    if (-not $eng) { throw 'perpl-engine is absent: the bridge starts after the engine, which serves OPENCODE_BASE_URL 127.0.0.1:4096 (design section 4 item 10)' }
    if ($eng.Status -ne 'Running') { throw "perpl-engine is $($eng.Status): the bridge starts after the engine (design section 4 item 10)" }
    $result.engine = $eng.Status.ToString()

    # 5) The service in the live shape: cmd.exe, the wrapper, restart on exit,
    #    logs under logs\. Install-PerplCmdService is defined by module 08 and
    #    dot-sourced into the same scope, so one implementation covers both.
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
    $arguments = '/c ' + $wrapper
    $r = Install-PerplCmdService -NssmPath $nssm -ServiceName $name -Arguments $arguments -AppDirectory $root -Account $acct -StdoutLog (Join-Path $logDir 'nssm-bridge.out.log') -StderrLog (Join-Path $logDir 'nssm-bridge.err.log')
    $result.service_created = [bool]$r.created

    # 6) Environment: the five profile variables of the live service (read back
    #    from laptop_2 on 29.12.2026, the same values as on perpl-engine) and the
    #    proxy port of the site, which is what makes the wrapper portable
    #    without editing it (design section 4 item 10). The profile path is
    #    resolved from ProfileList by the SID of the vault account, not written
    #    here: defect D9 of the 8r5 cleanup showed a reinstall gives that account
    #    a new SID and a suffixed folder (pplx_svc.FOK-AI by the
    #    perpl_probe.FOK-AI precedent of this node), and a hardcoded path would
    #    keep pointing at the profile of the previous run. The same account as on
    #    perpl-engine: the store and the caches of the stack live in one profile.
    #    An absent record stops the step instead of guessing C:\Users\<name>.
    $vaultSvc = $null
    foreach ($s in @($cfg.services)) { if ([string]$s.name -eq 'AgentSecretsKeychain') { $vaultSvc = $s } }
    if (-not $vaultSvc) { throw 'installer config has no service AgentSecretsKeychain: the profile variables of perpl-bridge point at the profile of its account (design section 4 item 10)' }
    $vaultAccount = [string]$vaultSvc.account
    if ([string]::IsNullOrWhiteSpace($vaultAccount)) { throw 'installer config has no account for AgentSecretsKeychain: the profile variables of perpl-bridge cannot be resolved without it' }
    $profile = Get-PerplProfilePath -Account $vaultAccount
    if ([string]::IsNullOrWhiteSpace($profile)) {
        throw "profile of $vaultAccount is absent in ProfileList: the profile variables of perpl-bridge point at it (design section 4 item 10). The vault step creates that profile before this step; a missing record means it did not, and the installer does not guess with C:\Users\<name> (defect D9)"
    }
    $result.profile = $profile

    # 6a) Права учётки моста на её каталог в профиле хранилища (дефект D10 замечаний
    #     8r6). Набор прав минимальный: Modify на AppData\Local\opencode-mcp профиля
    #     хранилища, по SID учётки моста, наследование вниз (OI)(CI), как в записях узла.
    #     Источник прав — живой laptop_2, снятие преемника 01.01.2027, только чтение.
    #     Каталог создаётся здесь: прав на корень профиля у служебной учётки нет и быть
    #     не должно, поэтому порядок — создать каталог, выдать право, стартовать службу.
    #     Снятие права идёт откатом выдачи (Remove-PerplAclSid по SID) до снятия профиля.
    $mcpData = Join-Path $profile 'AppData\Local\opencode-mcp'
    if (-not (Test-Path -LiteralPath $mcpData)) { $null = New-Item -ItemType Directory -Path $mcpData -Force }
    $bridgeRight = Grant-PerplAclSid -Path $mcpData -Account $acct -Rights 'Modify'
    $result.profile_rights = @($bridgeRight.path + '=' + $bridgeRight.state)

    $vars = @{
        USERPROFILE = $profile
        HOME = $profile
        APPDATA = ($profile + '\AppData\Roaming')
        LOCALAPPDATA = ($profile + '\AppData\Local')
        XDG_CONFIG_HOME = ($profile + '\.config')
    }
    $vars[$portVar] = [string]$port

    # 6a) Proxy auth token: the same bridge secret step 11 puts into the ngrok
    #    policy, read from the node store and given to the service. Without it a
    #    probe without a token gets 406, and the watchdog counts only 200, 401,
    #    403 and 405 as alive, so a healthy bridge would be restarted up to five
    #    times per hour and the watchdog check of step 90 would go red and roll
    #    the whole install back. With the token set the probe gets 401 and the
    #    watchdog stays calm. Report: name and length only, never the value.
    $tokenName = [string]$cfg.secrets.bridge_token
    if ([string]::IsNullOrWhiteSpace($tokenName)) { throw 'installer config has no secrets.bridge_token' }
    $tokenValue = Read-PerplSecretValue -Name $tokenName
    if ([string]::IsNullOrWhiteSpace($tokenValue)) {
        throw ("секрет моста $tokenName отсутствует в хранилище: без него мост отвечает 406 на пробу без токена, а сторож считает живым только 200, 401, 403 и 405, поэтому шаг останавливается")
    }
    $vars['MCP_PROXY_AUTH_TOKEN'] = $tokenValue
    $result.proxy_token_name = $tokenName
    $result.proxy_token_length = $tokenValue.Length

    # 6b) Engine password: opencode-mcp 4.0.0 talks to the external engine under
    #    basic auth, so the bridge needs the same OPENCODE_SERVER_PASSWORD that
    #    step 07 created and the engine carries (audit item 17-2, 30.12.2026).
    #    Without it the bridge starts and every call gets 401 from the engine.
    #    Report: length only, never the value.
    $serverPw = Read-PerplSecretValue -Name 'OPENCODE_SERVER_PASSWORD'
    if ([string]::IsNullOrWhiteSpace([string]$serverPw)) {
        throw 'секрет OPENCODE_SERVER_PASSWORD отсутствует в хранилище: без него мост поднимается, но каждый вызов движка получает 401, поэтому шаг останавливается. Пароль создаёт шаг 07'
    }
    $vars['OPENCODE_SERVER_PASSWORD'] = [string]$serverPw
    $result.server_password_state = 'store'
    $result.server_password_length = ([string]$serverPw).Length
    $result.environment_records = (Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName $name -Variables $vars).total
    $result.proxy_port_env = $portVar
    $result.proxy_port = $port

    # 7) Started, then proven alive with a living HTTP answer on the bridge port.
    $result.started = (Start-PerplService -Name $name -TimeoutSec 240).started
    $probe = 'http://' + $bind + ':' + $port + '/mcp'
    $answer = Wait-PerplHttpAnswer -Url $probe -TimeoutSec 120
    $result.readiness = $probe
    $result.readiness_status = $answer.code
    return $result
}
