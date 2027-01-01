# watchdog-fok.ps1 — сторож стека FOK. Отличия от laptop_2: компоненты — только
# службы NSSM (никаких задач планировщика), цикл внутри процесса, служба
# perpl-watchdog-fok запускает этот скрипт от perpl_svc.
# Проверки: engine 4096, bridge 8100 (401 без токена = жив), prefect 4200 (живость по /api/health,
# потому что корень /api на Prefect 3.x отвечает 404), туннель: процесс ngrok + туннели API 4040.
# Рестарты: только службы, с кулдауном 3 мин и лимитом 5/час на компонент.
# Проба модельной авторизации движка (живой ответ модели через провайдера) — раз в 15 минут,
# отказ auth/401 перезапускает движок не чаще раза в 30 минут, сеть и таймаут — только журнал.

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

# Проба модельной авторизации движка: живой ответ модели через провайдера.
# Зачем: после перезагрузки движок поднимается без ключа провайдера и отвечает
# 401 Authentication Fails (governor) на каждый вызов, а порт 4096 при этом
# слушается — проба порта такой отказ не видит. Проба редкая (по умолчанию раз в
# 15 минут) и повторяет живой путь движка 2.6.4: сессия, сообщение, ответ
# ассистента (та же форма, что у пробы установщика, модуль 09-engine). Значения
# ключей не печатаются и в журнал не пишутся. Отказ класса auth/401 перезапускает
# perpl-engine, но не чаще одного раза в 30 минут (защита от шторма); отказ
# другого класса (сеть, таймаут) — только запись в журнал, без перезапуска.

function Test-StampOlderThan([string]$Path, [int]$Minutes) {
    # Отметка времени старше порога — действие разрешено. Нет файла или битая
    # отметка — тоже разрешено: запрет без доказательства времени не ставится.
    if (-not (Test-Path $Path)) { return $true }
    $t = [datetime]::MinValue
    try { $t = [datetime]::Parse((((Get-Content -Path $Path -Raw) -as [string])).Trim()) } catch { return $true }
    return (((Get-Date) - $t).TotalMinutes -ge $Minutes)
}

function Test-ModelAuthFailure([string]$Text) {
    # Класс отказа «авторизация провайдера» по тексту ошибки модели. Живой текст
    # инцидента 01.01.2027: 'Authentication Fails (governor)', код 401 приходит в
    # том же тексте. Сеть и таймаут в этот класс не попадают намеренно: их
    # перезапуск не лечит.
    if ([string]::IsNullOrWhiteSpace($Text)) { return $false }
    foreach ($p in @('401', 'Authentication', 'Unauthorized', 'api key', 'governor')) {
        if ($Text.IndexOf($p, [StringComparison]::OrdinalIgnoreCase) -ge 0) { return $true }
    }
    return $false
}

