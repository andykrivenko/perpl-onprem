#requires -Version 5.1
<#
.SYNOPSIS
Differential matrix of the one-shot scheduled task form: one factor per task.

.DESCRIPTION
The A/B check showed that a work directory outside the account profiles does not cure the
hang: both variants hung the same way, and 0x8007010B in event 201 appears after the stop
on timeout, that is it is the forced-termination code and not a property of the directory.
The cause is elsewhere. This matrix isolates it: every variant is the live-proven L1 form
plus exactly one difference, and every difference is a factor of the form itself.

Variant 1 is the reproduction control: the L1 form as proven live on laptop_2 - cmd.exe
with the redirect on the command line, no runner file, no action working directory, no
run level, with the L1 settings set. Expected: task code 0 and the output file present.

Variant 2: the L1 form with a runner file whose contents carry the redirect.
Variant 3: the L1 form with the action working directory C:\Windows.
Variant 4: the L1 form with the run level Highest.
Variant 5: the L1 form without the settings set, that is with the scheduler defaults.

The matrix stops at the first hang: the culprit is found, the remaining variants are not
run. For every variant the report carries the task code, whether the output file exists,
the elapsed seconds, and the counts of events 201 and 330 for that task.

The password of the target account is asked interactively with Read-Host -AsSecureString
and goes into Register-ScheduledTask only: never into a command line, never into a file,
never into the report. Nothing on the stack is changed: no services, no configuration,
no product directories. The work root lies outside the product tree. Tasks, directories
and the access rules granted here are removed at the end.

.PARAMETER Account
Target account the tasks run as. Default perpl_svc.

.PARAMETER WorkRoot
Root of the work directories, outside the product tree. Default under ProgramData.

.PARAMETER Payload
Program the tasks run. Default whoami.exe from System32: it exits by itself and prints
the account name, so the output file proves which account the task really used.

.PARAMETER TimeoutSec
How long to wait for each task. Default 60.

.EXAMPLE
pwsh -ExecutionPolicy Bypass -File .\tools\perpl-w82-taskform-matrix.ps1
#>
[CmdletBinding()]
param(
    [string]$Account = 'perpl_svc',
    [string]$WorkRoot = (Join-Path $env:ProgramData 'perpl-taskform-matrix'),
    [string]$Payload = (Join-Path $env:SystemRoot 'System32\whoami.exe'),
    [int]$TimeoutSec = 60
)

$ErrorActionPreference = 'Stop'

function Write-Mf {
    param([string]$Text)
    Write-Host ('MF ' + $Text)
}

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'This matrix registers scheduled tasks: run it from an elevated PowerShell.'
}

$cmdExe = Join-Path $env:SystemRoot 'System32\cmd.exe'
$icacls = Join-Path $env:SystemRoot 'System32\icacls.exe'
foreach ($exe in @($cmdExe, $icacls, $Payload)) {
    if (-not (Test-Path -LiteralPath $exe)) { throw ('Missing executable: ' + $exe) }
}

if ($Payload -match ' ') { throw ('Payload path must not contain spaces: ' + $Payload) }
if ($WorkRoot -match ' ') { throw ('Work root must not contain spaces: ' + $WorkRoot) }

$target = Get-LocalUser -Name $Account -ErrorAction SilentlyContinue
if (-not $target) { throw ('Target account not found: ' + $Account) }
if (-not $target.Enabled) { throw ('Target account is disabled: ' + $Account) }

$secure = Read-Host -Prompt ('Password for ' + $Account) -AsSecureString
# The password stays in this process and goes into Register-ScheduledTask only.
$plain = [System.Net.NetworkCredential]::new('', $secure).Password
if (-not $plain) { throw 'Empty password.' }

# The settings set of the form proven live: batteries allowed, stop on battery not
# requested, execution limit five minutes. Variant 5 is the same form without it.
$l1Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5)

if (-not (Test-Path -LiteralPath $WorkRoot)) { $null = New-Item -ItemType Directory -Path $WorkRoot -Force }
$null = & $icacls $WorkRoot /grant ($Account + ':(X)')
Write-Mf ('ACCOUNT name=' + $Account + ' sid=' + [string]$target.SID.Value)
Write-Mf ('ROOT ' + $WorkRoot + ' payload=' + $Payload + ' timeout=' + $TimeoutSec)

