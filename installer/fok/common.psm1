# common.psm1 — общий слой установщика FOK. PowerShell 5.1.
# Правила (уроки laptop_2 + ревью 26.12):
#   - никаких EAP=Stop вокруг нативных вызовов: только коды возврата и флаги;
#   - stop -> ждать Stopped -> start -> ждать Running -> контрольный read-back;
#   - каждый шаг пишет журнал; красный шаг гоняет откат в обратном порядке и стоп;
#   - откаты передаются ЯВНЫМИ аргументами (-UndoArgs), БЕЗ замыканий:
#     GetNewClosure копирует область своего вызова, а не точку регистрации,
#     поэтому локальные переменные регистратора в откат не попадают;
#   - nssm set ObjectName для служебных учёток требует пароль;
#   - TLS 1.2 выставляется явно: PS 5.1 без него не говорит с api.github.com;
#   - имена функций с префиксом Perpl (нет коллизий с алиасами и глаголами PS).

Set-StrictMode -Version 2.0

try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }

$script:Root = 'C:\Perpl_onprem'
$script:JournalDir = $null
$script:JournalPath = $null
$script:RollbackStack = @()
$script:FailFast = $true
$script:StackKeptOnFail = $false
$script:PerplAccounts = @{}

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

function Get-PerplOptionalMarkerAbsentText {
    # Формулировка для журнала и отчёта установки: необязательный маркер без значения
    # не молчит, а называется по имени в каждом итоговом отчёте. Текст живёт здесь, потому что модули
    # установщика держат чистый ASCII, а словарь отчёта — русский.
    return 'значение отсутствует, доставит владелец'
}

function Get-PerplEngineModelWithoutKeyText {
    # Формулировка для журнала и итогового сообщения: ключ модели не доставлен, установка
    # продолжается, но движок без ключа моделью не отвечает. Текст живёт здесь, потому что
    # модуль 09-engine держит чистый ASCII, а словарь отчёта — русский.
    return 'движок поднят, модель без ключа не отвечает'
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
    # Последний статус шага по журналу: ok | $null
    # Откат снимает зелёный статус со всех шагов (находка аудита Р1): он удаляет
    # сделанное всеми прежними шагами, поэтому возобновление с пропуском после
    # отката запрещено. Иначе повторный запуск пропускал бы шаги, чьи артефакты
    # уже удалены, и падал бы на первом же обращении к ним.
    # Пропуск статус не меняет (находка P4E по окну 1.5.22): раньше событие skip
    # становилось последним событием шага, зелёный статус терялся, и третий запуск
    # подряд выполнял шаг заново. Цель контракта: первый запуск выполняет, второй
    # и третий пропускают.
    param([Parameter(Mandatory=$true)][string]$Step)
    if (-not $script:JournalPath -or -not (Test-Path $script:JournalPath)) { return $null }
    $last = $null
    foreach ($line in [System.IO.File]::ReadLines($script:JournalPath)) {
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        try {
            $o = $line | ConvertFrom-Json
            if ([string]$o.event -eq 'rollback') { $last = $null; continue }
            if ([string]$o.event -eq 'skip') { continue }
            if ($o.step -eq $Step) { $last = $o.event }
        } catch { continue }
    }
    if ($last -eq 'ok') { return 'ok' }
    return $null
}

function Register-PerplRollback {
    # Откат передаётся ЯВНЫМИ аргументами, без семантики замыканий: GetNewClosure
    # копирует переменные области, в которой вызван (здесь — регистратора), а не
    # области точки регистрации, поэтому скриптблоки с локальными переменными
    # регистратора не работают. Вместо этого: -Undo <блок> -UndoArgs @(значения).
    param(
        [Parameter(Mandatory=$true)][scriptblock]$Undo,
        [object[]]$UndoArgs = @()
    )
    $script:RollbackStack += ,@{ block = $Undo; args = @($UndoArgs) }
}

function Get-PerplPendingRollbackCount {
    return $script:RollbackStack.Count
}

function Invoke-PerplRollbackAll {
    for ($i = $script:RollbackStack.Count - 1; $i -ge 0; $i--) {
        $step = "rollback#$i"
        try {
            $entry = $script:RollbackStack[$i]
            # Сплат только через переменную: @($entry.args) — это выражение, и PowerShell
            # передаёт его блоку ОДНИМ аргументом, а не разворачивает массив. Красный №5
            # этапа 4: rollback#3 получил Object[] вместо строки-SID, rollback#6 — массив
            # с null вместо пути, оба отката упали. Проверено живым прогоном в pwsh.
            $undoArgs = [object[]]$entry.args
            & $entry.block @undoArgs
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
    # Исключение — шаг со свитчем -NoRollback: это приёмка, то есть свидетельство
    # о уже поднятом стеке, а не его сборка. Её красный результат оставляет стек
    # как есть (отчёт приёмки уже записан телом шага) и поднимает флаг, по
    # которому оркестратор ставит отдельный код возврата 3. Установочные шаги
    # 00-13 откатываются как прежде.
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [Parameter(Mandatory=$true)][scriptblock]$Body,
        [switch]$NoRollback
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
        if ($NoRollback) {
            # Стек не трогаем: он рабочий, красная приёмка — его свидетельство.
            $script:StackKeptOnFail = $true
        } else {
            Invoke-PerplRollbackAll
        }
        if ($script:FailFast) { throw "Шаг $Name красный: $($_.Exception.Message)" }
    }
}

function Get-PerplStackKeptOnFail {
    # Флаг для оркестратора: последний красный шаг был приёмкой, откат не делался.
    return $script:StackKeptOnFail
}

function Get-PerplAccountPassword {
    # Пароль служебной учётки для установки служб. Если прогона-родителя уже нет
    # (возобновление после падения между 01 и 07), пароль неизвестен. Ротация
    # разрешена ТОЛЬКО когда ни одна служба не работает под этой учёткой:
    # поднятая служба после ротации пароля не стартует повторно.
    param([Parameter(Mandatory=$true)][string]$Name)
    if ($script:PerplAccounts.ContainsKey($Name)) { return $script:PerplAccounts[$Name] }
    $inUse = @(Get-CimInstance Win32_Service -Filter "StartName LIKE '%\\$Name'" -ErrorAction SilentlyContinue)
    if ($inUse.Count -gt 0) {
        $list = ($inUse | Select-Object -ExpandProperty Name) -join ','
        throw "пароль учётки $Name неизвестен (возобновление), но под ней работают службы: $list. Ротация сломает их вход. Перезапусти установку с нуля (uninstall-fok.ps1) либо внеси пароль в прогон."
    }
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $pw = [Convert]::ToBase64String($bytes)
    $sec = ConvertTo-SecureString $pw -AsPlainText -Force
    Set-LocalUser -Name $Name -Password $sec -ErrorAction Stop
    $script:PerplAccounts[$Name] = $pw
    return $pw
}

function Set-PerplAccountPassword {
    # Единственный писатель реестра паролей учёток. Реестр живёт в области этого
    # модуля: модули установщика дот-сорсятся в область оркестратора, и их
    # $script:PerplAccounts — другая переменная, из-за чего пароль, положенный
    # шагом 01 напрямую, не видел Get-PerplAccountPassword и тот шёл в ротацию.
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [Parameter(Mandatory=$true)][string]$Password
    )
    $script:PerplAccounts[$Name] = $Password
}

function Get-PerplKnownAccountPassword {
    # Чтение без ротации: $null, если пароль в этом прогоне не создавался.
    # Нужно шагам, которые только переносят известные пароли в хранилище.
    param([Parameter(Mandatory=$true)][string]$Name)
    if ($script:PerplAccounts.ContainsKey($Name)) { return $script:PerplAccounts[$Name] }
    return $null
}

function Assert-PerplFileReadable {
    # Проверка «файл на месте и читается» до и сразу после опасного шага:
    # антивирус снимает скачанный файл прямо во время сверки, и без проверки
    # отказ выглядит падением по свойству Hash вместо понятной причины.
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [string]$Stage = ''
    )
    $where = $Path
    if (-not [string]::IsNullOrWhiteSpace($Stage)) { $where = "$Path ($Stage)" }
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "файл исчез или заблокирован антивирусом: $where"
    }
    try {
        $probe = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
        $probe.Close()
    } catch {
        throw "файл исчез или заблокирован антивирусом: $where : $($_.Exception.Message)"
    }
}

