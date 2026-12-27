# collect-versions-laptop2.ps1 — read-only съём версий прод-стека laptop_2 для
# лока манифеста установщика FOK (releases/manifest.json). Запускается на
# laptop_2, ничего не меняет. Результат: state\ops\versions-lock.json.
#
# powershell -ExecutionPolicy Bypass -File tools\collect-versions-laptop2.ps1

$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Get-CmdVersion {
    # Параметр НЕ называется Args: $Args — автоматическая переменная PowerShell,
    # имя не привязывается (доказано живым тестом 27.12: Args=[] против
    # ArgLine=['-c','echo hi']). Из-за этого дети запускались без аргументов и
    # висели в REPL — пять двойных таймаутов по 60 с на каждый прогон S3.
    param([string]$Exe, [string]$ArgLine, [string]$WorkingDirectory)
    if (-not (Test-Path -LiteralPath $Exe)) { return $null }
    # Один защитный повтор на пустой stdout и на таймаут; попытки, код возврата,
    # длительность и stderr — в лок для разбора (живые прогоны 27.12).
    $lastExit = -1
    for ($attempt = 1; $attempt -le 2; $attempt++) {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $Exe
        $psi.Arguments = $ArgLine
        $psi.WorkingDirectory = $WorkingDirectory
        $psi.UseShellExecute = $false
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $p = New-Object System.Diagnostics.Process
        $p.StartInfo = $psi
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $null = $p.Start()
        # Таймаут — тоже повод для повтора (живой прогон 27.12: python_base
        # version=TIMEOUT attempts=1, повтор задумывался только на пустой stdout).
        if (-not $p.WaitForExit(60000)) {
            try { $p.Kill(); $p.WaitForExit() } catch {}
            try { $lastExit = $p.ExitCode } catch { $lastExit = -2 }
            $sw.Stop()
            if ($attempt -lt 2) { continue }
            return @{ stdout = 'TIMEOUT'; exit = $lastExit; attempts = $attempt; ms = $sw.ElapsedMilliseconds }
        }
        $stdout = $p.StandardOutput.ReadToEnd().Trim()
        $stderr = $p.StandardError.ReadToEnd().Trim()
        $sw.Stop()
        $lastExit = $p.ExitCode
        if ($stdout) { return @{ stdout = $stdout; exit = $lastExit; attempts = $attempt; ms = $sw.ElapsedMilliseconds; stderr = $stderr } }
    }
    return @{ stdout = ''; exit = $lastExit; attempts = 2 }
}

$root = 'C:\Perpl_onprem'
$out = [ordered]@{
    ts = (Get-Date).ToUniversalTime().ToString('o')
    node = 'node-v22.24.0-win-x64\node.exe'
    python = $null
    prefect = $null
    nssm = $null
    ngrok = $null
    opencode = $null
    agentsecrets_cli = $null
    keychain_auth = $null
}

$nodeExe = Join-Path $root 'releases\node\node-v22.24.0-win-x64\node.exe'
$nodeV = Get-CmdVersion -Exe $nodeExe -ArgLine '--version' -WorkingDirectory (Split-Path $nodeExe)
$out.node = @{ path = $nodeExe; version = $nodeV.stdout }

$pyExe = Join-Path $root 'releases\prefect-venv\Scripts\python.exe'
$pyV = Get-CmdVersion -Exe $pyExe -ArgLine '--version' -WorkingDirectory (Split-Path $pyExe)
$out.python = @{ path = $pyExe; version = $pyV.stdout }

# Базовый интерпретатор venv: pyvenv.cfg -> home
$cfg = Join-Path $root 'releases\prefect-venv\pyvenv.cfg'
if (Test-Path $cfg) {
    # $HOME в PowerShell только для чтения — переменная называется $venvHome.
    $venvHome = (Get-Content $cfg | Where-Object { $_ -match '^home\s*=' }) -replace 'home\s*=\s*',''
    if ($venvHome) {
        $basePy = Join-Path $venvHome.Trim() 'python.exe'
        if (Test-Path $basePy) {
            $baseV = Get-CmdVersion -Exe $basePy -ArgLine '--version' -WorkingDirectory $venvHome.Trim()
            $out.python_base = @{ path = $basePy; version = $baseV.stdout; from = 'pyvenv.cfg'; attempts = $baseV.attempts; exit = $baseV.exit; ms = $baseV.ms; stderr = $baseV.stderr }
        }
    }
}

$prefectV = Get-CmdVersion -Exe $pyExe -ArgLine '-m prefect version' -WorkingDirectory (Split-Path $pyExe)
$out.prefect = @{ version = $prefectV.stdout }

