#requires -Version 5.1
param(
    [string]$InstallerPath = 'C:\temp\VanyaVPN.exe',
    [switch]$SkipChannel
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }
function Say([string]$m) { Write-Output ('VANYA ' + $m) }
function Fail([string]$m) { Write-Output ('RESULT FAIL ' + $m); exit 1 }
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { Fail 'run in an elevated console' }
Say ('start ' + (Get-Date).ToString('s') + ' host=' + $env:COMPUTERNAME)

# --- 1. protect remote access routes before the VPN takes the default route
$gw = (Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object RouteMetric | Select-Object -First 1).NextHop
if (-not $gw) { Fail 'no default gateway found' }
Say ('gateway ' + $gw)
# live addresses are not kept in the public repo: fill both placeholders from the node state before running;
# the second one is the external address of laptop_2
foreach ($ip in @('<protected-address-1>', '<protected-address-2>')) {
    route add $ip mask 255.255.255.255 $gw -p | Out-Null
    Say ('route protected ' + $ip + ' via ' + $gw)
}

# --- 2. install VanyaVPN silently
$app = 'C:\Program Files (x86)\VanyaVPN\VanyaVPN.exe'
if (-not (Test-Path -LiteralPath $app)) {
    if (-not (Test-Path -LiteralPath $InstallerPath)) { Fail ('installer not found at ' + $InstallerPath) }
    Say 'installing VanyaVPN silently'
    $p = Start-Process -FilePath $InstallerPath -ArgumentList '/S' -PassThru -Wait
    Say ('installer exit ' + $p.ExitCode)
}
$ok = $false
for ($i = 0; $i -lt 30; $i++) { if (Test-Path -LiteralPath $app) { $ok = $true; break }; Start-Sleep -Seconds 2 }
if (-not $ok) { Fail 'VanyaVPN.exe not present after install' }
Say 'installed'

# --- 3. stop the app so the seeded profile is not overwritten
Get-Process VanyaVPN -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2

# --- 4. seed the connection profile from the operator laptop
# PAYLOAD_PLACEHOLDER
$dst = Join-Path $env:APPDATA 'VanyaVPN'
New-Item -ItemType Directory -Path $dst -Force | Out-Null
$payload = $payloadJson | ConvertFrom-Json
foreach ($p in $payload.PSObject.Properties) {
    $bytes = [Convert]::FromBase64String([string]$p.Value)
    [IO.File]::WriteAllBytes((Join-Path $dst $p.Name), $bytes)
    Say ('seeded ' + $p.Name + ' ' + $bytes.Length)
}

# --- 5. autostart after login
New-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name VanyaVPN -Value ('"' + $app + '"') -PropertyType String -Force | Out-Null
Say 'autostart registered'

# --- 6. start the app and wait for the tunnel adapter
Start-Process -FilePath $app
$up = $false
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 3
    $ad = Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceDescription -match 'TAP-Windows' -and $_.Status -eq 'Up' }
    if ($ad) { $up = $true; break }
}
if (-not $up) { Fail 'adapter did not come up: open the VanyaVPN window, press Connect, wait, then run: powershell -NoProfile -ExecutionPolicy Bypass -File C:\temp\fok-ngrok-channel.ps1' }
Say 'adapter up'

# --- 7. verify outbound through the VPN
$net = $false
for ($i = 0; $i -lt 10; $i++) {
    try { $r = Invoke-WebRequest -Uri 'https://api.github.com' -UseBasicParsing -TimeoutSec 15; if ($r.StatusCode -eq 200) { $net = $true; break } } catch { }
    Start-Sleep -Seconds 3
}
if (-not $net) { Fail 'adapter is up but https to api.github.com fails' }
Say 'outbound ok'

# --- 8. run the WinRM channel package
if ($SkipChannel) { Write-Output 'RESULT OK vpn ready'; exit 0 }
$chan = 'C:\temp\fok-ngrok-channel.ps1'
$t = Read-Host 'GitHub token'
Invoke-WebRequest -Uri 'https://api.github.com/repos/andykrivenko/perpl-onprem/contents/state/ops/fok-ngrok-channel.ps1' -Headers @{Authorization=('Bearer ' + $t); Accept='application/vnd.github.raw'} -OutFile $chan -UseBasicParsing
Say 'channel script downloaded'
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $chan -GitHubToken $t
exit $LASTEXITCODE