function Get-PerplFileHash {
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [ValidateSet('SHA256')][string]$Algorithm = 'SHA256'
    )
    Assert-PerplFileReadable -Path $Path -Stage 'перед вычислением хэша'
    $h = $null
    try {
        $h = Get-FileHash -Path $Path -Algorithm $Algorithm -ErrorAction Stop
    } catch {
        throw "файл исчез или заблокирован антивирусом: $Path (во время вычисления хэша) : $($_.Exception.Message)"
    }
    if ($null -eq $h -or [string]::IsNullOrWhiteSpace([string]$h.Hash)) {
        # Пустой результат при исчезнувшем файле — тот же первичный красный с
        # причиной и путём, а не падение по свойству Hash.
        Assert-PerplFileReadable -Path $Path -Stage 'после вычисления хэша, хэш не получен'
        throw "хэш не получен: $Path"
    }
    Assert-PerplFileReadable -Path $Path -Stage 'после вычисления хэша'
    return $h.Hash
}

function Invoke-PerplDownload {
    # Скачивание с обязательной сверкой size + sha256. Большие файлы — частями,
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
    Assert-PerplFileReadable -Path $tmp -Stage 'после скачивания'
    $actualSize = (Get-Item $tmp).Length
    if ($ExpectedSize -ge 0 -and $actualSize -ne $ExpectedSize) {
        Remove-Item $tmp -Force
        throw "размер не совпал: ожидалось $ExpectedSize, получено $actualSize ($Url)"
    }
    if ($ExpectedSha256) {
        Assert-PerplFileReadable -Path $tmp -Stage 'перед сверкой sha256'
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

function Get-PerplServiceStepMap {
    # Служба стека -> шаг, который её ставит. Нужна проверке портов: порт,
    # занятый своей службой, чей шаг записан в журнале как ok, помехой не
    # считается (находка P4E по окну 1.5.22: после красной приёмки кодом 3 свои
    # службы держат 8099, 8100, 4096, 4200, 8000, 8790 и 4040, и повтор установки
    # выходил кодом 2 на собственных портах). Имена сверены с модулями:
    # 06-agentsecrets — AgentSecretsPostgres и AgentSecretsKeychain,
    # 07-secrets — AgentSecretsApi и AgentSecretsOpaque,
    # 08-prefect — perpl-prefect и perpl-worker,
    # 09-bridge — perpl-bridge, 09-engine — perpl-engine, 09-limit — perpl-limit,
    # 10-watchdogs — perpl-watchdog-fok,
    # 11-tunnel — perpl-ngrok-fok и perpl-ngrok-bridge.
    return @{
        'AgentSecretsPostgres' = 'agentsecrets'
        'AgentSecretsKeychain' = 'agentsecrets'
        'AgentSecretsApi' = 'secrets'
        'AgentSecretsOpaque' = 'secrets'
        'perpl-prefect' = 'prefect'
        'perpl-worker' = 'prefect'
        'perpl-bridge' = 'bridge'
        'perpl-engine' = 'engine'
        'perpl-limit' = 'limit'
        'perpl-watchdog-fok' = 'watchdogs'
        'perpl-ngrok-fok' = 'tunnel'
        'perpl-ngrok-bridge' = 'tunnel'
    }
}

function Get-PerplPortHolderService {
    # Служба, которой принадлежит слушающий процесс, или $null. Слушающий
    # процесс часто не сама служба, а её дитя: NSSM запускает приложение
    # дочерним процессом. Цепочка бывает длинной: живой замер P4E на laptop_2
    # дал 8100 пятой ступенью (python <- python <- mcp-proxy <- cmd <-
    # nssm[perpl-bridge]), 4200 седьмой, 4096 шестой, и подъём «до четырёх
    # уровней» возвращал пустой ответ — свой порт выглядел чужим. Поэтому идём
    # вверх до службы или до корня, без жёсткого числа ступеней: предел 16
    # ступеней остаётся только защитой от цикла, а visited не даёт ходить по
    # кругу, если родительские ссылки испорчены. Родитель обязан быть создан не
    # позже ребёнка (CreationDate): иначе номер процесса уже переиспользован
    # другим процессом, и подъём ушёл бы к чужой службе.
    param([Parameter(Mandatory=$true)][int]$ProcessId)
    $procId = $ProcessId
    $visited = New-Object System.Collections.Generic.List[int]
    for ($i = 0; $i -lt 16; $i++) {
        if ($procId -le 0) { break }
        if ($visited.Contains($procId)) { break }
        $visited.Add($procId)
        $svc = @(Get-CimInstance Win32_Service -Filter ('ProcessId=' + $procId) -ErrorAction SilentlyContinue | Where-Object { $null -ne $_ })
        if ($svc.Count -gt 0) { return [string]$svc[0].Name }
        $proc = @(Get-CimInstance Win32_Process -Filter ('ProcessId=' + $procId) -ErrorAction SilentlyContinue | Where-Object { $null -ne $_ })
        if ($proc.Count -eq 0) { break }
        # Свойства читаются через PSObject.Properties: у процесса из чужого
        # источника CreationDate может отсутствовать, и обращение к нему напрямую
        # валит проверку портов вместо мягкого ответа «владелец неизвестен».
        $childCreated = $null
        if ($proc[0].PSObject.Properties.Name -contains 'CreationDate') { $childCreated = $proc[0].CreationDate }
        $parentId = [int]$proc[0].ParentProcessId
        if ($parentId -le 0) { break }
        $parent = @(Get-CimInstance Win32_Process -Filter ('ProcessId=' + $parentId) -ErrorAction SilentlyContinue | Where-Object { $null -ne $_ })
        if ($parent.Count -eq 0) { break }
        $parentCreated = $null
        if ($parent[0].PSObject.Properties.Name -contains 'CreationDate') { $parentCreated = $parent[0].CreationDate }
        if (($null -ne $childCreated) -and ($null -ne $parentCreated)) {
            if ([datetime]$parentCreated -gt [datetime]$childCreated) { break }
        }
        $procId = $parentId
    }
    return $null
}

function Assert-PerplPortFree {
    param(
        [Parameter(Mandatory=$true)][int]$Port,
        [Parameter(Mandatory=$true)][string]$What,
        [hashtable]$OwnServices = @{}
    )
    if (Test-PerplPortFree -Port $Port) { return }
    $listeners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    $holders = @($listeners | Select-Object -ExpandProperty OwningProcess -Unique)
    if ($holders.Count -eq 0) { return }
    # Своя служба стека с шагом ok порт не освобождает, но и помехой не является.
    # Чужой процесс на порту остаётся отказом: иначе проверка перестала бы ловить
    # конфликт с чужими службами узла.
    $foreign = 0
    foreach ($h in $holders) {
        $svcKey = [string](Get-PerplPortHolderService -ProcessId ([int]$h))
        if ([string]::IsNullOrWhiteSpace($svcKey)) { $foreign++; continue }
        if (-not $OwnServices.ContainsKey($svcKey)) { $foreign++; continue }
        $step = [string]$OwnServices[$svcKey]
        if ($step -eq '' -or (Get-PerplStepStatus -Step $step) -ne 'ok') { $foreign++ }
    }
    if ($foreign -eq 0) { return }
    $holdersText = ($holders -join ',')
    throw "порт $Port занят (pid $holdersText), блокирует: $What"
}

function Get-PerplNssm {
    param([Parameter(Mandatory=$true)][string]$NssmPath)
    if (-not (Test-Path $NssmPath)) { throw "nssm.exe не найден: $NssmPath" }
    return $NssmPath
}

function Install-PerplNssmService {
    # Создание службы NSSM с проверкой кодов возврата каждого set и read-back.
    # НЕ ставит задачи от SYSTEM: аккаунт и пароль служебной учётки обязательны.
    # Пароль уходит в командной строке nssm на секунды установки — принято.
    param(
        [Parameter(Mandatory=$true)][string]$NssmPath,
        [Parameter(Mandatory=$true)][string]$ServiceName,
        [Parameter(Mandatory=$true)][string]$Program,
        [string]$Arguments,
        [Parameter(Mandatory=$true)][string]$AppDirectory,
        [Parameter(Mandatory=$true)][string]$AppExit,
        [Parameter(Mandatory=$true)][string]$ObjectName,
        [Parameter(Mandatory=$true)][string]$ObjectPassword
    )
    if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
        # Служба есть: каталог сверяем и правим при расхождении; ObjectName с
        # паролем ставим БЕЗУСЛОВНО — сверить пароль нельзя, а рассинхрон
        # (например, после ротации) молча ломает старт службы.
        $curObj = (& $NssmPath get $ServiceName ObjectName 2>$null) -join ''
        $curDir = (& $NssmPath get $ServiceName AppDirectory 2>$null) -join ''
        $repaired = @()
        if ($curDir.Trim() -ne $AppDirectory) {
            & $NssmPath set $ServiceName AppDirectory $AppDirectory | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "nssm set AppDirectory (ремонт) для $ServiceName вернул $LASTEXITCODE" }
            $repaired += 'AppDirectory'
        }
        & $NssmPath set $ServiceName ObjectName $ObjectName $ObjectPassword | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "nssm set ObjectName (ремонт) для $ServiceName вернул $LASTEXITCODE" }
        # Запись была всегда (пароль несверяем); в журнал — что именно менялось.
        if ($curObj -notmatch [regex]::Escape($ObjectName)) { $repaired += 'ObjectName' }
        else { $repaired += 'ObjectName+Password' }
        # Read-back ремонта.
        $rbDir = (& $NssmPath get $ServiceName AppDirectory 2>$null) -join ''
        $rbObj = (& $NssmPath get $ServiceName ObjectName 2>$null) -join ''
        if ($rbDir.Trim() -ne $AppDirectory) { throw "read-back ремонта AppDirectory не сошёлся" }
        if ($rbObj -notmatch [regex]::Escape($ObjectName)) { throw "read-back ремонта ObjectName не сошёлся" }
        return @{ created = $false; reason = 'already-exists'; repaired = $repaired }
    }
    & $NssmPath install $ServiceName $Program $Arguments | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "nssm install $ServiceName вернул $LASTEXITCODE" }
    # Аргументы nssm передаются ПО ОТДЕЛЬНОСТИ: nssm разбирает value и additional
    # как разные аргументы командной строки, схлопывание в одну строку ломает
    # ObjectName (нет пароля) и AppExit (нет кода выхода).
    $sets = @(
        @('AppDirectory', $AppDirectory),
        @('AppExit', 'Default', $AppExit),
        @('ObjectName', $ObjectName, $ObjectPassword),
        @('Start', 'SERVICE_AUTO_START')
    )
    foreach ($s in $sets) {
        & $NssmPath set $ServiceName @($s) | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "nssm set $($s[0]) для $ServiceName вернул $LASTEXITCODE" }
    }
    Register-PerplRollback -Undo { param($np, $sn) & $np remove $sn confirm | Out-Null } -UndoArgs @($NssmPath, $ServiceName)
    # Read-back: служба существует, каталог и учётка легли, автозапуск стоит.
    $svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if (-not $svc) { throw "служба $ServiceName не создана (read-back пуст)" }
    $rbDir = (& $NssmPath get $ServiceName AppDirectory 2>$null) -join ''
    $rbObj = (& $NssmPath get $ServiceName ObjectName 2>$null) -join ''
    $rbStart = (Get-CimInstance Win32_Service -Filter "Name='$ServiceName'").StartMode
    if ($rbDir.Trim() -ne $AppDirectory) { throw "read-back AppDirectory: '$rbDir' вместо '$AppDirectory'" }
    if ($rbObj -notmatch [regex]::Escape($ObjectName)) { throw "read-back ObjectName не совпал: '$rbObj'" }
    if ($rbStart -ne 'Auto') { throw "read-back StartMode: $rbStart вместо Auto" }
    return @{ created = $true; status = $svc.Status.ToString() }
}

