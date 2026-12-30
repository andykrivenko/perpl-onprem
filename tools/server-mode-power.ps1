param([switch]$Report)

$ErrorActionPreference = 'SilentlyContinue'
$root = 'C:\Perpl_onprem'
function Get-PublicBase {
  $p = (Join-Path $root 'state\ops\fok-public-endpoint.txt')
  if (-not (Test-Path -LiteralPath $p)) {{ throw ('PUBLIC ENDPOINT MISSING: ' + $p) }}
  $h = Select-String -LiteralPath $p -Pattern '^address=' | Select-Object -First 1
  if (-not $h) {{ throw ('PUBLIC ENDPOINT EMPTY: no address= line in ' + $p) }}
  $a = ($h.Line -replace '^address=', '').Trim()
  if ([string]::IsNullOrWhiteSpace($a)) {{ throw ('PUBLIC ENDPOINT EMPTY: address= has no value in ' + $p) }}
  return ($a.TrimEnd('/'))
}

function Say($m) { Write-Output $m }

function ReadPower($sub, $setting) {
    $out = powercfg /query SCHEME_CURRENT $sub $setting 2>&1
    $vals = @()
    foreach ($line in $out) {
        foreach ($m in [regex]::Matches([string]$line, '0x[0-9a-fA-F]{8}')) { $vals += $m.Value }
    }
    $ac = 'n/a'
    $dc = 'n/a'
    if ($vals.Count -ge 2) {
        $ac = $vals[$vals.Count - 2]
        $dc = $vals[$vals.Count - 1]
    }
    return @{ AC = $ac; DC = $dc; Count = $vals.Count }
}

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
Say ('ELEVATED=' + $isAdmin)

$lidBefore = ReadPower 'SUB_BUTTONS' 'LIDACTION'
$sbBefore = ReadPower 'SUB_SLEEP' 'STANDBYIDLE'
Say ('LID_BEFORE AC=' + $lidBefore.AC + ' DC=' + $lidBefore.DC)
Say ('STANDBY_BEFORE AC=' + $sbBefore.AC + ' DC=' + $sbBefore.DC)

if (-not $isAdmin) { Say 'ERROR нужен запуск от администратора'; return }

if (-not $Report) {
    Say 'шаг 1: закрытие крышки не отправляет ноут в сон'
    powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0 2>&1 | Out-Null
    powercfg /setdcvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0 2>&1 | Out-Null
    Say 'шаг 2: сон по простою выключен на питании и от батареи'
    powercfg /change standby-timeout-ac 0 2>&1 | Out-Null
    powercfg /change standby-timeout-dc 0 2>&1 | Out-Null
    powercfg /setactive SCHEME_CURRENT 2>&1 | Out-Null
    Start-Sleep -Seconds 2
}

$lidAfter = ReadPower 'SUB_BUTTONS' 'LIDACTION'
$sbAfter = ReadPower 'SUB_SLEEP' 'STANDBYIDLE'
Say ('LID_AFTER AC=' + $lidAfter.AC + ' DC=' + $lidAfter.DC)
Say ('STANDBY_AFTER AC=' + $sbAfter.AC + ' DC=' + $sbAfter.DC)

Say 'шаг 3: состояние компонентов'
$svc = Get-Service -Name 'ngrok' -ErrorAction SilentlyContinue
if ($svc) {
    Say ('SVC_NGROK=' + [string]$svc.Status)
    $qc = (sc.exe qc ngrok 2>&1) -join ' '
    if ($qc -match 'AUTO_START') { Say 'SVC_START=AUTO_START' } elseif ($qc -match 'DEMAND_START') { Say 'SVC_START=DEMAND_START' } else { Say 'SVC_START=UNKNOWN' }
} else {
    Say 'SVC_NGROK=ABSENT'
}
foreach ($n in @('perpl-ngrok', 'perpl-opencode', 'perpl-mcp-bridge', 'perpl-watchdog')) {
    $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
    if ($t) { Say ('TASK ' + $n + '=' + [string]$t.State) } else { Say ('TASK ' + $n + '=ABSENT') }
}

$code = -1
try {
    $r = Invoke-WebRequest -Uri ((Get-PublicBase) + '/mcp') -UseBasicParsing -TimeoutSec 20 -UserAgent 'perpl-setup/1.0'
    $code = [int]$r.StatusCode
} catch {
    if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
}
Say ('PROBE=' + $code)
Say 'DONE'
