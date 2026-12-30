# Perpl_onprem tunnel self-healing drill: kill port owner process, expect auto-restart
[CmdletBinding()]
param(
  [string]$Log = 'C:\Perpl_onprem\logs\drill-tunnel.log',
  [int]$TimeoutSec = 240
)
$ErrorActionPreference = 'Continue'
function W([string]$m) {
  $line = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss') + ' ' + $m
  Add-Content -Path $Log -Value $line -Encoding UTF8
  Write-Host $line
}
function PortOwner([int]$Port) {
  $c = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $c) { return $null }
  Get-CimInstance Win32_Process -Filter ('ProcessId=' + $c.OwningProcess) -ErrorAction SilentlyContinue
}
function Get-PublicUrl {
  $p = 'C:\Perpl_onprem\state\ops\fok-public-endpoint.txt'
  if (-not (Test-Path -LiteralPath $p)) { throw ('PUBLIC ENDPOINT MISSING: ' + $p) }
  $h = Select-String -LiteralPath $p -Pattern '^address=' | Select-Object -First 1
  if (-not $h) { throw ('PUBLIC ENDPOINT EMPTY: no address= line in ' + $p) }
  $a = ($h.Line -replace '^address=', '').Trim()
  if ([string]::IsNullOrWhiteSpace($a)) { throw ('PUBLIC ENDPOINT EMPTY: address= has no value in ' + $p) }
  return ($a.TrimEnd('/') + '/mcp')
}
function ProbePublic {
  try {
    $r = Invoke-WebRequest -Uri (Get-PublicUrl) -UserAgent 'perpl-watchdog/1.0' -TimeoutSec 20 -UseBasicParsing -ErrorAction Stop
    return ('code=' + [int]$r.StatusCode)
  } catch {
    $resp = $_.Exception.Response
    if ($resp) { return ('code=' + [int]$resp.StatusCode + ' auth=' + $resp.Headers['WWW-Authenticate']) }
    return ('error=' + $_.Exception.Message)
  }
}
function Drill([string]$Name, [int]$Port, [string]$Svc) {
  $o = PortOwner $Port
  if (-not $o) { W ('DRILL ' + $Name + ' SKIP no listener port=' + $Port); return $false }
  $oldPid = [int]$o.ProcessId
  W ('DRILL ' + $Name + ' START pid=' + $oldPid + ' name=' + $o.Name + ' ppid=' + $o.ParentProcessId + ' svc=' + $Svc)
  $null = & taskkill.exe /PID $oldPid /T /F 2>&1
  W ('DRILL ' + $Name + ' KILL rc=' + $LASTEXITCODE)
  $sw = [Diagnostics.Stopwatch]::StartNew()
  while ($sw.Elapsed.TotalSeconds -lt 30) {
    if (-not (Get-Process -Id $oldPid -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 300
  }
  $gone = -not (Get-Process -Id $oldPid -ErrorAction SilentlyContinue)
  W ('DRILL ' + $Name + ' GONE=' + $gone + ' after=' + [math]::Round($sw.Elapsed.TotalSeconds,1))
  $newPid = 0
  while ($sw.Elapsed.TotalSeconds -lt $TimeoutSec) {
    $n = PortOwner $Port
    if ($n -and ([int]$n.ProcessId -ne $oldPid)) { $newPid = [int]$n.ProcessId; break }
    Start-Sleep -Seconds 2
  }
  $sec = [math]::Round($sw.Elapsed.TotalSeconds,1)
  if ($newPid -eq 0) { W ('DRILL ' + $Name + ' FAIL no listener port=' + $Port + ' limit=' + $TimeoutSec); return $false }
  W ('DRILL ' + $Name + ' UP newpid=' + $newPid + ' seconds=' + $sec)
  $st = 'unknown'
  $s = Get-Service -Name $Svc -ErrorAction SilentlyContinue
  if ($s) { $st = [string]$s.Status }
  W ('DRILL ' + $Name + ' SVC=' + $st)
  return $true
}
W ('DRILL BEGIN host=' + $env:COMPUTERNAME)
$ok1 = Drill 'bridge' 8099 'perpl-bridge'
Start-Sleep -Seconds 5
W ('DRILL bridge PUBLIC=' + (ProbePublic))
$ok2 = Drill 'engine' 4096 'perpl-engine'
Start-Sleep -Seconds 8
W ('DRILL engine PUBLIC=' + (ProbePublic))
$c = 0
if ($ok1) { $c = $c + 1 }
if ($ok2) { $c = $c + 1 }
W ('DRILL DONE ok=' + $c + '/2')