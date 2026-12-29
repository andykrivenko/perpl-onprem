# 07-secrets.ps1 -- internal generated secrets for the Perpl_onprem stack.
#
# Scope: values the installer creates itself and never asks the owner for.
# Manual owner input (NGROK_AUTHTOKEN, MCP_BEARER) stays in installer/secrets.py
# and is NOT mixed with this path.
#
# Storage layout is byte-compatible with installer/secrets.py:
#   state\secrets\<NAME>.bin  =  base64( DPAPI blob, current-user scope )
# Both writers use DPAPI without extra entropy, so a value written by this
# module is readable by the python store and the other way round.
#
# The auth string is generated under the installing user (DPAPI current user).
# Services never decrypt the store themselves: they receive the value in their
# own environment at install time, set by this module and by module 08.
#
# This module also installs the AgentSecrets Api side that module 06 leaves out:
# module 06 installs Postgres and Keychain only. Here the Api virtual
# environment releases\as-venv is built from the pinned requirements of the
# sources shipped in the package (a venv is not portable between paths), and the
# AgentSecretsApi and AgentSecretsOpaque services are created with their
# non-secret environment. The Api database role and database, and the start of
# these two services, follow the database decisions recorded in the design.
#
# Report: presence and length only. The value never goes to the journal.

Add-Type -AssemblyName System.Security

