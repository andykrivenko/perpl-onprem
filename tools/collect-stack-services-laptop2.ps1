# collect-stack-services-laptop2.ps1 — read-only съём конфигураций всех служб
# стека Perpl_onprem с laptop_2. Нужен для модулей 06-09 установщика FOK:
# AgentSecrets (Postgres/API/Opaque/Keychain), prefect, bridge, engine, worker.
# Ничего не меняет. Значения аргументов и переменных окружения НЕ выгружаются
# вовсе (секрет может стоять отдельным аргументом после --token): AppParameters
# выгружается только именами ключей и флагов (appparameters_keys),
# AppEnvironmentExtra — только именами переменных (env_var_names).
# Дополнительно снимаются факты, нужные модулям 06-09: зависимости служб
# (depend_on_service), слушающие порты по дереву процессов службы (listen_ports)
# и пины prefect-окружения (prefect_pip_freeze). Живого опроса служб нет:
# только снимок состояния, в порты не стучимся.
# powershell -ExecutionPolicy Bypass -File tools\collect-stack-services-laptop2.ps1

$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Convert-NssmText([object]$Raw) {
    # nssm.exe отдаёт значения в UTF-16LE; при чтении однобайтовой кодировкой
    # между символами остаются NUL (доказано живым прогоном 27.12:
    # app_exe_missing приходил как "C\0:\0\\\0P\0..."). Вырезаем NUL целиком.
    if ($null -eq $Raw) { return '' }
    return (("$Raw") -replace "`0", '')
}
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

function ConvertTo-EnvNames([string[]]$lines) {
    # Чистый разбор: только имена переменных, значения не выгружаются.
    # Имя берётся как текст строки до первого '=', поэтому значение с '='
    # внутри (base64-хвост вида "...=") именем стать не может. Живой дефект
    # 29.12: прежний разбор склеивал строки через -join '' и искал шаблон
    # '([A-Za-z_][A-Za-z0-9_]*)=' по всему снимку, из-за чего в имена попадали
    # фрагменты значений секретов. Имя принимается только в виде
    # ЗАГЛАВНЫЕ_И_ПОДЧЁРКИВАНИЯ: если формат вывода не позволил выделить имя,
    # список остаётся пустым — это честный отказ, а не утечка.
    $names = @()
    foreach ($line in @($lines)) {
        $clean = Convert-NssmText $line
        if (-not $clean) { continue }
        $eq = $clean.IndexOf('=')
        if ($eq -lt 1) { continue }
        $name = $clean.Substring(0, $eq).Trim()
        if ($name -match '^[A-Z_][A-Z0-9_]*$' -and $names -notcontains $name) { $names += $name }
    }
    return $names
}

function ConvertTo-ParamKeys([string[]]$lines) {
    # Чистый разбор AppParameters: ТОЛЬКО имена ключей и флагов, без значений.
    # Секрет может стоять отдельным аргументом после --token или --api-key,
    # поэтому значения не выгружаются вовсе. Пары вида ИМЯ=значение разбираются
    # по одному аргументу: имя берётся до первого '=' и принимается только в
    # виде ЗАГЛАВНЫЕ_И_ПОДЧЁРКИВАНИЯ, чтобы хвост значения с '=' внутри не попал
    # в имена (тот же живой дефект 29.12).
    # nssm отдаёт значения в UTF-16LE: между символами остаются NUL, и без их
    # вырезания шаблон флагов не совпадает вовсе (живой прогон 29.12: у служб
    # с флагами --host/--port ключи пропали). Поэтому строка очищается тем же
    # Convert-NssmText, что и остальные чтения nssm.
    $raw = Convert-NssmText (@($lines) -join ' ')
    if ([string]::IsNullOrWhiteSpace($raw)) { return @('<empty>') }
    $keys = @()
    foreach ($m in [regex]::Matches($raw, '(--?[A-Za-z_][A-Za-z0-9_\-]*)')) { $keys += $m.Groups[1].Value }
    foreach ($token in ($raw -split '\s+')) {
        $eq = $token.IndexOf('=')
        if ($eq -lt 1) { continue }
        $name = $token.Substring(0, $eq)
        if ($name -match '^[A-Z_][A-Z0-9_]*$') { $keys += ($name + '=') }
    }
    if ($keys.Count -eq 0) { return @('<no-keys:значения опущены>') }
    return $keys
}

function Get-EnvNames([string]$svc) {
    if (-not (Test-Path $nssm)) { return @() }
    return ConvertTo-EnvNames @(& $nssm get $svc AppEnvironmentExtra 2>$null)
}

function Get-ParamKeys([string]$svc) {
    if (-not (Test-Path $nssm)) { return @() }
    return ConvertTo-ParamKeys @(& $nssm get $svc AppParameters 2>$null)
}

function Get-NssmValue([string]$svc, [string]$key) {
    if (-not (Test-Path $nssm)) { return '<no-nssm>' }
    $v = Convert-NssmText ((& $nssm get $svc $key 2>$null) -join '')
    if ([string]::IsNullOrWhiteSpace($v)) { return '<empty>' }
    return $v
}

