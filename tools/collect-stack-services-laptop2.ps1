# collect-stack-services-laptop2.ps1 — read-only съём конфигураций всех служб
# стека Perpl_onprem с laptop_2. Нужен для модулей 06-09 установщика FOK:
# AgentSecrets (Postgres/API/Opaque/Keychain), prefect, bridge, engine, worker.
# Ничего не меняет. Секретные значения не выгружаются: AppEnvironmentExtra —
# только имена переменных; AppParameters — имена ключей с маскировкой значений
# у ключей с token/password/secret/key/auth в имени.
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

function Get-MaskedParams([string]$svc) {
    # AppParameters с маскировкой: значения ключей с token/password/secret/key/auth
    # в имени заменяются на <masked>. Остальное — как есть (там пути и флаги).
    if (-not (Test-Path $nssm)) { return $null }
    $raw = (& $nssm get $svc AppParameters 2>$null) -join ''
    if (-not $raw) { return '<empty>' }
    $masked = $raw
    foreach ($m in [regex]::Matches($raw, '(?i)([A-Za-z_][A-Za-z0-9_\-]*(?:token|password|secret|key|auth)[A-Za-z0-9_\-]*)=("[^"]*"|\S+)')) {
        $masked = $masked.Replace($m.Value, ($m.Groups[1].Value + '=<masked>'))
    }
    return $masked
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
        $entry['appparameters_masked'] = Get-MaskedParams -svc $s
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
