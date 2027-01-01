#requires -Version 5.1
<#
perpl-ngrok-fok.ps1

Purpose: publish WinRM (TCP 5985) of THIS server through an ngrok TCP tunnel, so the
operator laptop can reach it from outside the hosting NAT.

Owner action: one only. Run this file in an elevated PowerShell console on this server.
It asks for the ngrok authtoken, and for a GitHub token with contents write on the
andykrivenko repo perpl-onprem unless one was passed as -GitHubToken. The ngrok binary
is fetched by the pin of releases/manifest.json: the versioned vendor archive first, the
stack repository copy second, and the copy must carry an asset of the same pinned version.
It reports RESULT OK or RESULT FAIL at the end.

Security note: the tunnel endpoint is reachable from the internet. The only protection
is WinRM authentication of the account the client uses. Nothing else guards the port.

Secrets: tokens are never written to files and never printed. The ngrok authtoken is
kept in the machine environment so the agent can start after reboot.
#>

param(
    [string]$GitHubToken,
    # The pin lives in the release manifest, not in this file. The address is the raw
    # file of the same repository: the operator runs this script on the server, where
    # no checkout of the stack exists, and the manifest is the single source of the
    # pinned ngrok version for both the installer and this channel.
    [string]$ManifestUrl = 'https://raw.githubusercontent.com/andykrivenko/perpl-onprem/main/releases/manifest.json'
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

function Say([string]$m) { Write-Output ('NGROK ' + $m) }
function Fail([string]$m) { Write-Output ('RESULT FAIL ' + $m); exit 1 }

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Fail 'run in an elevated console'
}

$base = 'C:\Perpl_onprem\ngrok'
$exe = Join-Path $base 'ngrok.exe'
$taskName = 'perpl-ngrok-fok'
$ruleName = 'WinRM via ngrok'
$repo = 'andykrivenko/perpl-onprem'
Say ('start ' + (Get-Date).ToString('s') + ' host=' + $env:COMPUTERNAME)

# --- 1. local WinRM listener must exist before a tunnel makes sense ----------
$listener = Get-NetTCPConnection -LocalPort 5985 -State Listen -ErrorAction SilentlyContinue
if (-not $listener) { Fail 'nothing listens on 5985, enable WinRM first' }
Say 'listener 5985 present'

# --- 2. ngrok binary ---------------------------------------------------------
# The pin has exactly one source: releases/manifest.json. Its ngrok entry is locked
# to a version and carries the versioned vendor archive URL with that archive size
# and sha256, plus the size and sha256 of ngrok.exe inside it. The old form of this
# file downloaded the floating stable address and checked it against a hash written
# into the script: on 01.01.2027 that stable archive was 12326476 bytes, sha256
# B0D75FED..., and carried ngrok.exe 32714056 / 4B1A4BDC..., which is the 3.39.17
# build, while the manifest is locked to 3.39.11 - archive 12257844 bytes, sha256
# 699BBF19..., ngrok.exe 33274696 / D339BCBD... A hash of a floating artifact proves
# only that today's floating artifact was fetched, so the node could end up with a
# version other than the one the installer pins. Therefore no archive hash is kept in
# this file: the pin is read from the manifest, and without the manifest the script
# refuses instead of installing whatever the address returns.
function Get-PerplNgrokPin {
    param([Parameter(Mandatory=$true)][string]$ManifestUrl)
    try { $manifest = Invoke-RestMethod -Uri $ManifestUrl -UseBasicParsing -TimeoutSec 60 }
    catch { Fail ('pin source unreachable: ' + $ManifestUrl + ' ' + $_.Exception.Message) }
    $entry = $null
    if ($manifest -and $manifest.entries) { $entry = $manifest.entries.ngrok }
    if (-not $entry) { Fail ('pin source has no ngrok entry: ' + $ManifestUrl) }
    if ([string]$entry.version_status -ne 'locked') { Fail ('ngrok entry is not locked: ' + [string]$entry.version_status) }
    foreach ($f in @('version', 'archive_url', 'archive_size_bytes', 'archive_sha256', 'size_bytes', 'sha256')) {
        if (-not $entry.$f) { Fail ('ngrok pin has no ' + $f) }
    }
    return @{
        version        = [string]$entry.version
        archive_url    = [string]$entry.archive_url
        archive_size   = [long]$entry.archive_size_bytes
        archive_sha256 = ([string]$entry.archive_sha256).ToUpperInvariant()
        exe_size       = [long]$entry.size_bytes
        exe_sha256     = ([string]$entry.sha256).ToUpperInvariant()
    }
}

