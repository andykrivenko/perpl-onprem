param([string]$Root = 'C:\Perpl_onprem')
$ErrorActionPreference = 'Continue'
$log = Join-Path $Root 'logs\ngrok-safe-apply.log'
function L([string]$m) { Add-Content -Path $log -Value ((Get-Date).ToString('yyyy-MM-ddTHH:mm:ss') + ' ' + $m) }
$cfg = Join-Path $Root 'state\ngrok-service.yml'
$exe = Join-Path $Root 'releases\ngrok\ngrok.exe'
$bak = $null
L 'START safe apply v2 no-dns'
try {
  $bak = Join-Path $Root ('state\backup\ngrok-service.yml.' + (Get-Date).ToString('yyyyMMdd-HHmmss'))
  Copy-Item $cfg $bak -Force
  L ('BACKUP ' + $bak)
  $tok = ((Get-Content (Join-Path $Root 'state\secrets\mcp-bearer-token.txt') -Raw) -as [string]).Trim()
  $authline = (Get-Content $cfg | Where-Object { $_ -match '^\s*authtoken:' } | Select-Object -First 1)
  if (-not $authline) { throw 'no authtoken line' }
  $pol = Join-Path $Root 'config\ngrok-policy.yml'
  $p = @()
  $p += 'on_http_request:'
  $p += '  - expressions:'
  $p += '      - "!hasReqHeader(''Authorization'') || getReqHeader(''Authorization'')[0] != ''Bearer ' + $tok + '''"'
  $p += '    actions:'
  $p += '      - type: deny'
  $p += '        config:'
  $p += '          status_code: 401'
  Set-Content -Path $pol -Value $p -Encoding ASCII
  icacls $pol /inheritance:r /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null
  L 'POLICY rendered'
  $n = @()
  $n += 'version: "3"'
  $n += 'agent:'
  $n += '    ' + $authline.Trim()
  $n += '    log: C:\Perpl_onprem\logs\ngrok-service.log'
  $n += '    log_level: info'
  $n += '    web_addr: 127.0.0.1:4040'
  $n += '    update_channel: stable'
  $n += '    connect_timeout: 30s'
  $n += '    heartbeat_interval: 10s'
  $n += '    heartbeat_tolerance: 30s'
  $n += 'endpoints:'
  $n += '    - name: perpl-mcp'
  $n += '      url: https://dolly-stubbly-plated.ngrok-free.dev'
  $n += '      traffic_policy_file: ' + $pol
  $n += '      upstream:'
  $n += '          url: http://127.0.0.1:8099'
  $tmpcfg = Join-Path $Root 'state\ngrok-service.new.yml'
  Set-Content -Path $tmpcfg -Value $n -Encoding ASCII
  $chk = & $exe config check --config $tmpcfg 2>&1
  $rc = $LASTEXITCODE
  L ('CHECK rc=' + $rc)
  if ($rc -ne 0) { throw 'config check failed' }
  Copy-Item $tmpcfg $cfg -Force
  L 'APPLIED'
  Restart-Service ngrok -Force
  L 'SERVICE restarted'
  $up = $false
  for ($i = 0; $i -lt 45; $i++) {
    Start-Sleep -Seconds 2
    try { $t = Invoke-RestMethod 'http://127.0.0.1:4040/api/tunnels' -TimeoutSec 3; if (@($t.tunnels).Count -ge 1) { $up = $true; break } } catch { }
  }
  L ('TUNNEL up=' + $up)
  if (-not $up) {
    foreach ($line in (Get-Content (Join-Path $Root 'logs\ngrok-service.log') -Tail 30 | Select-String -Pattern 'lvl=eror|err=' | Select-Object -Last 4)) { L ('NGROKERR ' + $line.Line) }
    throw 'tunnel did not come up'
  }
  $pc = 'none'; $realm = ''
  try { $r = Invoke-WebRequest 'https://dolly-stubbly-plated.ngrok-free.dev/mcp' -UseBasicParsing -TimeoutSec 20; $pc = [int]$r.StatusCode } catch { if ($_.Exception.Response) { $pc = [int]$_.Exception.Response.StatusCode; $realm = [string]$_.Exception.Response.Headers['WWW-Authenticate'] } else { $pc = '-1' } }
  L ('PLAIN code=' + $pc + ' realm=' + $realm)
  $wc = 'none'
  try { $r = Invoke-WebRequest 'https://dolly-stubbly-plated.ngrok-free.dev/mcp' -UseBasicParsing -TimeoutSec 20 -Headers @{ Authorization = ('Bearer ' + $tok) }; $wc = [int]$r.StatusCode } catch { if ($_.Exception.Response) { $wc = [int]$_.Exception.Response.StatusCode } else { $wc = '-1' } }
  L ('WITHTOKEN code=' + $wc)
  if ($pc -ne 401) { throw 'plain probe not 401' }
  if ($realm -match 'mcp-proxy') { throw 'edge policy not effective' }
  if ($wc -eq 401 -or $wc -eq '-1') { throw 'authorized probe failed' }
  L 'VERIFIED ok'
} catch {
  L ('FAIL ' + $_.Exception.Message)
  if ($bak -and (Test-Path $bak)) { Copy-Item $bak $cfg -Force; Restart-Service ngrok -Force; L 'IMMEDIATE ROLLBACK done' }
  exit 1
}