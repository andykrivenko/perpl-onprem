#requires -Version 5.1
<#
perpl-ngrok-fok.ps1

Purpose: publish WinRM (TCP 5985) of THIS server through an ngrok TCP tunnel, so the
operator laptop can reach it from outside the hosting NAT.

Owner action: one only. Run this file in an elevated PowerShell console on this server.
It asks for the ngrok authtoken, and for a GitHub token with contents write on the
andykrivenko repo perpl-onprem unless one was passed as -GitHubToken. The ngrok binary
is fetched from equinox, or from the stack repository copy if equinox is unreachable.
It reports RESULT OK or RESULT FAIL at the end.

Security note: the tunnel endpoint is reachable from the internet. The only protection
is WinRM authentication of the account the client uses. Nothing else guards the port.

Secrets: tokens are never written to files and never printed. The ngrok authtoken is
kept in the machine environment so the agent can start after reboot.
#>

param(
    [string]$GitHubToken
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
if (-not (Test-Path -LiteralPath $base)) { New-Item -ItemType Directory -Path $base -Force | Out-Null }
if (-not (Test-Path -LiteralPath $exe)) {
    $zip = Join-Path $env:TEMP 'ngrok-v3-stable-windows-amd64.zip'
    Say 'downloading ngrok'
    $dlOk = $false
    try {
        Invoke-WebRequest -Uri 'https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-windows-amd64.zip' -OutFile $zip -UseBasicParsing -TimeoutSec 60
        $dlOk = $true
    } catch {
        Say ('equinox download failed: ' + $_.Exception.Message)
    }
    if (-not $dlOk) {
        Say 'falling back to the stack repository copy'
        if ([string]::IsNullOrWhiteSpace($GitHubToken)) { Fail 'direct download failed and no GitHub token was given: rerun the command with -GitHubToken' }
        Invoke-WebRequest -Uri 'https://github.com/andykrivenko/perpl-onprem/releases/download/binaries-v1/ngrok-v3-stable-windows-amd64.zip' -Headers @{Authorization=('Bearer ' + $GitHubToken)} -OutFile $zip -UseBasicParsing
    }
    $expectedSha256 = 'B0D75FEDE4C1FA52BFE0B258B7D86ED0A950D3579F5F4BC9D920FEE7A6CB0FF7'
    $actualSha256 = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
    if ($actualSha256 -ne $expectedSha256) { Fail ('ngrok archive sha256 mismatch: expected ' + $expectedSha256 + ' got ' + $actualSha256) }
    Expand-Archive -LiteralPath $zip -DestinationPath $base -Force
    if (-not (Test-Path -LiteralPath $exe)) { Fail 'ngrok.exe missing after unpack' }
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