function Get-PerplNssmDependOn {
    # Чтение зависимостей службы тем же инструментом, что её создаёт: nssm get
    # DependOnService. Вывод идёт строками, имена могут быть перечислены через
    # запятую; пустой ответ — факт «зависимостей нет», а не ошибка. Так читает
    # зависимости живой узел (tools\collect-stack-services-laptop2.ps1).
    param(
        [Parameter(Mandatory=$true)][string]$NssmPath,
        [Parameter(Mandatory=$true)][string]$ServiceName
    )
    $out = @()
    foreach ($line in @(& $NssmPath get $ServiceName DependOnService 2>$null)) {
        foreach ($part in (([string]$line) -split ',')) {
            $t = $part.Trim()
            if ($t) { $out += $t }
        }
    }
    return $out
}

function Set-PerplServiceDependency {
    # Зависимость службы — механизм ОС, а не порядок модулей установщика. Проверка
    # «движок стартует после AgentSecretsKeychain» при установке держит порядок один
    # раз; после перезагрузки Windows поднимает службы сама, и без записи в SCM
    # движок стартует раньше хранилища. Инцидент 01.01.2027 на laptop_2: провайдер
    # ответил 401 Authentication Fails (governor), потому что ключ не дошёл до
    # движка при старте. Запись идёт nssm set того же nssm, которым службу создаёт
    # Install-PerplCmdService, поэтому она попадает и на живой узел, где служба уже
    # есть; существующий список зависимостей не затирается — пишется объединение.
    # Код возврата записи ничего не доказывает: после записи идёт обратное чтение
    # nssm get. Совпавшая зависимость не переписывается, поэтому повторный прогон
    # шага ничего не меняет. Откат не регистрируется намеренно: зависимость —
    # целевое состояние шага, её снятие вернуло бы гонку старта, а сама служба на
    # чистой установке снимается откатом Install-PerplCmdService.
    param(
        [Parameter(Mandatory=$true)][string]$NssmPath,
        [Parameter(Mandatory=$true)][string]$ServiceName,
        [Parameter(Mandatory=$true)][string]$DependsOn
    )
    if ([string]::IsNullOrWhiteSpace($DependsOn)) { throw "зависимость для $ServiceName не названа" }
    $before = @(Get-PerplNssmDependOn -NssmPath $NssmPath -ServiceName $ServiceName)
    if ($before -contains $DependsOn) { return @{ state = 'present'; dependencies = $before } }
    $want = @($before + $DependsOn)
    $argv = @('set', $ServiceName, 'DependOnService') + $want
    & $NssmPath @argv | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "nssm set DependOnService для $ServiceName вернул $LASTEXITCODE" }
    $after = @(Get-PerplNssmDependOn -NssmPath $NssmPath -ServiceName $ServiceName)
    if (-not ($after -contains $DependsOn)) { throw "обратное чтение nssm get DependOnService для $ServiceName не показывает зависимость $DependsOn" }
    return @{ state = 'written'; dependencies = $after }
}

function Grant-PerplServiceControl {
    # Даёт учётке права на управление службой: запуск, остановку и управляющий
    # код. Без них Restart-Service от непривилегированной учётки возвращает
    # отказ 5, и перезапуск сторожем молча не происходит (находка аудита
    # 30.12.2026, пункт А). SDDL снимается до правки и возвращается откатом
    # шага, после записи идёт обратное чтение тем же sc.exe sdshow, поэтому
    # «выдано» без подтверждения не бывает.
    param(
        [Parameter(Mandatory=$true)][string]$ServiceName,
        [Parameter(Mandatory=$true)][string]$Account
    )
    $sid = (New-Object System.Security.Principal.NTAccount($Account)).Translate([System.Security.Principal.SecurityIdentifier]).Value
    $ace = '(A;;RPWPCR;;;' + $sid + ')'
    $before = (& sc.exe sdshow $ServiceName) -join ''
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($before)) { throw "SDDL службы $ServiceName не прочитан: sc.exe sdshow вернул $LASTEXITCODE" }
    if ($before.Contains($ace)) { return 'already' }
    $open = $before.IndexOf('(')
    if ($open -lt 1) { throw "SDDL службы $ServiceName не разобран, в нём нет списка доступа: $before" }
    $after = $before.Substring(0, $open) + $ace + $before.Substring($open)
    Register-PerplRollback -Undo { param($p) & sc.exe sdset $p.name $p.sddl | Out-Null } -UndoArgs @(@{ name = $ServiceName; sddl = $before })
    & sc.exe sdset $ServiceName $after | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "sc.exe sdset службы $ServiceName вернул $LASTEXITCODE" }
    $back = (& sc.exe sdshow $ServiceName) -join ''
    if (-not $back.Contains($ace)) { throw "обратное чтение прав $Account на службу ${ServiceName}: записи $ace нет" }
    return 'granted'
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

