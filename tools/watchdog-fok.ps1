# watchdog-fok.ps1 — сторож стека FOK. Отличия от laptop_2: компоненты — только
# службы NSSM (никаких задач планировщика), цикл внутри процесса, служба
# perpl-watchdog-fok запускает этот скрипт от perpl_svc.
# Проверки: engine 4096, bridge 8099 (401 без токена = жив), prefect 4200 (живость по /api/health,
# потому что корень /api на Prefect 3.x отвечает 404), туннель: процесс ngrok + туннели API 4040.
# Рестарты: только службы, с кулдауном 3 мин и лимитом 5/час на компонент.

param(
    [int]$IntervalSeconds = 60,
    [int]$CooldownMinutes = 3,
    [int]$HourlyLimit = 5,
    [switch]$Check   # одиночный проход без рестартов, для приёмки
)

$ErrorActionPreference = 'Continue'
$root = 'C:\Perpl_onprem'
$logDir = Join-Path $root 'logs'
$stateDir = Join-Path $root 'state'
foreach ($d in @($logDir, $stateDir)) {
    if (-not (Test-Path $d)) { New-Item -ItemType Directory -Path $d -Force | Out-Null }
}
$log = Join-Path $logDir 'watchdog-fok.log'
$evFile = Join-Path $stateDir 'watchdog-fok-events.log'

function WLog($m) {
    Add-Content -Path $log -Value ((Get-Date).ToString('yyyy-MM-ddTHH:mm:ss') + ' ' + $m)
}

function TestPort($p) {
    $c = New-Object Net.Sockets.TcpClient
    $ok = $false
    try { $ok = $c.ConnectAsync('127.0.0.1', $p).Wait(1500) } catch { $ok = $false }
    try { $c.Close() } catch { }
    return $ok
}

function GetHttpCode($u) {
    try {
        $r = Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 10 -UserAgent 'perpl-watchdog-fok/1.0'
        return [int]$r.StatusCode
    } catch {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        return -1
    }
}

function TunnelCount {
    try {
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1:4040/api/tunnels' -UseBasicParsing -TimeoutSec 5
        return @(($r.Content | ConvertFrom-Json).tunnels).Count
    } catch { return -1 }
}

# Компоненты: имя -> служба, проба.
$components = @{
    engine = @{ svc = 'perpl-engine';    alive = { TestPort 4096 } }
    bridge = @{ svc = 'perpl-bridge';    alive = { (GetHttpCode 'http://127.0.0.1:8099/mcp') -in @(200, 401, 403, 405) } }
    prefect = @{ svc = 'perpl-prefect';   alive = { (GetHttpCode 'http://127.0.0.1:4200/api/health') -in @(200, 401, 403, 405) } }
    tunnel = @{ svc = 'perpl-ngrok-fok';  alive = { ((@(Get-Process ngrok -ErrorAction SilentlyContinue).Count -ge 1) -and ((TunnelCount) -ge 1)) } }
}

function MayRestart($name) {
    $now = Get-Date
    $lines = @()
    if (Test-Path $evFile) { $lines = @(Get-Content $evFile) }
    $keep = @(); $times = @()
    foreach ($l in $lines) {
        if ([string]::IsNullOrWhiteSpace($l)) { continue }
        $p = $l.Split('|')
        if ($p.Count -lt 2) { continue }
        try { $t = [datetime]::Parse($p[0]) } catch { continue }
        if (($now - $t).TotalHours -lt 24) {
            $keep += $l
            if ($p[1] -eq $name) { $times += $t }
        }
    }
    Set-Content -Path $evFile -Value $keep
    $hour = @($times | Where-Object { ($now - $_).TotalMinutes -lt 60 })
    if ($hour.Count -ge $HourlyLimit) { WLog ('SKIP ' + $name + ' reason=hourly_limit'); return $false }
    $last = $times | Sort-Object | Select-Object -Last 1
    if ($last -and (($now - $last).TotalMinutes -lt $CooldownMinutes)) { WLog ('SKIP ' + $name + ' reason=cooldown'); return $false }
    return $true
}

function OnePass {
    $healthy = $true
    foreach ($name in $components.Keys) {
        $c = $components[$name]
        $ok = $false
        try { $ok = [bool](& $c.alive) } catch { $ok = $false }
        if ($ok) { continue }
        WLog ('FAIL ' + $name)
        $healthy = $false
        if ($Check) { continue }
        if (-not (MayRestart $name)) { continue }
        try {
            Restart-Service -Name $c.svc -Force -ErrorAction Stop
            WLog ('RESTART ' + $name + ' svc=' + $c.svc)
            Add-Content -Path $evFile -Value ((Get-Date).ToString('o') + '|' + $name)
        } catch {
            WLog ('RESTARTFAIL ' + $name + ' err=' + $_.Exception.Message)
        }
    }
    return $healthy
}

if ($Check) {
    $h = OnePass
    Write-Output ('healthy=' + $h)
    if (Test-Path $log) { Get-Content $log -Tail 5 }
    return
}

WLog ('WATCHDOG START interval=' + $IntervalSeconds + 's')
while ($true) {
    $null = OnePass
    Start-Sleep -Seconds $IntervalSeconds
}