function Invoke-EngineModelAuthProbe {
    param(
        [string]$Api = 'http://127.0.0.1:4096',
        [hashtable]$Target = @{ Type = 'service'; Name = 'perpl-engine' },
        [int]$IntervalMinutes = 15,
        [int]$RestartMinutes = 30,
        [int]$BootGraceMinutes = 5,
        [int]$AnswerTimeoutSec = 40
    )
    $probeStamp = Join-Path $stateDir 'watchdog-engine-model-probe.txt'
    $restartStamp = Join-Path $stateDir 'watchdog-engine-model-restart.txt'
    $bootMin = 999
    try { $bootMin = ((Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime).TotalMinutes } catch { }
    if ($bootMin -lt $BootGraceMinutes) {
        WLog ('MODELAUTH skip=boot_grace boot_min=' + [math]::Round($bootMin, 1) + ' limit=' + $BootGraceMinutes)
        return 'boot_grace'
    }
    if (-not (Test-StampOlderThan $probeStamp $IntervalMinutes)) { return 'not_due' }
    Set-Content -Path $probeStamp -Value ((Get-Date).ToString('o'))
    # Пароль движка берётся из окружения службы сторожа; значение не печатается,
    # в журнал идёт только факт его отсутствия.
    $pw = [Environment]::GetEnvironmentVariable('OPENCODE_SERVER_PASSWORD')
    if ([string]::IsNullOrWhiteSpace($pw)) {
        WLog 'MODELAUTH skip=no_credentials'
        return 'no_credentials'
    }
    $headers = @{ Authorization = 'Basic ' + [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes('opencode:' + $pw)) }
    $sid = ''
    try {
        $session = Invoke-RestMethod -Uri ($Api + '/api/session') -Method Post -Headers $headers -ContentType 'application/json' -Body '{}' -TimeoutSec 20
        $sid = [string]$session.data.id
    } catch { $sid = '' }
    if ([string]::IsNullOrWhiteSpace($sid)) {
        WLog 'MODELAUTH fail kind=engine_noanswer'
        return 'engine_noanswer'
    }
    try {
        $null = Invoke-RestMethod -Uri ($Api + '/api/session/' + $sid + '/prompt') -Method Post -Headers $headers -ContentType 'application/json' -Body '{"text":"ping"}' -TimeoutSec 20
    } catch {
        WLog 'MODELAUTH fail kind=prompt_rejected'
        return 'prompt_rejected'
    }
    $text = ''
    $err = ''
    $deadline = (Get-Date).AddSeconds($AnswerTimeoutSec)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 3
        $list = $null
        try { $list = Invoke-RestMethod -Uri ($Api + '/api/session/' + $sid + '/message') -Method Get -Headers $headers -TimeoutSec 20 } catch { $list = $null }
        if (-not $list) { continue }
        foreach ($msg in @($list.data)) {
            if ([string]$msg.type -ne 'assistant') { continue }
            if ($msg.error -and -not [string]::IsNullOrWhiteSpace([string]$msg.error.message)) { $err = [string]$msg.error.message }
            foreach ($part in @($msg.content)) {
                if ([string]$part.type -eq 'text' -and -not [string]::IsNullOrWhiteSpace([string]$part.text)) { $text = [string]$part.text }
            }
        }
        if (-not [string]::IsNullOrWhiteSpace($text)) { break }
        if (-not [string]::IsNullOrWhiteSpace($err)) { break }
    }
    try { $null = Invoke-RestMethod -Uri ($Api + '/api/session/' + $sid) -Method Delete -Headers $headers -TimeoutSec 20 } catch { }
    if (-not [string]::IsNullOrWhiteSpace($text)) {
        WLog 'MODELAUTH ok'
        return 'ok'
    }
    if (Test-ModelAuthFailure $err) {
        WLog 'MODELAUTH fail kind=auth'
        if ($Check) { WLog 'WOULDRESTART engine reason=model_auth'; return 'auth' }
        if (-not (Test-StampOlderThan $restartStamp $RestartMinutes)) {
            WLog 'SKIP engine reason=model_auth_storm'
            return 'auth'
        }
        try {
            if ($Target.Type -eq 'service') {
                Restart-Service -Name $Target.Name -Force -ErrorAction Stop
            } else {
                Start-ScheduledTask -TaskName $Target.Name -ErrorAction Stop
            }
            Set-Content -Path $restartStamp -Value ((Get-Date).ToString('o'))
            WLog ('RESTART engine reason=model_auth target=' + $Target.Type + '=' + $Target.Name)
        } catch {
            WLog ('RESTARTFAIL engine reason=model_auth err=' + $_.Exception.Message)
        }
        return 'auth'
    }
    if (-not [string]::IsNullOrWhiteSpace($err)) {
        WLog 'MODELAUTH fail kind=model_error'
        return 'model_error'
    }
    WLog 'MODELAUTH fail kind=no_answer'
    return 'no_answer'
}

# Компоненты: имя -> служба, проба.
$components = @{
    engine = @{ svc = 'perpl-engine';    alive = { TestPort 4096 } }
    bridge = @{ svc = 'perpl-bridge';    alive = { (GetHttpCode 'http://127.0.0.1:8100/mcp') -in @(200, 401, 403, 405) } }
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
    $null = Invoke-EngineModelAuthProbe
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
