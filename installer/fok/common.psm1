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
$script:RollbackFailures = 0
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
        [Parameter(Mandatory=$true)][ValidateSet('start','ok','skip','fail','rollback','info','run_start','run_end')][string]$Event,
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

function Test-PerplUnfinishedRun {
    # Незаконченный прогон: в журнале есть начало прогона (run_start) и нет его
    # конца (run_end). Такой прогон означает, что процесса установки больше нет —
    # его убили или оборвали, — а откат сделанного живёт в памяти того процесса.
    # Отметки нужны потому, что следы шагов хрупки: при потере хвоста журнала
    # строка start оборванного шага пропадает, и по шагам оборванный прогон не
    # отличить от законченного. Решение архитектора 01.01.2027: отказ на любом
    # незаконченном прогоне, в том числе при обрыве между шагами, потому что
    # откатить сделанное после обрыва нечем в любом случае.
    # Решает последний прогон, а не любой прежний: после снятия установки и
    # новой установки старые отметки значения не имеют.
    if (-not $script:JournalPath -or -not (Test-Path $script:JournalPath)) { return $false }
    $unfinished = $false
    foreach ($line in [System.IO.File]::ReadLines($script:JournalPath)) {
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        try {
            $o = $line | ConvertFrom-Json
        } catch { continue }
        $ev = [string]$o.event
        if ($ev -eq 'run_start') { $unfinished = $true; continue }
        if ($ev -eq 'run_end') { $unfinished = $false }
    }
    return $unfinished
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

function Get-PerplInterruptedStep {
    # Шаг, на котором прогон установки оборвался. След оборванного прогона в
    # журнале — start без последующих ok/fail: процесс убили, откат не дошёл.
    # Возвращается имя последнего такого шага или $null. Красный шаг сюда не
    # попадает (у него последний след fail), пропущенный — тоже (skip).
    # Нужен оркестратору: откат и его стек живут в памяти процесса, поэтому
    # возобновление после обрыва запрещено машинно (D64).
    if (-not $script:JournalPath -or -not (Test-Path $script:JournalPath)) { return $null }
    $last = [ordered]@{}
    foreach ($line in [System.IO.File]::ReadLines($script:JournalPath)) {
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        try {
            $o = $line | ConvertFrom-Json
        } catch { continue }
        $ev = [string]$o.event
        if ($ev -ne 'start' -and $ev -ne 'ok' -and $ev -ne 'fail' -and $ev -ne 'skip') { continue }
        $last[[string]$o.step] = $ev
    }
    $interrupted = $null
    foreach ($step in $last.Keys) {
        if ($last[$step] -eq 'start') { $interrupted = $step }
    }
    return $interrupted
}

function Get-PerplStackPortHolders {
    # Службы стека, которые держат порты стека прямо сейчас, в виде 'имя (порт N)'.
    # Нужно отказу после обрыва (D64): сообщение «порт занят» без имени службы не
    # говорит оператору, кто именно держит порт и что с этим делать.
    param([object[]]$Ports = @())
    $found = @()
    foreach ($p in @($Ports)) {
        $port = [int]$p
        if ($port -lt 1) { continue }
        if (Test-PerplPortFree -Port $port) { continue }
        $listeners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
        foreach ($h in @($listeners | Select-Object -ExpandProperty OwningProcess -Unique)) {
            $svcKey = [string](Get-PerplPortHolderService -ProcessId ([int]$h))
            if ([string]::IsNullOrWhiteSpace($svcKey)) { continue }
            $found += ($svcKey + ' (порт ' + $port + ')')
        }
    }
    return @($found | Select-Object -Unique)
}

function Get-PerplRecordedList {
    # Список, который шаг записал в журнал отдельным info-событием. Возобновление
    # пропускает уже зелёные шаги, поэтому переменная прогона пуста, а факт обязан
    # дойти до итогового сообщения (D64): читаем его из журнала.
    param([Parameter(Mandatory=$true)][string]$Field)
    if (-not $script:JournalPath -or -not (Test-Path $script:JournalPath)) { return @() }
    $values = @()
    foreach ($line in [System.IO.File]::ReadLines($script:JournalPath)) {
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        try {
            $o = $line | ConvertFrom-Json
        } catch { continue }
        if ([string]$o.event -ne 'info' -or -not $o.data) { continue }
        if (-not ($o.data.PSObject.Properties.Name -contains $Field)) { continue }
        $values += @($o.data.$Field)
    }
    return @($values | Where-Object { $_ } | Select-Object -Unique)
}

function Get-PerplRecordedEngineModelWithoutKey {
    # Движок поднят без ключа модели по журналу: шаг движка при возобновлении
    # пропускается, и итоговое сообщение иначе молчало бы об этом (D64).
    if (-not $script:JournalPath -or -not (Test-Path $script:JournalPath)) { return $false }
    # Журнал читаем целиком: выход по return из перечисления ReadLines в Windows
    # PowerShell 5.1 оставляет файл открытым до сборки мусора (D84).
    $lines = [System.IO.File]::ReadAllLines($script:JournalPath)
    foreach ($line in $lines) {
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        try {
            $o = $line | ConvertFrom-Json
        } catch { continue }
        if ([string]$o.event -ne 'info' -or -not $o.data) { continue }
        if (-not ($o.data.PSObject.Properties.Name -contains 'model_alive')) { continue }
        if ($o.data.model_alive -eq $false) { return $true }
    }
    return $false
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
    $failed = 0
    for ($i = $script:RollbackStack.Count - 1; $i -ge 0; $i--) {
        $step = "rollback#$i"
        try {
            $entry = $script:RollbackStack[$i]
            # Сплат только через переменную: @($entry.args) — это выражение, и PowerShell
            # передаёт его блоку ОДНИМ аргументом, а не разворачивает массив. Красный №5
            # этапа 4: rollback#3 получил Object[] вместо строки-SID, rollback#6 — массив
            # с null вместо пути, оба отката упали. Проверено живым прогоном в pwsh.
            $undoArgs = [object[]]$entry.args
            # Вывод блока отката гасится: иначе он смешивается с итогом отката
            # (числом упавших шагов), и вызывающий получает мусор вместо счёта.
            $null = & $entry.block @undoArgs
            Write-PerplJournal -Event rollback -Step $step -Data @{ result = 'ok' }
        } catch {
            # Ошибка отката не отменяет остальные откаты, но фиксируется как
            # error и считается (D43). Раньше здесь стоял result='fail', а
            # ненулевой код возврата nssm/pg_ctl исключения не даёт вовсе, поэтому
            # журнал писал result=ok по всем шагам при фактических ошибках (живое
            # следствие на FOK: .err 12314 байт, служба осталась работать). Итог
            # отката — число упавших шагов в возврате и в журнале; ноль означает
            # чистый откат.
            $failed++
            Write-PerplJournal -Event rollback -Step $step -Data @{ result = 'error'; error = $_.Exception.Message }
        }
    }
    $script:RollbackStack = @()
    $script:RollbackFailures = $failed
    if ($failed -gt 0) {
        Write-PerplJournal -Event rollback -Step 'summary' -Data @{ result = 'error'; failed_steps = $failed }
    }
    return $failed
}

function Get-PerplRollbackFailureCount {
    # Итог последнего отката: сколько откатов завершились ошибкой (D43).
    # Ноль — откат чистый; ненулевое значение оркестратор обязан довести до
    # сведения оператора, иначе красный откат выглядит как успешный.
    return [int]$script:RollbackFailures
}

function Set-PerplStepDeferred {
    # A step body declares that it cannot act yet and has to run again later.
    # The installer has two such steps since D92: the vault project link and the
    # vault seeding wait for the owner's vault login, and only a repeated install
    # after that login can do the work. A deferred step is neither green nor red:
    # it writes no ok status, does not roll anything back and does not stop the
    # install, and the acceptance step after it reports the vault criterion red as
    # the window expects.
    # The reason is a short ASCII token (no-session today) and travels to the
    # journal as 'deferred:<reason>', so a report can tell a deferral from the
    # skip of an already green step.
    param([Parameter(Mandatory=$true)][string]$Reason)
    if ([string]::IsNullOrWhiteSpace($Reason)) { throw 'deferred step needs a reason' }
    # -cnotmatch, not -notmatch: a case insensitive match would accept 'No-Session'
    # and put a token with capitals into the journal, where the reports read the
    # reason by name.
    if ($Reason -cnotmatch '^[a-z0-9-]+$') { throw "deferred reason '$Reason' must be lowercase ascii letters, digits and dashes" }
    $script:StepDeferredReason = $Reason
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
    # The deferred mark belongs to one body only: a body that cannot act yet calls
    # Set-PerplStepDeferred, and the wrapper writes skip instead of ok (D92).
    $script:StepDeferredReason = ''
    try {
        $result = & $Body
        if ($script:StepDeferredReason) {
            # Deferred is not a success: the step has to run again on the next
            # install, otherwise a repeated run would skip it as already done and
            # the owner's later vault login would never be followed by seeding.
            # The event is skip and not a new one on purpose: both journal readers
            # already know skip. Get-PerplStepStatus ignores skip lines, so the
            # step keeps no ok status and runs again. Get-PerplInterruptedStep
            # counts skip as a closing trace, so a deferred step is not mistaken
            # for the step an interrupted run died on. A new event name would have
            # to be taught to both readers, and a missing lesson there is a silent
            # trap: an unrecognised event leaves start as the last trace and the
            # next install refuses to resume, naming a step that finished.
            $deferredReason = [string]$script:StepDeferredReason
            $script:StepDeferredReason = ''
            Write-PerplJournal -Event skip -Step $Name -Data @{ reason = ('deferred:' + $deferredReason) }
            return
        }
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
    # Память прогона и хранилище узла — оба источника известного пароля. Второй
    # закрывает возобновление после обрыва между шагами 01 и 07: пароль лежит в
    # хранилище с момента создания, поэтому ротация не нужна и службы под этой
    # учёткой не теряют вход (дефект D57).
    $known = Get-PerplKnownAccountPassword -Name $Name
    if ($known) { return $known }
    $inUse = @(Get-CimInstance Win32_Service -Filter "StartName LIKE '%\\$Name'" -ErrorAction SilentlyContinue)
    if ($inUse.Count -gt 0) {
        $list = ($inUse | Select-Object -ExpandProperty Name) -join ','
        throw "пароль учётки $Name неизвестен (возобновление), но под ней работают службы: $list. Ротация сломает их вход. Перезапусти установку с нуля (uninstall-fok.ps1) либо внеси пароль в прогон."
    }
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $pw = [Convert]::ToBase64String($bytes)
    $sec = ConvertTo-SecureString $pw -AsPlainText -Force
    # Порядок обязателен: память, затем хранилище, и только потом смена пароля
    # (дефект D57, вторичный аудит). Обрыв между сменой пароля и записью в
    # хранилище терял бы новый пароль навсегда: на узле он уже сменён, а узнать
    # его неоткуда. Запись идёт единственным писателем, он же кладёт пароль в
    # память прогона и в хранилище узла.
    Set-PerplAccountPassword -Name $Name -Password $pw
    Set-LocalUser -Name $Name -Password $sec -ErrorAction Stop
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
    # Пароль идёт в хранилище узла сразу при создании (дефект D57): реестр выше
    # живёт только в памяти процесса, поэтому возобновление после обрыва между
    # шагами 01 и 07 пароля не находило, шаг 07 молча пропускал учётку, а приёмка
    # 8.2 читает пароль perpl_svc из хранилища и краснела без причины. Отказ
    # записи останавливает шаг: пароль, о котором знает только память, после
    # обрыва не восстановить.
    $null = Write-PerplAccountSecret -Name $Name -Password $Password
}

function Get-PerplKnownAccountPassword {
    # Чтение без ротации: $null, если пароль в этом прогоне не создавался.
    # Нужно шагам, которые только переносят известные пароли в хранилище.
    param([Parameter(Mandatory=$true)][string]$Name)
    if ($script:PerplAccounts.ContainsKey($Name)) { return $script:PerplAccounts[$Name] }
    # Второй источник — хранилище узла: пароль лежит там с момента создания, так
    # что возобновление берёт его оттуда и не ротирует пароль учётки, под которой
    # уже работают службы (дефект D57). Отсутствие файла по-прежнему даёт $null:
    # решает вызывающий шаг, и шаг 07 на этом отказывает.
    $stored = Read-PerplAccountSecret -Name $Name
    if ($stored) { return $stored }
    return $null
}

function Get-PerplAccountSecretMap {
    # Единственный список служебных учёток и имён их секретов в хранилище узла.
    # Им пользуются шаг 01 (какие учётки создавать), запись пароля в хранилище при
    # создании и шаг 07 (что переносить в хранилище). Пока список был свой в каждом
    # месте, шаг 07 переносил только те пароли, о которых знал, и молча пропускал
    # perpl_svc, а приёмка 8.2 искала PERPL_SVC_PASSWORD в хранилище и краснела без
    # причины (дефект D57).
    return [ordered]@{
        'perpl_eng' = 'PERPL_ENG_PASSWORD'
        'perpl_svc' = 'PERPL_SVC_PASSWORD'
        'pplx_svc'  = 'PPLX_SVC_PASSWORD'
    }
}

function Get-PerplAccountSecretName {
    # Имя секрета учётки в хранилище узла. Учётка вне списка — отказ: её пароль
    # некуда положить, он остался бы только в памяти процесса, а это ровно дефект
    # D57; тихого пропуска здесь быть не должно.
    param([Parameter(Mandatory=$true)][string]$Name)
    $map = Get-PerplAccountSecretMap
    if (-not $map.Contains($Name)) {
        throw ("учётка " + $Name + " не входит в список служебных учёток установщика, поэтому её пароль негде хранить в узле: список задан один раз в Get-PerplAccountSecretMap в common.psm1")
    }
    return [string]$map[$Name]
}

function Get-PerplAccountSecretPath {
    # Путь секрета в хранилище узла: state\secrets\<NAME>.bin = base64(blob DPAPI
    # CurrentUser) — ровно тот формат, который пишет шаг 07. Собирается
    # Path::Combine, а не Join-Path: на не-Windows прогоне путь вида C:\... не
    # разрешается, и Combine даёт одинаковый ответ и на узле, и в проверках.
    param([Parameter(Mandatory=$true)][string]$Name)
    return [System.IO.Path]::Combine($script:Root, 'state', 'secrets', $Name + '.bin')
}

function ConvertTo-PerplAccountSecretBlob {
    # Открытый текст -> base64(blob DPAPI CurrentUser), те же байты, что пишет шаг 07.
    param([Parameter(Mandatory=$true)][string]$Value)
    Add-Type -AssemblyName System.Security
    $plain = [System.Text.Encoding]::UTF8.GetBytes($Value)
    $blob = [System.Security.Cryptography.ProtectedData]::Protect(
        $plain, $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
    return [Convert]::ToBase64String($blob)
}

function ConvertFrom-PerplAccountSecretBlob {
    # base64 -> открытый текст. Блоб другой учётки не угадывается, а называется:
    # иначе владелец не поймёт, что пароль внесён под другой учётной записью.
    param([Parameter(Mandatory=$true)][string]$Base64)
    Add-Type -AssemblyName System.Security
    $blob = [Convert]::FromBase64String($Base64)
    try {
        $plain = [System.Security.Cryptography.ProtectedData]::Unprotect(
            $blob, $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
    } catch {
        throw ('пароль учётки в хранилище узла не расшифровывается под текущей учёткой: блоб зашифрован DPAPI CurrentUser, значит он создан другой учётной записью или на другом узле. Запустите установку под той же учёткой, что создала файл, либо снесите установку и поставьте заново')
    }
    return [System.Text.Encoding]::UTF8.GetString($plain)
}

function Read-PerplAccountSecret {
    # Пароль учётки из хранилища узла; $null, если файла нет. Второй источник
    # после памяти прогона: возобновление установки после обрыва между шагами 01
    # и 07 берёт пароль здесь, а не ротацией (дефект D57).
    param([Parameter(Mandatory=$true)][string]$Name)
    $secret = Get-PerplAccountSecretName -Name $Name
    $path = Get-PerplAccountSecretPath -Name $secret
    if (-not [System.IO.File]::Exists($path)) { return $null }
    $b64 = ([System.IO.File]::ReadAllText($path)).Trim()
    if ([string]::IsNullOrWhiteSpace($b64)) { return $null }
    return ConvertFrom-PerplAccountSecretBlob -Base64 $b64
}

function Write-PerplAccountSecret {
    # Пароль учётки в хранилище узла. Запись сверяется обратным чтением: без сверки
    # запись, которая легла не тем байтом, выглядела бы успехом до приёмки.
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [Parameter(Mandatory=$true)][string]$Password
    )
    $secret = Get-PerplAccountSecretName -Name $Name
    $path = Get-PerplAccountSecretPath -Name $secret
    $dir = [System.IO.Path]::GetDirectoryName($path)
    if (-not [System.IO.Directory]::Exists($dir)) { $null = [System.IO.Directory]::CreateDirectory($dir) }
    $b64 = ConvertTo-PerplAccountSecretBlob -Value $Password
    Set-Content -LiteralPath $path -Value $b64 -Encoding ascii -NoNewline
    $back = Read-PerplAccountSecret -Name $Name
    if ($back -cne $Password) { throw ("пароль учётки " + $Name + " после записи в хранилище не читается тем же значением: " + $path) }
    return $path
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

function Get-PerplNssmVersionBanner {
    # Живой ответ `nssm.exe version` — один рецепт на весь пакет: им пользуются
    # шаг 04 и приёмка 90. NSSM 2.24 не знает подкоманды version: печатает
    # баннер помощи в stderr и выходит с кодом 1, баннер несёт строку
    # «Version 2.24 64-bit», stdout пуст. Живое наблюдение laptop_2:
    # интерактивный nssm version ждёт нажатия клавиши, а под Invoke-PerplProcess
    # с закрытым stdin возвращает 1 — поэтому форма с явным ожидаемым кодом и
    # сверкой версии по stderr устойчива в обоих мирах. Баннер приходит в
    # UTF-16LE (красный №7 этапа 4, попытка №6 на П50): без явной кодировки
    # .NET читает поток однобайтовой, нули рвут сверку, поэтому просим Unicode —
    # значение из белого списка Invoke-PerplProcess. Копий рецепта быть не
    # должно: приёмка 90 сверяла версию общим циклом (ожидание кода 0 и чтение
    # stdout) и всегда краснела на nssm (блокер аудита P4E 01.01.2027).
    param(
        [Parameter(Mandatory=$true)][string]$NssmPath,
        [Parameter(Mandatory=$true)][string]$WorkingDirectory
    )
    return Invoke-PerplProcess -FilePath $NssmPath -Arguments 'version' -WorkingDirectory $WorkingDirectory -TimeoutSec 30 -ExpectedExitCode 1 -OutputEncoding 'Unicode'
}

function Get-PerplNssmValue {
    # Единственное чтение nssm get на весь установщик. nssm отвечает в UTF-16LE, и без
    # Unicode-кодировки консоли строка приходит с нулевыми байтами: -ne и -contains нули
    # не замечают (живая проверка на laptop_2, PS 5.1), а -notmatch замечает — поэтому
    # часть сверок проходила случайно, а read-back ObjectName на 8r5 упал. Смена
    # кодировки взята у образца Set-PerplNssmEnvironment: старая возвращается в finally.
    # Код возврата проверяется здесь же: без него пустой ответ неотличим от отказа
    # инструмента. Нули здесь НЕ вычищаются: их убирает кодировка, и подмена чтения без
    # Unicode обязана остаться видимой снаружи.
    param(
        [Parameter(Mandatory=$true)][string]$NssmPath,
        [Parameter(Mandatory=$true)][string]$ServiceName,
        [Parameter(Mandatory=$true)][string]$Parameter
    )
    $oldEnc = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = [Text.Encoding]::Unicode
        $lines = @(& $NssmPath get $ServiceName $Parameter 2>$null)
    } finally {
        [Console]::OutputEncoding = $oldEnc
    }
    if ($LASTEXITCODE -ne 0) { throw "nssm get $Parameter для $ServiceName вернул $LASTEXITCODE" }
    return ((@($lines) | ForEach-Object { ([string]$_).Trim() }) -join "`n")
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
    # Право «Вход в качестве службы» выдаём сами ДО того, как nssm поставит учётку: nssm
    # выдаёт его сам при set ObjectName (см. Set-PerplServiceLogonRight), но тогда право
    # достаётся без владельца — ни откат, ни снятие установки его не убирают, и в политике
    # остаётся SID удалённой учётки (живой 8r5: pplx_svc …-1040). Уже стоявшее право не
    # трогаем: функция вернёт already-present и отката не зарегистрирует.
    # SID не определился — право ведёт nssm, как было раньше; факт пишем в журнал, а не
    # выдаём молчаливое согласие.
    $svcSid = Get-PerplAccountSid -Account $ObjectName
    if ($svcSid) {
        $null = Set-PerplServiceLogonRight -Sid $svcSid -Mode add
    } else {
        # Журнал может быть ещё не открыт (вызов помощника вне шага установки) — тогда
        # факт остаётся только в ответе функции, а не роняет вызов пустым путём журнала.
        if ($script:JournalPath) {
            Write-PerplJournal -Event skip -Step 'service-logon-right' -Data ([ordered]@{ account = $ObjectName; reason = 'SID учётной записи не определён, право выдаёт nssm' })
        }
    }
    if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
        # Служба есть: каталог сверяем и правим при расхождении; ObjectName с
        # паролем ставим БЕЗУСЛОВНО — сверить пароль нельзя, а рассинхрон
        # (например, после ротации) молча ломает старт службы.
        $curObj = Get-PerplNssmValue -NssmPath $NssmPath -ServiceName $ServiceName -Parameter 'ObjectName'
        $curDir = Get-PerplNssmValue -NssmPath $NssmPath -ServiceName $ServiceName -Parameter 'AppDirectory'
        $repaired = @()
        if ($curDir -ne $AppDirectory) {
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
        $rbDir = Get-PerplNssmValue -NssmPath $NssmPath -ServiceName $ServiceName -Parameter 'AppDirectory'
        $rbObj = Get-PerplNssmValue -NssmPath $NssmPath -ServiceName $ServiceName -Parameter 'ObjectName'
        if ($rbDir -ne $AppDirectory) { throw "read-back ремонта AppDirectory не сошёлся" }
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
    Register-PerplRollback -Undo { param($np, $sn) Stop-PerplServiceForRemoval -Name $sn | Out-Null; & $np remove $sn confirm | Out-Null; if ($LASTEXITCODE -ne 0) { throw "nssm remove $sn confirm вернул код $LASTEXITCODE" } } -UndoArgs @($NssmPath, $ServiceName)
    # Read-back: служба существует, каталог и учётка легли, автозапуск стоит.
    $svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if (-not $svc) { throw "служба $ServiceName не создана (read-back пуст)" }
    $rbDir = Get-PerplNssmValue -NssmPath $NssmPath -ServiceName $ServiceName -Parameter 'AppDirectory'
    $rbObj = Get-PerplNssmValue -NssmPath $NssmPath -ServiceName $ServiceName -Parameter 'ObjectName'
    $rbStart = (Get-CimInstance Win32_Service -Filter "Name='$ServiceName'").StartMode
    if ($rbDir -ne $AppDirectory) { throw "read-back AppDirectory: '$rbDir' вместо '$AppDirectory'" }
    if ($rbObj -notmatch [regex]::Escape($ObjectName)) { throw "read-back ObjectName не совпал: '$rbObj'" }
    if ($rbStart -ne 'Auto') { throw "read-back StartMode: $rbStart вместо Auto" }
    return @{ created = $true; status = $svc.Status.ToString() }
}

function Get-PerplAccountSid {
    # SID учётной записи службы по имени: сначала локальная SAM (учётки стека локальные),
    # затем перевод NTAccount — как имя разрешает ConvertTo-PerplRightSid, только
    # в обратную сторону. Имя принимается и как '.\name', и голым, и с именем машины:
    # nssm получает '.\name', а в выгрузке политики то же имя стоит без префикса.
    # Пустая строка — имя не разрешилось; решает вызывающий.
    param([Parameter(Mandatory=$true)][string]$Account)
    $name = $Account -replace '^\.\\', ''
    if ($name -match '\\') { $name = ($name -split '\\')[-1] }
    try { $local = Get-LocalUser -Name $name -ErrorAction Stop; if ($local -and $local.SID) { return [string]$local.SID.Value } } catch { }
    try { return [string]([System.Security.Principal.NTAccount]::new($Account).Translate([System.Security.Principal.SecurityIdentifier]).Value) } catch { return '' }
}

function Get-PerplProfilePath {
    # Путь профиля учётной записи по её SID из ProfileList, а не по имени папки.
    # Живой факт чистки после 8r5: фактический каталог профиля Windows держит в
    # HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\<SID> как
    # ProfileImagePath, а повторная установка с новым SID получает суффиксное имя
    # (pplx_svc.FOK-AI по прецеденту perpl_probe.FOK-AI на этом узле). Значит
    # C:\Users\<имя> — догадка, и код, который её зашивает, после переустановки
    # работает со старым профилем. Профиль ищется по SID: ключ задаёт вызывающий —
    # по имени учётки, когда она есть, или готовым SID, когда имя уже не
    # разрешается (снятие установки знает SID до Remove-LocalUser).
    # Пустая строка — записи нет или в ней нет пути; решает вызывающий. Молчаливого
    # перехода на C:\Users\<имя> здесь нет намеренно: это и был дефект D9.
    # ProfileImagePath бывает REG_EXPAND_SZ (%SystemDrive%\Users\...), поэтому
    # значение разворачивается переменными среды.
    param(
        [string]$Account,
        [string]$Sid
    )
    if (-not $Sid -and $Account) { $Sid = Get-PerplAccountSid -Account $Account }
    if (-not $Sid) { return '' }
    $key = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\' + $Sid
    $raw = ''
    try { $raw = [string](Get-ItemProperty -LiteralPath $key -Name 'ProfileImagePath' -ErrorAction Stop).ProfileImagePath } catch { return '' }
    if (-not $raw) { return '' }
    return [Environment]::ExpandEnvironmentVariables($raw)
}

function ConvertTo-PerplRightSid {
    # Запись права из выгрузки secedit переводится в SID: SID со звёздочкой (*S-1-5-18)
    # отдаётся без звёздочки, имя разрешается локальной SAM, затем переводом NTAccount.
    # Причина: имя secedit пишет для ЛОКАЛЬНОЙ учётки (живой FOK 31.12.2026:
    # «SeBatchLogonRight = perpl_probe,*S-1-5-32-544»), поэтому сверка права по строке
    # имени его не находила и валила установку с «право не выдано». Сравнение только по SID.
    # Реализация одна на весь установщик: раньше та же логика лежала двумя копиями —
    # ConvertTo-PerplRightSid модуля 01 и ConvertTo-PerplRightEntrySid здесь, и копии
    # разошлись: модуль 01 проверял форму SID, а помощник срезал звёздочку у любой строки.
    # Живёт реализация в common, потому что слой common ниже модулей: модуль 01 зовёт её
    # как общую, а обратное невозможно — импортированному common функции модулей не видны.
    # Неразрешимая запись остаётся несопоставленной — чужое право не наше.
    param([Parameter(Mandatory=$true)][AllowEmptyString()][string]$Entry)
    $text = ([string]$Entry).Trim()
    if (-not $text) { return $null }
    if ($text -match '^\*?S-1-[\d-]+$') { return ($text -replace '^\*', '') }
    # Локальный SAM первым: на доменном узле NTAccount один увёл бы к доменной учётке
    # с тем же именем, а secedit пишет в политику узла локальную.
    try { $local = Get-LocalUser -Name $text -ErrorAction Stop; if ($local -and $local.SID) { return [string]$local.SID.Value } } catch { }
    try { return [string]([System.Security.Principal.NTAccount]::new($text).Translate([System.Security.Principal.SecurityIdentifier]).Value) } catch { return $null }
}

function Get-PerplToolErrorSuffix {
    # Причина отказа инструмента дописывается к сообщению только тогда, когда она
    # есть. Пустой текст ошибки давал в отказе хвост из точки и пробела без причины,
    # а причина прошлой фазы выдавала себя за причину текущей: у цикла правки политики
    # три фазы secedit, и переменная была на них одна (находка аудитора, D73).
    param([AllowEmptyString()][string]$Text)
    if ([string]::IsNullOrWhiteSpace($Text)) { return '' }
    return ' ' + $Text.Trim()
}

function Invoke-PerplUserRightPolicy {
    # Цикл правки политики узла через secedit — один на весь пакет: выгрузка политики,
    # правка строки права, применение, ОБЯЗАТЕЛЬНАЯ проверка контрольной выгрузкой.
    # Код возврата secedit доказательством не служит: он бывает 1 и при успехе, поэтому
    # решение принимает только состояние строки права в контрольной выгрузке.
    # Имя права и режим — параметры: прав у пакета два (пакетное задание и вход в
    # качестве службы), а мест четыре — выдача и снятие в установщике, снятие установки
    # и чтение приёмкой 8.2. Раньше цикл лежал четырьмя копиями, и копии разошлись:
    # снятие не умело дописывать отсутствующую строку права, приёмка считала неудачную
    # выгрузку отсутствием права, ответы были трёх разных форм. Точки вызова держат
    # только свои ответы, сам цикл — здесь.
    # Режим чтения политику не меняет и отвечает до применения: приёмка 8.2 проверяет
    # право, не переписывая настройку узла. Неудачная выгрузка в чтении — это отсутствие
    # права, а не отказ шага: так проверка отказывала подготовкой пробы, а не падала.
    param(
        [Parameter(Mandatory=$true)][string]$Right,
        [Parameter(Mandatory=$true)][string]$Sid,
        [Parameter(Mandatory=$true)][ValidateSet('read', 'add', 'remove')][string]$Mode,
        [int]$ExportTimeoutSec = 180
    )
    $secedit = Join-Path $env:SystemRoot 'System32\secedit.exe'
    $tag = [guid]::NewGuid().ToString('N')
    $src = Join-Path $env:TEMP ('perpl-right-' + $tag + '-src.inf')
    $dst = Join-Path $env:TEMP ('perpl-right-' + $tag + '-dst.inf')
    $db = Join-Path $env:TEMP ('perpl-right-' + $tag + '.sdb')
    $toolError = ''
    try {
        try { $null = Invoke-PerplProcess -FilePath $secedit -Arguments ('/export /cfg "' + $src + '" /areas USER_RIGHTS') -WorkingDirectory $env:SystemRoot -TimeoutSec $ExportTimeoutSec } catch { $toolError = $_.Exception.Message }
        if (-not (Test-Path $src)) {
            if ($Mode -eq 'read') { return @{ result = 'absent'; entries = 0 } }
            throw ('право ' + $Right + ': политика не выгружена.' + (Get-PerplToolErrorSuffix -Text $toolError))
        }
        $lines = @(Get-Content -Path $src -Encoding Unicode)
        $idx = -1
        for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match ('^\s*' + $Right + '\s*=')) { $idx = $i; break } }
        $entries = @()
        if ($idx -ge 0) {
            $value = [string](($lines[$idx] -split '=', 2)[1]).Trim()
            if ($value) { $entries = @($value -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ }) }
        }
        # Своя запись узнаётся по SID, а не по строке: secedit пишет SID со звёздочкой
        # (*S-1-5-18), а локальную учётку — именем (perpl_svc). Сверка по строке такого
        # права на узле не находила и валила установку «право не выдано» (красный №3
        # этапа 4, живой FOK 31.12.2026), поэтому каждая запись переводится в SID.
        $present = [bool](@($entries | Where-Object { (ConvertTo-PerplRightSid -Entry $_) -eq $Sid }).Count -gt 0)
        # Чтение отвечает здесь и политику не трогает.
        if ($Mode -eq 'read') { return @{ result = $(if ($present) { 'present' } else { 'absent' }); entries = $entries.Count } }
        # Идемпотентность: право уже стоит — не трогаем, откат на него не регистрируется.
        if ($Mode -eq 'add' -and $present) { return @{ result = 'already-present'; entries = $entries.Count } }
        if ($Mode -eq 'remove' -and -not $present) { return @{ result = 'absent'; entries = $entries.Count } }
        if ($Mode -eq 'remove') {
            # Снятие убирает запись в любом виде — и имя, и *SID: иначе вторая запись
            # того же права переживёт снятие, и контрольная выгрузка снова его найдёт.
            $entries = @($entries | Where-Object { (ConvertTo-PerplRightSid -Entry $_) -ne $Sid })
        } else {
            $entries += ('*' + $Sid)
        }
        $newLine = $Right + ' = ' + ($entries -join ',')
        if ($idx -ge 0) {
            $lines[$idx] = $newLine
        } else {
            # Строки права нет: она дописывается в раздел [Privilege Rights], потому что
            # secedit читает права только оттуда.
            $section = -1
            for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match '^\s*\[Privilege Rights\]') { $section = $i; break } }
            if ($section -lt 0) { throw ('право ' + $Right + ': в выгруженной политике нет раздела [Privilege Rights]') }
            $grown = New-Object System.Collections.Generic.List[string]
            for ($i = 0; $i -lt $lines.Count; $i++) {
                $grown.Add($lines[$i])
                if ($i -eq $section) { $grown.Add($newLine) }
            }
            $lines = $grown.ToArray()
        }
        Set-Content -Path $dst -Value $lines -Encoding Unicode
        # Своя причина на каждую фазу: иначе ошибка применения выдаёт себя за
        # причину контрольной выгрузки (находка аудитора, D73).
        $toolError = ''
        try { $null = Invoke-PerplProcess -FilePath $secedit -Arguments ('/configure /db "' + $db + '" /cfg "' + $dst + '" /areas USER_RIGHTS /quiet') -WorkingDirectory $env:SystemRoot -TimeoutSec 300 } catch { $toolError = $_.Exception.Message }
        # Откат регистрируется сразу после применения политики и ДО контрольной проверки:
        # если проверка ниже упадёт, выданное право всё равно снимется откатом, а не
        # останется на узле (красный №3 этапа 4, FOK 31.12.2026). Сюда доходим только с
        # новым правом: уже стоявшее вернулось выше как already-present и отката не
        # получает, поэтому чужую настройку узла снятие не унесёт. Откат зовёт этот же
        # цикл: право то же, режим — снятие.
        if ($Mode -eq 'add') { Register-PerplRollback -Undo { param($r, $s) $null = Invoke-PerplUserRightPolicy -Right $r -Sid $s -Mode remove } -UndoArgs @($Right, $Sid) }
        # Контрольная выгрузка: она и только она решает, применилась ли политика.
        Remove-Item -Path $src -Force -ErrorAction SilentlyContinue
        $toolError = ''
        try { $null = Invoke-PerplProcess -FilePath $secedit -Arguments ('/export /cfg "' + $src + '" /areas USER_RIGHTS') -WorkingDirectory $env:SystemRoot -TimeoutSec $ExportTimeoutSec } catch { $toolError = $_.Exception.Message }
        $check = @()
        if (Test-Path $src) {
            foreach ($line in @(Get-Content -Path $src -Encoding Unicode)) {
                if ($line -match ('^\s*' + $Right + '\s*=')) {
                    $v = [string](($line -split '=', 2)[1]).Trim()
                    if ($v) { $check = @($v -split ',' | ForEach-Object { $_.Trim() }) }
                    break
                }
            }
        }
        $nowPresent = [bool](@($check | Where-Object { (ConvertTo-PerplRightSid -Entry $_) -eq $Sid }).Count -gt 0)
        if ($Mode -eq 'add' -and -not $nowPresent) { throw ('право ' + $Right + ' не выдано: контрольная выгрузка его не содержит.' + (Get-PerplToolErrorSuffix -Text $toolError)) }
        if ($Mode -eq 'remove' -and $nowPresent) { throw ('право ' + $Right + ' не снято: контрольная выгрузка его содержит.' + (Get-PerplToolErrorSuffix -Text $toolError)) }
        return @{ result = $(if ($Mode -eq 'add') { 'added' } else { 'removed' }); entries = $check.Count }
    } finally {
        foreach ($f in @($src, $dst, $db)) { Remove-Item -Path $f -Force -ErrorAction SilentlyContinue }
    }
}

