param(
    [switch]$Uninstall,
    [switch]$Status,
    [switch]$DryRun
)

$ErrorActionPreference = 'Continue'
$root = 'C:\Perpl_onprem'
$logs = Join-Path $root 'logs'
$stateDir = Join-Path $root 'state'
$stateFile = Join-Path $stateDir 'services-switch.json'
function Get-PublicBase {
  $p = (Join-Path $root 'state\ops\fok-public-endpoint.txt')
  if (-not (Test-Path -LiteralPath $p)) {{ throw ('PUBLIC ENDPOINT MISSING: ' + $p) }}
  $h = Select-String -LiteralPath $p -Pattern '^address=' | Select-Object -First 1
  if (-not $h) {{ throw ('PUBLIC ENDPOINT EMPTY: no address= line in ' + $p) }}
  $a = ($h.Line -replace '^address=', '').Trim()
  if ([string]::IsNullOrWhiteSpace($a)) {{ throw ('PUBLIC ENDPOINT EMPTY: address= has no value in ' + $p) }}
  return ($a.TrimEnd('/'))
}
$watchdogTask = 'perpl-watchdog'
$svcHome = 'C:\Users\pplx_svc'
$nssmStable = Join-Path $root 'tools\nssm.exe'
$nssmZipUrl = 'https://nssm.cc/release/nssm-2.24.zip'

$components = @(
    @{ Name = 'engine'; Svc = 'perpl-engine'; Task = 'perpl-opencode'; Cmd = 'C:\Perpl_onprem\bin\start-opencode.cmd'; Port = 4096; Mode = 'port'; Desc = 'OpenCode engine' },
    @{ Name = 'bridge'; Svc = 'perpl-bridge'; Task = 'perpl-mcp-bridge'; Cmd = 'C:\Perpl_onprem\bin\start-mcp-bridge.cmd'; Port = 8099; Mode = 'http'; Desc = 'Perpl MCP bridge' }
)

function Say($m) { Write-Output $m }
function Log($m) {
    try { [IO.File]::AppendAllText((Join-Path $logs 'svc-install-steps.log'), ((Get-Date -Format 'yyyy-MM-ddTHH:mm:ss') + ' ' + $m + [Environment]::NewLine)) } catch { }
}

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    return $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Test-Port($port, $timeoutMs = 2000) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $client.BeginConnect('127.0.0.1', $port, $null, $null)
        if (-not $iar.AsyncWaitHandle.WaitOne($timeoutMs)) { return $false }
        $client.EndConnect($iar)
        return $true
    } catch { return $false } finally { $client.Close() }
}

function Test-Bridge {
    try {
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8099/mcp' -UseBasicParsing -TimeoutSec 15 -UserAgent 'perpl-setup/1.0'
        return [int]$r.StatusCode
    } catch {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        return -1
    }
}

function Test-Public {
    try {
        $r = Invoke-WebRequest -Uri ((Get-PublicBase) + '/mcp') -UseBasicParsing -TimeoutSec 20 -UserAgent 'perpl-setup/1.0'
        return [int]$r.StatusCode
    } catch {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        return -1
    }
}

function Test-Health($c) {
    if ($c.Mode -eq 'http') {
        $code = Test-Bridge
        return ($code -eq 401 -or $code -eq 403 -or $code -eq 200)
    }
    return (Test-Port $c.Port)
}

function Wait-Healthy($c, $tries = 30) {
    for ($i = 1; $i -le $tries; $i++) {
        if (Test-Health $c) { return $true }
        Start-Sleep -Seconds 2
    }
    return $false
}

