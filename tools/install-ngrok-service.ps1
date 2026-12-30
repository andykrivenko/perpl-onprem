param([switch]$Uninstall, [switch]$Status)

$ErrorActionPreference = 'Stop'
$root = 'C:\Perpl_onprem'
$ngrok = Join-Path $root 'releases\ngrok\ngrok.exe'
$cfg = Join-Path $root 'state\ngrok-service.yml'
$svcLog = Join-Path $root 'logs\ngrok-service.log'
$stateDir = Join-Path $root 'state'
function Get-PublicBase {
  $p = (Join-Path $root 'state\ops\fok-public-endpoint.txt')
  if (-not (Test-Path -LiteralPath $p)) {{ throw ('PUBLIC ENDPOINT MISSING: ' + $p) }}
  $h = Select-String -LiteralPath $p -Pattern '^address=' | Select-Object -First 1
  if (-not $h) {{ throw ('PUBLIC ENDPOINT EMPTY: no address= line in ' + $p) }}
  $a = ($h.Line -replace '^address=', '').Trim()
  if ([string]::IsNullOrWhiteSpace($a)) {{ throw ('PUBLIC ENDPOINT EMPTY: address= has no value in ' + $p) }}
  return ($a.TrimEnd('/'))
}
$taskName = 'perpl-ngrok'
$taskXml = Join-Path $stateDir 'perpl-ngrok.task.xml'
$svcName = 'ngrok'

function Say($m) { Write-Output $m }

function TestPublic {
    try {
        $r = Invoke-WebRequest -Uri ((Get-PublicBase) + '/mcp') -UseBasicParsing -TimeoutSec 20 -UserAgent 'perpl-setup/1.0'
        return [int]$r.StatusCode
    } catch {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        return -1
    }
}

function WaitPublic($tries, $gap) {
    $c = -1
    for ($i = 1; $i -le $tries; $i++) {
        $c = TestPublic
        if ($c -eq 401 -or $c -eq 403 -or $c -eq 405 -or $c -eq 200) { return @{ Ok = $true; Code = $c } }
        Start-Sleep -Seconds $gap
    }
    return @{ Ok = $false; Code = $c }
}

function GetTaskState($n) {
    $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
    if ($t) { return [string]$t.State }
    return 'ABSENT'
}

function GetSvcState($n) {
    $s = Get-Service -Name $n -ErrorAction SilentlyContinue
    if ($s) { return [string]$s.Status }
    return 'ABSENT'
}

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if ($Status) {
    Say ('ELEVATED=' + $isAdmin)
    Say ('SVC=' + (GetSvcState $svcName))
    Say ('TASK=' + (GetTaskState $taskName))
    Say ('CONFIG=' + (Test-Path $cfg))
    Say ('PROBE=' + (TestPublic))
    return
}

if (-not $isAdmin) { Say 'ERROR нужен запуск от администратора'; return }

if ($Uninstall) {
    Say 'шаг 1: удаляю службу'
    if (Test-Path $ngrok) { & $ngrok service stop 2>&1 | Out-Null; & $ngrok service uninstall 2>&1 | Out-Null }
    Say ('SVC=' + (GetSvcState $svcName))
    Say 'шаг 2: возвращаю задачу'
    Enable-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue | Out-Null
    Start-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    $w = WaitPublic 18 10
    Say ('PROBE=' + $w.Code)
    Say ('TASK=' + (GetTaskState $taskName))
    if ($w.Ok) { Say 'DONE' } else { Say 'ERROR канал не поднялся, проверьте задачу perpl-ngrok' }
    return
}

if (-not (Test-Path $ngrok)) { Say ('ERROR не найден ' + $ngrok); return }

Say 'шаг 1: беру параметры текущего запуска'
$token = $null
$curTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($curTask) {
    foreach ($a in $curTask.Actions) {
        $arg = [string]$a.Arguments
        $m = [regex]::Match($arg, '(?:--authtoken|authtoken)[\s=]+([A-Za-z0-9_\-\.]+)')
        if ($m.Success -and -not $token) { $token = $m.Groups[1].Value }
    }
}
if (-not $token) {
    foreach ($f in @((Join-Path $stateDir 'ngrok.yml'), (Join-Path $stateDir 'ngrok.yaml'))) {
        if ($token) { continue }
        if (Test-Path $f) {
            foreach ($line in Get-Content $f) {
                $m = [regex]::Match([string]$line, '^\s*authtoken\s*:\s*(\S+)\s*$')
                if ($m.Success) { $token = $m.Groups[1].Value.Trim('"').Trim("'") }
            }
        }
    }
}
if (-not $token) { Say 'ERROR не нашел authtoken в задаче или в state\ngrok.yml, службу не ставлю'; return }
Say 'authtoken найден, в вывод не печатаю'