function Invoke-Form {
    param(
        [string]$Label,
        [string]$Note,
        [string]$WorkPath,
        [bool]$UseRunner,
        [string]$WorkingDirectory,
        [bool]$HighestRunLevel,
        [bool]$UseL1Settings
    )
    $taskName = 'perpl-mf-' + $Label.ToLowerInvariant()
    $result = [ordered]@{
        label = $Label
        note = $Note
        code = -1
        out = $false
        outText = ''
        secs = -1
        events201 = -1
        events330 = -1
        verdict = 'unknown'
        error = ''
    }
    try {
        $null = New-Item -ItemType Directory -Path $WorkPath -Force
        $null = & $icacls $WorkPath /grant ($Account + ':(OI)(CI)M')
        $outPath = Join-Path $WorkPath 'probe.out'
        $errPath = Join-Path $WorkPath 'probe.err'
        if ($UseRunner) {
            # Wrapper form: the redirect lives inside the runner file, not on the command line.
            $runner = Join-Path $WorkPath 'run.cmd'
            $batch = @(
                '@echo off',
                $Payload + ' > "' + $outPath + '" 2> "' + $errPath + '"',
                'exit /b %ERRORLEVEL%'
            )
            Set-Content -LiteralPath $runner -Value $batch -Encoding Default
            $argument = '/c "' + $runner + '"'
        } else {
            # Control form proven live: the redirect stands on the command line itself.
            $argument = '/c ' + $Payload + ' > "' + $outPath + '" 2> "' + $errPath + '"'
        }
        if ($WorkingDirectory) {
            $action = New-ScheduledTaskAction -Execute $cmdExe -Argument $argument -WorkingDirectory $WorkingDirectory
        } else {
            $action = New-ScheduledTaskAction -Execute $cmdExe -Argument $argument
        }
        $register = @{ TaskName = $taskName; Action = $action; User = $Account; Password = $plain; Force = $true }
        if ($UseL1Settings) { $register['Settings'] = $l1Settings }
        if ($HighestRunLevel) { $register['RunLevel'] = 'Highest' }
        Register-ScheduledTask @register | Out-Null
        $startedAt = Get-Date
        Start-ScheduledTask -TaskName $taskName
        $deadline = $startedAt.AddSeconds($TimeoutSec)
        $hang = $false
        while ($true) {
            $state = ''
            $info = $null
            try { $state = [string](Get-ScheduledTask -TaskName $taskName -ErrorAction Stop).State } catch { $state = '' }
            try { $info = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction Stop } catch { $info = $null }
            # The task is Ready both before the start and after the end. The run is over only
            # when the state is Ready and the last run time is inside this run's window.
            if ($state -eq 'Ready' -and $info -and $info.LastRunTime -ge $startedAt.AddSeconds(-2)) { break }
            if ((Get-Date) -gt $deadline) { $hang = $true; break }
            Start-Sleep -Seconds 1
        }
        $result.secs = [int](((Get-Date) - $startedAt).TotalSeconds)
        if ($hang) {
            try { Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue } catch { }
            # The forced stop leaves its own code in the task history: report it as is.
            Start-Sleep -Seconds 2
            $stopped = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction SilentlyContinue
            if ($stopped) { $result.code = [int]$stopped.LastTaskResult }
            $result.verdict = 'hang'
        } else {
            $info = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction SilentlyContinue
            if ($info) { $result.code = [int]$info.LastTaskResult }
        }
        if (Test-Path -LiteralPath $outPath) {
            $result.out = $true
            $result.outText = ([string](Get-Content -LiteralPath $outPath -Raw -Encoding Default)).Trim()
        }
        if (-not $hang) {
            if ($result.code -eq 0 -and $result.out -and $result.outText) { $result.verdict = 'ok' }
            elseif ($result.verdict -ne 'hang') { $result.verdict = 'fail' }
        }
        # Events 201 and 330 of this task inside the window of the run.
        try {
            $events = Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-TaskScheduler/Operational'; StartTime = $startedAt; Id = 201, 330 } -ErrorAction Stop
            $mine = @($events | Where-Object { [string]$_.Message -like ('*' + $taskName + '*') })
            $result.events201 = @($mine | Where-Object { $_.Id -eq 201 }).Count
            $result.events330 = @($mine | Where-Object { $_.Id -eq 330 }).Count
        } catch {
            if ([string]$_.FullyQualifiedErrorId -like '*NoMatchingEventsFound*') {
                $result.events201 = 0
                $result.events330 = 0
            } else {
                $result.events201 = -1
                $result.events330 = -1
            }
        }
    } catch {
        $result.error = $_.Exception.Message
        if ($result.verdict -eq 'unknown') { $result.verdict = 'error' }
    } finally {
        try { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue } catch { }
        try { $null = & $icacls $WorkPath /remove $Account } catch { }
        if (Test-Path -LiteralPath $WorkPath) {
            try { Remove-Item -LiteralPath $WorkPath -Recurse -Force -ErrorAction SilentlyContinue } catch { }
        }
    }
    Write-Mf ($result.label + ' form="' + $result.note + '" code=' + [string]$result.code + ' out=' + [string]$result.out + ' secs=' + [string]$result.secs + ' events201=' + [string]$result.events201 + ' events330=' + [string]$result.events330 + ' verdict=' + $result.verdict + $(if ($result.error) { ' error="' + $result.error + '"' } else { '' }))
    if ($result.outText) { Write-Mf ($result.label + ' out_text="' + (($result.outText -split "`n")[0]).Trim() + '"') }
    return $result
}

