#requires -Version 5.1
<#
.SYNOPSIS
A/B check of the working directory of cross-account one-shot scheduled tasks.

.DESCRIPTION
Runs the same one-shot scheduled task twice under the target service account and compares
two shapes of the work directory.

Variant A is the shape the installer used before the fix: the work directory is created
under TEMP of the calling administrator, that is inside another account profile, and the
target account gets rights on the work directory only. Expected result: the wrapper never
finishes, the wait times out, the task ends with 0x8007010B (event 201, "the directory
name is invalid"), no output file appears.

Variant B is the shape of the fix: the work directory is created under a fixed root
outside every profile, the target account gets traverse on every parent and write on the
work directory. Expected result: task code 0 and the file probe.out with the word ok.

The password of the target account is asked interactively with Read-Host -AsSecureString
and goes into Register-ScheduledTask only: never into a command line, never into a file,
never into the report. The script creates no services and changes no configuration.
Tasks, ACL entries and directories it creates are removed at the end.

.PARAMETER Account
Target service account the task runs as. Default perpl_svc.

.PARAMETER WorkRoot
Fixed root outside every profile for variant B. Default C:\Perpl_onprem\state\ops,
the same root the installer uses for one-shot task work directories.

.PARAMETER TimeoutSec
How long to wait for the wrapper of each variant. Default 60.

.EXAMPLE
pwsh -ExecutionPolicy Bypass -File .\tools\perpl-w82-workdir-ab.ps1
#>
[CmdletBinding()]
param(
    [string]$Account = 'perpl_svc',
    [string]$WorkRoot = 'C:\Perpl_onprem\state\ops',
    [int]$TimeoutSec = 60
)

$ErrorActionPreference = 'Stop'

function Write-Ab {
    param([string]$Text)
    Write-Host ('AB ' + $Text)
}

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'This check registers scheduled tasks: run it from an elevated PowerShell.'
}

$cmdExe = Join-Path $env:SystemRoot 'System32\cmd.exe'
$icacls = Join-Path $env:SystemRoot 'System32\icacls.exe'
foreach ($exe in @($cmdExe, $icacls)) {
    if (-not (Test-Path -LiteralPath $exe)) { throw ('Missing executable: ' + $exe) }
}

$target = Get-LocalUser -Name $Account -ErrorAction SilentlyContinue
if (-not $target) { throw ('Target account not found: ' + $Account) }
if (-not $target.Enabled) { throw ('Target account is disabled: ' + $Account) }

$secure = Read-Host -Prompt ('Password for ' + $Account) -AsSecureString
# The password stays in this process and goes into Register-ScheduledTask only.
$plain = [System.Net.NetworkCredential]::new('', $secure).Password
if (-not $plain) { throw 'Empty password.' }

