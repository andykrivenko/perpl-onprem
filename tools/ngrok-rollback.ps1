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
L ('ROLLBACK from ' + $b)
Start-Sleep -Seconds 25
$pc = 'none'
try { $r = Invoke-WebRequest 'https://dolly-stubbly-plated.ngrok-free.dev/mcp' -UseBasicParsing -TimeoutSec 20; $pc = [int]$r.StatusCode } catch { if ($_.Exception.Response) { $pc = [int]$_.Exception.Response.StatusCode } else { $pc = '-1' } }
L ('POST code=' + $pc)