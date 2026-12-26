# collect-stack-services-laptop2.ps1 — read-only съём конфигураций всех служб
# стека Perpl_onprem с laptop_2. Нужен для модулей 06-09 установщика FOK:
# AgentSecrets (Postgres/API/Opaque/Keychain), prefect, bridge, engine, worker.
# Ничего не меняет. Значения аргументов и переменных окружения НЕ выгружаются
# вовсе (секрет может стоять отдельным аргументом после --token): AppParameters
# выгружается только именами ключей и флагов (appparameters_keys),
# AppEnvironmentExtra — только именами переменных (env_var_names).
# powershell -ExecutionPolicy Bypass -File tools\collect-stack-services-laptop2.ps1

$ErrorActionPreference = 'Continue'
$root = 'C:\Perpl_onprem'
$nssm = Join-Path $root 'tools\nssm.exe'
$opsDir = Join-Path $root 'state\ops'
if (-not (Test-Path $opsDir)) { New-Item -ItemType Directory -Path $opsDir -Force | Out-Null }
$outPath = Join-Path $opsDir 'stack-services-lock.json'
$services = @(
    'AgentSecretsPostgres', 'AgentSecretsApi', 'AgentSecretsOpaque', 'AgentSecretsKeychain',
    'perpl-prefect', 'perpl-bridge', 'perpl-engine', 'perpl-worker',
    'ngrok', 'perpl-heartbeat', 'perpl-limit'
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

function Get-ParamKeys([string]$svc) {
    # AppParameters выгружаются ТОЛЬКО именами ключей и флагов, без значений:
    # секрет может стоять отдельным аргументом после --token или --api-key,
    # и маскирование пар не покрывает этот случай. Значения не выгружаем вовсе.
    if (-not (Test-Path $nssm)) { return @() }
    $raw = (& $nssm get $svc AppParameters 2>$null) -join ''
    if (-not $raw) { return @('<empty>') }
    $keys = @()
    foreach ($m in [regex]::Matches($raw, '(--?[A-Za-z_][A-Za-z0-9_\-]*)')) { $keys += $m.Groups[1].Value }
    foreach ($m in [regex]::Matches($raw, '([A-Za-z_][A-Za-z0-9_]*)=')) { $keys += ($m.Groups[1].Value + '=') }
    if ($keys.Count -eq 0) { return @('<no-keys:значения опущены>') }
    return $keys
}

function Get-NssmValue([string]$svc, [string]$key) {
    if (-not (Test-Path $nssm)) { return '<no-nssm>' }
    $v = (& $nssm get $svc $key 2>$null) -join ''
    if ([string]::IsNullOrWhiteSpace($v)) { return '<empty>' }
    return $v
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
        foreach ($key in @('Application', 'AppDirectory', 'AppExit', 'AppStdout', 'AppStderr', 'AppRotateFiles')) {
            $entry[($key.ToLower())] = Get-NssmValue -svc $s -key $key
        }
        $entry['appparameters_keys'] = @(Get-ParamKeys -svc $s)
        $entry['env_var_names'] = @(Get-EnvNames $s)
        # Отпечаток берём из nssm get Application: PathName у NSSM-служб — это
        # сам nssm.exe, он одинаков у всех и приложения не описывает.
        $appExe = $entry['application']
        if ($appExe -and $appExe -ne '<empty>' -and $appExe -ne '<no-nssm>') {
            $exePath = ($appExe -replace '^"([^"]+)".*$','$1') -replace '^(\S+\.exe).*','$1'
            if (Test-Path $exePath) {
                $f = Get-Item $exePath
                $entry['app_exe_size'] = $f.Length
                $entry['app_exe_sha256'] = (Get-FileHash $exePath -Algorithm SHA256).Hash
            } else {
                $entry['app_exe_missing'] = $exePath
            }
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