# Variant A keeps the work directory inside the profile of the calling account: that is the
# defect. Variant B keeps it under a fixed root outside every profile: that is the fix.
$tempRoot = [string]$env:TEMP
$tempInsideProfile = $false
if ($tempRoot) {
    $profileRoot = Join-Path $env:SystemDrive ('Users\' + [string]$env:USERNAME)
    $tempInsideProfile = $tempRoot.StartsWith($profileRoot, [System.StringComparison]::OrdinalIgnoreCase)
}
Write-Ab ('CALLER temp=' + $tempRoot + ' temp_in_caller_profile=' + [string]$tempInsideProfile)
Write-Ab ('ACCOUNT name=' + $Account + ' sid=' + [string]$target.SID.Value)

function Invoke-Variant {
    param(
        [string]$Label,
        [string]$WorkPath,
        [string[]]$TraversePaths
    )
    $taskName = 'perpl-ab-' + $Label.ToLowerInvariant()
    $result = [ordered]@{
        label = $Label
        dir = $WorkPath
        grant = 'work-only'
        code = -1
        timeout = $false
        out = ''
        err = ''
        note = ''
    }
    if ($TraversePaths.Count -gt 0) { $result.grant = 'path' }
    $granted = @()
    try {
        $null = New-Item -ItemType Directory -Path $WorkPath -Force
        # Traverse on every parent of the fixed root, then write on the work directory itself.
        foreach ($p in $TraversePaths) {
            if (-not (Test-Path -LiteralPath $p)) { $null = New-Item -ItemType Directory -Path $p -Force }
            $null = & $icacls $p /grant ($Account + ':(X)')
            $granted += $p
        }
        # Variant A grants the work directory only, exactly like the installer before the fix.
        $null = & $icacls $WorkPath /grant ($Account + ':(OI)(CI)M')

        $outPath = Join-Path $WorkPath 'whoami.out'
        $errPath = Join-Path $WorkPath 'whoami.err'
        $okPath = Join-Path $WorkPath 'probe.out'
        $runner = Join-Path $WorkPath 'run.cmd'
        $batch = @(
            '@echo off',
            '"' + $cmdExe + '" /c whoami > "' + $outPath + '" 2> "' + $errPath + '"',
            'echo ok> "' + $okPath + '"',
            'exit /b %ERRORLEVEL%'
        )
        Set-Content -LiteralPath $runner -Value $batch -Encoding Default

        $action = New-ScheduledTaskAction -Execute $cmdExe -Argument ('/c "' + $runner + '"') -WorkingDirectory $env:SystemRoot
        Register-ScheduledTask -TaskName $taskName -Action $action -User $Account -Password $plain -RunLevel Highest -Force | Out-Null
        Start-ScheduledTask -TaskName $taskName
        Write-Ab ($Label + ' task started, waiting up to ' + $TimeoutSec + ' s')

        $deadline = (Get-Date).AddSeconds($TimeoutSec)
        while ($true) {
            $state = ''
            try { $state = [string](Get-ScheduledTask -TaskName $taskName -ErrorAction Stop).State } catch { $state = '' }
            if ($state -eq 'Ready') { break }
            if ((Get-Date) -gt $deadline) { $result.timeout = $true; break }
            Start-Sleep -Seconds 2
        }
        if ($result.timeout) {
            try { Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue } catch { }
            $result.code = -1
        } else {
            $info = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction SilentlyContinue
            if ($info) { $result.code = [int]$info.LastTaskResult }
        }
        if (Test-Path -LiteralPath $okPath) {
            $result.out = ([string](Get-Content -LiteralPath $okPath -Raw -Encoding Default)).Trim()
        }
        if (Test-Path -LiteralPath $errPath) {
            $result.err = (([string](Get-Content -LiteralPath $errPath -Raw -Encoding Default)).Trim() -split "`n")[0]
        }
    } catch {
        $result.note = $_.Exception.Message
    } finally {
        try { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue } catch { }
        foreach ($p in $granted) {
            try { $null = & $icacls $p /remove $Account } catch { }
        }
        if (Test-Path -LiteralPath $WorkPath) {
            try { Remove-Item -LiteralPath $WorkPath -Recurse -Force -ErrorAction SilentlyContinue } catch { }
        }
    }
    Write-Ab ($result.label + ' dir=' + $result.dir + ' grant=' + $result.grant + ' code=' + [string]$result.code + ' timeout=' + [string]$result.timeout + ' out="' + $result.out + '"' + $(if ($result.err) { ' err="' + $result.err + '"' } else { '' }) + $(if ($result.note) { ' note="' + $result.note + '"' } else { '' }))
    return $result
}

$tag = [guid]::NewGuid().ToString('N')
$variantA = Invoke-Variant -Label 'A' -WorkPath (Join-Path $tempRoot ('perpl-ab-a-' + $tag)) -TraversePaths @()
if (-not (Test-Path -LiteralPath $WorkRoot)) { $null = New-Item -ItemType Directory -Path $WorkRoot -Force }
$parents = @()
$parts = $WorkRoot.TrimEnd('\').Split('\')
for ($i = 1; $i -lt $parts.Count; $i++) { $parents += ($parts[0..($i - 1)] -join '\') + '\' + $parts[$i] }
$variantB = Invoke-Variant -Label 'B' -WorkPath (Join-Path $WorkRoot ('perpl-ab-b-' + $tag)) -TraversePaths $parents

# Expected: variant A fails (timeout, non-zero code or no output file), variant B gives code 0
# and the word ok in probe.out. Anything else means the diagnosis does not hold on this node.
$failedA = ($variantA.timeout -or $variantA.code -ne 0 -or $variantA.out -ne 'ok')
$goodB = ((-not $variantB.timeout) -and $variantB.code -eq 0 -and $variantB.out -eq 'ok')
Write-Ab ('A expected_failure=' + [string]$failedA)
Write-Ab ('B expected_success=' + [string]$goodB)
if ($failedA -and $goodB) {
    Write-Ab 'RESULT=expected'
    exit 0
}
Write-Ab 'RESULT=unexpected'
exit 1