function Assert-PerplNgrokFile {
    # Size and hash are checked together: size alone passes a file of the right length
    # with other bytes, hash alone hides that the pinned size is not what arrived.
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [Parameter(Mandatory=$true)][long]$Size,
        [Parameter(Mandatory=$true)][string]$Sha256,
        [Parameter(Mandatory=$true)][string]$What
    )
    $len = (Get-Item -LiteralPath $Path).Length
    if ($len -ne $Size) { Fail ($What + ' size mismatch: pin ' + $Size + ' got ' + $len) }
    $hash = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToUpperInvariant()
    if ($hash -ne $Sha256) { Fail ($What + ' sha256 mismatch: pin ' + $Sha256 + ' got ' + $hash) }
}

function Get-PerplNgrokArchive {
    # The vendor versioned archive is the first source and the stack repository release
    # is the fallback, but the fallback must carry the same pin: its asset name is built
    # from the pinned version, never from the floating stable name. The release
    # binaries-v1 holds ngrok-v3-stable-windows-amd64.zip with sha256 B0D75FED..., the
    # floating artifact this file used to trust, and has no asset for the pinned
    # version, so that fallback cannot prove the pin and says so instead of installing it.
    param(
        [Parameter(Mandatory=$true)]$Pin,
        [string]$GitHubToken,
        [Parameter(Mandatory=$true)][string]$Zip
    )
    Remove-Item -LiteralPath $Zip -Force -ErrorAction SilentlyContinue
    try {
        Say ('downloading ' + $Pin.archive_url)
        Invoke-WebRequest -Uri $Pin.archive_url -OutFile $Zip -UseBasicParsing -TimeoutSec 300
    } catch {
        Say ('vendor download failed: ' + $_.Exception.Message)
    }
    if (Test-Path -LiteralPath $Zip) {
        Assert-PerplNgrokFile -Path $Zip -Size $Pin.archive_size -Sha256 $Pin.archive_sha256 -What 'ngrok archive'
        return
    }
    Say 'falling back to the stack repository copy'
    $asset = 'ngrok-v3-' + $Pin.version + '-windows-amd64.zip'
    $url = 'https://github.com/andykrivenko/perpl-onprem/releases/download/binaries-v1/' + $asset
    $headers = @{}
    if (-not [string]::IsNullOrWhiteSpace($GitHubToken)) { $headers['Authorization'] = 'Bearer ' + $GitHubToken }
    try {
        Invoke-WebRequest -Uri $url -Headers $headers -OutFile $Zip -UseBasicParsing -TimeoutSec 300
    } catch {
        Fail ('fallback asset ' + $asset + ' not available: ' + $_.Exception.Message +
            ' The floating asset ngrok-v3-stable-windows-amd64.zip is not a pin: it carries whatever build the vendor serves today and its sha256 does not match the locked version. Publishing the versioned asset ' + $asset + ' needs a decision from the architect; until then the pinned ngrok cannot be installed from the repository copy.')
    }
    Assert-PerplNgrokFile -Path $Zip -Size $Pin.archive_size -Sha256 $Pin.archive_sha256 -What ('fallback asset ' + $asset)
}

if (-not (Test-Path -LiteralPath $base)) { New-Item -ItemType Directory -Path $base -Force | Out-Null }
if (-not (Test-Path -LiteralPath $exe)) {
    $zip = Join-Path $env:TEMP 'ngrok-v3-windows-amd64.zip'
    $pin = Get-PerplNgrokPin -ManifestUrl $ManifestUrl
    Say ('pin ngrok ' + $pin.version + ' archive ' + $pin.archive_size + ' ' + $pin.archive_sha256)
    Get-PerplNgrokArchive -Pin $pin -GitHubToken $GitHubToken -Zip $zip
    Expand-Archive -LiteralPath $zip -DestinationPath $base -Force
    if (-not (Test-Path -LiteralPath $exe)) { Fail 'ngrok.exe missing after unpack' }
    Assert-PerplNgrokFile -Path $exe -Size $pin.exe_size -Sha256 $pin.exe_sha256 -What 'ngrok.exe'
}
$sig = Get-AuthenticodeSignature -LiteralPath $exe
if ($sig.Status -ne 'Valid') { Fail ('ngrok signature ' + $sig.Status) }
$ver = (& $exe version 2>&1 | Select-Object -First 1)
Say ('binary ok ' + $ver)