Say 'шаг 2: сохраняю резервную копию задачи'
try { Export-ScheduledTask -TaskName $taskName | Set-Content -Path $taskXml -Encoding UTF8 } catch { }

function WriteCfg($extra) {
    $lines = @(
        'version: "3"',
        'agent:',
        ('    authtoken: ' + $token),
        ('    log: ' + $svcLog),
        '    log_level: info',
        '    web_addr: 127.0.0.1:4040',
        '    update_channel: stable',
        '    connect_timeout: 30s',
        '    heartbeat_interval: 10s',
        '    heartbeat_tolerance: 30s',
        'tunnels:',
        '  perpl:',
        '    proto: http',
        '    addr: http://127.0.0.1:8099',
        ('    domain: ' + ((Get-PublicBase) -replace '^https?://', ''))
    )
    foreach ($e in $extra) { $lines += $e }
    Set-Content -Path $cfg -Value $lines -Encoding ASCII
}

Say 'шаг 3: останавливаю старую задачу, чтобы не было конфликта порта и домена'
Disable-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue | Out-Null
Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
Start-Sleep -Seconds 3
$left = @(Get-Process ngrok -ErrorAction SilentlyContinue)
foreach ($p in $left) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2
Say ('NGROK_PROCS=' + @(Get-Process ngrok -ErrorAction SilentlyContinue).Count)

$variants = @(
    @('    host_header: rewrite'),
    @('    host_header: localhost:8099')
)
$ok = $false
$round = 0
$lastCode = 0
foreach ($v in $variants) {
    $round++
    Say ('шаг 4.' + $round + ': конфиг, вариант ' + $round + ' (' + (($v -join ' ').Trim()) + ')')
    WriteCfg $v
    Say ('CONFIG=' + (Test-Path $cfg))
    $chk = & $ngrok config check --config $cfg 2>&1
    $chkRc = $LASTEXITCODE
    $chkTxt = (($chk | ForEach-Object { [string]$_ }) -join ' | ')
    Say ('CFGCHECK_RC=' + $chkRc)
    Say ('CFGCHECK=' + $chkTxt)
    if ($chkRc -ne 0) { Say ('вариант ' + $round + ' отклонен проверкой конфига'); continue }

    if ($round -eq 1) {
        & $ngrok service install --config $cfg 2>&1 | Out-Null
        Say ('INSTALL_RC=' + $LASTEXITCODE)
    } else {
        & $ngrok service stop 2>&1 | Out-Null
        Start-Sleep -Seconds 2
    }
    & $ngrok service start 2>&1 | Out-Null
    Say ('START_RC=' + $LASTEXITCODE)
    Start-Sleep -Seconds 6
    Say ('SVC=' + (GetSvcState $svcName))

    $w = WaitPublic 8 10
    Say ('PROBE=' + $w.Code)
    if ($w.Ok) { $ok = $true; break }
    $lastCode = $w.Code
    Say 'проба не прошла, последние строки лога службы:'
    if (Test-Path $svcLog) { Get-Content $svcLog -Tail 5 | ForEach-Object { [string]$_ } }
}

if ($ok) {
    Say 'шаг 5: настраиваю автозапуск при сбое и закрепляю результат'
    sc.exe failure $svcName reset= 86400 actions= restart/5000/restart/10000/restart/30000 2>&1 | Out-Null
    sc.exe config $svcName start= auto 2>&1 | Out-Null
    Say ('SVC=' + (GetSvcState $svcName))
    Say ('SVC_LOG=' + (Test-Path $svcLog))
    Say ('TASK=' + (GetTaskState $taskName))
    Say ('PROBE=' + (TestPublic))
    Say 'DONE'
} else {
    Say 'шаг 5: откат, возвращаю задачу'
    & $ngrok service stop 2>&1 | Out-Null
    & $ngrok service uninstall 2>&1 | Out-Null
    Start-Sleep -Seconds 2
    Enable-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue | Out-Null
    Start-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    $w2 = WaitPublic 18 10
    Say ('SVC=' + (GetSvcState $svcName))
    Say ('TASK=' + (GetTaskState $taskName))
    Say ('PROBE=' + $w2.Code)
    if ($w2.Ok) { Say ('ERROR служба не поднялась (последний код ' + $lastCode + '), откат вернул задачу, канал жив') } else { Say 'ERROR канал не поднялся ни службой, ни задачей' }
}
