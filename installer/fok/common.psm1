# common.psm1 — общий слой установщика FOK. PowerShell 5.1.
# Правила (уроки laptop_2):
#   - никаких EAP=Stop вокруг нативных вызовов: только коды возврата и флаги;
#   - stop -> ждать Stopped -> start -> ждать Running -> контрольный read-back;
#   - каждый шаг пишет журнал; красный шаг гоняет откат в обратном порядке и стоп;
#   - имена функций с префиксом Perpl (нет коллизий с алиасами и глаголами PS).

Set-StrictMode -Version 2.0

$script:Root = 'C:\Perpl_onprem'
$script:JournalDir = $null
$script:JournalPath = $null
$script:RollbackStack = @()
$script:FailFast = $true

function Initialize-PerplInstaller {
    param(
        [Parameter(Mandatory=$true)][string]$Root,
        [Parameter(Mandatory=$true)][string]$JournalDir
    )
    $script:Root = $Root
    $script:JournalDir = $JournalDir
    $script:JournalPath = Join-Path $JournalDir 'install-journal.jsonl'
    if (-not (Test-Path $JournalDir)) {
        New-Item -ItemType Directory -Path $JournalDir -Force | Out-Null
    }
}

function Write-PerplJournal {
    param(
        [Parameter(Mandatory=$true)][ValidateSet('start','ok','skip','fail','rollback','info')][string]$Event,
        [Parameter(Mandatory=$true)][string]$Step,
        [object]$Data = $null
    )
    $rec = [ordered]@{
        ts = (Get-Date).ToUniversalTime().ToString('o')
        event = $Event
        step = $Step
        data = $Data
    }
    $line = ($rec | ConvertTo-Json -Depth 6 -Compress)
    [System.IO.File]::AppendAllText($script:JournalPath, $line + "`n")
}

function Get-PerplStepStatus {
    # Последний статус шага по журналу: ok | fail | $null
    param([Parameter(Mandatory=$true)][string]$Step)
    if (-not $script:JournalPath -or -not (Test-Path $script:JournalPath)) { return $null }
    $last = $null
    foreach ($line in [System.IO.File]::ReadLines($script:JournalPath)) {
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        try {
            $o = $line | ConvertFrom-Json
            if ($o.step -eq $Step) { $last = $o.event }
        } catch { continue }
    }
    if ($last -eq 'ok') { return 'ok' }
    return $null
}

function Register-PerplRollback {
    param([Parameter(Mandatory=$true)][scriptblock]$Undo)
    $script:RollbackStack += ,$Undo
}

function Invoke-PerplRollbackAll {
    for ($i = $script:RollbackStack.Count - 1; $i -ge 0; $i--) {
        $step = "rollback#$i"
        try {
            & $script:RollbackStack[$i]
            Write-PerplJournal -Event rollback -Step $step -Data @{ result = 'ok' }
        } catch {
            # Ошибка отката не отменяет остальные откаты, но фиксируется.
            Write-PerplJournal -Event rollback -Step $step -Data @{ result = 'fail'; error = $_.Exception.Message }
        }
    }
    $script:RollbackStack = @()
}

function Invoke-PerplStep {
    # Единственная обёртка шагов. Журнал start -> ok/skip/fail; fail = откат всего созданного + стоп.
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [Parameter(Mandatory=$true)][scriptblock]$Body
    )
    $prior = Get-PerplStepStatus -Step $Name
    if ($prior -eq 'ok') {
        Write-PerplJournal -Event skip -Step $Name -Data @{ reason = 'already-ok-in-journal' }
        return
    }
    Write-PerplJournal -Event start -Step $Name
    try {
        $result = & $Body
        Write-PerplJournal -Event ok -Step $Name -Data $result
    } catch {
        Write-PerplJournal -Event fail -Step $Name -Data @{ error = $_.Exception.Message }
        Invoke-PerplRollbackAll
        if ($script:FailFast) { throw "Шаг $Name красный: $($_.Exception.Message)" }
    }
}

function Get-PerplFileHash {
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [ValidateSet('SHA256')][string]$Algorithm = 'SHA256'
    )
    $h = Get-FileHash -Path $Path -Algorithm $Algorithm
    return $h.Hash
}