function Wait-PerplHttpAnswer {
    # Живой ответ HTTP от локального порта: возвращается код первого ответа,
    # отказ соединения повторяется до таймаута, затем шаг падает с последним
    # состоянием. Готовность службы доказывается ответом порта, а не статусом
    # службы (молчащая служба готовой не считается).
    param(
        [Parameter(Mandatory=$true)][string]$Url,
        [int]$TimeoutSec = 120
    )
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $last = 'no-answer'
    while ($sw.Elapsed.TotalSeconds -lt $TimeoutSec) {
        try {
            $r = Invoke-WebRequest -Uri $Url -Method Get -TimeoutSec 10 -UseBasicParsing
            return @{ code = [int]$r.StatusCode }
        } catch {
            $code = 0
            if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
            if ($code -gt 0) { return @{ code = $code } }
            $last = $_.Exception.Message
        }
        Start-Sleep -Seconds 2
    }
    throw "нет HTTP-ответа от $Url за $TimeoutSec c (последнее: $last)"
}

function Invoke-PerplProcess {
    # Нативный вызов с таймаутом и кодом возврата; вывод НЕ считается ошибкой PowerShell.
    # Stdin перенаправляется и сразу закрывается (неинтерактивность), на таймауте
    # убивается дерево через taskkill /T /F — Kill() не трогает потомков.
    param(
        [Parameter(Mandatory=$true)][string]$FilePath,
        [string]$Arguments,
        [Parameter(Mandatory=$true)][string]$WorkingDirectory,
        [int]$TimeoutSec = 300,
        [int]$ExpectedExitCode = 0,
        # Переменные окружения ТОЛЬКО дочернего процесса: пароль подключения не
        # попадает ни в аргументы, ни в окружение установщика, ни в журнал.
        [hashtable]$Environment,
        # Текст, подаваемый на stdin дочернего процесса. Секреты в SQL уходят
        # этим путём, а не через -c, потому что аргументы видны в сообщениях
        # таймаутов и в журналах.
        [string]$StandardInput,
        # Значения, которые нельзя печатать в тексте отказа. Нужны там, где
        # секрет поневоле идёт аргументом и другого пути нет (pg_ctl register
        # -P): перед выдачей сообщения значение заменяется на *** и в
        # аргументах, и в stderr, чтобы журнал установки его не получил.
        [string[]]$Secret,
        # Кодировка вывода дочернего процесса, строкой из белого списка. Нужна
        # там, где инструмент пишет в UTF-16LE: NSSM 2.24 печатает так баннер
        # помощи, а .NET без явной кодировки читает поток однобайтовой, между
        # символами появляются нули и сверка версии по stderr не проходит
        # (красный №7 этапа 4, попытка №6 на П50). Смена [Console]::OutputEncoding
        # на этот путь не действует: System.Diagnostics.Process читает своим
        # декодером, поэтому кодировка задаётся на ProcessStartInfo.
        [string]$OutputEncoding
    )
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $FilePath
    $psi.Arguments = $Arguments
    $psi.WorkingDirectory = $WorkingDirectory
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.RedirectStandardInput = $true
    if ($PSBoundParameters.ContainsKey('OutputEncoding')) {
        # Белый список: кодировка берётся строкой, произвольное значение не
        # принимается. Одна кодировка на оба потока: разбирать stdout и stderr
        # по-разному пока не требуется ни одному потребителю.
        $outputTextEncoding = switch ($OutputEncoding) {
            'Unicode' { [System.Text.Encoding]::Unicode }
            default { throw "кодировка вывода не из белого списка: $OutputEncoding; допустимо: Unicode" }
        }
        $psi.StandardOutputEncoding = $outputTextEncoding
        $psi.StandardErrorEncoding = $outputTextEncoding
    }
    if ($Environment) {
        foreach ($key in $Environment.Keys) {
            $psi.EnvironmentVariables[[string]$key] = [string]$Environment[$key]
        }
    }
    $p = New-Object System.Diagnostics.Process
    $p.StartInfo = $psi
    $out = New-Object System.Text.StringBuilder
    $err = New-Object System.Text.StringBuilder
    $null = $p.Start()
    if ($PSBoundParameters.ContainsKey('StandardInput')) { $p.StandardInput.Write($StandardInput) }
    $p.StandardInput.Close()
    $outTask = $p.StandardOutput.ReadToEndAsync()
    $errTask = $p.StandardError.ReadToEndAsync()
    if (-not $p.WaitForExit($TimeoutSec * 1000)) {
        $null = & taskkill /PID $p.Id /T /F 2>$null
        try { $p.Kill() } catch { }
        # Секрет мог уйти аргументом: затираем его в тексте аргументов до
        # выдачи сообщения, чтобы значение не осело в журнале установки.
        if ($Secret) {
            $Arguments = [string]$Arguments
            foreach ($s in $Secret) {
                if ([string]::IsNullOrEmpty($s)) { continue }
                $Arguments = $Arguments.Replace($s, '***')
            }
        }
        throw "таймаут ${TimeoutSec}s: $FilePath $Arguments"
    }
    $stdout = $outTask.Result
    $stderr = $errTask.Result
    if ($p.ExitCode -ne $ExpectedExitCode) {
        $errTrim = $stderr.Trim()
        # Хвост stdout в тексте отказа обязателен: часть инструментов пишет
        # причину туда, а не в stderr (secedit на вопрос подтверждения отвечает
        # в stdout, и пустой stderr скрывал причину), поэтому отказ без stdout
        # снова сделал бы разбор слепым.
        $outTrim = $stdout.Trim()
        # Отказ инструмента тоже не должен печатать секрет, если тот пришёл
        # аргументом и попал в вывод диагностики. Затирание идёт по обоим
        # потокам: секрет может оказаться в любом из них.
        if ($Secret) {
            foreach ($s in $Secret) {
                if ([string]::IsNullOrEmpty($s)) { continue }
                $errTrim = $errTrim.Replace($s, '***')
                $outTrim = $outTrim.Replace($s, '***')
            }
        }
        throw "$FilePath вернул $($p.ExitCode), ожидался $ExpectedExitCode. stderr: $($errTrim.Substring(0, [Math]::Min(500, $errTrim.Length))). stdout: $($outTrim.Substring(0, [Math]::Min(500, $outTrim.Length)))"
    }
    return @{ exit = $p.ExitCode; stdout = $stdout; stderr = $stderr }
}

function Read-PerplManifest {
    # Читает манифест и возвращает список незалоченных записей с причинами.
    param([Parameter(Mandatory=$true)][string]$Path)
    $m = Get-Content -Path $Path -Raw | ConvertFrom-Json
    $pending = @()
    foreach ($name in $m.entries.PSObject.Properties.Name) {
        $e = $m.entries.$name
        $st = $null
        if ($e.PSObject.Properties['version_status']) { $st = $e.version_status }
        if ($st -ne 'locked') { $pending += "$name(status=$st)" }
    }
    return @{ manifest = $m; pending = $pending }
}

function Assert-PerplArchiveEntry {
    # Проверка записи манифеста для загрузки по archive-полям. Загрузка идёт
    # архивом или установщиком вендора, а size_bytes/sha256 описывают
    # УСТАНОВЛЕННЫЙ бинарник и до первого замера на площадке могут быть пустыми.
    param(
        [Parameter(Mandatory=$true)][object]$Entry,
        [Parameter(Mandatory=$true)][string]$Name
    )
    if (-not $Entry) { throw "в манифесте нет записи '$Name'" }
    foreach ($f in @('version', 'archive_url', 'archive_size_bytes', 'archive_sha256')) {
        $v = $null
        if ($Entry.PSObject.Properties[$f]) { $v = $Entry.$f }
        if ([string]::IsNullOrWhiteSpace([string]$v)) { throw "манифест '$Name': поле $f не заполнено" }
    }
}

