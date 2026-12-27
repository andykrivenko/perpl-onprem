# collect-versions-laptop2.ps1 — read-only съём версий прод-стека laptop_2 для
# лока манифеста установщика FOK (releases/manifest.json). Запускается на
# laptop_2, ничего не меняет. Результат: state\ops\versions-lock.json.
#
# powershell -ExecutionPolicy Bypass -File tools\collect-versions-laptop2.ps1

$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Get-CmdVersion {
    param([string]$Exe, [string]$Args, [string]$WorkingDirectory)
    if (-not (Test-Path $Exe)) { return $null }
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $Exe
    $psi.Arguments = $Args
    $psi.WorkingDirectory = $WorkingDirectory
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $p = New-Object System.Diagnostics.Process
    $p.StartInfo = $psi
    $null = $p.Start()
    if (-not $p.WaitForExit(60000)) { try { $p.Kill() } catch {}; return 'TIMEOUT' }
    return @{ stdout = $p.StandardOutput.ReadToEnd().Trim(); exit = $p.ExitCode }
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
$nodeV = Get-CmdVersion -Exe $nodeExe -Args '--version' -WorkingDirectory (Split-Path $nodeExe)
$out.node = @{ path = $nodeExe; version = $nodeV.stdout }

$pyExe = Join-Path $root 'releases\prefect-venv\Scripts\python.exe'
$pyV = Get-CmdVersion -Exe $pyExe -Args '--version' -WorkingDirectory (Split-Path $pyExe)
$out.python = @{ path = $pyExe; version = $pyV.stdout }

# Базовый интерпретатор venv: pyvenv.cfg -> home
$cfg = Join-Path $root 'releases\prefect-venv\pyvenv.cfg'
if (Test-Path $cfg) {
    # $HOME в PowerShell только для чтения — переменная называется $venvHome.
    $venvHome = (Get-Content $cfg | Where-Object { $_ -match '^home\s*=' }) -replace 'home\s*=\s*',''
    if ($venvHome) {
        $basePy = Join-Path $venvHome.Trim() 'python.exe'
        if (Test-Path $basePy) {
            $baseV = Get-CmdVersion -Exe $basePy -Args '--version' -WorkingDirectory $venvHome.Trim()
            $out.python_base = @{ path = $basePy; version = $baseV.stdout; from = 'pyvenv.cfg' }
        }
    }
}

$prefectV = Get-CmdVersion -Exe $pyExe -Args '-m prefect version' -WorkingDirectory (Split-Path $pyExe)
$out.prefect = @{ version = $prefectV.stdout }

$nssmExe = Join-Path $root 'tools\nssm.exe'
if (-not (Test-Path $nssmExe)) {
    $found = Get-ChildItem $root -Recurse -Filter 'nssm.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { $nssmExe = $found.FullName }
}
if (Test-Path $nssmExe) {
    $nssmV = Get-CmdVersion -Exe $nssmExe -Args 'version' -WorkingDirectory (Split-Path $nssmExe)
    $f = Get-Item $nssmExe
    $out.nssm = @{ path = $nssmExe; version = $nssmV.stdout; size = $f.Length; sha256 = (Get-FileHash $nssmExe -Algorithm SHA256).Hash }
}

$ngrokExe = Join-Path $root 'ngrok\ngrok.exe'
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
    $asV = Get-CmdVersion -Exe $asPath -Args '--version' -WorkingDirectory (Split-Path $asPath)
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
