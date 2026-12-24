param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Host 'ERROR: run this script from an elevated PowerShell window'
    exit 1
}

$taskName = 'perpl-watchdog-engine'
$script = 'C:\Perpl_onprem\tools\watchdog-engine.ps1'
$taskArgs = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $script + '"'

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    schtasks /delete /tn $taskName /f | Out-Null
    Write-Host 'engine watchdog task removed'
    exit 0
}

if (-not (Test-Path $script)) {
    Write-Host ('ERROR: missing ' + $script)
    exit 1
}

$registered = $false
try {
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $taskArgs
    $trigger = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(1)) -RepetitionInterval (New-TimeSpan -Minutes 2) -RepetitionDuration (New-TimeSpan -Days 3650)
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    $registered = $true
    Write-Host 'METHOD=Register-ScheduledTask'
} catch {
    Write-Host ('CMDLET_FAILED=' + $_.Exception.Message)
}

if (-not $registered) {
    $tr = "powershell.exe " + $taskArgs
    $out = schtasks /create /tn $taskName /tr $tr /sc minute /mo 2 /ru SYSTEM /rl HIGHEST /f 2>&1
    Write-Host ('SCHTASKS=' + ($out -join ' '))
    if (Test-Path ('C:\Windows\System32\Tasks\' + $taskName)) {
        $registered = $true
        Write-Host 'METHOD=schtasks'
    }
}

if (-not $registered) {
    Write-Host 'ERROR: task registration failed, nothing changed'
    exit 1
}

Start-ScheduledTask -TaskName $taskName
Start-Sleep -Seconds 20

$info = Get-ScheduledTaskInfo -TaskName $taskName
$state = (Get-ScheduledTask -TaskName $taskName).State
Write-Host ('TASK_STATE=' + $state)
Write-Host ('LAST_RUN=' + $info.LastRunTime + ' RESULT=' + $info.LastTaskResult + ' NEXT=' + $info.NextRunTime)
Write-Host '--- watchdog-engine.log tail ---'
if (Test-Path 'C:\Perpl_onprem\logs\watchdog.log') {
    Get-Content 'C:\Perpl_onprem\logs\watchdog-engine.log' -Tail 12
} else {
    Write-Host 'no engine watchdog log yet'
}
Write-Host 'DONE'