function Assert-PerplManifestEntry {
    # Проверка записи манифеста перед использованием: все обязательные поля.
    param(
        [Parameter(Mandatory=$true)][object]$Entry,
        [Parameter(Mandatory=$true)][string]$Name,
        [switch]$NeedUrl
    )
    if (-not $Entry) { throw "в манифесте нет записи '$Name'" }
    foreach ($f in @('version', 'sha256', 'size_bytes')) {
        $v = $null
        if ($Entry.PSObject.Properties[$f]) { $v = $Entry.$f }
        if ([string]::IsNullOrWhiteSpace([string]$v)) { throw "манифест '$Name': поле $f не заполнено" }
    }
    if ($NeedUrl) {
        $u = $null
        if ($Entry.PSObject.Properties['source_url']) { $u = $Entry.source_url }
        if ([string]::IsNullOrWhiteSpace($u)) { throw "манифест '$Name': source_url не заполнен" }
    }
}

function Assert-PerplPinEntry {
    # Проверка записи манифеста для компонента, который собирается НА МЕСТЕ из
    # закреплённых входов (venv по requirements, npm по package.json). Пара
    # size+sha256 установленного бинарника тут не нужна: отпечаток несёт сам
    # вход, и он же сверяется до сборки.
    param(
        [Parameter(Mandatory=$true)][object]$Entry,
        [Parameter(Mandatory=$true)][string]$Name
    )
    if (-not $Entry) { throw "в манифесте нет записи '$Name'" }
    foreach ($f in @('version', 'inputs_path', 'inputs_size_bytes', 'inputs_sha256')) {
        $v = $null
        if ($Entry.PSObject.Properties[$f]) { $v = $Entry.$f }
        if ([string]::IsNullOrWhiteSpace([string]$v)) { throw "манифест '$Name': поле $f не заполнено" }
    }
}

function Assert-PerplPinnedInput {
    # Вход сборки сверяется с манифестом до запуска pip или npm: подменённый
    # requirements или package.json останавливает шаг, а не ставит другое.
    param(
        [Parameter(Mandatory=$true)][string]$Root,
        [Parameter(Mandatory=$true)][object]$Entry,
        [Parameter(Mandatory=$true)][string]$Name
    )
    $rel = [string]$Entry.inputs_path
    if ([string]::IsNullOrWhiteSpace($rel)) { throw "манифест '$Name': поле inputs_path не заполнено" }
    $path = Join-Path $Root $rel
    if (-not (Test-Path -LiteralPath $path)) { throw "вход сборки '$Name' отсутствует: $path" }
    $len = (Get-Item -LiteralPath $path).Length
    if ($len -ne [long]$Entry.inputs_size_bytes) {
        throw "вход сборки '$Name' не совпал с манифестом: $path размер $len, в манифесте $($Entry.inputs_size_bytes)"
    }
    $h = Get-PerplFileHash -Path $path
    if ($h -ne ([string]$Entry.inputs_sha256).ToUpper()) {
        throw "вход сборки '$Name' не совпал с манифестом: $path sha256 $h"
    }
    return $path
}

function Get-PerplJsonPin {
    # Ровно один точный пин пакета в package.json, или жёсткая остановка.
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [Parameter(Mandatory=$true)][string]$Package
    )
    if (-not (Test-Path -LiteralPath $Path)) { throw "файл пинов отсутствует: $Path" }
    $j = Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
    $dep = $null
    if ($j.PSObject.Properties['dependencies']) { $dep = $j.dependencies }
    if (-not $dep) { throw "файл пинов $Path без раздела dependencies" }
    $v = $null
    if ($dep.PSObject.Properties[$Package]) { $v = [string]$dep.$Package }
    if ([string]::IsNullOrWhiteSpace($v)) { throw "файл пинов $Path не закрепляет $Package" }
    if ($v -notmatch '^[0-9]+\.[0-9]+\.[0-9]+$') { throw "файл пинов $Path закрепляет $Package как '$v', нужна точная версия" }
    return $v
}

