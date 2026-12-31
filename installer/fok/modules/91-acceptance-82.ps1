# 91-acceptance-82.ps1 — приёмка окна 8.2 (дизайн, раздел 6; чек-лист
# installer/fok/acceptance-8.2-checklist.json, ревизия 4). Отдельный шаг после
# 90-acceptance.ps1: ничего не ставит, только живые пробы. Одиннадцать
# критериев W82-01..W82-13, у каждого свой набор кодов отказа из чек-листа.
# Отчёт — state\install\fok-acceptance-8.2.json, по критерию на запись.
# Значения секретов не печатаются и в отчёт не попадают: только имена и длины.
#
# Эталон профиля essential (W82-05): пакет opencode-mcp 4.0.0, файл
# src/mcp-server.ts, строки 18-20 — множество из 25 имён, всё остальное при
# профиле essential не регистрируется (там же, строка 56). Версия и отпечаток
# пакета — manifests/components.json: version 4.0.0, shasum
# dbd7044b82603c137b8e35a5e7598cd212be4418. ПРИ СМЕНЕ ПИНА opencode-mcp
# эталон переписывается тем же коммитом, что и пин: иначе ворот сравнивает
# живой перечень со старым продуктом.
#
# Цепочка зависимостей (W82-02) — из конфигурации установщика, services[].depend_on:
# AgentSecretsPostgres (RPCSS) -> AgentSecretsApi и AgentSecretsOpaque ->
# AgentSecretsKeychain -> perpl-engine -> perpl-bridge -> perpl-prefect,
# perpl-worker и perpl-ngrok-bridge. Источник один: то же поле применяет
# установщик в конце модуля 11, поэтому проверка и построение цепочки не могут
# разойтись. Замок донора stack-services-lock.json цепочку не несёт (в нём
# только Postgres -> RPCSS) и остаётся справкой. Для perpl-ngrok-bridge дизайн
# порядок не детализирует, ожидание берётся из конфигурации наравне с
# остальными, а пометка о дизайне остаётся в отчёте строкой dependency_tunnel_note.
#
# Состав окна — десять служб (дизайн 1.0.4, раздел 6: «Состав служб окна —
# десять»), все цели берутся из конфигурации (services), в том числе службы
# ограничителя perpl-limit и туннеля perpl-ngrok-bridge. Ожидаемые имена
# перечислены ниже константой по дизайну, раздел 6, и чек-листу W82-01: имя,
# которого нет в конфигурации, — красное svc_absent, а не тихая дорисовка
# цели модулем.
# Учётка каждой службы — из её же записи в services.