$nssmExe = Join-Path $root 'tools\nssm.exe'
if (-not (Test-Path $nssmExe)) {
    $found = Get-ChildItem $root -Recurse -Filter 'nssm.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { $nssmExe = $found.FullName }
}
if (Test-Path $nssmExe) {
    # Команда 'version' появилась в nssm 26.04.2017 (коммит 'Added --version
    # command'), а на узле стоит релиз 2.24 от 31.08.2014: аргумент он не знает
    # и уходит в usage() — без консольного окна (GetConsoleWindow()=NULL) это
    # popup MessageBox, процесс висит до клика. Живое подтверждение 27.12:
    # nssm=TIMEOUT при мгновенных node/python/prefect. Версия снимается из
    # ресурса VERSIONINFO без запуска процесса — метод уже доказан на этом же
    # бинарнике в install-perpl-services.ps1 (NSSM_VERSION, матч 2\.24).
    $nssmVer = ''
    try { $nssmVer = [Diagnostics.FileVersionInfo]::GetVersionInfo($nssmExe).FileVersion } catch { $nssmVer = '' }
    if (-not $nssmVer) { try { $nssmVer = [Diagnostics.FileVersionInfo]::GetVersionInfo($nssmExe).ProductVersion } catch { $nssmVer = '' } }
    $f = Get-Item $nssmExe
    $out.nssm = @{ path = $nssmExe; version = $nssmVer; size = $f.Length; sha256 = (Get-FileHash $nssmExe -Algorithm SHA256).Hash }
}

# Реальный бинарь ngrok разрешаем из конфигурации службы (PathName): после
# перехода на платный тариф агент переехал в releases\ngrok, старый путь
# C:\Perpl_onprem\ngrok\ngrok.exe на узле отсутствует (факт 27.12).
$ngrokExe = $null
$ngrokSvc = Get-CimInstance Win32_Service -Filter "Name='ngrok'" -ErrorAction SilentlyContinue
if ($ngrokSvc -and $ngrokSvc.PathName) {
    $first = ($ngrokSvc.PathName -split '\s+')[0].Trim('"')
    if ($first -and (Test-Path -LiteralPath $first)) { $ngrokExe = $first }
}
if (-not $ngrokExe) { $ngrokExe = Join-Path $root 'ngrok\ngrok.exe' }
if (Test-Path -LiteralPath $ngrokExe) {
    $f = Get-Item -LiteralPath $ngrokExe
    $out.ngrok = @{ path = $ngrokExe; size = $f.Length; sha256 = (Get-FileHash -LiteralPath $ngrokExe -Algorithm SHA256).Hash }
} else {
    # файл не найден — пишем это явно, а не молчаливый null в локе
    $out.ngrok = @{ missing = $ngrokExe }
}

# opencode: движок поднимается start-opencode.cmd; версия снимается из самого бинаря,
# путь ищется по образцу dist как на laptop_2.
$ocCandidates = @(Get-ChildItem (Join-Path $root 'releases') -Recurse -Filter 'opencode*.exe' -ErrorAction SilentlyContinue | Select-Object -First 3)
$ocList = @()
foreach ($c in $ocCandidates) {
    $ocList += @{ path = $c.FullName; size = $c.Length; sha256 = (Get-FileHash $c.FullName -Algorithm SHA256).Hash }
}
$out.opencode = $ocList

# AgentSecrets CLI: базовый бинарь и копии.
$asPath = 'C:\Users\pplx_svc\.agentsecrets\bin\agentsecrets.exe_3.4.0'
if (Test-Path $asPath) {
    $f = Get-Item $asPath
    $asV = Get-CmdVersion -Exe $asPath -ArgLine '--version' -WorkingDirectory (Split-Path $asPath)
    $out.agentsecrets_cli = @{ path = $asPath; version = $asV.stdout; size = $f.Length; sha256 = (Get-FileHash $asPath -Algorithm SHA256).Hash }
}
$kcaPath = 'C:\Users\pplx_svc\.agentsecrets\bin\keychain-auth.exe'
if (Test-Path $kcaPath) {
    $out.keychain_auth = @{ path = $kcaPath; size = (Get-Item $kcaPath).Length; sha256 = (Get-FileHash $kcaPath -Algorithm SHA256).Hash }
}

$outPath = Join-Path $root 'state\ops\versions-lock.json'
$out | ConvertTo-Json -Depth 5 | Set-Content -Path $outPath -Encoding UTF8
Write-Host 'собрано:' $outPath
$outPath
