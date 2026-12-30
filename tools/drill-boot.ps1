$log = 'C:\Perpl_onprem\logs\drill-boot.log'
function W([string]$m) { Add-Content -Path $log -Value ((Get-Date).ToString('yyyy-MM-ddTHH:mm:ss') + ' ' + $m) -Encoding UTF8; Write-Host $m }
function Get-PublicBase {
  $p = 'C:\Perpl_onprem\state\ops\fok-public-endpoint.txt'
  if (-not (Test-Path -LiteralPath $p)) {{ throw ('PUBLIC ENDPOINT MISSING: ' + $p) }}
  $h = Select-String -LiteralPath $p -Pattern '^address=' | Select-Object -First 1
  if (-not $h) {{ throw ('PUBLIC ENDPOINT EMPTY: no address= line in ' + $p) }}
  $a = ($h.Line -replace '^address=', '').Trim()
  if ([string]::IsNullOrWhiteSpace($a)) {{ throw ('PUBLIC ENDPOINT EMPTY: address= has no value in ' + $p) }}
  return ($a.TrimEnd('/'))
}
function ProbePublic {
  try {
    $r = Invoke-WebRequest -Uri ((Get-PublicBase) + '/mcp') -UserAgent 'perpl-drill/1.0' -TimeoutSec 15 -UseBasicParsing -ErrorAction Stop
    return ('code=' + [int]$r.StatusCode)
  } catch {
    $resp = $_.Exception.Response
    if ($resp) { return ('code=' + [int]$resp.StatusCode) }
    return 'err'
  }
}
W 'DRILLBOOT BEGIN'
W ('DRILLBOOT user=' + [Security.Principal.WindowsIdentity]::GetCurrent().Name)
if (-not (Test-Path 'C:\Perpl_onprem\tools\boot-report.ps1')) { W 'DRILLBOOT FAIL no boot-report.ps1'; return }
foreach ($n in 'perpl-engine','perpl-bridge','ngrok') { $s = Get-Service -Name $n -ErrorAction SilentlyContinue; if ($s) { W ('DRILLBOOT pre svc ' + $n + '=' + $s.Status) } else { W ('DRILLBOOT pre svc ' + $n + ' MISSING') } }
W ('DRILLBOOT pre public=' + (ProbePublic))
$act = 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\Perpl_onprem\tools\boot-report.ps1'
$null = & schtasks.exe /create /tn perpl-boot-report /tr $act /sc onstart /ru SYSTEM /rl HIGHEST /f 2>&1
W ('DRILLBOOT TASK_CREATE rc=' + $LASTEXITCODE)
$q = & schtasks.exe /query /tn perpl-boot-report /xml 2>&1 | Out-String
W ('DRILLBOOT TASK_PRESENT=' + [bool]($q -match 'perpl-boot-report'))
W 'DRILLBOOT REBOOT_IN=30'
$null = & shutdown.exe /r /t 30 /f /c 'Perpl tunnel drill reboot' 2>&1
W ('DRILLBOOT SHUTDOWN rc=' + $LASTEXITCODE)