$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
$R = 'C:\Perpl_onprem'
$REL = Join-Path $R 'releases'
$LOG = Join-Path $R 'logs'
$SEC = Join-Path $R 'state\secrets'
$BINP = Join-Path $R 'bin'
foreach ($p in @($LOG,$SEC,$BINP)) { New-Item -ItemType Directory -Force -Path $p | Out-Null }
$out = New-Object System.Collections.ArrayList
function Say($s) { [void]$out.Add([string]$s) }
function New-Key($n) { $b = New-Object 'byte[]' $n; $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create(); $rng.GetBytes($b); ($b | ForEach-Object { $_.ToString('x2') }) -join '' }
function Test-Port($pt) { $c = New-Object System.Net.Sockets.TcpClient; try { $c.Connect('127.0.0.1',$pt); $c.Close(); return 1 } catch { try { $c.Close() } catch { }; return 0 } }
function Get-Code($url, $hdr) { $a = @('-s','-o','NUL','-w','%{http_code}','--max-time','12'); if ($hdr) { $a += @('-H', $hdr) }; $a += $url; try { return [string](& 'C:\Windows\System32\curl.exe' @a) } catch { return 'curl_err' } }
$abort = $false
$adm = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
Say ('ADMIN=' + $adm)
if (-not $adm) { $abort = $true; Say 'NEED=elevated PowerShell' }
$exeOC = Join-Path $REL 'opencode\opencode.exe'
$exeNode = Join-Path $REL 'node\node-v22.24.0-win-x64\node.exe'
$jsMCP = Join-Path $REL 'opencode-mcp\node_modules\opencode-mcp\dist\index.js'
$exePX = Join-Path $REL 'mcp-proxy-venv\Scripts\mcp-proxy.exe'
$miss = @()
foreach ($p in @($exeOC,$exeNode,$jsMCP,$exePX)) { if (-not (Test-Path $p)) { $miss += (Split-Path $p -Leaf) } }
Say ('MISSING=' + $miss.Count + ' ' + ($miss -join ','))
if ($miss.Count -gt 0) { $abort = $true }
if (-not $abort) {
  foreach ($t in @('perpl-opencode','perpl-mcp-bridge')) { & schtasks /End /TN $t 2>$null | Out-Null }
  Get-Process opencode -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  Get-Process mcp-proxy -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  Get-CimInstance Win32_Process -Filter "Name='node.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*opencode-mcp*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  Start-Sleep -Seconds 3
  Say 'OLD_STOPPED=1'
}
if (-not $abort) {
  $fPwd = Join-Path $SEC 'opencode-server-password.txt'
  $fTok = Join-Path $SEC 'mcp-bearer-token.txt'
  if (Test-Path $fPwd) { $ocPwd = (Get-Content $fPwd -Raw).Trim(); Say 'SERVER_PASSWORD=reused' } else { $ocPwd = New-Key 24; Set-Content -Path $fPwd -Value $ocPwd -NoNewline -Encoding Ascii; Say 'SERVER_PASSWORD=generated' }
  if (Test-Path $fTok) { $mcpTok = (Get-Content $fTok -Raw).Trim(); Say 'MCP_TOKEN=reused' } else { $mcpTok = New-Key 32; Set-Content -Path $fTok -Value $mcpTok -NoNewline -Encoding Ascii; Say 'MCP_TOKEN=generated' }
  foreach ($f in @($fPwd,$fTok)) { & icacls $f /inheritance:r /grant:r '*S-1-5-32-544:F' '*S-1-5-18:F' | Out-Null }
  Say ('SECRETS_OK=' + ((Test-Path $fPwd) -and (Test-Path $fTok)))
  [Environment]::SetEnvironmentVariable('OPENCODE_SERVER_PASSWORD',$ocPwd,'Machine')
  [Environment]::SetEnvironmentVariable('MCP_PROXY_AUTH_TOKEN',$mcpTok,'Machine')
  $env:OPENCODE_SERVER_PASSWORD = $ocPwd
  $env:MCP_PROXY_AUTH_TOKEN = $mcpTok
  Say 'ENV_MACHINE=OPENCODE_SERVER_PASSWORD,MCP_PROXY_AUTH_TOKEN'
  $dk = [Environment]::GetEnvironmentVariable('DEEPSEEK_API_KEY','Machine')
  if ([string]::IsNullOrEmpty($dk)) { Say 'DEEPSEEK_MACHINE=MISSING' } else { Say ('DEEPSEEK_MACHINE=SET len=' + $dk.Length) }
}
if (-not $abort) {
  $bkp = Join-Path $R ('state\backup\keys-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
  New-Item -ItemType Directory -Force -Path $bkp | Out-Null
  Copy-Item (Join-Path $R 'config\opencode.jsonc') (Join-Path $bkp 'opencode.jsonc.repo.bak') -Force -ErrorAction SilentlyContinue
  $cfgDir = Join-Path $env:ProgramData 'opencode'
  New-Item -ItemType Directory -Force -Path $cfgDir | Out-Null
  $cfgPath = Join-Path $cfgDir 'opencode.jsonc'
  if (Test-Path $cfgPath) { Copy-Item $cfgPath (Join-Path $bkp 'opencode.jsonc.machine.bak') -Force }
  $cfg = '{"$schema":"https://opencode.ai/config.json","model":"deepseek/deepseek-v4-pro","automations":false,"providers":{"deepseek":{"env":["DEEPSEEK_API_KEY"]}},"permissions":[{"action":"shell","resource":"*","effect":"deny"},{"action":"shell","resource":"*prefect-run.cmd*","effect":"allow"},{"action":"execute","resource":"*","effect":"deny"},{"action":"edit","resource":"*prefect-run.cmd","effect":"deny"},{"action":"edit","resource":"*opencode.jsonc*","effect":"deny"}]}'
  Set-Content -Path $cfgPath -Value $cfg -Encoding Ascii
  Say ('CONFIG_MACHINE=' + $cfgPath)
  Say ('BACKUP=' + $bkp)
}
if (-not $abort) {
  $ocCmd = Join-Path $BINP 'start-opencode.cmd'
  $l1 = @('@echo off', ('"' + $exeOC + '" serve --hostname 127.0.0.1 --port 4096 >> "' + (Join-Path $LOG 'opencode.log') + '" 2>&1'))
  Set-Content -Path $ocCmd -Value $l1 -Encoding Ascii
  $mcpCmd = Join-Path $BINP 'start-mcp-bridge.cmd'
  $l2 = @('@echo off', 'set "OPENCODE_BASE_URL=http://127.0.0.1:4096"', ('"' + $exePX + '" --port=8099 --host=127.0.0.1 --pass-environment -- "' + $exeNode + '" "' + $jsMCP + '" >> "' + (Join-Path $LOG 'mcp-bridge.log') + '" 2>&1'))
  Set-Content -Path $mcpCmd -Value $l2 -Encoding Ascii
  $trg = New-ScheduledTaskTrigger -AtStartup
  $prn = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
  $set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
  $cmdExe = Join-Path $env:SystemRoot 'System32\cmd.exe'
  foreach ($pair in @(@('perpl-opencode',$ocCmd),@('perpl-mcp-bridge',$mcpCmd))) {
    $act = New-ScheduledTaskAction -Execute $cmdExe -Argument ('/c "' + $pair[1] + '"') -WorkingDirectory $R
    Register-ScheduledTask -TaskName $pair[0] -Action $act -Trigger $trg -Principal $prn -Settings $set -Force | Out-Null
  }
  Say 'TASKS=perpl-opencode,perpl-mcp-bridge'
  Start-ScheduledTask -TaskName 'perpl-opencode'
  Start-Sleep -Seconds 14
  Start-ScheduledTask -TaskName 'perpl-mcp-bridge'
  Start-Sleep -Seconds 16
  foreach ($n in @('perpl-opencode','perpl-mcp-bridge')) { $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue; Say ('TASK_' + $n + '=' + $t.State) }
  Say ('PORT_4096=' + (Test-Port 4096))
  Say ('PORT_8099=' + (Test-Port 8099))
  $hMcp = 'Authorization: Bearer ' + $mcpTok
  $hOc = 'Authorization: Basic ' + [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes('opencode:' + $ocPwd))
  Say ('MCP_NOAUTH=' + (Get-Code 'http://127.0.0.1:8099/healthz' $null))
  Say ('MCP_AUTH=' + (Get-Code 'http://127.0.0.1:8099/healthz' $hMcp))
  Say ('OC_NOAUTH=' + (Get-Code 'http://127.0.0.1:4096/' $null))
  Say ('OC_AUTH=' + (Get-Code 'http://127.0.0.1:4096/' $hOc))
  foreach ($f in @('opencode.log','mcp-bridge.log')) {
    $p = Join-Path $LOG $f
    if (Test-Path $p) { $tl = [string](Get-Content $p -Tail 1 -ErrorAction SilentlyContinue); if ($tl.Length -gt 110) { $tl = $tl.Substring(0,110) }; Say ('LOG_' + $f + '=' + (Get-Item $p).Length + ' | ' + $tl) } else { Say ('LOG_' + $f + '=absent') }
  }
  Say ('TOKEN_FILE=' + $fTok)
  Say ('PASSWORD_FILE=' + $fPwd)
}
Say ('RESULT=' + $(if ($abort) { 'STOPPED' } else { 'DONE' }))
$out | ForEach-Object { Write-Host $_ }