function Set-PerplServiceLogonRight {
    # Право «Вход в качестве службы» (SeServiceLogonRight) на политике узла: выдача и
    # снятие. Сам цикл правки политики — выгрузка, правка строки права, применение и
    # ОБЯЗАТЕЛЬНАЯ проверка контрольной выгрузкой — живёт одним общим помощником
    # Invoke-PerplUserRightPolicy выше: раньше он лежал четырьмя копиями. Код возврата
    # secedit доказательством не служит: он бывает 1 и при успехе, поэтому решение
    # принимает только состояние политики в контрольной выгрузке.
    # Кто выдаёт это право без нас — сам nssm при set ObjectName. Документация nssm (nssm.cc)
    # обещает: nssm will automatically ensure that the account you choose has the necessary
    # log on as a service permissions; разбор исходников nssm показывает LsaAddAccountRights
    # с SeServiceLogonRight в grant_logon_as_service. SCM право не выдаёт: sc.exe config с
    # obj= требует, чтобы оно уже стояло. Отсюда живой след 8r5: после отката в политике
    # остался SID удалённой pplx_svc (…-1040) в SeServiceLogonRight — 3994/69E81D48 против
    # базовой 3904/4295B95A, отличие единственное, — потому что право выдал nssm, а ни откат,
    # ни снятие установки его не снимали, и каждый прогон оставлял след. Поэтому установщик
    # выдаёт право САМ до создания службы: уже стоявшее возвращается как already-present и
    # отката не получает, а выданное нами снимается откатом здесь же и снятием установки.
    param(
        [Parameter(Mandatory=$true)][string]$Sid,
        [Parameter(Mandatory=$true)][ValidateSet('add', 'remove')][string]$Mode
    )
    return Invoke-PerplUserRightPolicy -Right 'SeServiceLogonRight' -Sid $Sid -Mode $Mode
}