function Wait-PortFree($port, $tries = 20) {
    for ($i = 1; $i -le $tries; $i++) {
        if (-not (Test-Port $port)) { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}
function Get-SvcState($name) {
    $o = (& sc.exe query $name 2>&1 | Out-String)
    if ($LASTEXITCODE -ne 0) { return 'absent' }
    if ($o -match 'RUNNING|РАБОТАЕТ') { return 'Running' }
    if ($o -match 'STOPPED|ОСТАНОВЛЕН') { return 'Stopped' }
    return 'Other'
}

function Get-Nssm {
    $candidates = @($nssmStable, (Join-Path $root 'state\nssm-unz\nssm-2.24\win64\nssm.exe'), (Join-Path $root 'releases\nssm\nssm.exe'))
    foreach ($p in $candidates) {
        if (Test-Path $p) {
            if ((Get-Item $p).Length -gt 100000) {
                if ($p -ne $nssmStable) {
                    try {
                        New-Item -ItemType Directory -Path (Split-Path $nssmStable) -Force | Out-Null
                        Copy-Item $p $nssmStable -Force
                        Say ('NSSM_COPIED=' + $nssmStable)
                        return $nssmStable
                    } catch { return $p }
                }
                return $p
            }
        }
    }
    Say 'NSSM_LOCAL=absent'
    if ($DryRun) { return $null }
    Say 'NSSM_DOWNLOAD=start'
    $zip = Join-Path $env:TEMP 'nssm-2.24.zip'
    $dest = Join-Path $stateDir 'nssm-dl'
    try {
        Invoke-WebRequest -Uri $nssmZipUrl -OutFile $zip -UseBasicParsing -TimeoutSec 120
        Say ('NSSM_ZIP_SIZE=' + (Get-Item $zip).Length)
        if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
        Expand-Archive -Path $zip -DestinationPath $dest -Force
        $found = Get-ChildItem $dest -Recurse -Filter 'nssm.exe' | Where-Object { $_.DirectoryName -match 'win64' } | Select-Object -First 1
        if (-not $found) { throw 'nssm.exe не найден в архиве' }
        New-Item -ItemType Directory -Path (Split-Path $nssmStable) -Force | Out-Null
        Copy-Item $found.FullName $nssmStable -Force
        return $nssmStable
    } catch {
        Say ('NSSM_DOWNLOAD=FAIL ' + [string]$_.Exception.Message)
        return $null
    }
}

function Set-Watchdog($state) {
    $null = (& schtasks /query /tn $watchdogTask 2>&1 | Out-String)
    if ($LASTEXITCODE -ne 0) { Say 'WATCHDOG=absent'; return }
    if ($DryRun) { Say ('WATCHDOG=would_' + $state); return }
    if ($state -eq 'disable') {
        & schtasks /change /tn $watchdogTask /disable 2>&1 | Out-Null
    } else {
        & schtasks /change /tn $watchdogTask /enable 2>&1 | Out-Null
    }
    Say ('WATCHDOG=' + $state + '_rc' + $LASTEXITCODE)
}

function Get-TaskState($name) {
    $o = (& schtasks /query /tn $name /xml 2>&1 | Out-String)
    if ($o -match '<Enabled>false</Enabled>') { return 'disabled' }
    if ($LASTEXITCODE -ne 0) { return 'absent' }
    if ($o -match 'Disabled|Отключена') { return 'disabled' }
    return 'enabled'
}

function Stop-TaskComp($c) {
    & schtasks /change /tn $c.Task /disable 2>&1 | Out-Null
    Say ('TASK_DISABLE=' + $c.Task + '_rc' + $LASTEXITCODE)
    & schtasks /end /tn $c.Task 2>&1 | Out-Null
    Say ('TASK_END=' + $c.Task + '_rc' + $LASTEXITCODE)
    Start-Sleep -Seconds 3
}

function Start-TaskComp($c) {
    & schtasks /change /tn $c.Task /enable 2>&1 | Out-Null
    Say ('TASK_ENABLE=' + $c.Task + '_rc' + $LASTEXITCODE)
    & schtasks /run /tn $c.Task 2>&1 | Out-Null
    Say ('TASK_RUN=' + $c.Task + '_rc' + $LASTEXITCODE)
}

function Remove-Svc($c, $nssm) {
    $st = Get-SvcState $c.Svc
    if ($st -eq 'absent') { return }
    & $nssm stop $c.Svc 2>&1 | Out-Null
    & $nssm remove $c.Svc confirm 2>&1 | Out-Null
    Say ('SVC_REMOVE=' + $c.Svc + '_rc' + $LASTEXITCODE)
    Start-Sleep -Seconds 2
}

function Install-Component($c, $nssm) {
    Say ('STEP=install_' + $c.Name)
Log ('STEP_INSTALL ' + $c.Name)
    if (-not (Test-Path $c.Cmd)) { Say ('ERROR script_missing ' + $c.Cmd); return $false }
    if ($DryRun) { Say ('DRYRUN would_install ' + $c.Svc + ' via cmd /c ' + $c.Cmd); return $true }

    Stop-TaskComp $c
    Remove-Svc $c $nssm
    if (Wait-PortFree $c.Port) {
        Say ('PORT_FREE=' + $c.Port)
    } else {
        $own = (Get-NetTCPConnection -LocalPort $c.Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1).OwningProcess
        if ($own) {
            Say ('PORT_KILL=' + $c.Port + '_pid' + $own)
            Stop-Process -Id $own -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 3
        }
        if (Wait-PortFree $c.Port) { Say ('PORT_FREE_AFTER_KILL=' + $c.Port) } else { Say ('WARN port_still_busy ' + $c.Port) }
    }

    & $nssm install $c.Svc 'cmd.exe' ('/c "' + $c.Cmd + '"') 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { Say ('ERROR nssm_install_failed ' + $c.Svc); return $false }

    & $nssm set $c.Svc AppDirectory $root 2>&1 | Out-Null
    & $nssm set $c.Svc DisplayName ('Perpl ' + $c.Desc) 2>&1 | Out-Null
    & $nssm set $c.Svc Description ('Perpl_onprem ' + $c.Name + ' managed by NSSM') 2>&1 | Out-Null
    & $nssm set $c.Svc Start SERVICE_AUTO_START 2>&1 | Out-Null
    & $nssm set $c.Svc AppExit Default Restart 2>&1 | Out-Null
    & $nssm set $c.Svc AppRestartDelay 5000 2>&1 | Out-Null
    & $nssm set $c.Svc AppThrottle 5000 2>&1 | Out-Null
    & $nssm set $c.Svc AppStopMethodSkip 0 2>&1 | Out-Null
    & $nssm set $c.Svc AppKillProcessTree 1 2>&1 | Out-Null
    & $nssm set $c.Svc AppStdout (Join-Path $logs ('nssm-' + $c.Name + '.out.log')) 2>&1 | Out-Null
    & $nssm set $c.Svc AppStderr (Join-Path $logs ('nssm-' + $c.Name + '.err.log')) 2>&1 | Out-Null
    & $nssm set $c.Svc AppRotateFiles 1 2>&1 | Out-Null
    & $nssm set $c.Svc AppRotateBytes 10485760 2>&1 | Out-Null
    & $nssm set $c.Svc AppEnvironmentExtra ('USERPROFILE=' + $svcHome) ('HOME=' + $svcHome) ('APPDATA=' + $svcHome + '\AppData\Roaming') ('LOCALAPPDATA=' + $svcHome + '\AppData\Local') ('XDG_CONFIG_HOME=' + $svcHome + '\.config') 2>&1 | Out-Null

    & sc.exe failure $c.Svc reset= 86400 actions= restart/5000/restart/10000/restart/30000 2>&1 | Out-Null
    Say ('SVC_FAILURE=' + $c.Svc + '_rc' + $LASTEXITCODE)

    & $nssm start $c.Svc 2>&1 | Out-Null
    Say ('SVC_START=' + $c.Svc + '_rc' + $LASTEXITCODE)
Log ('SVC_START ' + $c.Svc + ' rc=' + $LASTEXITCODE)

    if (Wait-Healthy $c) {
        Say ('HEALTH=' + $c.Name + '_ok')
        return $true
    }
    Say ('HEALTH=' + $c.Name + '_fail')
    return $false
}

function Rollback-All($nssm) {
    Say 'ROLLBACK=start'
    foreach ($c in $components) {
        if (-not $DryRun) { Remove-Svc $c $nssm }
        Start-TaskComp $c
    }
    foreach ($c in $components) {
        if (Wait-Healthy $c) { Say ('ROLLBACK_HEALTH=' + $c.Name + '_ok') } else { Say ('ROLLBACK_HEALTH=' + $c.Name + '_fail') }
    }
    Say 'ROLLBACK=done'
}

function Show-Status($nssm) {
    Say '--- STATUS'
    foreach ($c in $components) {
        Say ('SVC ' + $c.Svc + '=' + (Get-SvcState $c.Svc))
        Say ('TASK ' + $c.Task + '=' + (Get-TaskState $c.Task))
        Say ('HEALTH ' + $c.Name + '=' + (Test-Health $c))
    }
    Say ('PROBE public=' + (Test-Public))
}

Say ('ELEVATED=' + (Test-Admin))
if (-not (Test-Admin) -and -not $DryRun) {
    Say 'ERROR нужны права администратора: запустите из elevated PowerShell'
    exit 1
}

$nssm = Get-Nssm
if ($nssm) { Say ('NSSM=' + $nssm) } else { Say 'NSSM=none' }

if ($Status) { Show-Status $nssm; Say 'DONE'; exit 0 }

if ($Uninstall) {
    Say 'MODE=uninstall'
    Set-Watchdog 'disable'
    foreach ($c in $components) {
        Say ('STEP=remove_' + $c.Name)
        if (-not $DryRun) { Remove-Svc $c $nssm }
        Start-TaskComp $c
    }
    foreach ($c in $components) {
        if (Wait-Healthy $c) { Say ('HEALTH=' + $c.Name + '_ok') } else { Say ('HEALTH=' + $c.Name + '_fail') }
    }
    Set-Watchdog 'enable'
    Show-Status $nssm
    Say 'DONE'
    exit 0
}

Say ('MODE=install dryrun=' + [bool]$DryRun)
Log ('MODE_INSTALL dryrun=' + [bool]$DryRun)
if (-not $nssm) { Say 'ERROR nssm отсутствует и скачать не удалось'; exit 1 }
$ver = ''
try { $ver = ([Diagnostics.FileVersionInfo]::GetVersionInfo($nssm)).FileVersion } catch { $ver = '' }
if (-not $ver) { try { $ver = ([Diagnostics.FileVersionInfo]::GetVersionInfo($nssm)).ProductVersion } catch { $ver = '' } }
Say ('NSSM_VERSION=' + $ver)
Log ('NSSM_VERSION=' + $ver)
if (-not $DryRun -and $ver -notmatch '2\.24') { Say 'ERROR версия nssm не 2.24'; exit 1 }

$before = @{}
foreach ($c in $components) { $before[$c.Task] = Get-TaskState $c.Task }
Say ('TASKS_BEFORE=' + ($before | ConvertTo-Json -Compress))
if (-not $DryRun) {
    New-Item -ItemType Directory -Path $stateDir -Force | Out-Null
    @{ time = (Get-Date).ToString('o'); tasks = $before } | ConvertTo-Json -Depth 5 | Set-Content -Path $stateFile -Encoding UTF8
}

Set-Watchdog 'disable'

$okAll = $true
try {
foreach ($c in $components) {
    if (-not (Install-Component $c $nssm)) { $okAll = $false; break }
}

if ($okAll) {
    $pub = Test-Public
    Say ('PROBE public=' + $pub)
    if ($pub -ne 401 -and -not $DryRun) { Say 'WARN публичная точка не 401, проверьте туннель и заголовок Host' }
} else {
    Rollback-All $nssm
    Say 'ERROR служба не поднялась, откат вернул задачи'
}

} catch {
    Say ('ERROR unhandled ' + [string]$_.Exception.Message)
Log ('FATAL ' + [string]$_.Exception.Message)
    $okAll = $false
    try { Rollback-All $nssm } catch { Say ('ROLLBACKFAIL ' + [string]$_.Exception.Message) }
} finally {
Set-Watchdog 'enable'
Show-Status $nssm
}
if ($okAll) { Say 'DONE' } else { Say 'ROLLED_BACK' }