function Get-PerplSecretDir {
    $dir = Join-Path $script:Root 'state\secrets'
    if (-not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    return $dir
}

function Get-PerplSecretPath {
    param([Parameter(Mandatory=$true)][string]$Name)
    return (Join-Path (Get-PerplSecretDir) ($Name + '.bin'))
}

function ConvertTo-PerplSecretBlob {
    # Plain text -> base64(DPAPI blob), same bytes as the python store writes.
    param([Parameter(Mandatory=$true)][string]$Value)
    $plain = [System.Text.Encoding]::UTF8.GetBytes($Value)
    $blob = [System.Security.Cryptography.ProtectedData]::Protect(
        $plain, $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
    return [Convert]::ToBase64String($blob)
}

function Read-PerplSecretValue {
    # Returns the plain value or $null. A broken blob is reported, not guessed.
    param([Parameter(Mandatory=$true)][string]$Name)
    $path = Get-PerplSecretPath -Name $Name
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    $b64 = (Get-Content -LiteralPath $path -Raw).Trim()
    if ([string]::IsNullOrWhiteSpace($b64)) { return $null }
    $blob = [Convert]::FromBase64String($b64)
    $plain = [System.Security.Cryptography.ProtectedData]::Unprotect(
        $blob, $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
    return [System.Text.Encoding]::UTF8.GetString($plain)
}

function Write-PerplSecretValue {
    # Writes the value into the store. -KeepExisting never rotates silently.
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [Parameter(Mandatory=$true)][string]$Value,
        [switch]$KeepExisting
    )
    $path = Get-PerplSecretPath -Name $Name
    if ($KeepExisting -and (Test-Path -LiteralPath $path)) {
        $current = Read-PerplSecretValue -Name $Name
        if ($current) { return $false }
    }
    $b64 = ConvertTo-PerplSecretBlob -Value $Value
    Set-Content -LiteralPath $path -Value $b64 -Encoding ascii -NoNewline
    # read-back: the store returned what we just wrote, byte for byte in memory.
    $back = Read-PerplSecretValue -Name $Name
    if ($back -cne $Value) { throw "secret $Name read-back mismatch after write" }
    return $true
}

function New-PerplPrefectAuthString {
    # Node format: ASCII, login and colon inside, length 42 (6 + 36 hex chars).
    $bytes = New-Object byte[] 18
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $hex = -join ($bytes | ForEach-Object { $_.ToString('x2') })
    $value = 'admin:' + $hex
    if ($value.Length -ne 42) { throw "auth string length $($value.Length), expected 42" }
    return $value
}

Invoke-PerplStep -Name 'secrets' -Body {
    $root = $script:Root
    $result = @{}

    # 1) Prefect auth strings: internal loopback credentials, generated once and
    #    reused. Prefect reads two settings: PREFECT_SERVER_API_AUTH_STRING on the
    #    process that holds the server and PREFECT_API_AUTH_STRING on every client
    #    process. Basic authentication only works while both carry the same
    #    admin:pass value, so one value is generated here and stored under both
    #    names: the wrapper injects the whole vault into every service, and the
    #    server and its clients each pick the name that belongs to them.
    $authName = 'PREFECT_SERVER_API_AUTH_STRING'
    $clientAuthName = 'PREFECT_API_AUTH_STRING'
    $existing = Read-PerplSecretValue -Name $authName
    if ($existing) {
        $auth = $existing
        $result.prefect_auth = 'reused'
    } else {
        $auth = New-PerplPrefectAuthString
        Write-PerplSecretValue -Name $authName -Value $auth | Out-Null
        $result.prefect_auth = 'generated'
    }
    if (-not ($auth -cmatch '^[\x20-\x7E]+$')) { throw 'auth string is not ASCII' }
    $result.prefect_auth_length = $auth.Length
    $clientAuth = Read-PerplSecretValue -Name $clientAuthName
    if (-not $clientAuth) {
        Write-PerplSecretValue -Name $clientAuthName -Value $auth | Out-Null
        $result.prefect_client_auth = 'generated'
    } elseif ($clientAuth -cne $auth) {
        # A different client string would answer 401 to every call. Rotating it
        # silently is forbidden, so this stops and names the conflict instead.
        throw 'prefect auth strings differ: PREFECT_API_AUTH_STRING does not match PREFECT_SERVER_API_AUTH_STRING. Silent rotation is forbidden; resolve by hand.'
    } else {
        $result.prefect_client_auth = 'reused'
    }
    $clientBack = Read-PerplSecretValue -Name $clientAuthName
    if ($clientBack -cne $auth) { throw 'prefect auth strings read-back mismatch after write' }
    # Kept in process memory only, never printed and never written to files.
    $script:PerplPrefectAuth = $auth

    # 2) Service account passwords from step 01. Step 01 resets them on every
    # run, so the store is updated unconditionally to stay in sync.
    $accountSecrets = @{
        'perpl_eng' = 'PERPL_ENG_PASSWORD'
        'perpl_svc' = 'PERPL_SVC_PASSWORD'
        'pplx_svc'  = 'PPLX_SVC_PASSWORD'
    }
    $storedAccounts = @()
    foreach ($acct in $accountSecrets.Keys) {
        # Read-only access to the single registry of common.psm1: this step
        # transfers passwords that step 01 created, it never rotates them.
        $pw = Get-PerplKnownAccountPassword -Name $acct
        if ($pw) {
            Write-PerplSecretValue -Name $accountSecrets[$acct] -Value $pw | Out-Null
            $storedAccounts += $acct
        }
    }
    $result.account_secrets = $storedAccounts

    # 3) Presence report: names and lengths only, never values.
    $names = @($authName, $clientAuthName, 'PERPL_ENG_PASSWORD', 'PERPL_SVC_PASSWORD', 'PPLX_SVC_PASSWORD')
    $present = @()
    foreach ($n in $names) {
        $v = Read-PerplSecretValue -Name $n
        if ($v) { $present += ($n + ':' + $v.Length) }
    }
    $result.present = $present

    # 4) Api sources and virtual environment. The sources travel in the package
    # as an inventoried catalog; the venv is built here from their pinned
    # requirements with the base interpreter of module 02.
    $apiSrc = Join-Path $root 'releases\as-server-src\agentsecrets-server-main'
    if (-not (Test-Path -LiteralPath $apiSrc)) {
        throw "AgentSecretsApi application directory is absent: $apiSrc. This module creates the Api service, so the sources must be in the package."
    }
    $requirements = Join-Path $apiSrc 'requirements.txt'
    if (-not (Test-Path -LiteralPath $requirements)) {
        throw "API sources have no requirements.txt: $requirements"
    }
    $apiVenv = Join-Path $root 'releases\as-venv'
    $apiUvicorn = Join-Path $apiVenv 'Scripts\uvicorn.exe'
    if (Test-Path -LiteralPath $apiUvicorn) {
        $result.api_venv = 'present'
    } else {
        $basePy = Join-Path $root 'releases\python\python.exe'
        if (-not (Test-Path -LiteralPath $basePy)) {
            throw "base interpreter is absent: $basePy. Module 02 provisions releases\python; this is a step order fault, not a reason to skip."
        }
        $null = Invoke-PerplProcess -FilePath $basePy -Arguments ('-m venv "' + $apiVenv + '"') -WorkingDirectory $root -TimeoutSec 900
        $venvPy = Join-Path $apiVenv 'Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $venvPy)) { throw "venv was not created: $venvPy" }
        Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force } } -UndoArgs @($apiVenv)
        $pipArgs = '-m pip install --no-input --disable-pip-version-check --requirement "' + $requirements + '"'
        $null = Invoke-PerplProcess -FilePath $venvPy -Arguments $pipArgs -WorkingDirectory $root -TimeoutSec 3600
        if (-not (Test-Path -LiteralPath $apiUvicorn)) { throw "uvicorn.exe did not appear after pip install: $apiUvicorn" }
        $result.api_venv = 'created'
    }

    # 5) AgentSecretsApi and AgentSecretsOpaque. Their program exists only now,
    # which is why module 06 leaves them out.
    $nssm = Get-PerplNssm -NssmPath (Join-Path $root 'releases\nssm\ssm.exe')
    $targets = @{
        'AgentSecretsApi' = @{ program = $apiUvicorn; dir = $apiSrc }
        'AgentSecretsOpaque' = @{ program = (Join-Path $root 'bin\opaque-sidecar.exe'); dir = $root }
    }
    $created = @{}
    foreach ($n in @('AgentSecretsApi', 'AgentSecretsOpaque')) {
        $svcCfg = $null
        foreach ($s in @($cfg.services)) {
            if ([string]$s.name -eq $n) { $svcCfg = $s }
        }
        if (-not $svcCfg) { throw "installer config has no service $n" }
        if ([string]::IsNullOrWhiteSpace([string]$svcCfg.arguments)) { throw "installer config has no arguments for service $n" }
        $acct = [string]$svcCfg.account
        if ([string]::IsNullOrWhiteSpace($acct)) { throw "installer config has no account for $n" }
        $pw = Get-PerplAccountPassword -Name $acct
        $r = Install-PerplNssmService -NssmPath $nssm -ServiceName $n -Program $targets[$n].program -Arguments ([string]$svcCfg.arguments) -AppDirectory $targets[$n].dir -AppExit 'Restart' -ObjectName (('.\' + $acct)) -ObjectPassword $pw
        $created[$n] = $r.created
    }
    $result.services_created = $created

    # 6) Environment of these two services: literals now, a vault:NAME marker is
    # reported by name only and never set here.
    $envRecords = @{}
    $vaultMarkers = @{}
    foreach ($n in @('AgentSecretsApi', 'AgentSecretsOpaque')) {
        $svcCfg = $null
        foreach ($s in @($cfg.services)) {
            if ([string]$s.name -eq $n) { $svcCfg = $s }
        }
        $literal = @{}
        $pending = @()
        if ($svcCfg -and $svcCfg.environment) {
            foreach ($p in $svcCfg.environment.PSObject.Properties) {
                $value = [string]$p.Value
                if ($value -like 'vault:*') {
                    $pending += ($p.Name + '<-' + $value.Substring(6))
                    continue
                }
                $literal[$p.Name] = $value
            }
        }
        if ($literal.Count -gt 0) {
            $set = Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName $n -Variables $literal
            $envRecords[$n] = $set.total
        }
        if ($pending.Count -gt 0) { $vaultMarkers[$n] = $pending }
    }
    $result.environment_records = $envRecords
    $result.vault_markers = $vaultMarkers

    # 7) Start is not part of this step: the Api reads the Api database, so both
    # services start after the database role exists.
    $result.deferred_start = @('AgentSecretsApi', 'AgentSecretsOpaque')
    return $result
}