function Get-DependOnService([string]$svc, [object]$svcObj) {
    # Зависимости читаются штатно, на узле ничего не меняется. Для NSSM-служб —
    # nssm get DependOnService, для остальных (Postgres через pg_ctl) — SCM:
    # у Win32_Service свойства зависимостей нет, поэтому берём Get-Service.
    # Пустой список — это факт «зависимостей нет», а не ошибка: пишется как есть.
    if ($svcObj.PathName -like '*nssm*' -and (Test-Path $nssm)) {
        $out = @()
        foreach ($line in @(& $nssm get $svc DependOnService 2>$null)) {
            $clean = Convert-NssmText $line
            foreach ($part in ("$clean" -split ',')) {
                $t = $part.Trim()
                if ($t) { $out += $t }
            }
        }
        return $out
    }
    $sc = Get-Service -Name $svc -ErrorAction SilentlyContinue
    if (-not $sc) { return @() }
    $names = @()
    foreach ($d in @($sc.ServicesDependedOn)) { $names += $d.ServiceName }
    return $names
}

function Get-ServiceListenPorts([int]$svcPid) {
    # Снимок слушающих сокетов по дереву процессов службы: сам pid и все потомки
    # через Win32_Process ParentProcessId. Только чтение состояния: кто отвечает
    # первым, живым опросом не выясняем — это вопрос журналов старта.
    if (-not $svcPid) { return @() }
    if (-not (Get-Command Get-NetTCPConnection -ErrorAction SilentlyContinue)) { return @('<no-nettcp>') }
    $all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Select-Object ProcessId, ParentProcessId)
    $tree = @($svcPid)
    $grown = $true
    while ($grown) {
        $grown = $false
        foreach ($p in $all) {
            $pp = [int]$p.ProcessId
            if (($tree -contains [int]$p.ParentProcessId) -and -not ($tree -contains $pp)) {
                $tree += $pp
                $grown = $true
            }
        }
    }
    $out = @()
    foreach ($c in @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue)) {
        if ($tree -contains [int]$c.OwningProcess) {
            $out += @{ addr = $c.LocalAddress; port = [int]$c.LocalPort; pid = [int]$c.OwningProcess }
        }
    }
    return $out
}

function Get-PipFreeze([string]$pyExe) {
    # Пины prefect-окружения тем же интерпретатором, что в манифесте (запись
    # python — базовый интерпретатор venv prefect-venv). Только чтение.
    if (-not (Test-Path $pyExe)) { return @('<no-python>') }
    $pkgs = @()
    foreach ($line in @(& $pyExe -m pip freeze 2>$null)) {
        $t = "$line".Trim()
        if (-not $t) { continue }
        if ($t -match '^(WARNING|ERROR|DEPRECATION|Notice)') { continue }
        $pkgs += $t
    }
    if ($pkgs.Count -eq 0) { return @('<empty>') }
    return $pkgs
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
        # $entry['application'] может прийти массивом (несколько строк вывода
        # nssm) — принудительно склеиваем в одну строку, иначе Test-Path
        # падает на привязке параметра. Сырьё сохраняем на случай RED.
        $appExe = "$($entry['application'])"
        if ($appExe -and $appExe -ne '<empty>' -and $appExe -ne '<no-nssm>') {
            $exePath = ($appExe -replace '^"([^"]+)".*$','$1') -replace '^(\S+\.exe).*','$1'
            try {
                if (Test-Path -LiteralPath $exePath -ErrorAction Stop) {
                    $f = Get-Item -LiteralPath $exePath
                    $entry['app_exe_size'] = $f.Length
                    $entry['app_exe_sha256'] = (Get-FileHash -LiteralPath $exePath -Algorithm SHA256).Hash
                } else {
                    $entry['app_exe_missing'] = $exePath
                }
            } catch {
                $entry['app_exe_error'] = ($_.Exception.Message + ' | raw_type=' + $entry['application'].GetType().FullName + ' | raw=' + $appExe)
            }
        }
    }
    $entry['depend_on_service'] = @(Get-DependOnService -svc $s -svcObj $svcObj)
    $entry['listen_ports'] = @(Get-ServiceListenPorts -svcPid ([int]$svcObj.ProcessId))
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

# Пины prefect-окружения: venv собирается на месте, поэтому переносим не каталог,
# а список пакетов — по нему модуль 08 повторит окружение с теми же версиями.
$prefectPy = Join-Path $root 'releases\prefect-venv\Scripts\python.exe'
$result['prefect_pip_freeze'] = @(Get-PipFreeze -pyExe $prefectPy)

# Глубина 6: listen_ports — массив объектов внутри службы, при 5 они станут строками.
$result | ConvertTo-Json -Depth 6 | Set-Content -Path $outPath -Encoding UTF8
Write-Host 'собрано:' $outPath
$outPath
