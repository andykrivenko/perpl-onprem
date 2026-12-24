<#
.SYNOPSIS
    Perpl_onprem - H2 -> laptop_2 SSH/SFTP connect (server side).
.DESCRIPTION
    Connects to laptop_2 over the ngrok TCP tunnel. Verifies the laptop host key
    fingerprint against a value received from the OWNER via a SEPARATE trusted
    channel BEFORE adding it to a dedicated known_hosts file. Never uses
    StrictHostKeyChecking=no.

    Usage (on H2-BR-SRV):
      powershell -NoProfile -ExecutionPolicy Bypass -File .\server\connect-laptop2.ps1 `
        -TargetHost 0.tcp.ngrok.io -TargetPort <ngrok tcp port> `
        -IdentityFile C:\PPLX_STACK\project\installer-lab\state\laptop2-access-20261219\perpl_laptop2_ed25519 `
        -KnownHostsFile C:\PPLX_STACK\project\installer-lab\state\known_hosts_laptop2 `
        -ExpectedFingerprint "SHA256:..."
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$TargetHost,
    [Parameter(Mandatory = $true)][int]$TargetPort,
    [Parameter(Mandatory = $true)][string]$IdentityFile,
    [Parameter(Mandatory = $true)][string]$ExpectedFingerprint,
    [string]$KnownHostsFile = ".\known_hosts_laptop2",
    [string]$User = "perpl_svc_access"
)

$ErrorActionPreference = 'Stop'

# 1) fetch the host key (no StrictHostKeyChecking anywhere)
$scan = & ssh-keyscan -T 5 -t ed25519 -p $TargetPort $TargetHost 2>$null
if ($LASTEXITCODE -ne 0 -or -not $scan) {
    Write-Error "ssh-keyscan failed for ${TargetHost}:${TargetPort}."
    exit 1
}
$keyLine = ($scan | Where-Object { $_ -notmatch '^#' -and $_ -match 'ssh-ed25519' } | Select-Object -First 1)
if (-not $keyLine) {
    Write-Error "no ed25519 host key returned."
    exit 2
}
$parts = $keyLine.Trim() -split '\s+'
$keyType = $parts[1]
$keyData = $parts[2]

# 2) compute SHA256 fingerprint
$tmp = Join-Path $env:TEMP ("hk_{0}" -f [guid]::NewGuid().ToString('N'))
try {
    "$keyType $keyData" | Set-Content -Path $tmp -Encoding ascii -NoNewline
    $fpLine = (& ssh-keygen -lf $tmp 2>$null) -join ' '
} finally {
    Remove-Item $tmp -Force -ErrorAction SilentlyContinue
}
if ($fpLine -notmatch 'SHA256:([A-Za-z0-9+/=]+)') {
    Write-Error "could not compute fingerprint."
    exit 3
}
$actualFp = 'SHA256:' + $Matches[1]
$expected = $ExpectedFingerprint.Trim()
if ($expected -notmatch '^SHA256:') { $expected = 'SHA256:' + $expected }

# 3) mandatory fingerprint verification via trusted channel
if ($actualFp -ne $expected) {
    Write-Error "HOST KEY MISMATCH: expected $expected got $actualFp. Aborting (fail-closed)."
    exit 4
}
Write-Host "Host key verified: $actualFp"

# 4) add to a dedicated known_hosts (not the default)
$entry = "[$TargetHost]:$TargetPort $keyType $keyData"
$knownDir = Split-Path $KnownHostsFile -Parent
if ($knownDir -and -not (Test-Path $knownDir)) {
    New-Item -ItemType Directory -Force -Path $knownDir | Out-Null
}
if (Test-Path $KnownHostsFile) {
    $existing = Get-Content $KnownHostsFile
    if ($existing -notcontains $entry) {
        Add-Content -Path $KnownHostsFile -Value $entry -Encoding ascii
    }
} else {
    Set-Content -Path $KnownHostsFile -Value $entry -Encoding ascii
}

# 5) connect (strict host key checking against the dedicated file)
& ssh -i $IdentityFile -p $TargetPort -o "UserKnownHostsFile=$KnownHostsFile" `
    -o "StrictHostKeyChecking=yes" -o "IdentitiesOnly=yes" "$User@$TargetHost"
