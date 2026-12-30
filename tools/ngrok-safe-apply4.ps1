param([string]$Root = 'C:\Perpl_onprem')
$ErrorActionPreference = 'Continue'
$log = Join-Path $Root 'logs\ngrok-safe-apply.log'
function L([string]$m) { Add-Content -Path $log -Value ((Get-Date).ToString('yyyy-MM-ddTHH:mm:ss') + ' ' + $m) }
$cfg = Join-Path $Root 'state\ngrok-service.yml'
$exe = Join-Path $Root 'releases\ngrok\ngrok.exe'
$ua = 'perpl-watchdog/1.0'
function Get-PublicBase {
  $p = (Join-Path $Root 'state\ops\fok-public-endpoint.txt')
  if (-not (Test-Path -LiteralPath $p)) {{ throw ('PUBLIC ENDPOINT MISSING: ' + $p) }}
  $h = Select-String -LiteralPath $p -Pattern '^address=' | Select-Object -First 1
  if (-not $h) {{ throw ('PUBLIC ENDPOINT EMPTY: no address= line in ' + $p) }}
  $a = ($h.Line -replace '^address=', '').Trim()
  if ([string]::IsNullOrWhiteSpace($a)) {{ throw ('PUBLIC ENDPOINT EMPTY: address= has no value in ' + $p) }}
  return ($a.TrimEnd('/'))
}
$bak = $null
L 'START safe apply v4 hostfix'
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
  $p += '  - actions:'
  $p += '      - type: add-headers'
  $p += '        config:'
  $p += '          headers:'
  $p += '            host: 127.0.0.1:8099'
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
  $n += ('      url: ' + (Get-PublicBase))
  $n += '      traffic_policy_file: ' + $pol
  $n += '      upstream:'
  $n += '          url: http://127.0.0.1:8099'
  $tmpcfg = Join-Path $Root 'state\ngrok-service.new.yml'
  Set-Content -Path $tmpcfg -Value $n -Encoding ASCII
  $chk = & $exe config check --config $tmpcfg 2>&1
  L ('CHECK rc=' + $LASTEXITCODE)
  if ($LASTEXITCODE -ne 0) { throw 'config check failed' }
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
  if (-not $up) { throw 'tunnel did not come up' }
  $pc = 'none'; $realm = ''
  try { $r = Invoke-WebRequest ((Get-PublicBase) + '/mcp') -UseBasicParsing -TimeoutSec 20 -UserAgent $ua; $pc = [int]$r.StatusCode } catch { if ($_.Exception.Response) { $pc = [int]$_.Exception.Response.StatusCode; $realm = [string]$_.Exception.Response.Headers['WWW-Authenticate'] } else { $pc = '-1' } }
  L ('PLAIN code=' + $pc + ' realm=' + $realm)
  if ($pc -ne 401) { throw 'plain probe not 401' }
  if ($realm -match 'mcp-proxy') { throw 'edge policy not effective' }
  $body = '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"apply-probe","version":"1"}}}'
  $mc = 'none'; $ok = $false
  try {
    $r = Invoke-WebRequest ((Get-PublicBase) + '/mcp') -Method POST -UseBasicParsing -TimeoutSec 25 -UserAgent $ua -ContentType 'application/json' -Headers @{ Authorization = ('Bearer ' + $tok); Accept = 'application/json, text/event-stream' } -Body $body
    $mc = [int]$r.StatusCode
    if ($r.Content -match 'jsonrpc') { $ok = $true }
  } catch { if ($_.Exception.Response) { $mc = [int]$_.Exception.Response.StatusCode } else { $mc = '-1' } }
  L ('MCP code=' + $mc + ' jsonrpc=' + $ok)
  if (-not $ok) { throw ('mcp probe failed code=' + $mc) }
  L 'VERIFIED ok'
} catch {
  L ('FAIL ' + $_.Exception.Message)
  if ($bak -and (Test-Path $bak)) { Copy-Item $bak $cfg -Force; Restart-Service ngrok -Force; L 'IMMEDIATE ROLLBACK done' }
  exit 1
}
