# node-return-batch-fok.ps1 - staged node queue for the return of the control channel.
# Runs on laptop_2 in live Windows PowerShell 5.1. Read-only, except the self-test
# marker in state\ops and a temporary rollback journal under %TEMP% (both removed
# by the stage that creates them).
#
# ORDER. Each stage prints its own protocol and stops the whole batch on red:
#   S1 parse    - [scriptblock]::Create over every installer PS file, both collectors
#                 and the bootstrap. Parse only: nothing is executed.
#   S2 selftest - Register-PerplRollback with explicit arguments and a marker file in
#                 state\ops, then Invoke-PerplRollbackAll. Green only when the marker
#                 file is gone, the variable arrived into the script scope and the
#                 pending rollback count is back to zero.
#   S3 versions - collect-versions-laptop2.ps1, then read back
#                 state\ops\versions-lock.json: parses, ts present, fields reported.
#   S4 stack    - collect-stack-services-laptop2.ps1, then read back
#                 state\ops\stack-services-lock.json: parses, ts present, every present
#                 service carries depend_on_service and listen_ports, top level carries
#                 prefect_pip_freeze. Listeners are reported per service.
#
# FORBIDDEN in this batch: no vault reads, no service start or stop, no nssm set,
# no ngrok calls, no changes to the node configuration. The storage package is NOT
# part of this queue: it goes separately on GO.
#
# PROTOCOL FORMAT. One line per check: [STAGE] key=value ... Red ends the batch with
# [BATCH] RED stage=Sx and exit code 1; green ends with [BATCH] GREEN stages=...
#
# powershell -NoProfile -ExecutionPolicy Bypass -File tools\node-return-batch-fok.ps1

param(
    [string]$RepoRoot = '',
    [string]$StateOps = 'C:\Perpl_onprem\state\ops',
    [string[]]$Stages = @('S1', 'S2', 'S3', 'S4')
)

$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Write-Proto([string]$Stage, [string]$Text) {
    [Console]::Out.WriteLine(('[' + $Stage + '] ' + $Text))
}

function New-Result([bool]$Ok, [int]$Code, [string]$Detail) {
    return @{ ok = $Ok; code = $Code; detail = $Detail }
}

