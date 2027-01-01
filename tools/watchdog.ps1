param([switch]$Check, [int]$BootGraceMinutes = 5)

$ErrorActionPreference = 'SilentlyContinue'
$root = 'C:\Perpl_onprem'
$logDir = Join-Path $root 'logs'
$stateDir = Join-Path $root 'state'
if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
if (-not (Test-Path $stateDir)) { New-Item -ItemType Directory -Path $stateDir -Force | Out-Null }
$log = Join-Path $logDir 'watchdog.log'
$evFile = Join-Path $stateDir 'watchdog-events.log'
$pubFile = Join-Path $stateDir 'watchdog-public.txt'
$zeroFile = Join-Path $stateDir 'watchdog-ngrok-zero.txt'
function Get-PublicBase {
  $p = (Join-Path $root 'state\ops\fok-public-endpoint.txt')
  if (-not (Test-Path -LiteralPath $p)) {{ throw ('PUBLIC ENDPOINT MISSING: ' + $p) }}
  $h = Select-String -LiteralPath $p -Pattern '^address=' | Select-Object -First 1
  if (-not $h) {{ throw ('PUBLIC ENDPOINT EMPTY: no address= line in ' + $p) }}
  $a = ($h.Line -replace '^address=', '').Trim()
  if ([string]::IsNullOrWhiteSpace($a)) {{ throw ('PUBLIC ENDPOINT EMPTY: address= has no value in ' + $p) }}
  return ($a.TrimEnd('/'))
}

if ((Test-Path $log) -and ((Get-Item $log).Length -gt 5MB)) { Move-Item $log ($log + '.1') -Force }

function WLog($m) {
    $ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss')
    Add-Content -Path $log -Value ($ts + ' ' + $m)
}

function TestPort($p) {
    $c = New-Object Net.Sockets.TcpClient
    $ok = $false
    try { $ok = $c.ConnectAsync('127.0.0.1', $p).Wait(1200) } catch { $ok = $false }
    try { $c.Close() } catch { }
    return $ok
}

function TunnelCount {
    try {
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1:4040/api/tunnels' -UseBasicParsing -TimeoutSec 5
        $j = $r.Content | ConvertFrom-Json
        return @($j.tunnels).Count
    } catch { return -1 }
}

function GetTarget($name) {
    $map = @{
        'ngrok'  = @{ Svc = 'ngrok';        Task = 'perpl-ngrok' }
        'engine' = @{ Svc = 'perpl-engine'; Task = 'perpl-opencode' }
        'bridge' = @{ Svc = 'perpl-bridge'; Task = 'perpl-mcp-bridge' }
    }
    $m = $map[$name]
    if (-not $m) { return $null }
    if ($m.Svc) {
        $s = Get-Service -Name $m.Svc -ErrorAction SilentlyContinue
        if ($s) { return @{ Type = 'service'; Name = $m.Svc } }
    }
    return @{ Type = 'task'; Name = $m.Task }
}