function Remove-PerplAclSid {
    # Снятие ACE учётной записи с пути ПО SID через .NET, а не icacls /remove:g:
    # живой факт чистки после 8r5 — icacls /remove:g по SID уже удалённой учётки
    # возвращает 1332 и ничего не снимает, а снятие через .NET по SID сработало
    # (код 0, контрольный листинг показал 0 записей этого SID). Поэтому зовём это
    # до удаления учётки, пока SID ещё сопоставляется, и не полагаемся на разбор
    # имён: локализованное имя на узле ничего не доказывает.
    # Возвращает факт контрольного листинга; остаток SID не глушится, а пишется
    # в журнал, потому что откат не имеет права падать и обрывать цепочку.
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [Parameter(Mandatory=$true)][string]$Sid
    )
    if (-not (Test-Path -LiteralPath $Path)) { return @{ path = $Path; state = 'absent'; removed = 0; left = 0 } }
    $acl = Get-Acl -LiteralPath $Path
    $removed = 0
    foreach ($ace in @($acl.Access)) {
        $aceSid = ''
        try { $aceSid = $ace.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value } catch { continue }
        if ($aceSid -ne $Sid) { continue }
        $acl.RemoveAccessRuleSpecific($ace) | Out-Null
        $removed++
    }
    if ($removed -gt 0) { Set-Acl -LiteralPath $Path -AclObject $acl }
    # Контроль: после записи SID не должен остаться ни в одной записи списка.
    $left = 0
    foreach ($ace in @((Get-Acl -LiteralPath $Path).Access)) {
        try { if ($ace.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value -eq $Sid) { $left++ } } catch { }
    }
    if ($left -gt 0 -and $script:JournalPath) {
        Write-PerplJournal -Event info -Step 'acl-removal' -Data ([ordered]@{ path = $Path; sid = $Sid; left = $left })
    }
    return @{ path = $Path; state = 'checked'; removed = $removed; left = $left }
}