function Install-PerplNpmTree {
    # Установка npm-пакета НА МЕСТЕ с криптографической сверкой: tarball
    # скачивается npm pack, sha512 считается по файлу и сравнивается с
    # integrity реестра, и только потом ставится из проверенного tarball.
    # Integrity реестра — единственный отпечаток, который вендор публикует,
    # поэтому проверка идёт по нему, а не по выдуманной сумме каталога.
    param(
        [Parameter(Mandatory=$true)][string]$NodeExe,
        [Parameter(Mandatory=$true)][string]$Prefix,
        [Parameter(Mandatory=$true)][string]$Package,
        [Parameter(Mandatory=$true)][string]$Version,
        [Parameter(Mandatory=$true)][string]$Integrity,
        [Parameter(Mandatory=$true)][string]$MarkerPath,
        [Parameter(Mandatory=$true)][string]$WorkingDirectory,
        [int]$TimeoutSec = 1800
    )
    if ([string]::IsNullOrWhiteSpace($Integrity) -or -not $Integrity.StartsWith('sha512-')) {
        throw "npm integrity пакета $Package должен быть sha512"
    }
    if (-not (Test-Path -LiteralPath $NodeExe)) { throw "node отсутствует: $NodeExe" }
    $nodeDir = Split-Path -Parent $NodeExe
    $npmCli = Join-Path $nodeDir 'node_modules\npm\bin\npm-cli.js'
    if (-not (Test-Path -LiteralPath $npmCli)) { throw "npm cli отсутствует: $npmCli" }
    $tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('perpl-npm-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tmp -Force | Out-Null
    $tgzName = ''
    $actual = ''
    try {
        $spec = $Package + '@' + $Version
        $packArgs = '"' + $npmCli + '" pack ' + $spec + ' --pack-destination "' + $tmp + '" --silent'
        $r = Invoke-PerplProcess -FilePath $NodeExe -Arguments $packArgs -WorkingDirectory $tmp -TimeoutSec $TimeoutSec
        $line = @($r.stdout -split "`n" | Where-Object { $_ -match '\.tgz$' })
        if ($line.Count -lt 1) { throw "npm pack не дал tarball для $spec" }
        $tgzName = ([string]$line[$line.Count - 1]).Trim()
        $tgz = Join-Path $tmp $tgzName
        if (-not (Test-Path -LiteralPath $tgz)) { throw "tarball npm отсутствует: $tgz" }
        $sha512 = [System.Security.Cryptography.SHA512]::Create()
        $stream = [System.IO.File]::OpenRead($tgz)
        try { $digest = $sha512.ComputeHash($stream) } finally { $stream.Close() }
        $actual = 'sha512-' + [Convert]::ToBase64String($digest)
        if ($actual -cne $Integrity) {
            throw "integrity tarball $spec не совпал: в реестре $Integrity, у файла $actual"
        }
        New-Item -ItemType Directory -Path $Prefix -Force | Out-Null
        $installArgs = '"' + $npmCli + '" install --prefix "' + $Prefix + '" --no-audit --no-fund "' + $tgz + '"'
        $null = Invoke-PerplProcess -FilePath $NodeExe -Arguments $installArgs -WorkingDirectory $tmp -TimeoutSec $TimeoutSec
    } finally {
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
    }
    if (-not (Test-Path -LiteralPath $MarkerPath)) {
        throw "npm-пакет $Package@$Version установлен без своего файла: $MarkerPath"
    }
    $pkgJson = Join-Path $Prefix ('node_modules\' + $Package + '\package.json')
    if (-not (Test-Path -LiteralPath $pkgJson)) { throw "метаданные установленного пакета отсутствуют: $pkgJson" }
    $installed = [string]((Get-Content -LiteralPath $pkgJson -Raw | ConvertFrom-Json).version)
    if ($installed -ne $Version) { throw "установлена версия $Package $installed, закреплена $Version" }
    return @{ package = $Package; version = $installed; tarball = $tgzName; integrity = $actual }
}

function Set-PerplNssmEnvironment {
    # Окружение службы NSSM ставится одной записью AppEnvironmentExtra.
    # Чтение и обратное чтение nssm идут в UTF-16: без смены кодировки вывод
    # приходит разряженным и число записей завышается (полевой урок 29.12.2026).
    # Слияние по именам: посторонние записи сохраняются, целевые перезаписываются;
    # -Replace стирает всё, кроме целевых. В журнал и в ошибки идут только имена
    # переменных, значения не печатаются никогда.
    param(
        [Parameter(Mandatory=$true)][string]$NssmPath,
        [Parameter(Mandatory=$true)][string]$ServiceName,
        [Parameter(Mandatory=$true)][hashtable]$Variables,
        [switch]$Replace
    )
    if ($Variables.Count -eq 0) { throw "окружение $ServiceName : пустой набор переменных" }
    if (-not (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue)) {
        throw "окружение $ServiceName : служба не найдена"
    }
    foreach ($k in $Variables.Keys) {
        if ([string]::IsNullOrWhiteSpace([string]$k)) { throw "окружение $ServiceName : пустое имя переменной" }
        if (([string]$Variables[$k]) -match "[`r`n]") { throw "окружение $ServiceName : значение $k содержит перевод строки" }
    }
    $oldEnc = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = [Text.Encoding]::Unicode
        $current = @(& $NssmPath get $ServiceName AppEnvironmentExtra 2>$null)
    } finally {
        [Console]::OutputEncoding = $oldEnc
    }
    if ($LASTEXITCODE -ne 0) { throw "окружение $ServiceName : nssm get AppEnvironmentExtra вернул $LASTEXITCODE" }
    # Посторонние записи сохраняются дословно и проверяются обратным чтением.
    $kept = New-Object System.Collections.Generic.List[string]
    if (-not $Replace) {
        foreach ($line in $current) {
            $t = [string]$line
            if ([string]::IsNullOrWhiteSpace($t)) { continue }
            $eq = $t.IndexOf('=')
            if ($eq -lt 1) { continue }
            $nm = $t.Substring(0, $eq)
            if (-not $Variables.ContainsKey($nm)) { $kept.Add($t) }
        }
    }
    $pairs = New-Object System.Collections.Generic.List[string]
    foreach ($t in $kept) { $pairs.Add($t) }
    $names = @($Variables.Keys | Sort-Object)
    foreach ($k in $names) { $pairs.Add([string]$k + '=' + [string]$Variables[$k]) }
    $nssmArgs = @('set', $ServiceName, 'AppEnvironmentExtra') + @($pairs.ToArray())
    & $NssmPath @nssmArgs | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "окружение $ServiceName : nssm set AppEnvironmentExtra вернул $LASTEXITCODE" }
    try {
        [Console]::OutputEncoding = [Text.Encoding]::Unicode
        $back = @(& $NssmPath get $ServiceName AppEnvironmentExtra 2>$null)
    } finally {
        [Console]::OutputEncoding = $oldEnc
    }
    if ($LASTEXITCODE -ne 0) { throw "окружение $ServiceName : nssm get (read-back) вернул $LASTEXITCODE" }
    $seen = @{}
    foreach ($line in $back) {
        $t = [string]$line
        if ([string]::IsNullOrWhiteSpace($t)) { continue }
        $eq = $t.IndexOf('=')
        if ($eq -lt 1) { continue }
        $seen[$t.Substring(0, $eq)] = $t.Substring($eq + 1)
    }
    foreach ($k in $names) {
        if (-not $seen.ContainsKey($k)) { throw "окружение $ServiceName : read-back без переменной $k" }
        if ($seen[$k] -cne [string]$Variables[$k]) { throw "окружение $ServiceName : read-back $k не совпал" }
    }
    foreach ($t in $kept) {
        $eq = $t.IndexOf('=')
        $nm = $t.Substring(0, $eq)
        if (-not $seen.ContainsKey($nm)) { throw "окружение $ServiceName : read-back потерял запись $nm" }
        if ($seen[$nm] -cne $t.Substring($eq + 1)) { throw "окружение $ServiceName : read-back изменил запись $nm" }
    }
    return @{ service = $ServiceName; set = $names; kept = $kept.Count; total = $seen.Count }
}

# --- Профиль узла ---------------------------------------------------------
# Сборка документа «Профиль узла» из фактов узла. Значения берутся только из
# переданного набора: отсутствующее или негодное поле — ошибка, а не подстановка
# по умолчанию. Требования полей — по схеме docs/perpl-profil-uzla-schema.json
# (v1.1.0). Сам документ создаётся на узле и в репозиторий не кладётся
# (решение архитектора 29.12.2026, вариант «а»).

function Get-PerplProfileFact {
    # Факт из набора. Отсутствие факта — ошибка: сборщик ничего не выдумывает.
    param([hashtable]$Facts, [string]$Name)
    if (-not $Facts.ContainsKey($Name)) { throw "node profile: fact '$Name' is missing" }
    return $Facts[$Name]
}

function Assert-PerplProfileText {
    param($Value, [string]$Field)
    if (-not ($Value -is [string])) { throw "node profile: $Field must be a string" }
    $s = [string]$Value
    if ($s.Trim().Length -eq 0) { throw "node profile: $Field must not be empty" }
    return $s
}

function Assert-PerplProfilePattern {
    param($Value, [string]$Field, [string]$Pattern)
    $s = Assert-PerplProfileText -Value $Value -Field $Field
    if (-not ($s -cmatch $Pattern)) { throw "node profile: $Field has an unexpected format" }
    return $s
}

function Assert-PerplProfileEnum {
    param($Value, [string]$Field, [string[]]$Allowed)
    $s = Assert-PerplProfileText -Value $Value -Field $Field
    if ($Allowed -cnotcontains $s) { throw "node profile: $Field must be one of " + ($Allowed -join '|') }
    return $s
}

function Assert-PerplProfileBool {
    param($Value, [string]$Field)
    if (-not ($Value -is [bool])) { throw "node profile: $Field must be a boolean" }
    return [bool]$Value
}

function Assert-PerplProfileInt {
    param($Value, [string]$Field, [int]$Min, [int]$Max)
    if (-not ($Value -is [int]) -and -not ($Value -is [long])) { throw "node profile: $Field must be an integer" }
    $n = [int]$Value
    if ($n -lt $Min -or $n -gt $Max) { throw "node profile: $Field is out of range" }
    return $n
}

function Assert-PerplProfileDateTime {
    param($Value, [string]$Field)
    $s = Assert-PerplProfileText -Value $Value -Field $Field
    if (-not ($s -cmatch '^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$')) {
        throw "node profile: $Field must be an ISO-8601 date-time"
    }
    return $s
}