# One factor per variant, everything else stays in the form proven live.
$forms = @(
    @{ label = 'V1'; note = 'L1 form as proven live'; useRunner = $false; wd = ''; highest = $false; l1 = $true },
    @{ label = 'V2'; note = 'L1 plus runner file with the redirect inside'; useRunner = $true; wd = ''; highest = $false; l1 = $true },
    @{ label = 'V3'; note = 'L1 plus action working directory'; useRunner = $false; wd = $env:SystemRoot; highest = $false; l1 = $true },
    @{ label = 'V4'; note = 'L1 plus run level Highest'; useRunner = $false; wd = ''; highest = $true; l1 = $true },
    @{ label = 'V5'; note = 'L1 without the settings set'; useRunner = $false; wd = ''; highest = $false; l1 = $false }
)

$tag = [guid]::NewGuid().ToString('N')
$culprit = ''
$controlOk = $false
foreach ($form in $forms) {
    $result = Invoke-Form -Label $form.label -Note $form.note -WorkPath (Join-Path $WorkRoot ($form.label.ToLowerInvariant() + '-' + $tag)) -UseRunner $form.useRunner -WorkingDirectory $form.wd -HighestRunLevel $form.highest -UseL1Settings $form.l1
    if ($form.label -eq 'V1') {
        $controlOk = ($result.verdict -eq 'ok')
        if (-not $controlOk) {
            Write-Mf 'CONTROL failed: the form proven live did not reproduce, the matrix is not comparable'
            break
        }
    }
    if ($result.verdict -eq 'hang') { $culprit = $form.label; Write-Mf ('MATRIX STOPPED at ' + $form.label + ': the variant hangs, remaining variants are not run'); break }
}
try { $null = & $icacls $WorkRoot /remove $Account } catch { }
if (Test-Path -LiteralPath $WorkRoot) {
    $left = @(Get-ChildItem -LiteralPath $WorkRoot -Force -ErrorAction SilentlyContinue)
    if ($left.Count -eq 0) { Remove-Item -LiteralPath $WorkRoot -Force -ErrorAction SilentlyContinue }
}

if (-not $controlOk) {
    Write-Mf 'RESULT=control_failed'
    exit 1
}
if ($culprit) {
    Write-Mf ('RESULT=culprit:' + $culprit)
    exit 0
}
Write-Mf 'RESULT=no_culprit'
exit 0