function Grant-PerplAclSid {
    # Выдача прав учётной записи на путь ПО SID через .NET: имя на узле ничего не
    # доказывает, а SID службы известен.
    # Источник прав — живой laptop_2, снятие преемника 01.01.2027, только чтение:
    # Modify для учётки движка на .cache, .config и .local профиля хранилища.
    # Наследование вниз (OI)(CI) — как в тех записях: прав на корень профиля у
    # служебной учётки нет и быть не должно, поэтому каталоги создаёт вызывающий до
    # выдачи прав.
    # Запись того же SID, уже стоящая на пути, возвращается как present и отката не
    # получает: чужую настройку узла снятие не унесёт.
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [Parameter(Mandatory=$true)][string]$Account,
        [string]$Rights = 'Modify'
    )
    # SID разрешается здесь: модули знают учётку из конфигурации, а имя на узле ничего
    # не доказывает. Нераспознанное имя — отказ, а не запись прав неизвестно кому.
    $Sid = Get-PerplAccountSid -Account $Account
    if ([string]::IsNullOrWhiteSpace($Sid)) { throw ('SID учётки ' + $Account + ' не разрешился: права на ' + $Path + ' выдать некому') }
    if (-not (Test-Path -LiteralPath $Path)) { throw ('права ' + $Sid + ': каталога ' + $Path + ' нет, вызывающий обязан создать его до выдачи') }
    $acl = Get-Acl -LiteralPath $Path
    foreach ($ace in @($acl.Access)) {
        try {
            if ($ace.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value -eq $Sid) {
                return @{ path = $Path; sid = $Sid; state = 'present' }
            }
        } catch { }
    }
    $identity = New-Object System.Security.Principal.SecurityIdentifier($Sid)
    $rule = New-Object System.Security.AccessControl.FileSystemAccessRule(
        $identity,
        $Rights,
        [System.Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit',
        [System.Security.AccessControl.PropagationFlags]::None,
        [System.Security.AccessControl.AccessControlType]::Allow
    )
    $acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $Path -AclObject $acl
    # Откат регистрируется сразу после записи и до контрольного чтения: выданное право
    # снимется откатом, даже если проверка ниже упадёт, и на узле не останется ACE
    # учётки, которую откат удалит.
    Register-PerplRollback -Undo { param($p, $s) $null = Remove-PerplAclSid -Path $p -Sid $s } -UndoArgs @($Path, $Sid)
    $granted = $false
    foreach ($ace in @((Get-Acl -LiteralPath $Path).Access)) {
        try { if ($ace.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value -eq $Sid) { $granted = $true } } catch { }
    }
    if (-not $granted) { throw ('права ' + $Sid + ' на ' + $Path + ' не выданы: контрольное чтение ACL записи этого SID не содержит') }
    return @{ path = $Path; sid = $Sid; state = 'granted'; rights = $Rights }
}