function New-PerplNodeProfile {
    # Возвращает объект профиля узла по схеме. Ошибка вместо подстановки: любое
    # незаполненное поле останавливает сборку, выдуманных значений не бывает.
    param([Parameter(Mandatory=$true)][hashtable]$Facts)

    $sidPattern = '^S-1-5-21(-\d+){3,}$|^S-1-5-(18|19|20)$'
    $profileVersion = Assert-PerplProfilePattern -Value (Get-PerplProfileFact -Facts $Facts -Name 'profile_version') -Field 'profile_version' -Pattern '^\d+\.\d+\.\d+$'
    $hostId = Assert-PerplProfilePattern -Value (Get-PerplProfileFact -Facts $Facts -Name 'host_id') -Field 'host_id' -Pattern '^[a-z0-9][a-z0-9_-]{1,62}$'

    $roles = @(Get-PerplProfileFact -Facts $Facts -Name 'roles')
    if ($roles.Count -lt 1) { throw "node profile: roles must contain at least one role" }
    $roleSeen = @{}
    foreach ($r in $roles) {
        $rv = Assert-PerplProfilePattern -Value $r -Field 'roles[]' -Pattern '^[a-z][a-z0-9-]{1,31}$'
        if ($roleSeen.ContainsKey($rv)) { throw "node profile: role '$rv' is duplicated" }
        $roleSeen[$rv] = $true
    }

    $accountFacts = @(Get-PerplProfileFact -Facts $Facts -Name 'accounts')
    if ($accountFacts.Count -lt 1) { throw "node profile: accounts must contain at least one account" }
    $accounts = @()
    foreach ($a in $accountFacts) {
        if (-not ($a -is [hashtable])) { throw "node profile: accounts[] must be a hashtable" }
        $acct = Assert-PerplProfileText -Value (Get-PerplProfileFact -Facts $a -Name 'account') -Field 'accounts[].account'
        $asid = Assert-PerplProfilePattern -Value (Get-PerplProfileFact -Facts $a -Name 'sid') -Field 'accounts[].sid' -Pattern $sidPattern
        $apurpose = Assert-PerplProfileText -Value (Get-PerplProfileFact -Facts $a -Name 'purpose') -Field 'accounts[].purpose'
        $aservice = Assert-PerplProfileBool -Value (Get-PerplProfileFact -Facts $a -Name 'service') -Field 'accounts[].service'
        $entry = [ordered]@{ account = $acct; sid = $asid; purpose = $apurpose; service = $aservice }
        if ($a.ContainsKey('notes')) { $entry['notes'] = (Assert-PerplProfileText -Value $a['notes'] -Field 'accounts[].notes') }
        $accounts += [pscustomobject]$entry
    }

    $serviceFacts = @(Get-PerplProfileFact -Facts $Facts -Name 'service_map')
    $serviceMap = @()
    foreach ($s in $serviceFacts) {
        if (-not ($s -is [hashtable])) { throw "node profile: service_map[] must be a hashtable" }
        $comp = Assert-PerplProfileText -Value (Get-PerplProfileFact -Facts $s -Name 'component') -Field 'service_map[].component'
        $sname = Assert-PerplProfileText -Value (Get-PerplProfileFact -Facts $s -Name 'service_name') -Field 'service_map[].service_name'
        $ssid = Assert-PerplProfilePattern -Value (Get-PerplProfileFact -Facts $s -Name 'account_sid') -Field 'service_map[].account_sid' -Pattern $sidPattern
        $auto = Assert-PerplProfileBool -Value (Get-PerplProfileFact -Facts $s -Name 'autostart') -Field 'service_map[].autostart'
        $sentry = [ordered]@{ component = $comp; service_name = $sname; account_sid = $ssid; autostart = $auto }
        if ($s.ContainsKey('note')) { $sentry['note'] = (Assert-PerplProfileText -Value $s['note'] -Field 'service_map[].note') }
        $serviceMap += [pscustomobject]$sentry
    }

    $pathFacts = Get-PerplProfileFact -Facts $Facts -Name 'paths'
    if (-not ($pathFacts -is [hashtable])) { throw "node profile: paths must be a hashtable" }
    if ($pathFacts.Count -lt 1) { throw "node profile: paths must contain at least one path" }
    $paths = [ordered]@{}
    foreach ($k in ($pathFacts.Keys | Sort-Object)) {
        $key = Assert-PerplProfilePattern -Value $k -Field 'paths key' -Pattern '^[a-z][a-z0-9_]{1,31}$'
        if ($paths.Contains($key)) { throw "node profile: path '$key' is duplicated" }
        $paths[$key] = (Assert-PerplProfileText -Value $pathFacts[$k] -Field ('paths.' + $key))
    }

    $portFacts = @(Get-PerplProfileFact -Facts $Facts -Name 'ports')
    $ports = @()
    foreach ($p in $portFacts) {
        if (-not ($p -is [hashtable])) { throw "node profile: ports[] must be a hashtable" }
        $pn = Assert-PerplProfileInt -Value (Get-PerplProfileFact -Facts $p -Name 'port') -Field 'ports[].port' -Min 1 -Max 65535
        $pproto = Assert-PerplProfileEnum -Value (Get-PerplProfileFact -Facts $p -Name 'protocol') -Field 'ports[].protocol' -Allowed @('tcp', 'udp')
        $pcomp = Assert-PerplProfileText -Value (Get-PerplProfileFact -Facts $p -Name 'component') -Field 'ports[].component'
        $pexp = Assert-PerplProfileEnum -Value (Get-PerplProfileFact -Facts $p -Name 'exposure') -Field 'ports[].exposure' -Allowed @('local', 'lan', 'public')
        $pentry = [ordered]@{ port = $pn; protocol = $pproto; component = $pcomp; exposure = $pexp }
        if ($p.ContainsKey('note')) { $pentry['note'] = (Assert-PerplProfileText -Value $p['note'] -Field 'ports[].note') }
        $ports += [pscustomobject]$pentry
    }

    $multFacts = @(Get-PerplProfileFact -Facts $Facts -Name 'process_multiplicity')
    $multiplicity = @()
    foreach ($m in $multFacts) {
        if (-not ($m -is [hashtable])) { throw "node profile: process_multiplicity[] must be a hashtable" }
        $mcomp = Assert-PerplProfileText -Value (Get-PerplProfileFact -Facts $m -Name 'component') -Field 'process_multiplicity[].component'
        $mcount = Assert-PerplProfileInt -Value (Get-PerplProfileFact -Facts $m -Name 'allowed_instances') -Field 'process_multiplicity[].allowed_instances' -Min 1 -Max 1024
        $mpurpose = Assert-PerplProfileText -Value (Get-PerplProfileFact -Facts $m -Name 'purpose') -Field 'process_multiplicity[].purpose'
        $mentry = [ordered]@{ component = $mcomp; allowed_instances = $mcount; purpose = $mpurpose }
        if ($m.ContainsKey('instance')) { $mentry['instance'] = (Assert-PerplProfileInt -Value $m['instance'] -Field 'process_multiplicity[].instance' -Min 1 -Max 1024) }
        if ($m.ContainsKey('note')) { $mentry['note'] = (Assert-PerplProfileText -Value $m['note'] -Field 'process_multiplicity[].note') }
        $multiplicity += [pscustomobject]$mentry
    }

    $taskFacts = @(Get-PerplProfileFact -Facts $Facts -Name 'task_allowlist')
    $tasks = @()
    foreach ($t in $taskFacts) {
        if (-not ($t -is [hashtable])) { throw "node profile: task_allowlist[] must be a hashtable" }
        $tpath = Assert-PerplProfileText -Value (Get-PerplProfileFact -Facts $t -Name 'task_path') -Field 'task_allowlist[].task_path'
        $tname = Assert-PerplProfileText -Value (Get-PerplProfileFact -Facts $t -Name 'task_name') -Field 'task_allowlist[].task_name'
        $tdec = Assert-PerplProfileEnum -Value (Get-PerplProfileFact -Facts $t -Name 'decision') -Field 'task_allowlist[].decision' -Allowed @('KEEP', 'RETIRE', 'BROKEN', 'UNKNOWN')
        $tentry = [ordered]@{ task_path = $tpath; task_name = $tname; decision = $tdec }
        if ($t.ContainsKey('owner_function')) { $tentry['owner_function'] = (Assert-PerplProfileText -Value $t['owner_function'] -Field 'task_allowlist[].owner_function') }
        if ($t.ContainsKey('note')) { $tentry['note'] = (Assert-PerplProfileText -Value $t['note'] -Field 'task_allowlist[].note') }
        $tasks += [pscustomobject]$tentry
    }

    $secretFacts = @(Get-PerplProfileFact -Facts $Facts -Name 'secret_names')
    $secretSeen = @{}
    foreach ($n in $secretFacts) {
        $nv = Assert-PerplProfilePattern -Value $n -Field 'secret_names[]' -Pattern '^[A-Z][A-Z0-9_]{0,63}$'
        if ($secretSeen.ContainsKey($nv)) { throw "node profile: secret name '$nv' is duplicated" }
        $secretSeen[$nv] = $true
    }

    $validUntil = Assert-PerplProfileDateTime -Value (Get-PerplProfileFact -Facts $Facts -Name 'valid_until') -Field 'valid_until'

    $ownerFacts = Get-PerplProfileFact -Facts $Facts -Name 'owner_approval'
    if (-not ($ownerFacts -is [hashtable])) { throw "node profile: owner_approval must be a hashtable" }
    $status = Assert-PerplProfileEnum -Value (Get-PerplProfileFact -Facts $ownerFacts -Name 'status') -Field 'owner_approval.status' -Allowed @('APPROVED', 'PENDING', 'REJECTED')
    $approvedBy = Assert-PerplProfileText -Value (Get-PerplProfileFact -Facts $ownerFacts -Name 'approved_by') -Field 'owner_approval.approved_by'
    $null = Get-PerplProfileFact -Facts $ownerFacts -Name 'approved_at'
    $approvedAt = $null
    if ($null -ne $ownerFacts['approved_at']) {
        $approvedAt = Assert-PerplProfileDateTime -Value $ownerFacts['approved_at'] -Field 'owner_approval.approved_at'
    }
    if ($status -eq 'PENDING' -and $null -ne $approvedAt) { throw "node profile: owner_approval.approved_at must be null while status is PENDING" }
    if ($status -ne 'PENDING' -and $null -eq $approvedAt) { throw "node profile: owner_approval.approved_at is required unless status is PENDING" }
    $owner = [ordered]@{ status = $status; approved_by = $approvedBy; approved_at = $approvedAt }
    if ($ownerFacts.ContainsKey('note')) { $owner['note'] = (Assert-PerplProfileText -Value $ownerFacts['note'] -Field 'owner_approval.note') }

    $profile = [ordered]@{
        profile_version = $profileVersion
        host_id = $hostId
        roles = @($roles)
        accounts = @($accounts)
        service_map = @($serviceMap)
        paths = $paths
        ports = @($ports)
        process_multiplicity = @($multiplicity)
        task_allowlist = @($tasks)
        secret_names = @($secretSeen.Keys | Sort-Object)
        valid_until = $validUntil
        owner_approval = [pscustomobject]$owner
    }
    return [pscustomobject]$profile
}