if (-not $RepoRoot) {
    # The script lives in <repo>\tools, so the repo root is its parent folder.
    $RepoRoot = Split-Path -Parent $PSScriptRoot
}
$RepoRoot = (Resolve-Path -LiteralPath $RepoRoot).Path.TrimEnd('\')
Write-Proto 'BATCH' ('repo=' + $RepoRoot + ' state=' + $StateOps + ' stages=' + ($Stages -join ','))

# ---------------------------------------------------------------- S1 parse

function Get-ParseTargets {
    $list = @()
    $boot = Join-Path $RepoRoot 'bootstrap'
    if (Test-Path -LiteralPath $boot) {
        $list += @(Get-ChildItem -LiteralPath $boot -File -Recurse -Include '*.ps1')
    }
    $inst = Join-Path $RepoRoot 'installer\fok'
    if (Test-Path -LiteralPath $inst) {
        $list += @(Get-ChildItem -LiteralPath $inst -File -Recurse -Include '*.ps1', '*.psm1')
    }
    foreach ($rel in @('tools\collect-versions-laptop2.ps1', 'tools\collect-stack-services-laptop2.ps1')) {
        $p = Join-Path $RepoRoot $rel
        if (Test-Path -LiteralPath $p) { $list += @(Get-Item -LiteralPath $p) }
    }
    # сам батч тоже входит в состав проверки: files= в summary совпадает с манифестом
    $list += @(Get-Item -LiteralPath ($PSCommandPath))
    return @($list)
}

function Invoke-StageParse {
    $targets = Get-ParseTargets
    if ($targets.Count -eq 0) {
        Write-Proto 'S1' 'RED no targets found under repo'
        return (New-Result $false 1 'no parse targets')
    }
    $ok = 0
    $bad = 0
    foreach ($f in $targets) {
        $rel = $f.FullName.Substring($RepoRoot.Length).TrimStart('\')
        try {
            $text = [System.IO.File]::ReadAllText($f.FullName)
            $null = [scriptblock]::Create($text)
            $ok++
            Write-Proto 'S1' ('ok file=' + $rel + ' bytes=' + $f.Length)
        } catch {
            $bad++
            Write-Proto 'S1' ('FAIL file=' + $rel + ' err=' + $_.Exception.Message)
        }
    }
    Write-Proto 'S1' ('summary files=' + $targets.Count + ' ok=' + $ok + ' fail=' + $bad)
    if ($bad -gt 0) { return (New-Result $false 2 ('parse failures: ' + $bad)) }
    return (New-Result $true 0 ('parsed ' + $ok + ' files'))
}

# ------------------------------------------------------------- S2 selftest

function Invoke-StageSelfTest {
    $modPath = Join-Path $RepoRoot 'installer\fok\common.psm1'
    if (-not (Test-Path -LiteralPath $modPath)) {
        Write-Proto 'S2' ('RED common.psm1 not found: ' + $modPath)
        return (New-Result $false 10 'common.psm1 absent')
    }
    if (-not (Test-Path -LiteralPath $StateOps)) {
        Write-Proto 'S2' ('RED state ops directory not found: ' + $StateOps)
        return (New-Result $false 11 'state ops absent')
    }
    $marker = Join-Path $StateOps 'node-return-selftest.marker'
    $tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('perpl-selftest-' + [guid]::NewGuid().ToString('N'))
    $preexisting = Test-Path -LiteralPath $marker
    if ($preexisting) { Write-Proto 'S2' 'warn marker existed before the test, it is overwritten' }
    try {
        Import-Module -Name $modPath -Force -ErrorAction Stop
        Write-Proto 'S2' ('imported ' + (Split-Path -Leaf $modPath))
        Initialize-PerplInstaller -Root $tmp -JournalDir (Join-Path $tmp 'journal')
        Write-Proto 'S2' ('journal temp=' + $tmp)
        Set-Content -LiteralPath $marker -Value 'node-return-selftest' -Encoding ASCII -ErrorAction Stop
        if (-not (Test-Path -LiteralPath $marker)) {
            Write-Proto 'S2' ('RED marker not created: ' + $marker)
            return (New-Result $false 12 'marker not created')
        }
        Write-Proto 'S2' ('marker created path=' + $marker)
        $script:SelftestReached = $false
        $undo = {
            param($m)
            Remove-Item -LiteralPath $m -Force -ErrorAction Stop
            $script:SelftestReached = $true
        }
        Register-PerplRollback -Undo $undo -UndoArgs @($marker)
        $pending = Get-PerplPendingRollbackCount
        Write-Proto 'S2' ('registered pending=' + $pending)
        Invoke-PerplRollbackAll
        $afterPending = Get-PerplPendingRollbackCount
        $markerGone = -not (Test-Path -LiteralPath $marker)
        $reached = [bool]$script:SelftestReached
        Write-Proto 'S2' ('check marker_gone=' + $markerGone + ' variable_arrived=' + $reached + ' pending_after=' + $afterPending)
        $fails = @()
        if (-not $markerGone) { $fails += 'marker_still_present' }
        if (-not $reached) { $fails += 'variable_not_arrived' }
        if ($afterPending -ne 0) { $fails += ('pending_' + $afterPending) }
        if ($fails.Count -gt 0) {
            Write-Proto 'S2' ('RED ' + ($fails -join ' '))
            return (New-Result $false 13 ($fails -join ' '))
        }
        Write-Proto 'S2' 'summary rollback chain green'
        return (New-Result $true 0 'rollback self-test green')
    } catch {
        Write-Proto 'S2' ('RED err=' + $_.Exception.Message)
        return (New-Result $false 14 $_.Exception.Message)
    } finally {
        if (Test-Path -LiteralPath $marker) {
            try { Remove-Item -LiteralPath $marker -Force -ErrorAction Stop } catch { }
            Write-Proto 'S2' 'warn leftover marker removed by the stage'
        }
        if (Test-Path -LiteralPath $tmp) {
            try { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction Stop } catch { }
        }
    }
}

# ------------------------------------------------------ S3/S4 shared runner

function Invoke-ChildScript([string]$ScriptPath) {
    $psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    if (-not (Test-Path -LiteralPath $psExe)) {
        return @{ code = 91; text = 'powershell.exe not found' }
    }
    $output = & $psExe -NoProfile -ExecutionPolicy Bypass -File $ScriptPath 2>&1
    $code = $LASTEXITCODE
    $text = ($output | Out-String).Trim()
    return @{ code = $code; text = $text }
}

function Read-LockJson([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    try {
        $raw = [System.IO.File]::ReadAllText($Path)
        return ($raw | ConvertFrom-Json)
    } catch {
        return $null
    }
}

function Get-PropValue($Object, [string]$Name) {
    if ($null -eq $Object) { return $null }
    if (-not $Object.PSObject.Properties[$Name]) { return $null }
    return $Object.$Name
}

# ------------------------------------------------------------- S3 versions

function Invoke-StageVersions {
    $scriptPath = Join-Path $RepoRoot 'tools\collect-versions-laptop2.ps1'
    if (-not (Test-Path -LiteralPath $scriptPath)) {
        Write-Proto 'S3' ('RED collector not found: ' + $scriptPath)
        return (New-Result $false 20 'versions collector absent')
    }
    $run = Invoke-ChildScript -ScriptPath $scriptPath
    Write-Proto 'S3' ('collector rc=' + $run.code)
    if ($run.text) {
        foreach ($line in ($run.text -split "`n")) {
            $t = $line.Trim()
            if ($t) { Write-Proto 'S3' ('out ' + $t) }
        }
    }
    if ($run.code -ne 0) { return (New-Result $false 21 ('collector rc=' + $run.code)) }
    $lockPath = Join-Path $StateOps 'versions-lock.json'
    if (-not (Test-Path -LiteralPath $lockPath)) {
        Write-Proto 'S3' ('RED artifact not found: ' + $lockPath)
        return (New-Result $false 22 'versions lock absent')
    }
    $doc = Read-LockJson -Path $lockPath
    if ($null -eq $doc) {
        Write-Proto 'S3' ('RED artifact is not valid JSON: ' + $lockPath)
        return (New-Result $false 23 'versions lock unparsable')
    }
    $size = (Get-Item -LiteralPath $lockPath).Length
    $ts = Get-PropValue $doc 'ts'
    Write-Proto 'S3' ('artifact=' + $lockPath + ' bytes=' + $size + ' ts=' + $ts)
    if (-not $ts) {
        Write-Proto 'S3' 'RED ts is empty'
        return (New-Result $false 24 'versions lock without ts')
    }
    $fields = @('node', 'python', 'prefect', 'nssm', 'ngrok', 'opencode', 'agentsecrets_cli', 'keychain_auth')
    $empty = 0
    foreach ($name in $fields) {
        $v = Get-PropValue $doc $name
        $present = $doc.PSObject.Properties[$name] -ne $null
        $state = 'empty'
        if ($v) { $state = 'set' }
        if ($state -eq 'empty') { $empty++ }
        Write-Proto 'S3' ('field ' + $name + '=' + $state + ' present=' + $present)
    }
    # Значения версий: присутствие поля не гарантирует значение. Прогоны 1-6
    # клали в lock TIMEOUT/пустые строки, а гейт смотрел только присутствие
    # полей (пустой счётчик empty считал null-поля, не значения). Теперь
    # node/python/python_base/prefect/nssm обязаны иметь живое значение.
    $verNames = @('node', 'python', 'prefect', 'nssm', 'agentsecrets_cli')
    $gateNames = @('node', 'python', 'prefect', 'nssm')
    $badVersions = @()
    foreach ($name in $verNames) {
        $v = Get-PropValue $doc $name
        $ver = ''
        if ($null -ne $v) { $ver = [string](Get-PropValue $v 'version') }
        Write-Proto 'S3' ('version ' + $name + '=' + $ver)
        if (($gateNames -contains $name) -and ([string]::IsNullOrWhiteSpace($ver) -or ($ver -eq 'TIMEOUT'))) {
            $badVersions += $name
        }
    }
    $pbPresent = $doc.PSObject.Properties['python_base'] -ne $null
    $pbVersion = ''
    $pbAttempts = ''
    if ($pbPresent) {
        $pb = Get-PropValue $doc 'python_base'
        $pbVersion = Get-PropValue $pb 'version'
        $pbAttempts = Get-PropValue $pb 'attempts'
    }
    Write-Proto 'S3' ('python_base present=' + $pbPresent + ' version=' + $pbVersion + ' attempts=' + $pbAttempts)
    if ($pbPresent -and (([string]::IsNullOrWhiteSpace([string]$pbVersion)) -or ($pbVersion -eq 'TIMEOUT'))) {
        $badVersions += 'python_base'
    }
    $ng = Get-PropValue $doc 'ngrok'
    $ngSha = ''
    $ngMissing = ''
    if ($null -ne $ng) {
        $ngSha = Get-PropValue $ng 'sha256'
        $ngMissing = Get-PropValue $ng 'missing'
    }
    Write-Proto 'S3' ('ngrok found=' + ([bool]$ngSha) + ' missing=' + $ngMissing)
    if (-not $ngSha) { $badVersions += 'ngrok' }
    Write-Proto 'S3' ('summary fields=' + $fields.Count + ' empty=' + $empty + ' bad_versions=' + ($badVersions -join ','))
    if ($badVersions.Count -gt 0) {
        return (New-Result $false 26 ('versions lock bad values: ' + ($badVersions -join ',')))
    }
    return (New-Result $true 0 ('versions lock ok, empty fields: ' + $empty))
}

# ---------------------------------------------------------------- S4 stack

function Invoke-StageStack {
    $scriptPath = Join-Path $RepoRoot 'tools\collect-stack-services-laptop2.ps1'
    if (-not (Test-Path -LiteralPath $scriptPath)) {
        Write-Proto 'S4' ('RED collector not found: ' + $scriptPath)
        return (New-Result $false 30 'stack collector absent')
    }
    $run = Invoke-ChildScript -ScriptPath $scriptPath
    Write-Proto 'S4' ('collector rc=' + $run.code)
    if ($run.text) {
        foreach ($line in ($run.text -split "`n")) {
            $t = $line.Trim()
            if ($t) { Write-Proto 'S4' ('out ' + $t) }
        }
    }
    if ($run.code -ne 0) { return (New-Result $false 31 ('collector rc=' + $run.code)) }
    $lockPath = Join-Path $StateOps 'stack-services-lock.json'
    if (-not (Test-Path -LiteralPath $lockPath)) {
        Write-Proto 'S4' ('RED artifact not found: ' + $lockPath)
        return (New-Result $false 32 'stack lock absent')
    }
    $doc = Read-LockJson -Path $lockPath
    if ($null -eq $doc) {
        Write-Proto 'S4' ('RED artifact is not valid JSON: ' + $lockPath)
        return (New-Result $false 33 'stack lock unparsable')
    }
    $size = (Get-Item -LiteralPath $lockPath).Length
    $ts = Get-PropValue $doc 'ts'
    Write-Proto 'S4' ('artifact=' + $lockPath + ' bytes=' + $size + ' ts=' + $ts)
    if (-not $ts) {
        Write-Proto 'S4' 'RED ts is empty'
        return (New-Result $false 34 'stack lock without ts')
    }
    $freeze = $doc.PSObject.Properties['prefect_pip_freeze'] -ne $null
    $freezeCount = 0
    if ($freeze) {
        $freezeValue = $doc.prefect_pip_freeze
        if ($null -ne $freezeValue) { $freezeCount = @($freezeValue).Count }
    }
    Write-Proto 'S4' ('prefect_pip_freeze present=' + $freeze + ' entries=' + $freezeCount)
    $services = @($doc.services)
    Write-Proto 'S4' ('services=' + $services.Count)
    $fails = @()
    if ($services.Count -lt 9) { $fails += ('services_' + $services.Count) }
    foreach ($s in $services) {
        $name = Get-PropValue $s 'name'
        $present = Get-PropValue $s 'present'
        if (-not $name) { $fails += 'entry_without_name'; continue }
        if ($present -ne $true) {
            Write-Proto 'S4' ('svc ' + $name + ' present=false')
            continue
        }
        $state = Get-PropValue $s 'state'
        $account = Get-PropValue $s 'account'
        $hasDeps = $s.PSObject.Properties['depend_on_service'] -ne $null
        $hasPorts = $s.PSObject.Properties['listen_ports'] -ne $null
        $depCount = 0
        $portCount = 0
        if ($hasDeps) {
            $depValue = $s.depend_on_service
            if ($null -ne $depValue) { $depCount = @($depValue).Count }
        }
        if ($hasPorts) {
            $portValue = $s.listen_ports
            if ($null -ne $portValue) { $portCount = @($portValue).Count }
        }
        if (-not $hasDeps) { $fails += ($name + '_without_depend_on_service') }
        if (-not $hasPorts) { $fails += ($name + '_without_listen_ports') }
        Write-Proto 'S4' ('svc ' + $name + ' present=true state=' + $state + ' account=' + $account + ' deps=' + $depCount + ' ports=' + $portCount)
    }
    if (-not $freeze) { $fails += 'without_prefect_pip_freeze' }
    $withKeys = 0; $withEnv = 0; $withSha = 0; $withMissing = 0; $withErr = 0
    foreach ($s in $services) {
        if (@(Get-PropValue $s 'appparameters_keys').Count -gt 0) { $withKeys++ }
        if (@(Get-PropValue $s 'env_var_names').Count -gt 0) { $withEnv++ }
        if (Get-PropValue $s 'app_exe_sha256') { $withSha++ }
        if (Get-PropValue $s 'app_exe_missing') { $withMissing++ }
        if (Get-PropValue $s 'app_exe_error') { $withErr++ }
    }
    Write-Proto 'S4' ('nssm_quality params_keys=' + $withKeys + ' env_names=' + $withEnv + ' exe_sha256=' + $withSha + ' exe_missing=' + $withMissing + ' exe_error=' + $withErr)
    Write-Proto 'S4' ('summary services=' + $services.Count + ' fails=' + $fails.Count)
    if ($fails.Count -gt 0) {
        Write-Proto 'S4' ('RED ' + ($fails -join ' '))
        return (New-Result $false 35 ($fails -join ' '))
    }
    return (New-Result $true 0 ('stack lock ok, services: ' + $services.Count))
}

# ------------------------------------------------------------------- main

$failed = $null
foreach ($stage in $Stages) {
    $r = $null
    switch ($stage) {
        'S1' { $r = Invoke-StageParse }
        'S2' { $r = Invoke-StageSelfTest }
        'S3' { $r = Invoke-StageVersions }
        'S4' { $r = Invoke-StageStack }
        default { $r = New-Result $false 90 ('unknown stage ' + $stage) }
    }
    if (-not $r.ok) {
        $failed = $stage
        Write-Proto $stage ('RED code=' + $r.code + ' detail=' + $r.detail)
        break
    }
    Write-Proto $stage ('GREEN code=' + $r.code + ' detail=' + $r.detail)
}

if ($failed) {
    Write-Proto 'BATCH' ('RED stage=' + $failed)
    exit 1
}
Write-Proto 'BATCH' ('GREEN stages=' + ($Stages -join ','))
exit 0