function Remove-PerplAccountProfile {
    # Профиль учётки, созданной установщиком, снимается вместе с учёткой при откате.
    # Живой 8r5: откат 01-accounts снимал только учётку, профиль оставался, после
    # initdb куст HKU\<SID> держался загруженным, reg unload возвращал 1, и профиль
    # pplx_svc того прогона снять не удалось.
    # Дефекты D11 и D12 замечаний 8r6. Каталог профиля берётся из ProfileImagePath
    # записи ProfileList по SID, а не собирается как C:\Users\<имя>: живая установка
    # 8r5 дала суффиксную папку pplx_svc.FOK-AI по прецеденту perpl_probe.FOK-AI.
    # Факт загрузки куста читается до и после выгрузки, потому что код возврата reg
    # unload равен 1 и при загруженном кусте (живой 8r5), то есть доказательством не
    # служит; все исходы идут в журнал. Читается он по пути Registry::HKEY_USERS, а не
    # через диск HKU: — такого диска в PowerShell по умолчанию нет, Test-Path по нему
    # даёт False всегда, и занятый куст вживую не обнаруживался (дефект D13 замечаний
    # 8r6, живая проба laptop_2: чтение через диск даёт False, чтение через
    # Registry::HKEY_USERS даёт True). Занятая папка не даёт молча удалить запись
    # ProfileList: запись остаётся, а остаток фиксируется в журнале явно.
    # Профиль, существовавший до установки, сюда не приходит: вызывающий удаляет
    # профиль только в ветке созданной учётки, где SID новый, а запись ProfileList и
    # каталог созданы установкой, поэтому догадка о профиле не нужна.
    param(
        [Parameter(Mandatory=$true)][string]$Sid,
        [Parameter(Mandatory=$true)][string]$Name
    )
    $reg = Join-Path $env:SystemRoot 'System32\reg.exe'
    $prof = Get-PerplProfilePath -Sid $Sid
    $busy = $false
    foreach ($suffix in @('', '_Classes')) {
        $hive = 'HKU\' + $Sid + $suffix
        $key = 'Registry::HKEY_USERS\' + $Sid + $suffix
        $loadedBefore = Test-Path -LiteralPath $key
        & $reg unload $hive 2>$null | Out-Null
        $code = $LASTEXITCODE
        $loadedAfter = Test-Path -LiteralPath $key
        if ($script:JournalPath) {
            Write-PerplJournal -Event info -Step 'profile-rollback' -Data ([ordered]@{ account = $Name; hive = $hive; loaded_before = [bool]$loadedBefore; code = $code; loaded_after = [bool]$loadedAfter })
        }
        if ($loadedAfter) { $busy = $true }
    }
    if ($busy) {
        if ($script:JournalPath) {
            Write-PerplJournal -Event info -Step 'profile-rollback' -Data ([ordered]@{ account = $Name; state = 'busy'; profile = $prof; profilelist = 'kept' })
        }
        return @{ account = $Name; state = 'busy'; profile = $prof }
    }
    & $reg delete ('HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\' + $Sid) /f 2>$null | Out-Null
    if ($prof -and (Test-Path -LiteralPath $prof)) {
        Remove-Item -LiteralPath $prof -Recurse -Force -ErrorAction SilentlyContinue
        if ((Test-Path -LiteralPath $prof) -and $script:JournalPath) {
            Write-PerplJournal -Event info -Step 'profile-rollback' -Data ([ordered]@{ account = $Name; profile = $prof; state = 'left' })
        }
    }
    return @{ account = $Name; state = $(if ($prof) { 'checked' } else { 'no-record' }); profile = $prof }
}

function Remove-PerplInstalledAccount {
    # Снятие учётки, созданной установщиком, в откате: сначала профиль, потом учётка.
    # Обратный порядок оставляет профиль без владельца — Remove-LocalUser не трогает
    # ни каталог профиля, ни куст HKU\<SID> (живой 8r5). SID берётся у ещё существующей
    # учётки, поэтому ACE учётки снимаются раньше, откатом того шага, который их выдал.
    # Дефект D11 замечаний 8r6: флага «профиль был до установки» нет. Функцию зовут
    # только в ветке созданной учётки, где SID новый, а запись ProfileList и каталог
    # созданы установкой, поэтому профиль снимается по SID всегда.
    param(
        [Parameter(Mandatory=$true)][string]$Name
    )
    $sid = ''
    try { $u = Get-LocalUser -Name $Name -ErrorAction Stop; if ($u -and $u.SID) { $sid = [string]$u.SID.Value } } catch { }
    if ($sid) { Remove-PerplAccountProfile -Sid $sid -Name $Name }
    Remove-LocalUser -Name $Name -ErrorAction SilentlyContinue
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
    $value = Get-PerplNssmValue -NssmPath $NssmPath -ServiceName $ServiceName -Parameter 'DependOnService'
    foreach ($line in ($value -split "`n")) {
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

function Stop-PerplServiceForRemoval {
    # Остановка службы ПЕРЕД снятием её регистрации (D43). nssm remove и
    # pg_ctl unregister снимают регистрацию, не останавливая процесс: на FOK
    # после «успешного» отката AgentSecretsKeychain осталась работать (nssm 2180,
    # keychain-auth 9324), файлы были заняты и не удалились, Postgres дважды
    # аварийно завершился во время отката. Останавливаем с ожиданием Stopped; по
    # таймауту снимаем процесс принудительно и пишем след в журнал, чтобы откат
    # не висел, а принудительное снятие не прошло молча.
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [int]$TimeoutSec = 60
    )
    $svc = Get-Service -Name $Name -ErrorAction SilentlyContinue
    if ($null -eq $svc) { return @{ stopped = $false; reason = 'not-exists' } }
    if ($svc.Status -eq 'Stopped') { return @{ stopped = $false; reason = 'already-stopped' } }
    Stop-Service -Name $Name -Force -ErrorAction SilentlyContinue
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    while ($sw.Elapsed.TotalSeconds -lt $TimeoutSec) {
        $svc = Get-Service -Name $Name -ErrorAction SilentlyContinue
        if ($null -eq $svc -or $svc.Status -eq 'Stopped') { return @{ stopped = $true } }
        Start-Sleep -Milliseconds 500
    }
    $procId = 0
    $cim = Get-CimInstance Win32_Service -Filter "Name='$Name'" -ErrorAction SilentlyContinue
    if ($cim) { $procId = [int]$cim.ProcessId }
    if ($procId -gt 0) { & taskkill.exe /PID $procId /T /F 2>$null | Out-Null }
    Write-PerplJournal -Event rollback -Step ('stop-before-remove:' + $Name) -Data @{ result = 'forced-stop'; pid = $procId; timeout_sec = $TimeoutSec }
    $svc = Get-Service -Name $Name -ErrorAction SilentlyContinue
    if ($null -ne $svc -and $svc.Status -ne 'Stopped') {
        throw "служба $Name не остановилась за $TimeoutSec c и не снялась принудительно (статус: $($svc.Status))"
    }
    return @{ stopped = $true; forced = $true }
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

function Get-PerplVaultRunContext {
    # The two actors of every vault operation on the node (D92, part 2).
    # The vault account owns the vault session: the profile of its account holds
    # config.json, and its services are Postgres, Api, Opaque and the keychain
    # daemon. The flow account is the one that runs catalog flows: it owns the
    # access list of state\ascli, and the window acceptance starts the key probe
    # under it. A vault command must therefore be a process of the flow account
    # with the home of the vault account, which is what the probe does as well.
    # Both names come from the installer config, never from the node: the profile
    # is resolved by SID through ProfileList, because a reinstall gives the
    # account a new SID and a suffixed folder, and C:\Users\<name> stops being
    # the live profile after that (D9).
    # A missing service, account or profile record stops the caller instead of
    # guessing: a vault step that silently picks the wrong profile would write
    # secrets where no service reads them.
    param(
        [Parameter(Mandatory=$true)]$Config,
        [Parameter(Mandatory=$true)][string]$Root
    )
    $vaultSvc = $null
    $flowSvc = $null
    foreach ($s in @($Config.services)) {
        if ([string]$s.name -eq 'AgentSecretsApi') { $vaultSvc = $s }
        if ([string]$s.name -eq 'perpl-worker') { $flowSvc = $s }
    }
    if (-not $vaultSvc) { throw 'vault context: installer config has no service AgentSecretsApi, so the vault account is unknown' }
    if (-not $flowSvc) { throw 'vault context: installer config has no service perpl-worker, so the flow account is unknown' }
    $vaultAccount = [string]$vaultSvc.account
    $flowAccount = [string]$flowSvc.account
    if ([string]::IsNullOrWhiteSpace($vaultAccount)) { throw 'vault context: installer config has no account for AgentSecretsApi' }
    if ([string]::IsNullOrWhiteSpace($flowAccount)) { throw 'vault context: installer config has no account for perpl-worker' }
    $profile = Get-PerplProfilePath -Account $vaultAccount
    if ([string]::IsNullOrWhiteSpace($profile)) {
        throw ('vault context: profile of ' + $vaultAccount + ' is absent in ProfileList, so the vault session home is unknown. ' +
            'The vault services create that profile; a missing record means the account was never used, and the installer does not guess with C:\Users\<name> (D9)')
    }
    $cli = Join-Path $Root 'bin\agentsecrets.exe_3.4.0'
    $ascli = Join-Path $Root 'state\ascli'
    return @{
        vault_account = $vaultAccount
        vault_profile = $profile
        flow_account = $flowAccount
        password_name = ($flowAccount.ToUpperInvariant() + '_PASSWORD')
        cli = $cli
        work_dir = $ascli
    }
}

function Set-PerplVaultHomeAccess {
    # Права учётной записи потока на домашний каталог хранилища (D96).
    # Причина: шаги 88 и 89 и проба ключа W82-11 запускают CLI от учётной записи
    # потока с домом в профиле служебной учётки хранилища. Сессия хранилища и
    # config.json лежат в <профиль>\.agentsecrets, а прав на этот каталог у учётки
    # потока не было: status читал config.json и получал отказ, вывод не совпадал ни
    # с одной меткой, и шаг откладывался как «сессии нет» — отсутствие прав
    # выглядело как отсутствие входа (стоп-факт исполнителя по П63, проверен на
    # 1d17f31). Источник набора прав — исходники CLI, а не догадка: status читает
    # ~/.agentsecrets/config.json и токены из хранилища ОС через keychain-auth;
    # в storage-mode 1 значения секретов пишутся только в хранилище ОС, и делает это
    # служебный демон, а не процесс учётки потока (pkg/keyring делегирует все
    # операции демону, файлового хранилища в v3 нет). Поэтому Modify учётке потока не
    # нужен: единственные записи, которые CLI пытается сделать в профиль от её имени
    # (кэш проверки обновлений, телеметрия, перенос token.json), объявлены в
    # исходниках как best effort и ошибку не возвращают, а config.json при входе
    # переписывает команда входа из-под оператора, не учётка потока.
    # Наследование вниз (OI)(CI) обязательно: config.json создаётся заново при входе,
    # и право на каталог должно достаться новому файлу, иначе status снова ослепнет.
    # Существующие записи (SYSTEM, администраторы, сама служебная учётка) не
    # снимаются: Grant-PerplAclSid добавляет одну запись SID учётки потока.
    param(
        [Parameter(Mandatory=$true)][string]$Profile,
        [Parameter(Mandatory=$true)][string]$Account
    )
    if ([string]::IsNullOrWhiteSpace($Profile)) { throw 'vault home access: профиль хранилища пуст' }
    if ([string]::IsNullOrWhiteSpace($Account)) { throw 'vault home access: учётка потока пуста' }
    $dir = Join-Path $Profile '.agentsecrets'
    $state = 'existing'
    if (-not (Test-Path -LiteralPath $dir)) {
        $null = New-Item -ItemType Directory -Path $dir -Force
        $state = 'created'
    }
    $grant = Grant-PerplAclSid -Path $dir -Account $Account -Rights 'ReadAndExecute'
    return @{
        state = $state
        path = $dir
        sid = [string]$grant.sid
        acl = [string]$grant.state
        rights = 'ReadAndExecute'
        inheritance = 'container+object'
    }
}

function Get-PerplVaultSessionState {
    # Tells from the text of `agentsecrets status` whether a vault session exists
    # (D92). The vault steps wait for the owner's login, so they must be able to
    # answer this before doing anything else.
    # Why the text and not the exit code: status finishes successfully in both
    # states by design (its RunE returns nil), so the code carries no answer at
    # all. A live session prints "Logged in as: <email>" with the session rows; an
    # empty one prints a dim "Logged in: No". The CLI styles its output, so colour
    # escape sequences stand between a label and its value as well as in front of
    # it; the text is stripped of them before matching, otherwise the value would
    # not sit next to its label and every real session would read as unknown.
    # 'unknown' is a first class answer, not a synonym of 'absent': the caller
    # defers on both, but only because the window expects the vault steps to wait
    # for the owner instead of failing the first install, and a report has to be
    # able to tell a parser surprise from a confirmed empty session.
    param([string]$StatusText)
    if ([string]::IsNullOrWhiteSpace($StatusText)) { return 'unknown' }
    $clean = [regex]::Replace($StatusText, ('[' + [char]27 + ']\[[0-9;?]*[A-Za-z]'), '')
    if ($clean -match 'Logged in as:\s*\S') { return 'session' }
    if ($clean -match 'Logged in:\s*No\b') { return 'absent' }
    return 'unknown'
}

function New-PerplVaultCliTaskArgument {
    # Аргумент cmd.exe для разового задания CLI хранилища в форме L1 (D101):
    # переменные профиля, рабочий каталог и перенаправление вывода стоят прямо в
    # аргументе, файла-обёртки run.cmd больше нет. Причина смены формы: обёртка
    # была отдельным файлом, и её отказ (set или cd) не останавливал CLI, а
    # оставлял запуск с чужим профилем; цепочка && останавливает, потому что
    # каждое звено — отдельная команда.
    # Отказы стоят ДО создания задания: путь с символом, который cmd
    # перетолкует (%, &, ^, !, кавычка, |, <, >) или с управляющим знаком, и
    # строка длиннее предела командной строки cmd в 8191 знак. Значения
    # аргументов CLI здесь не печатаются: они несут секреты.
    param(
        [Parameter(Mandatory=$true)][string]$CliPath,
        [string[]]$Arguments = @(),
        [Parameter(Mandatory=$true)][string]$WorkingDirectory,
        [Parameter(Mandatory=$true)][string]$Profile,
        [string]$StdOutPath,
        [string]$StdErrPath
    )
    # Предел командной строки cmd.exe — 8191 знак; длиннее cmd не примет, а
    # отказ после регистрации оставил бы задание с ключом в описании.
    $cmdLimit = 8191
    $forbidden = '[\x00-\x1f%&^!"|<>]'
    $paths = @(
        @('the CLI path', $CliPath),
        @('the working directory', $WorkingDirectory),
        @('the vault profile', $Profile),
        @('the stdout file', $StdOutPath),
        @('the stderr file', $StdErrPath)
    )
    foreach ($pair in $paths) {
        $value = [string]$pair[1]
        if ([string]::IsNullOrEmpty($value)) { continue }
        if ($value -match $forbidden) {
            throw ('vault cli: ' + [string]$pair[0] + ' carries a character the command shell would reinterpret, so the one-time task is not created: ' + $value)
        }
    }
    $chain = @(
        ('set "USERPROFILE=' + $Profile + '"'),
        ('set "HOME=' + $Profile + '"'),
        ('set "APPDATA=' + $Profile + '\AppData\Roaming"'),
        ('set "LOCALAPPDATA=' + $Profile + '\AppData\Local"'),
        ('cd /d "' + $WorkingDirectory + '"')
    )
    $call = '"' + $CliPath + '"'
    if (@($Arguments).Count -gt 0) {
        $quoted = @()
        foreach ($a in @($Arguments)) { $quoted += ('"' + [string]$a + '"') }
        $call += ' ' + ($quoted -join ' ')
    }
    $chain += $call
    $command = $chain -join ' && '
    if (-not [string]::IsNullOrEmpty($StdOutPath)) { $command += ' > "' + $StdOutPath + '"' }
    if (-not [string]::IsNullOrEmpty($StdErrPath)) { $command += ' 2> "' + $StdErrPath + '"' }
    # /s снимает ровно первую и последнюю кавычку и оставляет остальное как есть:
    # без него cmd перетолковывает внутренние кавычки цепочки set.
    $argument = '/s /c "' + $command + '"'
    if ($argument.Length -gt $cmdLimit) {
        throw ('vault cli: the command line of the one-time task is ' + $argument.Length + ' characters, the command shell takes at most ' + $cmdLimit + ', so the task is not created; the values are not printed because vault arguments hold secrets')
    }
    return $argument
}

function Stop-PerplVaultCliProcessTree {
    # Завершение дерева ПРОЦЕССОВ своего задания CLI, а не только задания (D101, D102):
    # Stop-ScheduledTask останавливает задание, а запущенный cmd.exe с CLI
    # продолжает жить. Метка прогона входит в пути перенаправления, поэтому есть
    # только у cmd.exe, а у самого CLI её нет: если cmd.exe завершится раньше
    # снятия, поиск по метке не найдёт ничего. Поэтому PID корня запоминается при
    # старте задания и передаётся сюда, а потомки находятся по цепочке
    # ParentProcessId от запомненного PID даже тогда, когда сам корень уже мёртв.
    # По имени образа убивать нельзя: рядом работают службы хранилища с тем же
    # именем, и они упали бы вместе с CLI. Запомненный PID корня сверяется по
    # времени создания: номер мог достаться чужому процессу.
    # Живых процессов не нашлось — отказ, а не успех: живой CLI с ключом в
    # аргументах иначе остался бы работать молча. Уже завершённые PID
    # пропускаются: taskkill по ним под ErrorActionPreference=Stop на PowerShell
    # 5.1 дал бы ложный отказ «процесс не найден», поэтому итог судится только по
    # финальной проверке живых процессов.
    # Ключ -AllowEmpty нужен проверке после обычного завершения задания (D105):
    # там пустое дерево — норма, а не отказ. Отказ по пустому дереву остаётся
    # только у снятия по нашему таймауту, где CLI обязан был быть жив.
    param(
        [Parameter(Mandatory=$true)][string]$Tag,
        [int]$RootPid = 0,
        [Nullable[datetime]]$RootCreated = $null,
        [string]$CliImagePath = '',
        [switch]$AllowEmpty
    )
    $marker = 'perpl-vault-' + $Tag
    $all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
    $born = @{}
    foreach ($one in $all) {
        $stamp = $one.PSObject.Properties['CreationDate']
        if ($null -ne $stamp -and $null -ne $stamp.Value) { $born[[int]$one.ProcessId] = [datetime]$stamp.Value }
    }
    # Повторное использование PID (D102, пункт 8; уточнено D114): номер умершего
    # корня может достаться чужому процессу, и тогда цепочка от этого номера ведёт
    # к чужим потомкам, завершать которые нельзя. Сверяется время создания: если
    # под запомненным номером сейчас процесс с другим временем создания, сам номер
    # корнем не берётся. Но и терять всё дерево нельзя: живой CLI, созданный нашим
    # заданием до чужого процесса, остаётся под этим же ParentProcessId, и без него
    # CLI с ключом в аргументах выживал бы молча (О5, подтверждено живой пробой
    # D113). Поэтому ниже потомки запомненного PID собираются отдельно, по времени
    # создания. Потомок не может быть создан раньше родителя, поэтому процесс с
    # совпавшим ParentProcessId, но созданный раньше корня, тоже чужой.
    $madeAt = $null
    if ($null -ne $RootCreated) { $madeAt = [datetime]$RootCreated }
    $reused = $false
    $foreignBorn = $null
    $roots = @()
    if ($RootPid -gt 0) {
        if ($null -ne $madeAt -and $born.ContainsKey($RootPid) -and $born[$RootPid] -ne $madeAt) {
            $reused = $true
            $foreignBorn = $born[$RootPid]
            Write-Verbose ('vault cli: pid ' + $RootPid + ' now belongs to another process, the chain from it is not taken')
        } else {
            $roots += $RootPid
            if ($null -eq $madeAt -and $born.ContainsKey($RootPid)) { $madeAt = $born[$RootPid] }
        }
    }
    $roots += @($all | Where-Object { $_.CommandLine -and ([string]$_.CommandLine).Contains($marker) } |
        ForEach-Object { [int]$_.ProcessId })
    # Потомки переиспользованного PID (D114, О5): сам номер теперь чужой, но дети,
    # которых наше задание успело создать до появления чужого процесса, остаются
    # нашими и снимаются. Берутся дети запомненного PID, созданные не раньше нашего
    # корня и строго до рождения чужого процесса: созданные раньше корня — не наши,
    # созданные в момент рождения чужого или позже — его. Верхняя граница времени
    # действует только на этот первый шаг: потомки наших детей, созданные позже,
    # наши и снимаются обычным обходом. Сам чужой процесс и его потомки в дерево не
    # попадают: обход начинается с наших детей, а не с занятого номера.
    if ($reused -and $null -ne $madeAt -and $null -ne $foreignBorn) {
        $roots += @($all | Where-Object {
            if ([int]$_.ParentProcessId -ne $RootPid) { return $false }
            $stamp = $_.PSObject.Properties['CreationDate']
            if ($null -eq $stamp -or $null -eq $stamp.Value) { return $false }
            $bornAt = [datetime]$stamp.Value
            if ($bornAt -lt $madeAt) { return $false }
            if ($bornAt -ge $foreignBorn) { return $false }
            return $true
        } | ForEach-Object { [int]$_.ProcessId })
    }
    $roots = @($roots | Select-Object -Unique)
    $tree = @()
    $frontier = @($roots)
    while ($frontier.Count -gt 0) {
        $next = @()
        foreach ($one in $frontier) {
            if ($tree -contains $one) { continue }
            $tree += $one
            $next += @($all | Where-Object {
                if ([int]$_.ParentProcessId -ne $one) { return $false }
                # Потомок создан раньше корня — это чужой процесс с совпавшим
                # ParentProcessId, а не наш: его не трогаем.
                $stamp = $_.PSObject.Properties['CreationDate']
                if ($null -ne $madeAt -and $null -ne $stamp -and $null -ne $stamp.Value -and [datetime]$stamp.Value -lt $madeAt) { return $false }
                return $true
            } | ForEach-Object { [int]$_.ProcessId })
        }
        $frontier = @($next)
    }
    # Запасной поиск по точному пути образа CLI (D114, вариант C аудитора в Ж14):
    # PID корня сохраняется не всегда — он ищется не дольше 2 секунд и только пока
    # задание Running или Queued, — а метка прогона есть только у cmd.exe. Если
    # номер не пойман и cmd.exe умер отдельно от CLI, ни по PID, ни по метке дерево
    # не собрать, и живой CLI с ключом в аргументах оставался бы работать молча.
    # Поэтому, когда основных корней не нашлось вовсе, берутся процессы с точным
    # равенством пути образа переданному вызывающими: по имени образа убивать
    # нельзя (рядом службы хранилища с тем же именем), а копия CLI в профиле
    # службы, cmd.exe заданий и чужие процессы не трогаются — у них другой путь.
    if ($tree.Count -eq 0 -and -not [string]::IsNullOrWhiteSpace($CliImagePath)) {
        $byImage = @($all | Where-Object {
            $image = $_.PSObject.Properties['ExecutablePath']
            if ($null -eq $image -or $null -eq $image.Value) { return $false }
            return ([string]$image.Value -eq $CliImagePath)
        } | ForEach-Object { [int]$_.ProcessId })
        if ($byImage.Count -gt 0) {
            $tree = @($byImage | Select-Object -Unique)
            Write-Verbose ('vault cli: no pid and no marker, the process tree was collected by the exact image path: ' + $CliImagePath)
        }
    }
    $found = @($tree | Where-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue })
    if ($found.Count -eq 0) {
        if ($AllowEmpty) { return @() }
        throw 'vault cli: the process of the one-time task was not found, so its stop is not confirmed'
    }
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        foreach ($procId in $tree) {
            if (-not (Get-Process -Id $procId -ErrorAction SilentlyContinue)) { continue }
            & taskkill.exe /PID $procId /T /F 2>$null | Out-Null
        }
    } finally { $ErrorActionPreference = $previous }
    # Процессу нужно время умереть: сразу после taskkill он ещё виден, и
    # немедленная проверка давала ложный отказ «did not stop» при нуле живых
    # через несколько секунд (дефект Б D102, подтверждён живой пробой третьей
    # стороны: 2 из 3 параллельных прогонов). Ждём исчезновения с опросом до 10
    # секунд, отказ выдаётся только если процессы живы и после ожидания.
    $gone = (Get-Date).AddSeconds(10)
    $alive = @($tree | Where-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue })
    while ($alive.Count -gt 0 -and (Get-Date) -lt $gone) {
        Start-Sleep -Milliseconds 250
        $alive = @($tree | Where-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue })
    }
    if ($alive.Count -gt 0) {
        throw ('vault cli: the process tree of the one-time task did not stop (pids: ' + ($alive -join ', ') + ')')
    }
    return $tree
}
function Invoke-PerplVaultCli {
    # Runs the vault CLI as the account that runs flows, with the vault profile as
    # that process home and a working directory under the install root (D92).
    # Why not Invoke-PerplProcess: the vault session does not belong to the
    # installer account. Its config.json lives in the profile of the vault
    # services account, and the OS keychain behind it is reachable only from the
    # account that runs the flow, so the CLI has to be a process of THAT account
    # with USERPROFILE, HOME, APPDATA and LOCALAPPDATA pointed at the vault
    # profile. The installer account cannot become that account in place: the
    # flow account holds the batch logon right only, and a process started with
    # its password uses exactly that right, so the run goes through a scheduled
    # task. The task form (cmd.exe with output redirection in the action, two
    # second poll, unregister in finally) is the same form the W82-11 probe of the
    # window acceptance uses. The action carries the whole command in L1 form
    # (D101): profile variables, working directory and redirection stand in the
    # argument itself, joined by && so a failed set or cd stops the CLI instead of
    # running it with a foreign profile, and there is no wrapper file whose
    # failure could go unnoticed.
    # Arguments are validated against a shell-safe alphabet on purpose: cmd.exe
    # expands percent signs and treats quotes and ampersands as its own syntax,
    # so a value with such a character would change the command instead of being
    # passed to the CLI. The refusal names the argument position and never the
    # value: these arguments include secret values.
    param(
        [Parameter(Mandatory=$true)][string]$Root,
        [Parameter(Mandatory=$true)][string]$CliPath,
        [Parameter(Mandatory=$true)][string[]]$Arguments,
        [Parameter(Mandatory=$true)][string]$WorkingDirectory,
        [Parameter(Mandatory=$true)][string]$Profile,
        [Parameter(Mandatory=$true)][string]$Account,
        [Parameter(Mandatory=$true)][System.Security.SecureString]$Password,
        [int]$TimeoutSec = 300
    )
    if ([string]::IsNullOrWhiteSpace($Root)) { throw 'vault cli: install root is empty' }
    if (-not (Test-Path -LiteralPath $CliPath)) { throw "vault cli: $CliPath is absent" }
    if (-not (Test-Path -LiteralPath $WorkingDirectory)) { throw "vault cli: working directory $WorkingDirectory is absent" }
    if ([string]::IsNullOrWhiteSpace($Profile)) { throw 'vault cli: vault profile is empty' }
    if (@($Arguments).Count -eq 0) { throw 'vault cli: no arguments given' }
    $safe = '^[A-Za-z0-9_.:/+=-]+$'
    for ($i = 0; $i -lt @($Arguments).Count; $i++) {
        if ([string]$Arguments[$i] -notmatch $safe) {
            throw ("vault cli: argument {0} of {1} carries a character the command shell would reinterpret; the value is not printed because vault arguments hold secrets" -f ($i + 1), @($Arguments).Count)
        }
    }

    $opsRoot = Join-Path $Root 'state\ops'
    if (-not (Test-Path -LiteralPath $opsRoot)) { $null = New-Item -ItemType Directory -Path $opsRoot -Force }
    $tag = [guid]::NewGuid().ToString('N')
    $work = Join-Path $opsRoot ('perpl-vault-' + $tag)
    $taskName = 'perpl-vault-cli-' + $tag
    $outFile = Join-Path $work 'cli.out'
    $errFile = Join-Path $work 'cli.err'
    $stdout = ''
    $stderr = ''
    $code = -1
    $timeout = $false
    $failure = $null
    # The task argument is built and checked BEFORE the task exists: a path with
    # a character cmd.exe would reinterpret, or a line longer than the command
    # shell limit, has to refuse while nothing is registered. The refusal never
    # prints the values, only the path role, because vault arguments hold secrets.
    $argument = New-PerplVaultCliTaskArgument -CliPath $CliPath -Arguments $Arguments -WorkingDirectory $WorkingDirectory -Profile $Profile -StdOutPath $outFile -StdErrPath $errFile
    # Предел задания считается от TimeoutSec, а не берётся зашитым (дефект А
    # D102): при зашитых 5 минутах и TimeoutSec 300 у шага посева наш таймаут и
    # предел планировщика совпадали, и кто успеет первым, не гарантировано. Если
    # первым срабатывал планировщик, задание заканчивалось без нашего таймаута, и
    # дерево не проверялось вовсе. Запас 2 минуты делает наш таймаут всегда
    # раньше предела по построению.
    $l1Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Seconds ($TimeoutSec + 120))
    try {
        $null = New-Item -ItemType Directory -Path $work -Force
        # Traverse is needed on every parent of the output directory: the task
        # account has no passage through the installer's own profile, and rights
        # on the leaf directory alone would not help.
        foreach ($p in @($Root, (Join-Path $Root 'state'), $opsRoot)) {
            $null = Invoke-PerplProcess -FilePath (Join-Path $env:SystemRoot 'System32\icacls.exe') -Arguments ('"' + $p + '" /grant "' + $Account + ':(X)"') -WorkingDirectory $env:SystemRoot -TimeoutSec 60
        }
        $null = Invoke-PerplProcess -FilePath (Join-Path $env:SystemRoot 'System32\icacls.exe') -Arguments ('"' + $work + '" /grant "' + $Account + ':(OI)(CI)M"') -WorkingDirectory $env:SystemRoot -TimeoutSec 60
        $action = New-ScheduledTaskAction -Execute (Join-Path $env:SystemRoot 'System32\cmd.exe') -Argument $argument
        $cred = New-Object System.Management.Automation.PSCredential($Account, $Password)
        $plain = $cred.GetNetworkCredential().Password
        Register-ScheduledTask -TaskName $taskName -Action $action -Settings $l1Settings -User $Account -Password $plain -Force | Out-Null
        $plain = $null
        $started = Get-Date
        $deadline = $started.AddSeconds($TimeoutSec)
        Start-ScheduledTask -TaskName $taskName
        # The run marker stands only in the command line of cmd.exe (the redirect
        # paths), the CLI itself carries none. The root PID is remembered right
        # after the start (D102): if cmd.exe dies before the timeout, the children
        # are still found by the ParentProcessId chain from this PID, and a live
        # CLI holding a key in its arguments cannot be left behind.
        $rootPid = 0
        $rootCreated = $null
        $rootDeadline = (Get-Date).AddSeconds(2)
        while ($rootPid -eq 0 -and (Get-Date) -lt $rootDeadline) {
            $found = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
                Where-Object { $_.CommandLine -and ([string]$_.CommandLine).Contains('perpl-vault-' + $tag) })
            if ($found.Count -gt 0) {
                $rootPid = [int]$found[0].ProcessId
                $stamp = $found[0].PSObject.Properties['CreationDate']
                if ($null -ne $stamp) { $rootCreated = $stamp.Value }
                break
            }
            $stateNow = [string](Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue).State
            if ($stateNow -ne 'Running' -and $stateNow -ne 'Queued') { break }
            Start-Sleep -Milliseconds 200
        }
        while ($true) {
            Start-Sleep -Seconds 2
            $info = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction SilentlyContinue
            $state = [string](Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue).State
            $ran = [bool]($info -and $info.LastRunTime -and ([datetime]$info.LastRunTime) -ge $started.AddSeconds(-5))
            if ($ran -and $state -ne 'Running' -and $state -ne 'Queued') { $code = [int]$info.LastTaskResult; break }
            if ((Get-Date) -gt $deadline) { $timeout = $true; break }
        }
        if ($timeout) {
            # The tree goes first and the task second (D102): at the moment of the
            # timeout cmd.exe is still alive, so the tree is bound and the marker
            # finds the root. A stopped task may end only cmd.exe, and the CLI child
            # would stay alive with the secret in its arguments and no marker left
            # to find it by. The tree is killed by run tag and saved PID, never by
            # image name, because storage services of the same image run next to it.
            try { $null = Stop-PerplVaultCliProcessTree -Tag $tag -RootPid $rootPid -RootCreated $rootCreated -CliImagePath $CliPath } catch { if (-not $failure) { $failure = $_.Exception.Message } }
            try { Stop-ScheduledTask -TaskName $taskName -ErrorAction Stop } catch { }
            $code = -1
        } else {
            # Пояс и подтяжки (D105, дефект А D102): задание могло закончиться не
            # нашим таймаутом — его прервал планировщик по своему пределу или
            # cmd.exe умер сам, оставив CLI жить. Тогда цикл видит «задание
            # закончилось» и раньше не проверял дерево вовсе: CLI со значениями
            # ключей в аргументах оставался работать молча. Поэтому после ЛЮБОГО
            # завершения задания проверяются потомки сохранённого корня. Живых
            # нет — обычный путь; есть — дерево снимается, а прогон отказывает:
            # код возврата задания не доказывает, что CLI закончил.
            $left = @()
            try { $left = @(Stop-PerplVaultCliProcessTree -Tag $tag -RootPid $rootPid -RootCreated $rootCreated -AllowEmpty -CliImagePath $CliPath) }
            catch { if (-not $failure) { $failure = $_.Exception.Message } }
            if ($left.Count -gt 0 -and -not $failure) {
                $failure = 'vault cli: the one-time task finished, but its process tree was still alive and was stopped (pids: ' + ($left -join ', ') + '); the task result does not prove the CLI finished, so the run stops; the task arguments are not printed because they hold secrets'
            }
        }
        if (Test-Path $outFile) { $stdout = [string](Get-Content -Path $outFile -Raw -Encoding Default) }
        if (Test-Path $errFile) { $stderr = [string](Get-Content -Path $errFile -Raw -Encoding Default) }
    } finally {
        # A registration that cannot be removed is a refusal, not a silence: the
        # leftover task would run the CLI again. The message names the task and
        # never its arguments, because the seed description holds a key value.
        try { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction Stop } catch {
            if (-not $failure) {
                $failure = 'vault cli: the one-time task ' + $taskName + ' could not be removed, so the run stops; the task arguments are not printed because they hold secrets'
            }
        }
        Remove-Item -Path $work -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($failure) { throw $failure }
    return @{ code = $code; stdout = $stdout; stderr = $stderr; timeout = $timeout }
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

# Экспорт — это и есть доступность: модуль подключают install-fok.ps1,
# uninstall-fok.ps1 и приёмка, и вызов неэкспортированной функции падает с
# «термин не распознан», то есть красным шагом. Wait-PerplHttpAnswer и
# Grant-PerplServiceControl были объявлены, но не экспортированы (блокер
# аудита P4E 01.01.2027); полноту экспорта стережёт машинный тест
# tests/test_common_exports.py — он разбирает вызовы, а не список имён.
Export-ModuleMember -Function `
    Initialize-PerplInstaller, Write-PerplJournal, Get-PerplStepStatus, Get-PerplInterruptedStep, Get-PerplStackPortHolders, Get-PerplRecordedList, Get-PerplRecordedEngineModelWithoutKey, `
    Register-PerplRollback, Get-PerplPendingRollbackCount, Invoke-PerplRollbackAll, Get-PerplRollbackFailureCount, Invoke-PerplStep, Set-PerplStepDeferred, Get-PerplStackKeptOnFail, `
    Get-PerplAccountPassword, Set-PerplAccountPassword, Get-PerplKnownAccountPassword, Get-PerplFileHash, Invoke-PerplDownload, Test-PerplPortFree, Assert-PerplPortFree, Get-PerplServiceStepMap, `
    Get-PerplNssm, Get-PerplNssmValue, Install-PerplNssmService, Set-PerplNssmEnvironment, Set-PerplServiceLogonRight, Grant-PerplAclSid, Remove-PerplAclSid, Remove-PerplInstalledAccount, Get-PerplProfilePath, ConvertTo-PerplRightSid, Invoke-PerplUserRightPolicy, Start-PerplService, Stop-PerplService, Stop-PerplServiceForRemoval, Get-PerplNssmDependOn, Set-PerplServiceDependency, `
    Invoke-PerplProcess, Invoke-PerplVaultCli, New-PerplVaultCliTaskArgument, Stop-PerplVaultCliProcessTree, Get-PerplVaultSessionState, Get-PerplVaultRunContext, Set-PerplVaultHomeAccess, Read-PerplManifest, Assert-PerplManifestEntry, Assert-PerplArchiveEntry, `
    Assert-PerplPinEntry, Assert-PerplPinnedInput, Get-PerplJsonPin, Install-PerplNpmTree, New-PerplNodeProfile, Assert-PerplSecretReadable, `
    Get-PerplOptionalMarkerAbsentText, Get-PerplEngineModelWithoutKeyText, Select-PerplTunnelAddress, `
    Wait-PerplHttpAnswer, Grant-PerplServiceControl, Get-PerplNssmVersionBanner, Get-PerplAccountSecretMap, ConvertTo-PerplAccountSecretBlob, ConvertFrom-PerplAccountSecretBlob, Test-PerplUnfinishedRun