# --- 3. authtoken: prompt once, keep in machine environment ------------------
$secure = Read-Host -AsSecureString 'ngrok authtoken'
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
$token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
[Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
if ([string]::IsNullOrWhiteSpace($token)) { Fail 'empty authtoken' }
[Environment]::SetEnvironmentVariable('NGROK_AUTHTOKEN', $token, 'Machine')
$env:NGROK_AUTHTOKEN = $token
Say 'authtoken stored in machine environment'

# --- 4. autostart task with the agent as the only process --------------------
$action = New-ScheduledTaskAction -Execute $exe -Argument 'tcp 5985'
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
}
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings `
    -User 'SYSTEM' -RunLevel Highest -Description 'perpl: ngrok tcp 5985 for WinRM' | Out-Null
Start-ScheduledTask -TaskName $taskName
Say ('task ' + $taskName + ' registered and started')

# --- 5. firewall: the tunnel arrives from ngrok servers, source is not fixed -
$fw = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
if ($fw) {
    Set-NetFirewallRule -DisplayName $ruleName -Enabled True -Action Allow -Profile Any
    Set-NetFirewallAddressFilter -AssociatedNetFirewallRule $fw -RemoteAddress Any
} else {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort 5985 `
        -Action Allow -RemoteAddress Any -Profile Any `
        -Description 'perpl: WinRM reachable through ngrok tunnel, protection is WinRM authentication only' | Out-Null
}
Say ('firewall rule ' + $ruleName + ' allows 5985 from any source')

# --- 6. wait for the public endpoint from the local api ---------------------
$api = 'http://127.0.0.1:4040/api/tunnels'
$endpoint = $null
for ($i = 1; $i -le 30; $i++) {
    Start-Sleep -Seconds 2
    try {
        $json = Invoke-RestMethod -Uri $api -TimeoutSec 5
        $tun = $json.tunnels | Where-Object { $_.proto -eq 'tcp' } | Select-Object -First 1
        if ($tun -and $tun.public_url) { $endpoint = ($tun.public_url -replace '^tcp://', ''); break }
    } catch { }
}
if (-not $endpoint) { Fail 'no tcp tunnel on 127.0.0.1:4040, check ngrok authtoken' }
Say ('public endpoint ' + $endpoint)

# --- 7. publish the endpoint into the private stack repository --------------
$gh = $GitHubToken
if ([string]::IsNullOrWhiteSpace($gh)) {
    $ghSecure = Read-Host -AsSecureString 'GitHub token (contents write)'
    $ghBstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($ghSecure)
    $gh = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ghBstr)
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ghBstr)
}
if ([string]::IsNullOrWhiteSpace($gh)) { Fail 'empty GitHub token' }

$path = 'state/ops/fok-ngrok-endpoint.txt'
$url = 'https://api.github.com/repos/' + $repo + '/contents/' + $path
$headers = @{
    Authorization          = 'Bearer ' + $gh
    Accept                 = 'application/vnd.github+json'
    'X-GitHub-Api-Version' = '2022-11-28'
    'User-Agent'           = 'perpl-fok-ngrok'
}
$sha = $null
try { $cur = Invoke-RestMethod -Uri ($url + '?ref=main') -Headers $headers -Method Get -TimeoutSec 20; $sha = $cur.sha } catch { }
$stamp = (Get-Date).ToUniversalTime().ToString('s') + 'Z'
$content = 'endpoint=' + $endpoint + "`n" + 'updated=' + $stamp + "`n"
$body = @{
    message = 'fok ngrok endpoint ' + $stamp
    content = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($content))
    branch  = 'main'
}
if ($sha) { $body['sha'] = $sha }
try {
    Invoke-RestMethod -Uri $url -Headers $headers -Method Put -Body ($body | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 30 | Out-Null
} catch {
    $gh = $null
    Fail ('github publish ' + $_.Exception.Message)
}
$gh = $null
$token = $null
Say ('published ' + $path + ' on main')

# --- 8. summary -------------------------------------------------------------
$local = Test-NetConnection -ComputerName '127.0.0.1' -Port 5985 -WarningAction SilentlyContinue
Say ('local 5985 tcp=' + $local.TcpTestSucceeded)
Say 'address on the free plan is not reserved: after an agent restart the endpoint may change, then run this file again'
Write-Output ('RESULT OK fok-ngrok endpoint=' + $endpoint)
