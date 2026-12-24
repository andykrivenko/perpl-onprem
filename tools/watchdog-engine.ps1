param([switch]$Check,[switch]$Init,[string]$Simulate='',[int]$FailMinutes=5,[int]$BootGraceMinutes=5)
$ErrorActionPreference='SilentlyContinue'
$root='C:\Perpl_onprem'
$svc='perpl-engine'
$nssm=Join-Path $root 'tools\nssm.exe'
$logDir=Join-Path $root 'logs'
$stateDir=Join-Path $root 'state'
foreach($d in @($logDir,$stateDir)){ if(-not(Test-Path $d)){ New-Item -ItemType Directory -Path $d -Force | Out-Null } }
$log=Join-Path $logDir 'watchdog-engine.log'
$evFile=Join-Path $stateDir 'watchdog-engine-events.log'
$failFile=Join-Path $stateDir 'watchdog-engine-fail.txt'
$snapFile=Join-Path $stateDir 'engine-lastgood.json'
if((Test-Path $log) -and ((Get-Item $log).Length -gt 5MB)){ Move-Item $log ($log+'.1') -Force }
function WLog($m){ Add-Content -Path $log -Value ((Get-Date).ToString('yyyy-MM-ddTHH:mm:ss')+' '+$m) }
function TestPort($p){ $c=New-Object Net.Sockets.TcpClient; $ok=$false; try{ $ok=$c.ConnectAsync('127.0.0.1',$p).Wait(1200) }catch{ $ok=$false }; try{ $c.Close() }catch{ }; return $ok }
function Get-Code($u){ try{ $r=Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 10 -UserAgent 'perpl-watchdog-engine/1.0'; return [int]$r.StatusCode }catch{ if($_.Exception.Response){ return [int]$_.Exception.Response.StatusCode }; return -1 } }
function Test-Engine {
  if(-not(TestPort 4096)){ return 'port' }
  $body=''
  try{ $r=Invoke-WebRequest -Uri 'http://127.0.0.1:4096/' -UseBasicParsing -TimeoutSec 10 -UserAgent 'perpl-watchdog-engine/1.0'; $body=[string]$r.Content }catch{ return 'http' }
  if($body.Length -lt 5000){ return 'short' }
  if($body -notmatch '<title>OpenCode</title>'){ return 'marker' }
  $c=Get-Code 'http://127.0.0.1:4096/api/health'
  if($c -ne 200 -and $c -ne 401){ return ('api'+$c) }
  return 'ok'
}
function Clean-Params($s){
  if($null -eq $s){ return $null }
  $t=[string]$s
  if($t.IndexOf([char]0) -ge 0){ $t=$t.Replace([string][char]0,'') }
  $t=$t.Trim()
  if($t.Length -eq 0){ return $null }
  if($t -notmatch '^[ -~]+$'){ return $null }
  return $t
}
function Get-Params {
  $v=$null
  try{ $k=Get-ItemProperty -Path ('HKLM:SYSTEMCurrentControlSetServices'+$svc+'Parameters') -Name 'AppParameters' -ErrorAction Stop; $v=Clean-Params $k.AppParameters }catch{ $v=$null }
  if($v){ return $v }
  return (Clean-Params ([string](& $nssm get $svc AppParameters)))
}
function Set-ParamsChecked($p){
  if($Check){ WLog ('WOULDWRITE params_len='+$p.Length); return $false }
  & $nssm set $svc AppParameters $p | Out-Null
  $back=Get-Params
  if($back -ne $p){ WLog ('READBACK_MISMATCH wrote='+$p+' read='+$back); return $false }
  WLog ('WRITE_OK params='+$p)
  return $true
}
function Get-Snapshot {
  if(-not(Test-Path $snapFile)){ return $null }
  try{
    $raw=[string](Get-Content $snapFile -Raw)
    if($raw.IndexOf([char]0) -ge 0){ WLog 'SNAPSHOT_RAW_NUL'; return $null }
    $j=$raw | ConvertFrom-Json
    $q=Clean-Params ([string]$j.params)
    if($q){ return $q }
  }catch{ }
  return $null
}
function Save-Snapshot($p){
  if($Check){ WLog ('WOULDSAVE snapshot_len='+$p.Length); return $false }
  $cp=Clean-Params $p
  if(-not $cp -or $cp -ne $p){ WLog 'SNAPSAVE_REFUSED bad_params'; return $false }
  $sha=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($p))).Replace('-','')
  $json=([ordered]@{ params=$p; savedAt=((Get-Date).ToString('o')); sha256=$sha } | ConvertTo-Json -Compress)
  Set-Content -Path $snapFile -Value $json -Encoding UTF8
  $back=''
  try{ $back=[string](Get-Content $snapFile -Raw | ConvertFrom-Json).params }catch{ }
  if($back -ne $p){ WLog 'SNAPSAVE_READBACK_FAIL'; return $false }
  WLog ('SNAPSAVE_OK params='+$p+' sha='+$sha)
  return $true
}
function Can-Act {
  $now=Get-Date
  $lines=@()
  if(Test-Path $evFile){ $lines=@(Get-Content $evFile) }
  $keep=@(); $times=@()
  foreach($l in $lines){ if([string]::IsNullOrWhiteSpace($l)){ continue }; $q=$l.Split('|'); if($q.Count -lt 2){ continue }; $t=[datetime]::MinValue; try{ $t=[datetime]::Parse($q[0]) }catch{ continue }; if(($now-$t).TotalHours -lt 24){ $keep+=$l; $times+=$t } }
  if(-not $Check){ Set-Content -Path $evFile -Value $keep }
  if(@($times | Where-Object { ($now-$_).TotalMinutes -lt 60 }).Count -ge 3){ return 'hourly_limit' }
  $last=$times | Sort-Object | Select-Object -Last 1
  if($last -and (($now-$last).TotalMinutes -lt 5)){ return 'cooldown' }
  return 'ok'
}
function Mark-Act($w){ if($Check){ return }; Add-Content -Path $evFile -Value ((Get-Date).ToString('o')+'|'+$w) }
function Restart-Engine {
  if($Check){ WLog ('WOULDRESTART service='+$svc); return $false }
  try{ Restart-Service -Name $svc -Force -ErrorAction Stop; WLog ('RESTART service='+$svc); return $true }catch{ WLog ('RESTARTFAIL err='+$_.Exception.Message); return $false }
}
function Wait-Engine($sec){ $end=(Get-Date).AddSeconds($sec); while((Get-Date) -lt $end){ if((Test-Engine) -eq 'ok'){ return $true }; Start-Sleep -Seconds 5 }; return $false }
function Inside-Engine {
  $p0=$PID
  for($i=0;$i -lt 12;$i++){
    $pr=Get-CimInstance Win32_Process -Filter ('ProcessId='+$p0) -ErrorAction SilentlyContinue
    if(-not $pr){ return $false }
    $cl=[string]$pr.CommandLine
    if($cl -match 'start-opencode|opencode\.js|opencode\.cmd'){ return $true }
    if(-not $pr.ParentProcessId -or $pr.ParentProcessId -eq 0){ return $false }
    $p0=[int]$pr.ParentProcessId
  }
  return $false
}
$bootMin=999
try{ $bootMin=((Get-Date)-(Get-CimInstance Win32_OperatingSystem).LastBootUpTime).TotalMinutes }catch{ }
if($bootMin -lt $BootGraceMinutes){ WLog ('GRACE boot_min='+[math]::Round($bootMin,1)); exit 0 }
if((Inside-Engine) -and (-not ($Check -or $Simulate -or $Init))){ WLog 'REFUSE executor_inside_engine_tree'; exit 3 }
$st=Test-Engine
if($Simulate){ WLog ('SIMULATE requested='+$Simulate+' live='+$st); $st=$Simulate; $Check=$true }
WLog ('CHECK state='+$st)
if($st -eq 'ok'){
  $act=Get-Params
  $snap=Get-Snapshot
  $alen=0; if($act){ $alen=$act.Length }
  if($Init){ WLog ('SNAPSHOT update reason=init_rewrite act_len='+$alen); Save-Snapshot $act | Out-Null }
  elseif($snap -ne $act){ WLog ('SNAPSHOT update reason=healthy_params_differ act_len='+$alen); Save-Snapshot $act | Out-Null }
  else { WLog ('SNAPSHOT match act_len='+$alen) }
  if(Test-Path $failFile){ if(-not $Check){ Remove-Item $failFile -Force } }
  exit 0
}
if($Init){ WLog ('INIT_REFUSED reason=engine_not_healthy state='+$st); exit 7 }
$first=[datetime]::MinValue
if(Test-Path $failFile){ try{ $first=[datetime]::Parse((Get-Content $failFile -Raw).Trim()) }catch{ } }
if($first -eq [datetime]::MinValue){ if(-not $Check){ Set-Content -Path $failFile -Value ((Get-Date).ToString('o')) }; $first=Get-Date; WLog 'FAIL window_started' }
$mins=((Get-Date)-$first).TotalMinutes
if($mins -lt $FailMinutes){ WLog ('WARN waiting min='+[int]$mins+' limit='+$FailMinutes); exit 1 }
$can=Can-Act
if($can -ne 'ok'){ WLog ('SKIP action reason='+$can); exit 2 }
$act=Get-Params
$snap=Get-Snapshot
if(-not $snap){ WLog ('REPORT no_snapshot actual='+$act); exit 4 }
if($act -eq $snap){
  WLog 'DECISION params_match_restart_only'
  Mark-Act 'restart'
  if(Restart-Engine){ if(Wait-Engine 90){ WLog 'RECOVER restart'; if(-not $Check){ Remove-Item $failFile -Force }; exit 0 } else { WLog ('REPORT restart_no_effect state='+(Test-Engine)) } }
  exit 5
}
WLog ('DECISION params_differ actual='+$act)
WLog ('SNAPSHOT_PLANNED='+$snap)
if(Set-ParamsChecked $snap){
  Mark-Act 'params_restore'
  if(Restart-Engine){ if(Wait-Engine 90){ WLog 'RECOVER restore_restart'; if(-not $Check){ Remove-Item $failFile -Force }; exit 0 } else { WLog ('REPORT restore_restart_no_effect state='+(Test-Engine)) } }
  exit 5
}
WLog 'REPORT readback_mismatch_no_restart'
exit 6