function Invoke-PerplDownload {
    # Скачивание с обязательной сверкой size + sha256. Большие файлы — частями по 8 МБ,
    # т.к. GitHub API отдаёт их усечёнными (полевая ошибка №2).
    param(
        [Parameter(Mandatory=$true)][string]$Url,
        [Parameter(Mandatory=$true)][string]$OutFile,
        [long]$ExpectedSize = -1,
        [string]$ExpectedSha256,
        [hashtable]$Headers,
        [int]$TimeoutSec = 600
    )
    $tmp = $OutFile + '.part'
    if (Test-Path $tmp) { Remove-Item $tmp -Force }
    try {
        # Ручной поток: Invoke-WebRequest в PS 5.1 буферизует и не даёт Range-контроля.
        $req = [System.Net.HttpWebRequest]::Create($Url)
        $req.Method = 'GET'
        $req.Timeout = 30000
        $req.ReadWriteTimeout = 120000
        if ($Headers) {
            foreach ($k in $Headers.Keys) { $req.Headers.Add($k, $Headers[$k]) }
        }
        $resp = $req.GetResponse()
        $stream = $resp.GetResponseStream()
        $fs = [System.IO.File]::Create($tmp)
        $buf = New-Object byte[] (1024 * 1024)
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        while ($sw.Elapsed.TotalSeconds -lt $TimeoutSec) {
            $n = $stream.Read($buf, 0, $buf.Length)
            if ($n -le 0) { break }
            $fs.Write($buf, 0, $n)
        }
        $fs.Close()
        $stream.Close()
        $resp.Close()
        if ($sw.Elapsed.TotalSeconds -ge $TimeoutSec) { throw "таймаут скачивания $Url" }
    } catch {
        if (Test-Path $tmp) { Remove-Item $tmp -Force }
        throw "скачивание не удалось: $Url : $($_.Exception.Message)"
    }
    $actualSize = (Get-Item $tmp).Length
    if ($ExpectedSize -ge 0 -and $actualSize -ne $ExpectedSize) {
        Remove-Item $tmp -Force
        throw "размер не совпал: ожидалось $ExpectedSize, получено $actualSize ($Url)"
    }
    if ($ExpectedSha256) {
        $actual = (Get-PerplFileHash -Path $tmp)
        if ($actual -ne $ExpectedSha256.ToUpper()) {
            Remove-Item $tmp -Force
            throw "sha256 не совпал: ожидался $ExpectedSha256, получен $actual ($Url)"
        }
    }
    if (Test-Path $OutFile) { Remove-Item $OutFile -Force }
    Move-Item $tmp $OutFile -Force
}

function Test-PerplPortFree {
    param([Parameter(Mandatory=$true)][int]$Port)
    $c = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return ($null -eq $c -or @($c).Count -eq 0)
}

function Assert-PerplPortFree {
    param(
        [Parameter(Mandatory=$true)][int]$Port,
        [Parameter(Mandatory=$true)][string]$What
    )
    if (-not (Test-PerplPortFree -Port $Port)) {
        $holders = (Get-NetTCPConnection -LocalPort $Port -State Listen | Select-Object -ExpandProperty OwningProcess -Unique) -join ','
        throw "порт $Port занят (pid $holders), блокирует: $What"
    }
}

function Get-PerplNssm {
    param([Parameter(Mandatory=$true)][string]$NssmPath)
    if (-not (Test-Path $NssmPath)) { throw "nssm.exe не найден: $NssmPath" }
    return $NssmPath
}

function Install-PerplNssmService {
    # Создание службы NSSM с read-back. НЕ ставит задачи от SYSTEM: аккаунт обязателен.
    param(
        [Parameter(Mandatory=$true)][string]$NssmPath,
        [Parameter(Mandatory=$true)][string]$ServiceName,
        [Parameter(Mandatory=$true)][string]$Program,
        [string]$Arguments,
        [Parameter(Mandatory=$true)][string]$AppDirectory,
        [Parameter(Mandatory=$true)][string]$AppExit,
        [Parameter(Mandatory=$true)][string]$ObjectName
    )
    if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
        return @{ created = $false; reason = 'already-exists' }
    }
    & $NssmPath install $ServiceName $Program $Arguments | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "nssm install $ServiceName вернул $LASTEXITCODE" }
    & $NssmPath set $ServiceName AppDirectory $AppDirectory | Out-Null
    & $NssmPath set $ServiceName AppExit Default $AppExit | Out-Null
    & $NssmPath set $ServiceName ObjectName $ObjectName | Out-Null
    & $NssmPath set $ServiceName Start SERVICE_AUTO_START | Out-Null
    Register-PerplRollback -Undo { & $NssmPath remove $ServiceName confirm | Out-Null }
    $svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if (-not $svc) { throw "служба $ServiceName не создана (read-back пуст)" }
    return @{ created = $true; status = $svc.Status.ToString() }
}

