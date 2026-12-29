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
# own environment at install time, set by module 08.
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
    $result = @{}

    # 1) Prefect auth string: internal loopback secret, generated once and reused.
    $authName = 'PREFECT_SERVER_API_AUTH_STRING'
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
    # Kept in process memory only, for module 08 to place into service env.
    $script:PerplPrefectAuth = $auth

    # 2) Service account passwords from step 01. Step 01 resets them on every
    # run, so the store is updated unconditionally to stay in sync.
    $accountSecrets = @{
        'perpl_eng' = 'PERPL_ENG_PASSWORD'
        'perpl_svc' = 'PERPL_SVC_PASSWORD'
        'pplx_svc'  = 'PPLX_SVC_PASSWORD'
    }
    $storedAccounts = @()
    if ($script:PerplAccounts) {
        foreach ($acct in $accountSecrets.Keys) {
            if ($script:PerplAccounts.ContainsKey($acct)) {
                $pw = $script:PerplAccounts[$acct]
                if ($pw) {
                    Write-PerplSecretValue -Name $accountSecrets[$acct] -Value $pw | Out-Null
                    $storedAccounts += $acct
                }
            }
        }
    }
    $result.account_secrets = $storedAccounts

    # 3) Presence report: names and lengths only, never values.
    $names = @($authName, 'PERPL_ENG_PASSWORD', 'PERPL_SVC_PASSWORD', 'PPLX_SVC_PASSWORD')
    $present = @()
    foreach ($n in $names) {
        $v = Read-PerplSecretValue -Name $n
        if ($v) { $present += ($n + ':' + $v.Length) }
    }
    $result.present = $present
    return $result
}