function RestartComp($name) {
    $now = Get-Date
    $lines = @()
    if (Test-Path $evFile) { $lines = @(Get-Content $evFile) }
    $keep = @()
    $times = @()
    foreach ($l in $lines) {
        if ([string]::IsNullOrWhiteSpace($l)) { continue }
        $p = $l.Split('|')
        if ($p.Count -lt 2) { continue }
        $t = [datetime]::MinValue
        try { $t = [datetime]::Parse($p[0]) } catch { continue }
        if (($now - $t).TotalHours -lt 24) {
            $keep += $l
            if ($p[1] -eq $name) { $times += $t }
        }
    }
    Set-Content -Path $evFile -Value $keep
    $hour = @($times | Where-Object { ($now - $_).TotalMinutes -lt 60 })
    if ($hour.Count -ge 5) { WLog ('SKIP ' + $name + ' reason=hourly_limit'); return }
    $last = $times | Sort-Object | Select-Object -Last 1
    if ($last -and (($now - $last).TotalMinutes -lt 3)) { WLog ('SKIP ' + $name + ' reason=cooldown'); return }
    $tg = GetTarget $name
    if (-not $tg) { return }
    $label = $tg.Type + '=' + $tg.Name
    if ($Check) { WLog ('WOULDRESTART ' + $name + ' ' + $label); return }
    try {
        if ($tg.Type -eq 'service') {
            Restart-Service -Name $tg.Name -Force -ErrorAction Stop
        } else {
            Start-ScheduledTask -TaskName $tg.Name -ErrorAction Stop
        }
        WLog ('RESTART ' + $name + ' ' + $label)
        Add-Content -Path $evFile -Value ($now.ToString('o') + '|' + $name)
    } catch {
        WLog ('RESTARTFAIL ' + $name + ' ' + $label + ' err=' + $_.Exception.Message)
    }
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

$healthy = $true

$engineOk = TestPort 4096
if (-not $engineOk) {
    WLog 'FAIL engine port4096'
    $healthy = $false
    RestartComp 'engine'
}

# Проба модельной авторизации движка: порт слушается и при 401 провайдера.
$null = Invoke-EngineModelAuthProbe -Target (GetTarget 'engine')

$bridgeOk = TestPort 8099
if (-not $bridgeOk) {
    WLog 'FAIL bridge port8099'
    $healthy = $false
    RestartComp 'bridge'
}

$ngrokProc = @(Get-Process ngrok -ErrorAction SilentlyContinue).Count
$tunnels = TunnelCount
$zero = 0
if (Test-Path $zeroFile) { [int]::TryParse(((Get-Content $zeroFile -Raw) -as [string]).Trim(), [ref]$zero) | Out-Null }
$bootMin = 999
try { $bootMin = ((Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime).TotalMinutes } catch { }
$bootGrace = ($bootMin -lt $BootGraceMinutes)
if ($bootGrace) { WLog ('GRACE ngrok checks skipped boot_min=' + [math]::Round($bootMin,1) + ' limit=' + $BootGraceMinutes) }
if ($ngrokProc -lt 1 -and (-not $bootGrace)) {
    WLog 'FAIL ngrok process'
    $healthy = $false
    Set-Content $zeroFile '0'
    RestartComp 'ngrok'
} elseif ($tunnels -lt 1 -and (-not $bootGrace)) {
    $zero = $zero + 1
    Set-Content $zeroFile ([string]$zero)
    WLog ('WARN ngrok tunnels=' + $tunnels + ' zero_count=' + $zero)
    $healthy = $false
    if ($zero -ge 2) {
        Set-Content $zeroFile '0'
        RestartComp 'ngrok'
    }
} else {
    Set-Content $zeroFile '0'
}

$lastPub = [datetime]::MinValue
$pf = 0
if (Test-Path $pubFile) {
    $pp = ((Get-Content $pubFile -Raw) -as [string]).Split('|')
    if ($pp.Count -ge 2) {
        try { $lastPub = [datetime]::Parse($pp[0]) } catch { }
        [int]::TryParse($pp[1], [ref]$pf) | Out-Null
    }
}
$probeMin = 30
if ($pf -ge 1) { $probeMin = 2 }
if (((Get-Date) - $lastPub).TotalMinutes -ge $probeMin) {
    $code = 0
    try {
        $r = Invoke-WebRequest -Uri ((Get-PublicBase) + '/mcp') -UseBasicParsing -TimeoutSec 20 -UserAgent 'perpl-watchdog/1.0'
        $code = [int]$r.StatusCode
    } catch {
        if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode } else { $code = -1 }
    }
    if ($code -eq 401 -or $code -eq 403 -or $code -eq 405 -or $code -eq 200) {
        if ($pf -ge 1) { WLog ('PUBLIC recover code=' + $code + ' after_fails=' + $pf) }
        $pf = 0
        WLog ('PUBLIC ok code=' + $code)
    } else {
        $pf = $pf + 1
        WLog ('PUBLIC fail code=' + $code + ' count=' + $pf)
        $healthy = $false
        if ($pf -ge 2) {
            $pf = 0
            RestartComp 'ngrok'
        }
    }
    Set-Content -Path $pubFile -Value ((Get-Date).ToString('o') + '|' + $pf)
}

$schedCmd = Join-Path $root 'bin\start-prefect-schedules.cmd'
$schedLog = Join-Path $logDir 'prefect-schedules.log'
$schedErr = Join-Path $logDir 'prefect-schedules.err.log'
$schedMark = Join-Path $stateDir 'watchdog-schedules-start.txt'
$schedCount = @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*prefect-schedules.py*' }).Count
if ($schedCount -lt 1) {
    $lastStart = [datetime]::MinValue
    if (Test-Path $schedMark) {
        try { $lastStart = [datetime]::Parse(((Get-Content $schedMark -Raw) -as [string]).Trim()) } catch { }
    }
    $cool = ((Get-Date) - $lastStart).TotalMinutes
    if (-not (TestPort 4200)) {
        WLog 'SKIP schedules reason=no_api'
    } elseif ($Check) {
        WLog ('WOULDSTART schedules cooldown_min=' + [int]$cool)
    } elseif ($cool -lt 10) {
        WLog ('SKIP schedules reason=cooldown started_min_ago=' + [int]$cool)
    } else {
        try {
            Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', ('"' + $schedCmd + '"') -WindowStyle Hidden -RedirectStandardOutput $schedLog -RedirectStandardError $schedErr | Out-Null
            Set-Content -Path $schedMark -Value ((Get-Date).ToString('o'))
            WLog 'START schedules runner'
        } catch {
            WLog ('STARTFAIL schedules err=' + $_.Exception.Message)
        }
    }
}
$flag = Join-Path $stateDir 'selfcheck.done'
if (-not (Test-Path $flag)) {
    $names = @('perpl-opencode', 'perpl-mcp-bridge', 'perpl-ngrok')
    $seen = @()
    foreach ($n in $names) {
        $tt = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
        if ($tt) { $seen += ($n + '=' + $tt.State) } else { $seen += ($n + '=NOTVISIBLE') }
    }
    $ngt = GetTarget 'ngrok'
    $ngtLabel = 'none'
    if ($ngt) { $ngtLabel = $ngt.Type + '=' + $ngt.Name }
    WLog ('SELFCHECK user=' + [Environment]::UserName + ' ' + ($seen -join ' ') + ' ngrok_target=' + $ngtLabel)
    Set-Content -Path $flag -Value 'done'
}

if ($Check) {
    Write-Output ('engine=' + $engineOk + ' bridge=' + $bridgeOk + ' ngrok_proc=' + $ngrokProc + ' tunnels=' + $tunnels + ' healthy=' + $healthy)
    $ng = GetTarget 'ngrok'
    if ($ng) { Write-Output ('ngrok_target=' + $ng.Type + '=' + $ng.Name) }
    if (Test-Path $evFile) { Write-Output ('events=' + @(Get-Content $evFile).Count) }
    if (Test-Path $log) { Write-Output '--- logic tail ---'; Get-Content $log -Tail 5 }
}
