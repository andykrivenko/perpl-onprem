$log = 'C:\Perpl_onprem\logs\boot-report.log'
function W([string]$m) { Add-Content -Path $log -Value ((Get-Date).ToString('yyyy-MM-ddTHH:mm:ss') + ' ' + $m) -Encoding UTF8 }
function PortUp([int]$p) { [bool](Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1) }
$boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
W ('BOOTREPORT BEGIN boot=' + $boot.ToString('HH:mm:ss') + ' host=' + $env:COMPUTERNAME)
$seen = @{}
$sw = [Diagnostics.Stopwatch]::StartNew()
while ($sw.Elapsed.TotalSeconds -lt 600) {
  foreach ($p in 4096,8099,4200) {
    if (-not $seen.ContainsKey($p)) {
      if (PortUp $p) { $seen[$p] = $true; $since = [math]::Round(((Get-Date) - $boot).TotalSeconds,1); W ('BOOTREPORT port ' + $p + ' up since_boot=' + $since + 's') }
    }
  }
  if ($seen.Count -ge 3) { break }
  Start-Sleep -Seconds 3
}
foreach ($p in 4096,8099,4200) { if (-not $seen.ContainsKey($p)) { W ('BOOTREPORT port ' + $p + ' NOT_UP') } }
foreach ($n in 'perpl-engine','perpl-bridge','ngrok') { $s = Get-Service -Name $n -ErrorAction SilentlyContinue; if ($s) { W ('BOOTREPORT svc ' + $n + '=' + $s.Status) } else { W ('BOOTREPORT svc ' + $n + ' MISSING') } }
$ok = ''
function Get-PublicBase {
  $p = 'C:\Perpl_onprem\state\ops\fok-public-endpoint.txt'
  if (-not (Test-Path -LiteralPath $p)) {{ throw ('PUBLIC ENDPOINT MISSING: ' + $p) }}
  $h = Select-String -LiteralPath $p -Pattern '^address=' | Select-Object -First 1
  if (-not $h) {{ throw ('PUBLIC ENDPOINT EMPTY: no address= line in ' + $p) }}
  $a = ($h.Line -replace '^address=', '').Trim()
  if ([string]::IsNullOrWhiteSpace($a)) {{ throw ('PUBLIC ENDPOINT EMPTY: address= has no value in ' + $p) }}
  return ($a.TrimEnd('/'))
}
$last = 'none'
$sw2 = [Diagnostics.Stopwatch]::StartNew()
while ($sw2.Elapsed.TotalSeconds -lt 300) {
  try {
    $r = Invoke-WebRequest -Uri ((Get-PublicBase) + '/mcp') -UserAgent 'perpl-boot-report/1.0' -TimeoutSec 15 -UseBasicParsing -ErrorAction Stop
    $last = 'code=' + [int]$r.StatusCode
    if ([int]$r.StatusCode -eq 401) { $ok = $last; break }
  } catch {
    $resp = $_.Exception.Response
    if ($resp) { $last = 'code=' + [int]$resp.StatusCode; if ([int]$resp.StatusCode -eq 401) { $ok = $last + ' auth=' + $resp.Headers['WWW-Authenticate']; break } } else { $last = 'err' }
  }
  Start-Sleep -Seconds 5
}
$since = [math]::Round(((Get-Date) - $boot).TotalSeconds,1)
if ($ok -eq '') { $ok = 'not401 last=' + $last }
W ('BOOTREPORT public=' + $ok + ' since_boot=' + $since + 's')
W 'BOOTREPORT DONE'
$null = & schtasks.exe /delete /tn perpl-boot-report /f 2>&1
W ('BOOTREPORT TASK_DELETED rc=' + $LASTEXITCODE)