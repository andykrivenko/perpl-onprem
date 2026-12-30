param([string]$Root = 'C:\Perpl_onprem')
$log = Join-Path $Root 'logs\ngrok-rollback.log'
function L([string]$m) { Add-Content -Path $log -Value ((Get-Date).ToString('yyyy-MM-ddTHH:mm:ss') + ' ' + $m) }
L 'TASK fired'
$marker = Join-Path $Root 'state\ngrok-apply-ok.txt'
if (Test-Path $marker) { L 'SKIP confirmed by marker'; exit 0 }
$baks = @(Get-ChildItem (Join-Path $Root 'state\backup') -Filter 'ngrok-service.yml.*' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending)
if ($baks.Count -lt 1) { L 'NO BACKUP'; exit 1 }
$b = $baks[0].FullName
Copy-Item $b (Join-Path $Root 'state\ngrok-service.yml') -Force
Restart-Service ngrok -Force
function Get-PublicBase {
  $p = (Join-Path $Root 'state\ops\fok-public-endpoint.txt')
  if (-not (Test-Path -LiteralPath $p)) {{ throw ('PUBLIC ENDPOINT MISSING: ' + $p) }}
  $h = Select-String -LiteralPath $p -Pattern '^address=' | Select-Object -First 1
  if (-not $h) {{ throw ('PUBLIC ENDPOINT EMPTY: no address= line in ' + $p) }}
  $a = ($h.Line -replace '^address=', '').Trim()
  if ([string]::IsNullOrWhiteSpace($a)) {{ throw ('PUBLIC ENDPOINT EMPTY: address= has no value in ' + $p) }}
  return ($a.TrimEnd('/'))
}
L ('ROLLBACK from ' + $b)
Start-Sleep -Seconds 25
$pc = 'none'
try { $r = Invoke-WebRequest ((Get-PublicBase) + '/mcp') -UseBasicParsing -TimeoutSec 20; $pc = [int]$r.StatusCode } catch { if ($_.Exception.Response) { $pc = [int]$_.Exception.Response.StatusCode } else { $pc = '-1' } }
L ('POST code=' + $pc)