Invoke-PerplStep -Name 'acceptance-82' -NoRollback -Body {
    $checks = [ordered]@{}
    $failsAll = @()

    # --- Общие помощники окна ---

    # HTTP-запрос с кодом ответа вместо исключения: 401 и 403 — ожидаемые
    # ответы приёмки, а не сбой.
    function Invoke-Perpl82Web {
        param([string]$Uri, [hashtable]$Headers, [int]$TimeoutSec = 15, [string]$Method = 'GET', [string]$Body = '')
        try {
            $req = @{ Uri = $Uri; UseBasicParsing = $true; TimeoutSec = $TimeoutSec; Headers = $Headers; Method = $Method; ErrorAction = 'Stop' }
            if ($Body) { $req['Body'] = $Body }
            $r = Invoke-WebRequest @req
            return @{ code = [int]$r.StatusCode; body = [string]$r.Content; err = '' }
        } catch {
            $resp = $_.Exception.Response
            if ($resp) { return @{ code = [int]$resp.StatusCode; body = ''; err = '' } }
            return @{ code = 0; body = ''; err = [string]$_.Exception.Message }
        }
    }

    # Запрос JSON-RPC к мосту. Ответ может прийти как обычный JSON или как
    # поток SSE строкой data: — принимаются оба вида, потому что транспорт
    # выбирает продукт, а не приёмка.
    function Invoke-Perpl82Mcp {
        param([string]$Uri, [hashtable]$Headers, [string]$Body, [int]$TimeoutSec = 20)
        try {
            $r = Invoke-WebRequest -Uri $Uri -Method Post -Headers $Headers -Body $Body -UseBasicParsing -TimeoutSec $TimeoutSec -ErrorAction Stop
            $raw = [string]$r.Content
            $sid = ''
            if ($r.Headers -and $r.Headers['Mcp-Session-Id']) { $sid = [string]$r.Headers['Mcp-Session-Id'] }
            $data = @($raw -split "`n" | Where-Object { $_ -match '^\s*data:\s*\{' } | Select-Object -First 1)
            if ($data.Count -gt 0 -and $data[0]) { $raw = ($data[0] -replace '^\s*data:\s*', '') }
            return @{ ok = $true; json = ($raw | ConvertFrom-Json); session = $sid; raw = $raw; code = [int]$r.StatusCode }
        } catch {
            # Код ответа нужен отчёту: 406 и 400 — разные причины отказа моста.
            $code = 0
            if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
            return @{ ok = $false; json = $null; session = ''; raw = [string]$_.Exception.Message; code = $code }
        }
    }

    # Снимок значения из хранилища: имя и длина, без значения.
    function Get-Perpl82Secret {
        param([string]$Name)
        if ([string]::IsNullOrWhiteSpace($Name)) { return @{ value = ''; note = 'имя секрета в конфигурации пустое' } }
        $v = Read-PerplSecretValue -Name $Name
        if ([string]::IsNullOrWhiteSpace($v)) { return @{ value = ''; note = ($Name + ': пусто, длина 0') } }
        return @{ value = [string]$v; note = ($Name + ': из хранилища, длина ' + ([string]$v).Length) }
    }

    # Признак утечки секрета в тексте вывода: значение любого секрета, который
    # модуль держит в этом прогоне, и признаки ключа.
    function Test-Perpl82Leak {
        param([string]$Text, [string[]]$Secrets)
        if ([string]::IsNullOrEmpty($Text)) { return $false }
        foreach ($s in $Secrets) {
            if ($s -and $s.Length -ge 8 -and $Text.Contains($s)) { return $true }
        }
        if ($Text -match 'sk-[A-Za-z0-9]{16,}') { return $true }
        return $false
    }

    function ConvertTo-PerplRightSid {
        # Запись права в выгрузке secedit приходит в двух видах: SID со звёздочкой
        # (*S-1-5-18) и имя учётной записи, причём имя secedit пишет для ЛОКАЛЬНОЙ
        # учётки (живой FOK 31.12.2026: «SeBatchLogonRight = perpl_probe,*S-1-5-32-544»).
        # Сверка по строке такую запись не находила, и проверка права отказывала при
        # выданном праве. Сравниваем только по SID; неразрешимая запись остаётся
        # несопоставленной. Локальный SAM первым: на доменном узле NTAccount один
        # увёл бы к доменной учётке с тем же именем, а secedit пишет локальную.
        param([Parameter(Mandatory=$true)][string]$Entry)
        $text = ([string]$Entry).Trim()
        if (-not $text) { return $null }
        if ($text -match '^\*?S-1-[\d-]+$') { return ($text -replace '^\*', '') }
        try { $local = Get-LocalUser -Name $text -ErrorAction Stop; if ($local -and $local.SID) { return [string]$local.SID.Value } } catch { }
        try { return [string]([System.Security.Principal.NTAccount]::new($text).Translate([System.Security.Principal.SecurityIdentifier]).Value) } catch { return $null }
    }

    # Право «Вход в качестве элемента пакетного задания» у учётки: только чтение
    # политики узла (выгрузка secedit и разбор строки права), без изменения. Своя
    # запись узнаётся по SID: secedit пишет SID со звёздочкой, а локальную учётку —
    # именем, и сверка по строке имя не находила (тот же класс, что красный №3).
    # Выгрузка не удалась — права считать отсутствующим, и запуск не идёт.
    function Test-Perpl82BatchLogonRight {
        param([string]$Sid)
        $inf = Join-Path $env:TEMP ('perpl-batch-check-' + [guid]::NewGuid().ToString('N') + '.inf')
        try {
            try { $null = Invoke-PerplProcess -FilePath (Join-Path $env:SystemRoot 'System32\secedit.exe') -Arguments ('/export /cfg "' + $inf + '" /areas USER_RIGHTS') -WorkingDirectory $env:SystemRoot -TimeoutSec 120 } catch { }
            if (-not (Test-Path $inf)) { return $false }
            foreach ($line in @(Get-Content -Path $inf -Encoding Unicode)) {
                if ($line -match '^\s*SeBatchLogonRight\s*=') {
                    $v = [string](($line -split '=', 2)[1]).Trim()
                    if (-not $v) { return $false }
                    foreach ($e in @($v -split ',' | ForEach-Object { $_.Trim() })) {
                        if ((ConvertTo-PerplRightSid -Entry $e) -eq $Sid) { return $true }
                    }
                    return $false
                }
            }
            return $false
        } finally {
            Remove-Item -Path $inf -Force -ErrorAction SilentlyContinue
        }
    }

    # Запуск процесса от служебной учётки разовым заданием планировщика. Причина:
    # запуск с учётными данными (ProcessStartInfo с UserName и Password) из задания
    # планировщика в session 0 падает 0xC0000142 STATUS_DLL_INIT_FAILED у любой
    # учётки — и у администратора, и с профилем, и с LoadUserProfile; доказано
    # живыми пробами на FOK 31.12.2026. На laptop_2 дефект не всплывал: установка
    # шла из интерактивного сеанса. Рабочий механизм, сверенный живым прогоном на
    # FOK: разовое задание от целевой учётки с паролем плюс право
    # SeBatchLogonRight у неё; без права планировщик отказывает 0x80070569 до
    # старта задания. Пароль уходит только в Register-ScheduledTask: ни в
    # командную строку, ни в окружение, ни в журнал он не попадает.
    # Задание не отдаёт потоки родителю, поэтому вывод идёт в файлы: каталог
    # создаётся установщиком, право записи в него выдаётся целевой учётке явно,
    # чтобы не зависеть от прав по умолчанию. Код возврата берётся из итога
    # задания, а вывод читается по разбору ключей ASCII, поэтому кодировка
    # остальных строк на ворота не влияет.
    function Invoke-Perpl82AsAccount {
        param(
            [string]$UserName,
            [System.Security.SecureString]$Password,
            [string]$FilePath,
            [string]$Arguments,
            [int]$TimeoutSec = 300
        )
        $acct = Get-LocalUser -Name $UserName -ErrorAction SilentlyContinue
        if (-not $acct) { throw ('provisioning fault: учётка ' + $UserName + ' не найдена, задание пробы не создаётся') }
        $sid = [string]$acct.SID.Value
        # Право проверяется до запуска: его отсутствие — отказ подготовки, а не
        # красный W82-11, поэтому перечень причин А.11.1 остаётся стабильным.
        if (-not (Test-Perpl82BatchLogonRight -Sid $sid)) {
            throw ('provisioning fault: у учётки ' + $UserName + ' нет права SeBatchLogonRight, задание пробы не создаётся')
        }
        $tag = [guid]::NewGuid().ToString('N')
        # Каталог вывода — фиксированный корень ВНЕ профилей: $env:TEMP установщика
        # лежит в его собственном профиле, а задание идёт от целевой учётки, у
        # которой нет прохода по чужому профилю, и права на сам каталог этого не
        # исправляют. Каталог берётся существующий, из списка снятия установки:
        # нового следа установка не оставляет.
        $workRoot = Join-Path $script:Root 'state\ops'
        $work = Join-Path $workRoot ('perpl-w82-11-' + $tag)
        $taskName = 'perpl-w82-11-probe-' + $tag
        $outFile = Join-Path $work 'probe.out'
        $errFile = Join-Path $work 'probe.err'
        $stdout = ''
        $stderr = ''
        $code = -1
        $timeout = $false
        # Набор параметров задания L1 — те же три значения, что в форме, доказанной
        # живьём: батареи разрешены, остановка при переходе на батарею не запрошена,
        # предел выполнения пять минут. Остальное — умолчания планировщика.
        $l1Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
        try {
            $null = New-Item -ItemType Directory -Path $work -Force
            # Право на весь путь, а не только на каталог вывода: целевой учётке нужен
            # проход по каждому родительскому каталогу до каталога вывода, иначе
            # задание до своих файлов вывода не доберётся. Запись — на сам каталог.
            foreach ($p in @($script:Root, (Join-Path $script:Root 'state'), $workRoot)) {
                $null = Invoke-PerplProcess -FilePath (Join-Path $env:SystemRoot 'System32\icacls.exe') -Arguments ('"' + $p + '" /grant "' + $UserName + ':(X)"') -WorkingDirectory $env:SystemRoot -TimeoutSec 60
            }
            $null = Invoke-PerplProcess -FilePath (Join-Path $env:SystemRoot 'System32\icacls.exe') -Arguments ('"' + $work + '" /grant "' + $UserName + ':(OI)(CI)M"') -WorkingDirectory $env:SystemRoot -TimeoutSec 60
            # Перенаправление стоит прямо в аргументе cmd.exe: у задания нет потоков
            # родителя, а cmd.exe отдаёт код возврата дочернего процесса как свой,
            # поэтому файл-обёртка не нужен. Форма взята из доказанной живьём L1:
            # матрица 31.12.2026 (tools/perpl-w82-taskform-matrix.ps1) подтвердила её
            # четыре раза кодом 0 за 7-8 с, а форма с обёрткой ведёт себя нестабильно.
            # Рабочий каталог действия не задаётся: проба называет абсолютные пути и
            # задаёт рабочий каталог своим подпроцессам сама (catalog/perpl-key-probe).
            $argument = '/c ""' + $FilePath + '" ' + $Arguments + ' > "' + $outFile + '" 2> "' + $errFile + '""'
            $action = New-ScheduledTaskAction -Execute (Join-Path $env:SystemRoot 'System32\cmd.exe') -Argument $argument
            $cred = New-Object System.Management.Automation.PSCredential($UserName, $Password)
            $plain = $cred.GetNetworkCredential().Password
            Register-ScheduledTask -TaskName $taskName -Action $action -Settings $l1Settings -User $UserName -Password $plain -Force | Out-Null
            $plain = $null
            $started = Get-Date
            $deadline = $started.AddSeconds($TimeoutSec)
            Start-ScheduledTask -TaskName $taskName
            while ($true) {
                Start-Sleep -Seconds 2
                $info = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction SilentlyContinue
                $state = [string](Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue).State
                # Признак завершения: задание уже стартовало и больше не идёт.
                $ran = [bool]($info -and $info.LastRunTime -and ([datetime]$info.LastRunTime) -ge $started.AddSeconds(-5))
                if ($ran -and $state -ne 'Running' -and $state -ne 'Queued') { $code = [int]$info.LastTaskResult; break }
                if ((Get-Date) -gt $deadline) { $timeout = $true; break }
            }
            if ($timeout) {
                # Принудительное завершение: иначе процесс учётки пережил бы приёмку.
                try { Stop-ScheduledTask -TaskName $taskName -ErrorAction Stop } catch { }
                $code = -1
            }
            if (Test-Path $outFile) { $stdout = [string](Get-Content -Path $outFile -Raw -Encoding Default) }
            if (Test-Path $errFile) { $stderr = [string](Get-Content -Path $errFile -Raw -Encoding Default) }
        } finally {
            try { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue } catch { }
            Remove-Item -Path $work -Recurse -Force -ErrorAction SilentlyContinue
        }
        return @{ code = $code; stdout = $stdout; stderr = $stderr; timeout = $timeout }
    }


    # --- Цели окна ---

    # Ожидаемые имена окна: дизайн 1.0.4, раздел 6, и чек-лист W82-01 (десять
    # служб). Ограничитель perpl-limit входит в состав окна: его ставит модуль
    # 09-limit, и W82-10 проверяет его живьём, поэтому состояние, тип запуска и
    # учётка ограничителя проверяются здесь же, а не остаются вне ворот.
    $expectedNames = @(
        'AgentSecretsPostgres', 'AgentSecretsApi', 'AgentSecretsOpaque', 'AgentSecretsKeychain',
        'perpl-engine', 'perpl-bridge', 'perpl-limit', 'perpl-prefect', 'perpl-worker', 'perpl-ngrok-bridge'
    )

    # --- W82-01: состояние, тип запуска и учётка служб ---

    $f1 = @()
    $svcState = [ordered]@{}
    $targets = @()
    foreach ($n in $expectedNames) {
        $declared = $null
        foreach ($s in @($cfg.services)) { if ([string]$s.name -eq $n) { $declared = $s } }
        if (-not $declared) { $f1 += ('svc_absent:' + $n); $svcState[$n] = 'absent_in_config'; continue }
        $targets += @{ name = $n; account = [string]$declared.account }
    }
    foreach ($t in $targets) {
        $n = $t.name
        $s = Get-Service -Name $n -ErrorAction SilentlyContinue
        if (-not $s) { $f1 += ('svc_absent:' + $n); $svcState[$n] = 'absent'; continue }
        if ($s.Status -ne 'Running') { $f1 += ('svc_not_running:' + $n + '=' + [string]$s.Status) }
        $c = Get-CimInstance Win32_Service -Filter ("Name='" + $n + "'")
        if ([string]$c.StartMode -ne 'Auto') { $f1 += ('svc_not_auto:' + $n + '=' + [string]$c.StartMode) }
        $start = [string]$c.StartName
        if ($start -eq 'LocalSystem') { $f1 += ('svc_system_account:' + $n) }
        elseif (-not ($start -match ('(?i)' + [regex]::Escape($t.account)))) { $f1 += ('svc_wrong_account:' + $n + '=' + $start) }
        $svcState[$n] = ([string]$s.Status + '/' + [string]$c.StartMode + '/' + $start)
    }
    $checks['W82-01'] = @{ ok = ($f1.Count -eq 0); fails = $f1; services = $svcState }
    $failsAll += $f1

    # --- W82-02: снимок зависимостей против целевой цепочки ---

    $f2 = @()
    $n2 = @()
    $snap = [ordered]@{}
    # Ожидание берётся из services[].depend_on той же конфигурации, по которой
    # установщик строит цепочку (конец модуля 11). Список служб цепочки — девять
    # имён дизайна: ограничитель perpl-limit в цепочку порядка старта не входит
    # (дизайн порядок ограничителя не задаёт, в конфигурации у него пустой список).
    $chainNames = @(
        'AgentSecretsPostgres', 'AgentSecretsApi', 'AgentSecretsOpaque', 'AgentSecretsKeychain',
        'perpl-engine', 'perpl-bridge', 'perpl-prefect', 'perpl-worker', 'perpl-ngrok-bridge'
    )
    $targetDeps = [ordered]@{}
    foreach ($n in $chainNames) {
        $declared = $null
        foreach ($s in @($cfg.services)) { if ([string]$s.name -eq $n) { $declared = $s } }
        $want = @()
        if ($declared -and ($declared.PSObject.Properties.Name -contains 'depend_on') -and $declared.depend_on) {
            $want = @($declared.depend_on | ForEach-Object { [string]$_ })
        }
        $targetDeps[$n] = $want
    }
    $taken = 0
    foreach ($n in $targetDeps.Keys) {
        $s = Get-Service -Name $n -ErrorAction SilentlyContinue
        if (-not $s) { $f2 += ('dependency_service_absent:' + $n); continue }
        $live = @($s.ServicesDependedOn | ForEach-Object { [string]$_.Name } | Sort-Object)
        $snap[$n] = $live
        $taken++
        $want = @($targetDeps[$n] | Sort-Object)
        if ($n -eq 'perpl-ngrok-bridge') {
            # Дизайн порядок туннеля не детализирует: ожидание берётся из
            # конфигурации наравне с остальными службами, а ограничение дизайна
            # остаётся видимым в отчёте.
            $n2 += 'dependency_tunnel_note: дизайн порядок туннеля не детализирует, ожидание взято из конфигурации установщика (services[].depend_on)'
        }
        if (($live -join ',') -ne ($want -join ',')) { $f2 += ('dependency_diverges_from_target:' + $n) }
    }
    if ($taken -eq 0) { $f2 += 'dependency_snapshot_missing' }
    # Замок донора — справка, не цель: расхождение с ним только пометка.
    $lockPath = Join-Path $env:PERPL_INSTALLER_DIR 'installer\fok\stack-services-lock.json'
    # Замок едет в корень пакета (tools\build-fok-package.ps1); путь рядом с
    # installer\fok оставлен для рабочего дерева, где файл лежит по месту репозитория.
    $lockRoot = Join-Path $env:PERPL_INSTALLER_DIR 'stack-services-lock.json'
    if (Test-Path -LiteralPath $lockRoot) { $lockPath = $lockRoot }
    if (Test-Path $lockPath) {
        try {
            $lock = Get-Content -LiteralPath $lockPath -Raw | ConvertFrom-Json
            $donorDeps = $lock.services
            # Сверки с донором здесь нет и не заявляется: донор и цель различаются
            # по дизайну, полной сверки не определено. Пометка говорит ровно то, что
            # сделано: замок прочитан и доступен как свидетельство.
            if ($donorDeps) { $n2 += 'donor_lock_read: замок донора прочитан; сверка зависимостей с донором не выполняется — донор и цель различаются по дизайну' }
        } catch { $n2 += 'donor_lock_unreadable: замок донора не разобран, сверка не выполнена' }
    } else { $n2 += 'donor_lock_absent: замок донора в пакете не найден' }
    $checks['W82-02'] = @{ ok = ($f2.Count -eq 0); fails = $f2; notes = $n2; snapshot = $snap }
    $failsAll += $f2

    # --- W82-03: артефакт публичного входа ---

    $f3 = @()
    $publicAddress = ''
    $publicPort = ''
    $pubRel = [string]$cfg.artifacts.public_endpoint
    $pubFile = Join-Path $script:Root $pubRel
    if (-not (Test-Path $pubFile)) { $f3 += 'public_endpoint_absent' }
    else {
        $raw = (Get-Content -LiteralPath $pubFile -Raw)
        if ([string]::IsNullOrWhiteSpace($raw)) { $f3 += 'public_endpoint_empty' }
        else {
            foreach ($line in ($raw -split "`n")) {
                if ($line -match '^\s*address=(.+)$') { $publicAddress = $Matches[1].Trim() }
                if ($line -match '^\s*port=(.+)$') { $publicPort = $Matches[1].Trim() }
            }
            if (-not $publicAddress) { $f3 += 'public_endpoint_empty' }
        }
    }
    $checks['W82-03'] = @{ ok = ($f3.Count -eq 0); fails = $f3; artifact = $pubRel }
    $failsAll += $f3

    # --- Общие входы для сетевых критериев ---

    $secretName = [string]$cfg.secrets.bridge_token
    $bridge = Get-Perpl82Secret -Name $secretName
    $token = $bridge.value
    # Путь входа моста — из конфигурации, не из памяти (дизайн, окно 8.2 п.5).
    $bridgePath = [string]$cfg.bridge.path
    $heldSecrets = @()
    if ($token) { $heldSecrets += $token }

    # --- W82-04: публичный вход без токена отвечает 401 ---

    $f4 = @()
    if (-not $publicAddress) { $f4 += 'public_no_answer: адрес туннеля не снят (W82-03)' }
    elseif (-not $bridgePath) { $f4 += 'public_no_answer: путь моста не задан в конфигурации' }
    else {
        $r = Invoke-Perpl82Web -Uri ($publicAddress.TrimEnd('/') + $bridgePath)
        if ($r.code -eq 0) { $f4 += 'public_no_answer' }
        elseif ($r.code -ne 401) { $f4 += ('public_status_without_token:' + [string]$r.code) }
    }
    $checks['W82-04'] = @{ ok = ($f4.Count -eq 0); fails = $f4 }
    $failsAll += $f4

    # --- W82-05: перечень инструментов с токеном против эталона essential ---

    # Эталон: opencode-mcp 4.0.0, src/mcp-server.ts:18-20, 25 имён.
    $essential = @(
        'opencode_setup', 'opencode_provider_list', 'opencode_provider_models', 'opencode_ask',
        'opencode_reply', 'opencode_run', 'opencode_fire', 'opencode_check', 'opencode_wait',
        'opencode_conversation', 'opencode_review_changes', 'opencode_context', 'opencode_status',
        'opencode_session_abort', 'opencode_session_create', 'opencode_session_list',
        'opencode_permission_list', 'opencode_session_permission', 'opencode_question_list',
        'opencode_question_reply', 'opencode_question_reject', 'opencode_job_get',
        'opencode_job_list', 'opencode_job_cancel', 'opencode_job_input'
    )
    $f5 = @()
    $n5 = @()
    $liveTools = @()
    $baseRel = [string]$cfg.artifacts.essential_tools
    $baseFile = Join-Path $script:Root $baseRel
    if (-not $token) { $f5 += 'tools_list_unavailable: токен моста не получен из хранилища' }
    elseif (-not $publicAddress) { $f5 += 'tools_list_unavailable: адрес туннеля не снят' }
    elseif (-not $bridgePath) { $f5 += 'tools_list_unavailable: путь моста не задан в конфигурации' }
    else {
        $uri = $publicAddress.TrimEnd('/') + $bridgePath
        $h = @{ 'Authorization' = ('Bearer ' + $token); 'Content-Type' = 'application/json'; 'Accept' = 'application/json, text/event-stream' }
        $init = '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"perpl-acceptance-82","version":"1.0"}}}'
        $ri = Invoke-Perpl82Mcp -Uri $uri -Headers $h -Body $init
        if (-not $ri.ok) { $f5 += ('tools_list_unavailable: рукопожатие MCP не прошло') }
        else {
            if ($ri.session) { $h['Mcp-Session-Id'] = $ri.session }
            $null = Invoke-Perpl82Mcp -Uri $uri -Headers $h -Body '{"jsonrpc":"2.0","method":"notifications/initialized"}'
            $rl = Invoke-Perpl82Mcp -Uri $uri -Headers $h -Body '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'
            if (-not $rl.ok -or -not $rl.json -or -not $rl.json.result) { $f5 += 'tools_list_unavailable: список инструментов не получен' }
            else {
                $liveTools = @($rl.json.result.tools | ForEach-Object { [string]$_.name } | Sort-Object)
                if ($liveTools.Count -eq 0) { $f5 += 'tools_list_unavailable: список инструментов пуст' }
                # Усиление ревизии 10 (пункт 17-4 аудита 30.12.2026): рукопожатия
                # и списка мало — обрыв между мостом и движком виден только на
                # вызове. opencode_status безопасен: он читает состояние движка
                # и ничего не запускает. Отказ вызова — красный критерий, а не
                # заметка: иначе мост без движка прошёл бы приёмку.
                if ($liveTools.Count -gt 0) {
                    $callBody = '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"opencode_status","arguments":{}}}'
                    $rcall = Invoke-Perpl82Mcp -Uri $uri -Headers $h -Body $callBody
                    if (-not $rcall.ok) {
                        $f5 += ('tool_call_unavailable: вызов opencode_status не прошёл, код ' + [string]$rcall.code)
                    } elseif ($rcall.json -and $rcall.json.error) {
                        $f5 += ('tool_call_failed: ' + [string]$rcall.json.error.message)
                    } elseif ($rcall.json.result -and ($rcall.json.result.isError -eq $true)) {
                        $f5 += 'tool_call_error_state: мост вернул isError, ответ движка не получен'
                    } else {
                        # Текст ответа собирается из всех text-полей content: мост
                        # при мёртвом движке отвечает обычным текстом
                        # «Server: UNREACHABLE» с result.isError=false, и прежняя
                        # проверка считала это зелёным (пятый блокер P4E,
                        # 30.12.2026). Зелёный теперь только явный признак живого
                        # движка в ответе: «Server: healthy».
                        $answerParts = @()
                        if ($rcall.json -and $rcall.json.result -and $rcall.json.result.content) {
                            foreach ($c in @($rcall.json.result.content)) {
                                if ($null -ne $c -and $null -ne $c.PSObject.Properties['text'] -and $null -ne $c.text) {
                                    $answerParts += [string]$c.text
                                }
                            }
                        }
                        $answerText = ($answerParts -join "`n")
                        if ([string]::IsNullOrWhiteSpace($answerText)) {
                            $f5 += 'tool_call_unexpected_answer: пустой ответ вызова opencode_status'
                        } elseif ($answerText -notmatch 'Server:\s*healthy') {
                            $head = $answerText.Trim()
                            if ($head.Length -gt 120) { $head = $head.Substring(0, 120) }
                            $f5 += ('tool_call_unexpected_answer: ' + $head)
                        } else {
                            $n5 += 'tool_call_answered: opencode_status, Server: healthy'
                        }
                    }
                }
            }
        }
    }
    if ($liveTools.Count -gt 0) {
        # Равенство множеств в обе стороны: лишнее имя — профиль не essential или
        # подмена, недостающее — профиль срезан или инструмент не зарегистрирован.
        foreach ($t in $liveTools) { if (-not ($essential -contains $t)) { $f5 += ('tool_outside_profile:' + $t) } }
        foreach ($t in $essential) { if (-not ($liveTools -contains $t)) { $f5 += ('tool_missing_from_profile:' + $t) } }
        # Артефакт фактического перечня пишется всегда, чтобы расхождение было
        # видно и вне прогона.
        try {
            $dir = Split-Path $baseFile
            if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
            $prev = @()
            if (Test-Path $baseFile) { try { $prev = @((Get-Content -LiteralPath $baseFile -Raw | ConvertFrom-Json).tools) } catch { $prev = @() } }
            if ($prev.Count -gt 0 -and (($prev | Sort-Object) -join ',') -ne ($liveTools -join ',')) {
                $n5 += 'essential_baseline_changed: живой перечень отличается от прошлого артефакта'
            }
            $doc = [ordered]@{
                ts = (Get-Date).ToUniversalTime().ToString('o')
                source = 'opencode-mcp 4.0.0, src/mcp-server.ts:18-20'
                expected_count = $essential.Count
                actual_count = $liveTools.Count
                tools = $liveTools
                equal = (($liveTools -join ',') -eq (@($essential | Sort-Object) -join ','))
            }
            $doc | ConvertTo-Json -Depth 4 | Set-Content -Path $baseFile -Encoding UTF8
            $n5 += ('essential_baseline_written: ' + $baseRel)
        } catch { $n5 += ('essential_baseline_unwritable: ' + [string]$_.Exception.Message) }
    }
    if (-not (Test-Path $baseFile)) { $n5 += 'baseline_artifact_missing: артефакт эталона не создан ни этим, ни прошлым прогоном' }
    $checks['W82-05'] = @{ ok = ($f5.Count -eq 0); fails = $f5; notes = $n5; live_count = $liveTools.Count; expected_count = $essential.Count }
    $failsAll += $f5

    # --- W82-06: prefect на 4200 без учётных данных отвечает 401 ---

    # Проба идёт на защищённую точку API, как шаг готовности 08-prefect.ps1:
    # /api/health отвечает 200 без учётных данных по устройству и об
    # авторизации не говорит (урок L38). Health остаётся заметкой о живости:
    # его код пишется в отчёт, но красным не считается.
    $f6 = @()
    $n6 = @()
    $r6 = Invoke-Perpl82Web -Uri 'http://127.0.0.1:4200/api/flow_runs?limit=1'
    if ($r6.code -eq 0) { $f6 += 'prefect_no_answer' }
    elseif ($r6.code -ne 401) { $f6 += ('prefect_open_without_auth:' + [string]$r6.code) }
    $rh = Invoke-Perpl82Web -Uri 'http://127.0.0.1:4200/api/health'
    $n6 += ('health_liveness:' + [string]$rh.code)
    $checks['W82-06'] = @{ ok = ($f6.Count -eq 0); fails = $f6; notes = $n6; code = $r6.code; health_code = $rh.code }
    $failsAll += $f6

    # --- W82-07: живой ответ модели движка ---

    $f7 = @()
    $n7 = @()
    $modelAlive = $false
    $key = Read-PerplSecretValue -Name 'DEEPSEEK_API_KEY'
    $keyRecorded = $false
    if ([string]::IsNullOrWhiteSpace($key)) {
        $n7 += 'движок поднят, модель без ключа не отвечает'
        $n7 += 'model_alive=false'
        $keyRecorded = $true
    } else {
        $h7 = @{ 'Content-Type' = 'application/json' }
        # Живая форма движка 2.6.4 (проба 30.12.2026 на временном движке):
        # сессия — POST /api/session под базовой авторизацией opencode:<пароль>
        # (401 без пароля, 200 с паролем, id в data.id), сообщение — POST
        # /api/session/<id>/prompt, ответ — запись type=assistant с частями
        # content[].type=text в списке GET /api/session/<id>/message. Путь
        # /session у 2.6.4 отвечает 405, прежняя проба сессии не создавала.
        $pw7 = Read-PerplSecretValue -Name 'OPENCODE_SERVER_PASSWORD'
        if (-not [string]::IsNullOrWhiteSpace($pw7)) {
            $h7['Authorization'] = 'Basic ' + [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes('opencode:' + $pw7))
        }
        $r7 = Invoke-Perpl82Web -Uri 'http://127.0.0.1:4096/api/session' -Headers $h7 -Method 'POST' -Body '{}'
        $sid = ''
        if ($r7.code -eq 200 -and $r7.body) {
            try { $sid = [string](($r7.body | ConvertFrom-Json).data.id) } catch { $sid = '' }
        }
        if (-not $sid) { $f7 += 'model_no_answer: сессия движка не создана' }
        else {
            $r7b = Invoke-Perpl82Web -Uri ('http://127.0.0.1:4096/api/session/' + $sid + '/prompt') -Headers $h7 -TimeoutSec 60 -Method 'POST' -Body '{"text":"ping"}'
            if ($r7b.code -eq 200) {
                $deadline7 = (Get-Date).AddSeconds(180)
                while ((Get-Date) -lt $deadline7) {
                    Start-Sleep -Seconds 3
                    $r7c = Invoke-Perpl82Web -Uri ('http://127.0.0.1:4096/api/session/' + $sid + '/message') -Headers $h7 -TimeoutSec 60
                    if ($r7c.code -ne 200 -or -not $r7c.body) { continue }
                    $list7 = $null
                    try { $list7 = ($r7c.body | ConvertFrom-Json).data } catch { $list7 = $null }
                    foreach ($m7 in @($list7)) {
                        if ([string]$m7.type -ne 'assistant') { continue }
                        foreach ($part7 in @($m7.content)) {
                            if ([string]$part7.type -eq 'text' -and -not [string]::IsNullOrWhiteSpace([string]$part7.text)) { $modelAlive = $true }
                        }
                    }
                    if ($modelAlive) { break }
                }
            }
        }
        if (-not $modelAlive) {
            # Ключ доставлен, а модель молчит — красное; ключа нет — запись выше.
            $f7 += 'model_no_answer'
        }
    }
    # Красное только тогда, когда ключа нет И записи об этом нет: без записи
    # отчёт скрывал бы, почему модель молчит.
    if ([string]::IsNullOrWhiteSpace($key) -and -not $keyRecorded) { $f7 += 'model_key_absent_without_record' }
    $checks['W82-07'] = @{ ok = ($f7.Count -eq 0); fails = $f7; notes = $n7; model_alive = $modelAlive }
    $failsAll += $f7

    # --- W82-08: публичный путь без токена 401, с токеном 200 ---

    $f8 = @()
    $n8 = @()
    if (-not $bridgePath) { $f8 += 'path_not_from_config' }
    elseif (-not $publicAddress) { $f8 += 'public_status_without_token:0' }
    else {
        $uri = $publicAddress.TrimEnd('/') + $bridgePath
        $r8a = Invoke-Perpl82Web -Uri $uri
        if ($r8a.code -eq 0) { $f8 += 'public_no_answer' }
        elseif ($r8a.code -ne 401) { $f8 += ('public_status_without_token:' + [string]$r8a.code) }
        if (-not $token) { $n8 += 'public_status_with_token: токен моста не получен из хранилища, проверка не выполнена'; $f8 += 'public_status_with_token:0' }
        else {
            # С токеном — рукопожатие MCP тем же initialize, что в W82-05:
            # без Accept: application/json, text/event-stream мост отвечает 406,
            # с неверным телом 400, поэтому 200 с результатом доказывает и путь,
            # и токен. Простой GET с токеном такой проверки не даёт.
            $h8 = @{ 'Authorization' = ('Bearer ' + $token); 'Content-Type' = 'application/json'; 'Accept' = 'application/json, text/event-stream' }
            $init8 = '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"perpl-acceptance-82","version":"1.0"}}}'
            $r8b = Invoke-Perpl82Mcp -Uri $uri -Headers $h8 -Body $init8
            if (-not $r8b.ok) { $f8 += ('public_status_with_token:' + [string]$r8b.code) }
            elseif (-not $r8b.json -or -not $r8b.json.result) { $f8 += 'public_status_with_token:no_result' }
        }
    }
    $checks['W82-08'] = @{ ok = ($f8.Count -eq 0); fails = $f8; notes = $n8 }
    $failsAll += $f8

    # --- W82-09: живой ответ движка, известные коды ---

    $f9 = @()
    $n9 = @()
    # Целевая конфигурация движка проверяется по живому перечню источников:
    # GET /api/config движка 2.6.4 отдаёт прочитанные источники, и в живой пробе
    # 30.12.2026 первым в нём стоит C:\ProgramData\opencode\opencode.jsonc с уже
    # разобранными permissions. Файл config\opencode.jsonc установки движок не
    # читает, поэтому чтение его с диска давало ложное closed. Запрет берётся
    # только в связке «действие shell, ресурс *, эффект deny», разрешение — в
    # связке «действие shell, ресурс с prefect-run.cmd, эффект allow»: слово
    # shell без этих связок ничего не доказывает. Отсутствие документа в перечне
    # читаемых источников — отдельное состояние, а не закрытый запрет.
    $cfgShell = 'unreadable'
    $pw9 = Read-PerplSecretValue -Name 'OPENCODE_SERVER_PASSWORD'
    $h9 = @{}
    if (-not [string]::IsNullOrWhiteSpace($pw9)) {
        $h9['Authorization'] = 'Basic ' + [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes('opencode:' + $pw9))
    }
    $r9c = Invoke-Perpl82Web -Uri 'http://127.0.0.1:4096/api/config' -Headers $h9 -TimeoutSec 30
    if ($r9c.code -eq 200 -and $r9c.body) {
        $cfgShell = 'absent'
        $src9 = $null
        try { $src9 = @($r9c.body | ConvertFrom-Json) } catch { $src9 = $null }
        $doc9 = @($src9 | Where-Object { [string]$_.type -eq 'document' -and ([string]$_.path) -match 'ProgramData\\opencode\\opencode\.jsonc$' })
        if ($doc9.Count -gt 0) {
            $denyAll = $false
            $allowRun = $false
            foreach ($perm9 in @($doc9[0].info.permissions)) {
                if ([string]$perm9.action -ne 'shell') { continue }
                if ([string]$perm9.resource -eq '*' -and [string]$perm9.effect -eq 'deny') { $denyAll = $true }
                if (([string]$perm9.resource) -match 'prefect-run\.cmd' -and [string]$perm9.effect -eq 'allow') { $allowRun = $true }
            }
            if ($denyAll -and $allowRun) { $cfgShell = 'closed' }
            elseif ($denyAll) { $cfgShell = 'closed_for_all' }
            else { $cfgShell = 'open' }
        }
        $n9 += ('engine_config=' + $cfgShell)
    } else {
        $n9 += 'engine_config=unreadable'
    }
    $r9 = Invoke-Perpl82Web -Uri 'http://127.0.0.1:4096/'
    if ($r9.code -eq 0) { $f9 += 'engine_no_answer' }
    elseif (@(200, 401, 403, 405) -notcontains $r9.code) { $f9 += ('engine_status:' + [string]$r9.code) }
    $checks['W82-09'] = @{ ok = ($f9.Count -eq 0); fails = $f9; notes = $n9; code = $r9.code; engine_config = $cfgShell }
    $failsAll += $f9

    # --- W82-10: ограничитель впереди моста, оба на своих портах ---
    # Критерий перевёрнут решением архитектора 30.12.2026: раньше на FOK
    # требовалось отсутствие ограничителя, теперь он обязателен. Причина —
    # публичный вход: туннель публикует 127.0.0.1:8099 (модуль 11), порт 8099
    # держит ограничитель, мост переехал на 8100 своей же записью в конфигурации
    # (services.perpl-bridge.port), поэтому каждый внешний запрос проходит
    # ограничитель первым — порядок донора laptop_2.
    $f10 = @()
    $n10 = @()
    # Порты — из записей служб в конфигурации (services), не из кода и не из
    # артефакта: у цели один источник.
    $limitPort = 0
    $port = 0
    foreach ($s in @($cfg.services)) {
        if ([string]$s.name -eq 'perpl-limit' -and $s.port) { $limitPort = [int]$s.port }
        if ([string]$s.name -eq 'perpl-bridge' -and $s.port) { $port = [int]$s.port }
    }
    # Дерево процессов службы: потомки через nssm и оболочку, вплоть до node.exe.
    $treeOf = {
        param($svcName)
        $tree = @()
        $ci = Get-CimInstance Win32_Service -Filter ("Name='" + $svcName + "'") -ErrorAction SilentlyContinue
        if ($ci -and $ci.ProcessId) { $tree += [int]$ci.ProcessId }
        $all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
        $frontier = @($tree)
        for ($i = 0; $i -lt 4; $i++) {
            $kids = @($all | Where-Object { $frontier -contains [int]$_.ParentProcessId } | ForEach-Object { [int]$_.ProcessId })
            if ($kids.Count -eq 0) { break }
            $tree += $kids
            $frontier = $kids
        }
        return ,$tree
    }
    # 1) Служба ограничителя: есть и работает.
    $limSvc = Get-Service -Name 'perpl-limit' -ErrorAction SilentlyContinue
    if (-not $limSvc) { $f10 += 'limiter_absent' }
    elseif ($limSvc.Status -ne 'Running') { $f10 += ('limiter_not_running:' + $limSvc.Status) }
    # 2) Ограничитель отвечает живым ответом на своём порту.
    $rLim = @{ code = 0 }
    if ($limitPort -eq 0) { $f10 += 'limiter_no_answer: порт ограничителя не задан в конфигурации (services.perpl-limit.port)' }
    else {
        $rLim = Invoke-Perpl82Web -Uri ('http://127.0.0.1:' + $limitPort + '/__limit/health') -TimeoutSec 10
        if ($rLim.code -ne 200) { $f10 += ('limiter_no_answer:' + [string]$rLim.code) }
    }
    # 3) Порт ограничителя слушается процессом из его дерева.
    if ($limitPort -gt 0) {
        $limPids = @(& $treeOf 'perpl-limit')
        $limListeners = @(Get-NetTCPConnection -LocalPort $limitPort -State Listen -ErrorAction SilentlyContinue)
        if ($limListeners.Count -eq 0) { $f10 += ('port_not_owned_by_limiter: порт ' + $limitPort + ' не слушается') }
        else {
            $limOwnerOk = $false
            foreach ($l in $limListeners) { if ($limPids -contains [int]$l.OwningProcess) { $limOwnerOk = $true } }
            if (-not $limOwnerOk) { $f10 += ('port_not_owned_by_limiter: владелец ' + [string]$limListeners[0].OwningProcess) }
        }
    }
    # 4) Мост отвечает на своём порту и владеет им.
    $r10 = @{ code = 0 }
    if ($port -eq 0) { $f10 += 'bridge_no_answer: порт моста не задан в конфигурации (services.perpl-bridge.port)' }
    else {
        $r10 = Invoke-Perpl82Web -Uri ('http://127.0.0.1:' + $port + $bridgePath) -TimeoutSec 10
        if ($r10.code -eq 0) { $f10 += 'bridge_no_answer' }
        $brPids = @(& $treeOf 'perpl-bridge')
        $listeners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
        if ($listeners.Count -eq 0) { $f10 += ('port_not_owned_by_bridge: порт ' + $port + ' не слушается') }
        else {
            $ownerOk = $false
            foreach ($l in $listeners) { if ($brPids -contains [int]$l.OwningProcess) { $ownerOk = $true } }
            if (-not $ownerOk) { $f10 += ('port_not_owned_by_bridge: владелец ' + [string]$listeners[0].OwningProcess) }
        }
    }
    if ($limSvc -and $limSvc.Status -eq 'Running') { $n10 += 'ограничитель perpl-limit в составе FOK, порт публичного входа держит он' }
    $checks['W82-10'] = @{ ok = ($f10.Count -eq 0); fails = $f10; notes = $n10; code = $r10.code; port = $port; limiter_port = $limitPort; limiter_code = $rLim.code }
    $failsAll += $f10

    # --- W82-11: живая проба ключа от perpl_svc, прямым вызовом скрипта ---

    $f11 = @()
    $n11 = @()
    $probeRel = 'catalog\perpl-key-probe\flow.py'
    $probeFile = Join-Path $script:Root $probeRel
    $venvRel = [string]$cfg.prefect.venv_dir
    $py = Join-Path (Join-Path $script:Root $venvRel) 'Scripts\python.exe'
    if (-not (Test-Path $probeFile)) { $f11 += 'probe_absent' }
    elseif (-not (Test-Path $py)) { $f11 += 'probe_failed:нет python в окружении prefect' }
    else {
        $pw = Read-PerplSecretValue -Name 'PERPL_SVC_PASSWORD'
        if ([string]::IsNullOrWhiteSpace($pw)) { $f11 += 'probe_failed:пароль perpl_svc не найден в хранилище' }
        else {
            $n11 += ('PERPL_SVC_PASSWORD: из хранилища, длина ' + $pw.Length)
            $sec = ConvertTo-SecureString $pw -AsPlainText -Force
            # Прямой вызов скриптом: flow.py имеет ветку __main__ (строки 91-92),
            # деплоймент не используется, поэтому probe_via_prefect_deploy
            # недостижим по устройству запуска.
            $run = Invoke-Perpl82AsAccount -UserName 'perpl_svc' -Password $sec -FilePath $py `
                -Arguments ('"' + $probeFile + '"') -TimeoutSec 300
            $outText = ([string]$run.stdout + "`n" + [string]$run.stderr)
            $leak = Test-Perpl82Leak -Text $outText -Secrets @($heldSecrets + @($pw))
            if ($leak) { $f11 += 'probe_prints_secret'; $n11 += 'вывод пробы заменён: содержит секрет' ; $outText = '[скрыто: вывод содержал секрет]' }
            if ($run.timeout) { $f11 += 'probe_failed:таймаут' }
            else {
                # Разбор по кодам ответа, а не по словам: проба печатает строки
                # AS_ENV <путь> rc=<код> ok=<True|False> и строки KEYPROBE <json>.
                # Путей два (bin и node), поэтому строк KEYPROBE может быть две:
                # берутся все, счётчик vault:true суммируется по ним.
                $okEnv = @($outText -split "`n" | Where-Object { $_ -match '^AS_ENV\s+.*\bok=True' })
                $probeLines = @($outText -split "`n" | Where-Object { $_ -match 'KEYPROBE ' })
                $parsedCount = 0
                $readCount = 0
                foreach ($pl in $probeLines) {
                    $jsonText = ($pl -replace '^.*KEYPROBE\s+', '')
                    try {
                        $parsed = $jsonText | ConvertFrom-Json
                        $parsedCount++
                        $readCount += @($parsed.rows.PSObject.Properties | Where-Object { $_.Value.vault }).Count
                    } catch { }
                }
                $n11 += ('строк KEYPROBE разобрано: ' + $parsedCount + ' из ' + $probeLines.Count)
                $n11 += ('секретов прочитано из хранилища: ' + $readCount)
                if ($okEnv.Count -eq 0) { $f11 += 'probe_failed:хранилище не прочитано, нет строки ok=True' }
                elseif ($parsedCount -eq 0) { $f11 += 'probe_failed:ответ пробы не разобран' }
                elseif ($readCount -eq 0) { $f11 += 'owner_vault_login_absent' }
            }
            $n11 += 'запуск: скрипт от perpl_svc, не через prefect-деплой'
        }
    }
    $checks['W82-11'] = @{ ok = ($f11.Count -eq 0); fails = $f11; notes = $n11 }
    $failsAll += $f11

    # --- W82-12: прослойка процессов на постоянном сервере ---

    # Критерий доказывает три вещи сразу: список развёртываний на постоянном
    # сервере совпадает с манифестом узла, у плановых развёртываний есть
    # расписания, и пул работы обслуживает живой работник. Обе стороны сравнения
    # приходят от одного разборщика tools\prefect-deployments.py: манифест читает
    # он же, поэтому формат таблиц командной строки в сравнение не попадает.
    $f12 = @()
    $n12 = @()
    $tool12 = Join-Path $script:Root 'tools\prefect-deployments.py'
    $manifest12 = Join-Path $script:Root 'prefect.yaml'
    $py12 = Join-Path (Join-Path $script:Root ([string]$cfg.prefect.venv_dir)) 'Scripts\python.exe'
    $prefect12 = @($cfg.services | Where-Object { [string]$_.name -eq 'perpl-prefect' }) | Select-Object -First 1
    $pool12 = 'perpl-process'
    if (-not (Test-Path $manifest12)) { $f12 += 'manifest_absent' }
    elseif (-not (Test-Path $tool12)) { $f12 += 'deployments_tool_absent' }
    elseif (-not (Test-Path $py12)) { $f12 += 'deployments_unreadable:нет python в окружении prefect' }
    elseif (-not $prefect12) { $f12 += 'deployments_unreadable:в конфигурации нет службы perpl-prefect' }
    else {
        $bind12 = [string]$prefect12.bind
        if ([string]::IsNullOrWhiteSpace($bind12)) { $bind12 = '127.0.0.1' }
        $api12 = 'http://' + $bind12 + ':' + [int]$prefect12.port + '/api'
        $client12 = Get-PerplPrefectClientEnv -ApiUrl $api12 -Home (Join-Path $script:Root 'state\prefect-home')
        $argSnap = '"' + $tool12 + '" snapshot "' + $manifest12 + '"'
        $argLive = '"' + $tool12 + '" registered'
        $argPool = '"' + $tool12 + '" pool ' + $pool12
        $snap = $null
        $live = $null
        $poolState = $null
        try {
            $snapRaw = (Invoke-PerplProcess -FilePath $py12 -Arguments $argSnap -WorkingDirectory $script:Root -TimeoutSec 300).stdout
            $snap = $snapRaw | ConvertFrom-Json
            $liveRaw = (Invoke-PerplProcess -FilePath $py12 -Arguments $argLive -WorkingDirectory $script:Root -TimeoutSec 300 -Environment $client12.variables -Secret $client12.secret).stdout
            $live = $liveRaw | ConvertFrom-Json
            $poolRaw = (Invoke-PerplProcess -FilePath $py12 -Arguments $argPool -WorkingDirectory $script:Root -TimeoutSec 300 -Environment $client12.variables -Secret $client12.secret).stdout
            $poolState = $poolRaw | ConvertFrom-Json
        } catch {
            $f12 += ('deployments_unreadable:' + $_.Exception.Message)
            $snap = $null
            $live = $null
            $poolState = $null
        }
        if ($snap -and $live) {
            $want = @{}
            foreach ($r in @($snap.deployments)) { if ($r) { $want[[string]$r.name] = $r } }
            $have = @{}
            foreach ($r in @($live.deployments)) { if ($r) { $have[[string]$r.name] = $r } }
            $n12 += ('развёртываний в манифесте: ' + $want.Count + ', на сервере: ' + $have.Count)
            if ($want.Count -eq 0) { $f12 += 'manifest_absent' }
            foreach ($nm in @($want.Keys)) {
                $w = $want[$nm]
                $h = $have[$nm]
                if (-not $h) { $f12 += ('deployment_absent:' + $nm); continue }
                if ([string]$h.pool -ne [string]$w.pool) { $f12 += ('deployment_pool_mismatch:' + $nm) }
                $wantCron = @($w.cron | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) } | ForEach-Object { [string]$_ })
                $haveCron = @($h.schedules | Where-Object { $_.cron } | ForEach-Object { [string]$_.cron })
                foreach ($wc in $wantCron) {
                    if ($haveCron -notcontains $wc) { $f12 += ('schedule_absent:' + $nm); break }
                }
                if ($wantCron.Count -eq 0 -and $haveCron.Count -gt 0) { $f12 += ('schedule_extra:' + $nm) }
            }
            foreach ($nm in @($have.Keys)) {
                if (-not $want.ContainsKey($nm)) { $f12 += ('deployment_extra:' + $nm) }
            }
        }
        if (-not $poolState) { $f12 += ('worker_pool_absent:' + $pool12) }
        else {
            if ([string]$poolState.type -ne 'process') { $f12 += ('worker_pool_type:' + [string]$poolState.type) }
            if ($poolState.is_paused) { $f12 += 'worker_pool_paused' }
            $workers = @($poolState.workers | Where-Object { $_ })
            $online = @($workers | Where-Object { [string]$_.status -like '*ONLINE*' }).Count
            $n12 += ('работников пула: ' + $workers.Count + ', в состоянии ONLINE: ' + $online)
            if ($online -lt 1) { $f12 += ('worker_offline:' + $pool12) }
        }
    }
    $checks['W82-12'] = @{ ok = ($f12.Count -eq 0); fails = $f12; notes = $n12 }
    $failsAll += $f12

    # --- W82-13: схема базы хранилища ---

    # Установщик применяет миграции Django сразу после создания базы, но
    # приёмка проверяет не его код возврата, а саму базу: таблицы либо есть,
    # либо их нет. Имена таблиц взяты из моделей вендора (db_table в
    # apps\secrets_app\models.py и apps\workspaces\models.py) и у Django.
    $f13 = @()
    $n13 = @()
    $psql13 = Join-Path $script:Root 'releases\pgsql\bin\psql.exe'
    $src13 = Join-Path $script:Root 'releases\as-server-src\agentsecrets-server-main'
    $env13 = Join-Path $src13 '.env'
    $db13 = Get-PerplApiDatabaseSetting -Path $env13 -Key 'POSTGRES_DB'
    $role13 = Get-PerplApiDatabaseSetting -Path $env13 -Key 'POSTGRES_USER'
    if (-not $db13) { $db13 = 'agentsecrets' }
    if (-not $role13) { $role13 = 'postgres' }
    $required13 = @('django_migrations', 'projects', 'secrets', 'secret_versions', 'workspaces', 'agent_tokens', 'audit_logs')
    if (-not (Test-Path $psql13)) { $f13 += 'schema_unreadable:нет psql в releases\pgsql\bin' }
    else {
        $pw13 = Read-PerplSecretValue -Name 'POSTGRES_PASSWORD'
        if ([string]::IsNullOrWhiteSpace($pw13)) { $f13 += 'schema_unreadable:пароль роли базы не найден в хранилище' }
        else {
            $args13 = '-X -q -w -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 5432 -U ' + $role13 + ' -d ' + $db13
            $sql13 = "SELECT 'table=' || tablename FROM pg_tables WHERE schemaname = 'public' AND tablename IN (" + ((@($required13 | ForEach-Object { "'" + $_ + "'" })) -join ', ') + ');' + "`n" + 'SELECT ' + "'migrations=' || count(*) FROM django_migrations;"
            try {
                $null = Assert-PerplPostgresName -Name $db13 -Source 'POSTGRES_DB'
                $null = Assert-PerplPostgresName -Name $role13 -Source 'POSTGRES_USER'
                $r13 = Invoke-PerplPsqlScript -Psql $psql13 -Arguments $args13 -Root $script:Root -TimeoutSec 120 -Environment @{ 'PGPASSWORD' = $pw13 } -Secret $pw13 -Script $sql13
                $lines13 = @($r13.stdout -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
                $seen13 = @($lines13 | Where-Object { $_ -like 'table=*' } | ForEach-Object { $_.Substring(6) })
                $mig13 = 0
                foreach ($ln13 in @($lines13 | Where-Object { $_ -like 'migrations=*' })) {
                    $mig13 = [int]($ln13.Substring(11).Trim())
                }
                foreach ($t13 in $required13) {
                    if ($seen13 -notcontains $t13) { $f13 += ('table_absent:' + $t13) }
                }
                if ($mig13 -lt 1) { $f13 += 'migrations_absent' }
                $n13 += ('база ' + $db13 + ': ключевых таблиц ' + $seen13.Count + ' из ' + $required13.Count + ', записей миграций ' + $mig13)
            } catch {
                $f13 += ('schema_unreadable:' + $_.Exception.Message)
            }
        }
    }
    $checks['W82-13'] = @{ ok = ($f13.Count -eq 0); fails = $f13; notes = $n13 }
    $failsAll += $f13

    # --- Отчёт окна ---

    $report = [ordered]@{
        ts = (Get-Date).ToUniversalTime().ToString('o')
        window = '8.2'
        checks = $checks
        fails = @($failsAll)
        green = ($failsAll.Count -eq 0)
    }
    $reportRel = 'state\install\fok-acceptance-8.2.json'
    $reportPath = Join-Path $script:Root $reportRel
    $reportDir = Split-Path $reportPath
    if (-not (Test-Path $reportDir)) { New-Item -ItemType Directory -Path $reportDir -Force | Out-Null }
    $report | ConvertTo-Json -Depth 6 | Set-Content -Path $reportPath -Encoding UTF8

    if ($failsAll.Count -gt 0) { throw ('приёмка 8.2 красная: ' + ($failsAll -join '; ')) }
    return @{ report = $reportPath; green = $true }
}