function Assert-PerplSecretReadable {
    # Проверка секрета в хранилище узла до старта шагов (находка аудита Н8).
    # Хранилище — state\secrets\<NAME>.bin = base64(DPAPI CurrentUser), так его
    # пишет модуль 07. Читаем тем же способом, поэтому
    # проверка видит ровно то, что увидит шаг туннеля. Отсутствие файла и блоб,
    # зашифрованный другой учёткой, дают разные сообщения: без этого владелец не
    # поймёт, что вносить секрет надо под учёткой установки, а не под своей.
    param(
        [Parameter(Mandatory=$true)][string]$Root,
        [Parameter(Mandatory=$true)][string]$Name
    )
    # Путь собирается Path::Combine, а не Join-Path: Join-Path разрешает диск и на
    # не-Windows прогоне с путём вида C:\... падает, давая пустой путь вместо
    # честного «секрета нет». Combine берёт разделители, родные для платформы, поэтому
    # проверка одинаково отвечает и на Windows, и в прогонах на POSIX.
    $path = [System.IO.Path]::Combine($Root, 'state', 'secrets', $Name + '.bin')
    if (-not [System.IO.File]::Exists($path)) {
        throw ("секрет " + $Name + " отсутствует в хранилище узла: " + $path + ". Задайте машинную переменную " + $Name + " и запустите установку заново в новой сессии; шаг 07 перенесёт значение в хранилище узла")
    }
    Add-Type -AssemblyName System.Security
    $b64 = [System.IO.File]::ReadAllText($path).Trim()
    if ([string]::IsNullOrWhiteSpace($b64)) {
        throw ("секрет " + $Name + " в хранилище узла пуст: " + $path)
    }
    try {
        $blob = [Convert]::FromBase64String($b64)
        $plain = [System.Security.Cryptography.ProtectedData]::Unprotect(
            $blob, $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
    } catch {
        # Два разных исхода не должны слиться в один: «секрет внесён под другой
        # учёткой» — ошибка владельца, её видно отказом; «DPAPI на этой платформе
        # физически нет» — не ошибка, а невозможность проверки. Установщик ставит
        # только Windows, поэтому послабление не открывает дыру на цели, а факт
        # невозможности уходит в журнал: молчаливого пропуска нет.
        $inner = $_.Exception
        $noDpapi = $false
        while ($inner) {
            if ($inner -is [System.PlatformNotSupportedException]) { $noDpapi = $true; break }
            $inner = $inner.InnerException
        }
        if (-not $noDpapi) {
            throw ("секрет " + $Name + " в хранилище узла не читается под текущей учёткой: " + $path + ". Хранилище зашифровано DPAPI CurrentUser, поэтому секрет вносится под той же учёткой, из-под которой идёт установка")
        }
        if ($script:JournalPath) {
            Write-PerplJournal -Event info -Step 'bootstrap' -Data @{
                bridge_secret = $Name
                readability = 'unchecked-platform'
                reason = 'DPAPI is not supported on this platform'
            }
        }
        return 'unchecked-platform'
    }
    $value = [System.Text.Encoding]::UTF8.GetString($plain)
    if ([string]::IsNullOrWhiteSpace($value)) {
        throw ("секрет " + $Name + " в хранилище узла пуст: " + $path)
    }
    return 'readable'
}

# П38 (вердикт P4E 30.12.2026): адрес управляющего туннеля выбирается сверкой
# public_url с зарезервированным адресом из конфигурации узла, а не «первый в
# списке». Причин две. Первая: на машине может работать не один агент ngrok —
# окно установки держит временного агента, у владельца бывают свои, — и первый
# туннель локального API не обязан быть туннелем службы. Вторая: молчаливая
# запись чужого адреса в state\ops\fok-ngrok-endpoint.txt не отличима от
# успеха, а обнаруживается только потерей управления площадкой после
# перезапуска. Живой случай 30.12.2026: модуль 11 брал первый туннель списка.
# Возвращает адрес или $null; с -ThrowIfUnmatched при непустом списке без
# совпадения отказывает и перечисляет найденные адреса.
function Select-PerplTunnelAddress {
    param(
        [Parameter(Mandatory = $false)][AllowEmptyCollection()][object[]]$Tunnels = @(),
        [Parameter(Mandatory = $true)][string]$RemoteAddr,
        [switch]$ThrowIfUnmatched
    )
    $want = ('tcp://' + $RemoteAddr).ToLowerInvariant()
    $seen = @()
    foreach ($t in @($Tunnels)) {
        if ($null -eq $t) { continue }
        $url = [string]$t.public_url
        if ([string]::IsNullOrWhiteSpace($url)) { continue }
        if ($url.ToLowerInvariant() -eq $want) { return $url }
        $seen += $url
    }
    if ($ThrowIfUnmatched -and $seen.Count -gt 0) {
        throw ("локальный API ngrok не отдал туннель зарезервированного адреса " + $want + ": найдены " + ($seen -join ', ') + ". Записывать в endpoint-файл чужой адрес нельзя: проверьте, что служба туннеля поднялась и локальный API на 4040 принадлежит её агенту.")
    }
    return $null
}

Export-ModuleMember -Function `
    Initialize-PerplInstaller, Write-PerplJournal, Get-PerplStepStatus, `
    Register-PerplRollback, Get-PerplPendingRollbackCount, Invoke-PerplRollbackAll, Invoke-PerplStep, Get-PerplStackKeptOnFail, `
    Get-PerplAccountPassword, Set-PerplAccountPassword, Get-PerplKnownAccountPassword, Get-PerplFileHash, Invoke-PerplDownload, Test-PerplPortFree, Assert-PerplPortFree, Get-PerplServiceStepMap, `
    Get-PerplNssm, Install-PerplNssmService, Set-PerplNssmEnvironment, Start-PerplService, Stop-PerplService, Get-PerplNssmDependOn, Set-PerplServiceDependency, `
    Invoke-PerplProcess, Read-PerplManifest, Assert-PerplManifestEntry, Assert-PerplArchiveEntry, `
    Assert-PerplPinEntry, Assert-PerplPinnedInput, Get-PerplJsonPin, Install-PerplNpmTree, New-PerplNodeProfile, Assert-PerplSecretReadable, `
    Get-PerplOptionalMarkerAbsentText, Get-PerplEngineModelWithoutKeyText, Select-PerplTunnelAddress
