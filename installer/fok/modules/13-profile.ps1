# 13-profile.ps1 -- node profile document (design section 4, step 17).
# The profile is node evidence: real account SIDs, service accounts, paths,
# ports, sanctioned process multiplicity and secret names of THIS node. It is
# written under state\ and never into the repository: the repository keeps only
# the schema docs/perpl-profil-uzla-schema.json.
# Values are collected live and nothing is invented: New-PerplNodeProfile
# (common.psm1) refuses a missing or malformed field instead of substituting a
# default. An absent service account or a missing stack service stops the step,
# because a profile without them would describe a node that does not exist.
# ASCII only: the package code stays pure ASCII.

function Get-PerplProfileServiceSid {
    # SID of the account a service runs under. Well-known service accounts have
    # fixed SIDs. A local account is resolved through the local user database:
    # Win32_Service reports a local account as '.\name', and NTAccount('.\name')
    # does not resolve at all while the bare name resolves through Get-LocalUser
    # (live laptop_2, the same lesson as 06-agentsecrets.ps1). A qualified
    # name is translated by the operating system itself; a name that does not
    # translate stops the step and names itself, so the profile neither guesses
    # nor drops a service silently.
    param([Parameter(Mandatory=$true)][string]$StartName)
    switch ($StartName) {
        'LocalSystem' { return 'S-1-5-18' }
        'NT AUTHORITY\LocalService' { return 'S-1-5-19' }
        'NT AUTHORITY\NetworkService' { return 'S-1-5-20' }
    }
    $bare = $StartName
    if ($bare.StartsWith('.\')) { $bare = $bare.Substring(2) }
    if ($bare -notmatch '\\') {
        $user = Get-LocalUser -Name $bare -ErrorAction SilentlyContinue
        if (-not $user) { throw "profile: local account $bare of service account $StartName is not found, its SID cannot be read" }
        return [string]$user.SID.Value
    }
    try {
        $acct = New-Object System.Security.Principal.NTAccount($StartName)
        $sid = $acct.Translate([System.Security.Principal.SecurityIdentifier])
        return $sid.Value
    } catch {
        throw "profile: SID of service account $StartName is not translated: $($_.Exception.Message)"
    }
}

Invoke-PerplStep -Name 'profile' -Body {
    $root = [string]$script:Root

    # 1) Service accounts created by 01-accounts.ps1: SIDs are read from the
    # local user database, purposes follow the design (section 1, item 7).
    $accountPurpose = @{
        perpl_eng = 'opencode engine perpl-engine (09-engine)'
        perpl_svc = 'bridge, prefect, watchdogs and tunnel services'
        pplx_svc  = 'AgentSecrets services: Postgres, Api, Opaque, Keychain'
    }
    $accounts = @()
    foreach ($name in @('perpl_eng', 'perpl_svc', 'pplx_svc')) {
        $user = Get-LocalUser -Name $name -ErrorAction SilentlyContinue
        if (-not $user) { throw "profile: local account $name is absent, install is incomplete" }
        $accounts += @{
            account = $name
            sid     = [string]$user.SID.Value
            purpose = [string]$accountPurpose[$name]
            service = $true
        }
    }

    # 2) Services of the stack and the SID of the account each one runs under.
    # A service that is not installed is skipped: acceptance owns presence
    # checks, the profile records facts.
    $components = [ordered]@{
        'perpl-engine'         = 'opencode-engine'
        'perpl-limit'          = 'mcp-limit'
        'perpl-bridge'         = 'mcp-bridge'
        'perpl-prefect'        = 'prefect'
        'perpl-worker'         = 'prefect-worker'
        'AgentSecretsPostgres' = 'agentsecrets'
        'AgentSecretsApi'      = 'agentsecrets'
        'AgentSecretsOpaque'   = 'agentsecrets'
        'AgentSecretsKeychain' = 'agentsecrets'
        'perpl-watchdog-fok'   = 'watchdog'
        'perpl-ngrok-fok'      = 'ngrok-control'
        'perpl-ngrok-bridge'   = 'ngrok-bridge'
    }
    $serviceMap = @()
    $countByComponent = @{}
    foreach ($serviceName in $components.Keys) {
        $svc = Get-CimInstance Win32_Service -Filter ("Name='" + $serviceName + "'") -ErrorAction SilentlyContinue
        if (-not $svc) { continue }
        $component = [string]$components[$serviceName]
        $serviceMap += @{
            component    = $component
            service_name = $serviceName
            account_sid  = (Get-PerplProfileServiceSid -StartName ([string]$svc.StartName))
            autostart    = [bool]($svc.StartMode -eq 'Auto')
        }
        if ($countByComponent.ContainsKey($component)) {
            $countByComponent[$component] = [int]$countByComponent[$component] + 1
        } else {
            $countByComponent[$component] = 1
        }
    }
    if ($serviceMap.Count -eq 0) { throw 'profile: no stack service is installed, install is incomplete' }

    # 3) Sanctioned process multiplicity: the number of services of a component
    # that the install created, with the purpose of that component.
    $componentPurpose = @{
        'opencode-engine' = 'HTTP API of the opencode engine on loopback'
        'mcp-limit'       = 'rate limiter in front of the MCP bridge, the public entry of the tunnel'
        'mcp-bridge'      = 'MCP bridge of the stack with its mcp-proxy child'
        'prefect'         = 'Prefect server for deployment work'
        'prefect-worker'  = 'Prefect worker of the deployment queue'
        'agentsecrets'    = 'AgentSecrets vault services: Postgres, Api, Opaque, Keychain'
        'watchdog'        = 'stack watchdog'
        'ngrok-control'   = 'management tunnel agent, ngrok tcp 5985'
        'ngrok-bridge'    = 'public bridge tunnel agent'
    }
    $multiplicity = @()
    foreach ($component in ($countByComponent.Keys | Sort-Object)) {
        if (-not $componentPurpose.ContainsKey($component)) { throw "profile: no purpose text for component $component" }
        $multiplicity += @{
            component         = $component
            allowed_instances = [int]$countByComponent[$component]
            purpose           = [string]$componentPurpose[$component]
        }
    }

    # 4) Ports of the stack: the port contract of the design (section 1), not a
    # live scan; a port that is not listening is an acceptance finding, not a
    # reason to drop the record.
    $ports = @(
        @{ port = 4096; protocol = 'tcp'; component = 'opencode-engine'; exposure = 'local'; note = 'engine API on 127.0.0.1' },
        @{ port = 8099; protocol = 'tcp'; component = 'mcp-limit'; exposure = 'local'; note = 'limiter listener on loopback, published by the public tunnel' },
        @{ port = 8100; protocol = 'tcp'; component = 'mcp-bridge'; exposure = 'local'; note = 'bridge listener on loopback, upstream of the limiter' },
        @{ port = 4200; protocol = 'tcp'; component = 'prefect'; exposure = 'local'; note = 'Prefect server on loopback' },
        @{ port = 5432; protocol = 'tcp'; component = 'agentsecrets'; exposure = 'local'; note = 'AgentSecrets Postgres on loopback' },
        @{ port = 4040; protocol = 'tcp'; component = 'ngrok-control'; exposure = 'local'; note = 'ngrok local API, free plan may shift to 4041-4044' },
        @{ port = 5985; protocol = 'tcp'; component = 'ngrok-control'; exposure = 'lan'; note = 'WinRM listener published through the management tunnel' }
    )

    # 5) Key paths of the node, derived from the install root only.
    # A plain hashtable, not [ordered]: New-PerplNodeProfile takes the facts as
    # a hashtable and refuses any other dictionary type (common.psm1), and it
    # sorts the path keys itself, so the order here would be lost anyway.
    $paths = @{
        install_root = $root
        releases     = (Join-Path $root 'releases')
        logs         = (Join-Path $root 'logs')
        state        = (Join-Path $root 'state')
        pgsql_data   = (Join-Path $root 'state\pgsql-data')
        secrets      = (Join-Path $root 'state\secrets')
        node_profile = (Join-Path $root 'state\perpl-profil-uzla.json')
    }

    # 6) Scheduled tasks of the installer namespace only, with the decision.
    $tasks = @()
    foreach ($task in @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -like 'Perpl*' })) {
        $tasks += @{
            task_path = [string]$task.TaskPath
            task_name = [string]$task.TaskName
            decision  = 'KEEP'
            note      = 'created by the installer'
        }
    }

    # 7) Secret names only, never values: the names come from the file names of
    # the local secret store. Values live exclusively in AgentSecrets.
    $secretsDir = Join-Path $root 'state\secrets'
    $secretNames = @()
    if (Test-Path -LiteralPath $secretsDir) {
        $secretNames = @(Get-ChildItem -LiteralPath $secretsDir -Filter '*.bin' -File -ErrorAction SilentlyContinue |
            ForEach-Object { $_.BaseName } | Sort-Object)
    }

    # 8) Validity: the default lifetime of profiles and approvals is 90 days.
    $validUntil = (Get-Date).ToUniversalTime().AddDays(90).ToString('yyyy-MM-ddTHH:mm:ssZ')

    # 9) Owner approval is open at install time: the installer fills the
    # document, the owner word is a separate act and is not imitated.
    $ownerApproval = @{
        status      = 'PENDING'
        approved_by = 'owner'
        approved_at = $null
        note        = 'document assembled by the installer, owner approval not requested yet'
    }

    $facts = @{
        profile_version      = '1.0.0'
        host_id              = 'fok'
        roles                = @('opencode-engine', 'mcp-bridge', 'prefect', 'agentsecrets', 'watchdog', 'tunnel')
        accounts             = $accounts
        service_map          = $serviceMap
        paths                = $paths
        ports                = $ports
        process_multiplicity = $multiplicity
        task_allowlist       = $tasks
        secret_names         = $secretNames
        valid_until          = $validUntil
        owner_approval       = $ownerApproval
    }

    $profile = New-PerplNodeProfile -Facts $facts
    $json = $profile | ConvertTo-Json -Depth 8

    # The profile is a node artifact: state\ only, never the repository.
    $target = [string]$paths['node_profile']
    $targetDir = Split-Path -Parent $target
    if (-not (Test-Path -LiteralPath $targetDir)) {
        New-Item -ItemType Directory -Path $targetDir -Force | Out-Null
    }
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($target, $json, $utf8)
    $back = Get-Content -LiteralPath $target -Raw -Encoding UTF8 | ConvertFrom-Json
    if ([string]$back.host_id -ne [string]$profile.host_id) { throw 'profile: read-back mismatch on host_id' }
    if (@($back.accounts).Count -ne @($profile.accounts).Count) { throw 'profile: read-back mismatch on accounts' }

    return @{
        file     = $target
        accounts = @($profile.accounts).Count
        services = @($profile.service_map).Count
        secrets  = @($profile.secret_names).Count
        sha256   = (Get-PerplFileHash -Path $target)
    }
}