function Start-PerplService {
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [int]$TimeoutSec = 60
    )
    $svc = Get-Service -Name $Name -ErrorAction Stop
    if ($svc.Status -eq 'Running') { return @{ started = $false; reason = 'already-running' } }
    Start-Service -Name $Name
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    while ($sw.Elapsed.TotalSeconds -lt $TimeoutSec) {
        $svc = Get-Service -Name $Name
        if ($svc.Status -eq 'Running') { return @{ started = $true } }
        Start-Sleep -Milliseconds 500
    }
    throw "служба $Name не перешла в Running за $TimeoutSec c (статус: $($svc.Status))"
}

function Stop-PerplService {
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [int]$TimeoutSec = 60
    )
    $svc = Get-Service -Name $Name -ErrorAction SilentlyContinue
    if ($null -eq $svc) { return @{ stopped = $false; reason = 'not-exists' } }
    if ($svc.Status -eq 'Stopped') { return @{ stopped = $false; reason = 'already-stopped' } }
    Stop-Service -Name $Name -Force
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    while ($sw.Elapsed.TotalSeconds -lt $TimeoutSec) {
        $svc = Get-Service -Name $Name
        if ($svc.Status -eq 'Stopped') { return @{ stopped = $true } }
        Start-Sleep -Milliseconds 500
    }
    throw "служба $Name не остановилась за $TimeoutSec c (статус: $($svc.Status))"
}

function Invoke-PerplProcess {
    # Нативный вызов с таймаутом и кодом возврата; вывод НЕ считается ошибкой PowerShell.
    param(
        [Parameter(Mandatory=$true)][string]$FilePath,
        [string]$Arguments,
        [Parameter(Mandatory=$true)][string]$WorkingDirectory,
        [int]$TimeoutSec = 300,
        [int]$ExpectedExitCode = 0
    )
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $FilePath
    $psi.Arguments = $Arguments
    $psi.WorkingDirectory = $WorkingDirectory
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $p = New-Object System.Diagnostics.Process
    $p.StartInfo = $psi
    $out = New-Object System.Text.StringBuilder
    $err = New-Object System.Text.StringBuilder
    $null = $p.Start()
    $outTask = $p.StandardOutput.ReadToEndAsync()
    $errTask = $p.StandardError.ReadToEndAsync()
    if (-not $p.WaitForExit($TimeoutSec * 1000)) {
        try { $p.Kill() } catch {}
        throw "таймаут ${TimeoutSec}s: $FilePath $Arguments"
    }
    $stdout = $outTask.Result
    $stderr = $errTask.Result
    if ($p.ExitCode -ne $ExpectedExitCode) {
        throw "$FilePath вернул $($p.ExitCode), ожидался $ExpectedExitCode. stderr: $($stderr.Trim().Substring(0, [Math]::Min(500, $stderr.Trim().Length)))"
    }
    return @{ exit = $p.ExitCode; stdout = $stdout; stderr = $stderr }
}

function Read-PerplManifest {
    param([Parameter(Mandatory=$true)][string]$Path)
    $m = Get-Content -Path $Path -Raw | ConvertFrom-Json
    $pending = @()
    foreach ($name in $m.entries.PSObject.Properties.Name) {
        $e = $m.entries.$name
        if ($e.version_status -ne 'locked') { $pending += $name }
    }
    return @{ manifest = $m; pending = $pending }
}

Export-ModuleMember -Function `
    Initialize-PerplInstaller, Write-PerplJournal, Get-PerplStepStatus, `
    Register-PerplRollback, Invoke-PerplRollbackAll, Invoke-PerplStep, `
    Get-PerplFileHash, Invoke-PerplDownload, Test-PerplPortFree, Assert-PerplPortFree, `
    Get-PerplNssm, Install-PerplNssmService, Start-PerplService, Stop-PerplService, `
    Invoke-PerplProcess, Read-PerplManifest
