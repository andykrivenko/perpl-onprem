# collect-stack-services-laptop2.ps1 — read-only съём конфигураций всех служб
# стека Perpl_onprem с laptop_2. Нужен для модулей 06-09 установщика FOK:
# AgentSecrets (Postgres/API/Opaque/Keychain), prefect, bridge, engine, worker.
# Ничего не меняет, секретные значения в AppEnvironmentExtra НЕ выгружаются
# (пишутся только имена переменных, без '=' и значений).
# powershell -ExecutionPolicy Bypass -File tools\collect-stack-services-laptop2.ps1

$ErrorActionPreference = 'Continue'
$root = 'C:\Perpl_onprem'
$nssm = Join-Path $root 'tools\nssm.exe'
$outPath = Join-Path $root 'state\ops\stack-services-lock.json'
$services = @(
    'AgentSecretsPostgres', 'AgentSecretsApi', 'AgentSecretsOpaque', 'AgentSecretsKeychain',
    'perpl-prefect', 'perpl-bridge', 'perpl-engine', 'perpl-worker',
    'ngrok', 'perpl-heartbeat'
)

function Get-EnvNames([string]$svc) {
    # Только имена переменных из AppEnvironmentExtra, значения не выгружаем.
    if (-not (Test-Path $nssm)) { return @() }
    $raw = (& $nssm get $svc AppEnvironmentExtra 2>$null) -join ''
    if (-not $raw) { return @() }
    $names = @()
    foreach ($m in [regex]::Matches($raw, '([A-Za-z_][A-Za-z0-9_]*)=')) { $names += $m.Groups[1].Value }
    return $names
}

$result = [ordered]@{
    ts = (Get-Date).ToUniversalTime().ToString('o')
    services = @()
}

foreach ($s in $services) {
    $svcObj = Get-CimInstance Win32_Service -Filter "Name='$s'" -ErrorAction SilentlyContinue
    if (-not $svcObj) {
        $result.services += @{ name = $s; present = $false }
        continue
    }
    $entry = [ordered]@{
        name = $s
        present = $true
        display = $svcObj.DisplayName
        state = $svcObj.State
        startmode = $svcObj.StartMode
        account = $svcObj.StartName
        pathname = $svcObj.PathName
        processid = $svcObj.ProcessId
    }
    if (Test-Path $nssm) {
        foreach ($key in @('Application', 'AppDirectory', 'AppParameters', 'AppExit', 'AppStdout', 'AppStderr', 'AppRotateFiles')) {
            $v = (& $nssm get $s $key 2>$null) -join ''
            if ($v) { $entry[($key.ToLower())] = $v }
        }
        $entry['env_var_names'] = @(Get-EnvNames $s)
    }
    # Отпечаток исполняемого файла службы.
    if ($svcObj.PathName) {
        $exe = ($svcObj.PathName -replace '^"([^"]+)".*$','$1') -replace '^(\S+\.exe).*','$1'
        if (Test-Path $exe) {
            $f = Get-Item $exe
            $entry['exe_size'] = $f.Length
            $entry['exe_sha256'] = (Get-FileHash $exe -Algorithm SHA256).Hash
        }
    }
    $result.services += $entry
}

# Каталоги бинарников хранилища и моста — состав файлов с хэшами, для переноса.
$dirs = @(
    @{ name = 'bin'; path = (Join-Path $root 'bin') },
    @{ name = 'agentsecrets-svc'; path = 'C:\Users\pplx_svc\.agentsecrets\bin' }
)
foreach ($d in $dirs) {
    if (-not (Test-Path $d.path)) { continue }
    $files = @()
    foreach ($f in (Get-ChildItem $d.path -File -ErrorAction SilentlyContinue)) {
        $files += @{ name = $f.Name; size = $f.Length; sha256 = (Get-FileHash $f.FullName -Algorithm SHA256).Hash }
    }
    $result[($d.name + '_files')] = $files
}

$result | ConvertTo-Json -Depth 5 | Set-Content -Path $outPath -Encoding UTF8
Write-Host 'собрано:' $outPath
$outPath
