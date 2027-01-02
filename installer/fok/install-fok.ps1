# install-fok.ps1 — оркестратор установки стека Perpl_onprem на FOK.
# Запуск из каталога установщика: powershell -ExecutionPolicy Bypass -File install-fok.ps1
# Дизайн: docs/perpl-etap8-ustanovshchik-fok.md. Секреты приходят переменными окружения
# WinRM-процесса и не печатаются и не пишутся в файлы.
#
# Возобновление: журнал install-journal.jsonl; шаги со статусом ok пропускаются.
# Оборванный прогон не возобновляется (D64): прогон помечается в журнале началом
# (run_start) и концом (run_end), и незаконченный прогон — начало без конца, даже
# если следы шагов потеряны, — отказывает, называя шаг или прогон, службы стека на
# портах и путь восстановления: снять установку без -KeepState и поставить заново.
# Решение архитектора 01.01.2027: после любого обрыва, между шагами или внутри шага,
# откат живёт только в памяти процесса, поэтому возобновление не поддерживается.
# Конец прогона пишется только на осознанном выходе (D71): мягкая остановка исполняет
# finally, но не catch, и прогон после неё остаётся незаконченным — повтор откажет.
# После отката ни один шаг не считается ok (находка аудита Р1): установка
# повторяет шаги с начала, потому что откат удалил сделанное всеми прежними.
# Красный шаг: откат созданного (в обратном порядке) и стоп.

param(
    [string]$Root = 'C:\Perpl_onprem',
    [string]$JournalDir,
    [string]$ConfigPath
)

$ErrorActionPreference = 'Continue'   # урока ради: ошибки ловим сами, не глобальным Stop
$installerDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $JournalDir) { $JournalDir = Join-Path $Root 'state\install' }
# Прямой запуск без bootstrap: каталог пакета определяем сами.
if ([string]::IsNullOrWhiteSpace($env:PERPL_INSTALLER_DIR)) { $env:PERPL_INSTALLER_DIR = $installerDir }
# Конфигурация установщика: целевая картина узла. По умолчанию — пример из пакета,
# путь можно задать параметром -ConfigPath.
if ([string]::IsNullOrWhiteSpace($ConfigPath)) { $ConfigPath = Join-Path $installerDir 'config\example.json' }

Import-Module (Join-Path $installerDir 'common.psm1') -Force
Initialize-PerplInstaller -Root $Root -JournalDir $JournalDir
# Модули дот-сорсятся в скоуп этого скрипта: дублируем корневые переменные
# в его script-scope ($script:Root модуля common.psm1 отсюда не виден).
$script:Root = $Root
$script:JournalDir = $JournalDir

function Fail-BeforeStart {
    param([Parameter(Mandatory=$true)][string]$Reason, [int]$Code = 2, [switch]$NoJournal)
    # Код возврата: 2 — отказ до первого шага (состояние узла не тронуто),
    # 1 — отказ после откатанного шага. По умолчанию 2: почти все вызовы стоят
    # в предусловиях.
    # -NoJournal: отказ, при котором писать в журнал нельзя (D97). Запись создаёт
    # новый install-journal.jsonl, а отказ при остатке прерванного снятия обязан
    # оставить узел ровно как был: иначе следующее снятие увидит журнал в двух
    # местах и оператор, выполнивший совет установщика, застрянет.
    $script:PerplFailCode = $Code
    if (-not $NoJournal) {
        Write-PerplJournal -Event fail -Step 'preconditions' -Data @{ error = $Reason }
    }
    throw $Reason
}

# Остаток прерванного снятия: state\install~ — каталог, в который снятие
# переименовывает state\install перед удалением (D97). Пока он есть, прежнее
# снятие не закончено: журнал лежит у соседа или уже удалён, и новая установка
# не узнала бы о незаконченном снятии и пошла бы поверх остатков. Отказ идёт без
# записи в журнал (-NoJournal): новый install-journal.jsonl рядом с журналом у
# соседа сделал бы повтор снятия неразрешимым.
$asideLeft = Join-Path $Root 'state\install~'
if (Test-Path -LiteralPath $asideLeft) {
    Fail-BeforeStart -NoJournal ('обнаружено незавершённое снятие, сначала завершите uninstall: каталог ' + $asideLeft + ' остался от прерванного снятия, установка поверх него не начинается')
}

# Явные коды возврата (пробел раздела 8 регламента, пункт 3): 0 — установка
# завершена зелёно, 1 — шаг упал и сделанное откатано, 2 — отказ до первого шага,
# состояние узла не тронуто, 3 — красная приёмка при живом стеке: отчёт записан,
# откат не делался. Загрузчик печатает код строкой bootstrap:
# install-fok exit=<код>, и по коду идёт разбор: 2 — смотреть предусловия,
# 1 — смотреть журнал упавшего шага и откат, 3 — смотреть отчёт приёмки и
# оставленный стек. Раньше код был только побочным
# следствием throw: 1 на любой отказ, и отличить «не начинали» от «сломались
# на середине» по нему было нельзя.
#
# Код ставится только на размеченных отказах: Fail-BeforeStart помечает 2, отказ
# шага помечает 1. Неразмеченная ошибка установку не останавливает, как и до этой
# правки: $ErrorActionPreference здесь Continue, и ловить такие ошибки трапом
# значило бы менять поведение установки, а не только код возврата. Живой прогон
# это и показал: первая версия с трапом останавливала установку там, где раньше
# она шла дальше, и тесты предусловий получили пустой журнал.
$script:PerplFailCode = 0
trap {
    $reason = $_.Exception.Message
    if ($script:PerplFailCode -eq 3) {
        Write-Host ('Приёмка красная, стек оставлен без отката: ' + $reason)
        exit 3
    }
    if ($script:PerplFailCode -eq 2) {
        Write-Host ('Установка не начата, состояние узла не тронуто: ' + $reason)
        exit 2
    }
    if ($script:PerplFailCode -eq 1) {
        Write-Host ('Установка остановлена, сделанное откатано: ' + $reason)
        exit 1
    }
    Write-Host ('Ошибка шага, установка продолжается: ' + $reason)
    continue
}

Write-PerplJournal -Event info -Step 'bootstrap' -Data @{
    root = $Root
    psversion = $PSVersionTable.PSVersion.ToString()
    os = [System.Environment]::OSVersion.VersionString
    secrets_env_present = @{
        deepseek = [bool]$env:DEEPSEEK_API_KEY
        ngrok_authtoken = [bool]$env:NGROK_AUTHTOKEN
        github_token_dev = [bool]$env:GITHUB_TOKEN_DEV
    }
}

# --- Предусловия ---------------------------------------------------------

# 0) Конфигурация установщика: грузится и проверяется до первого шага. Ноль умолчаний:
#    отсутствующий файл, битый JSON, пустое обязательное поле — красное с перечнем,
#    установка не начинается. Схема и валидатор лежат в пакете рядом с оркестратором.
$configValidator = Join-Path $installerDir 'config-validate.ps1'
if (-not (Test-Path $configValidator)) {
    Fail-BeforeStart "валидатор конфигурации не найден: $configValidator"
}
. $configValidator
$configSchema = Join-Path $installerDir 'config\schema.json'
try {
    $configRead = Read-PerplFokConfig -Path $ConfigPath -SchemaPath $configSchema
} catch {
    Fail-BeforeStart $_.Exception.Message
}
$cfg = $configRead.doc
foreach ($cw in $configRead.warnings) {
    Write-PerplJournal -Event info -Step 'config' -Data @{ warning = $cw }
}
Write-PerplJournal -Event info -Step 'config' -Data @{
    config = $ConfigPath
    services = @($cfg.services).Count
    warnings = $configRead.warnings.Count
}
# Корень установки задаёт загрузчик, но целевая конфигурация фиксирует его же:
# расхождение — красное, иначе конфиг и установка описывали бы разные узлы.
if ([string]$cfg.install_root -ne $Root) {
    Fail-BeforeStart ("корень установки расходится с конфигурацией: " + $Root + " против " + [string]$cfg.install_root)
}

# 1) Права администратора (службы, учётки, Defender).
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Fail-BeforeStart 'нужен запуск от администратора'
}

# 2) Манифест залочен: незалоченные версии ставят неизвестный прод-стеку софт.
# Пакет кладёт манифест в <installerDir>\releases\manifest.json (build-fok-package.ps1).
$manifestPath = Join-Path $installerDir 'releases\manifest.json'
if (-not (Test-Path $manifestPath)) {
    Fail-BeforeStart "манифест не найден: $manifestPath"
}
$m = Read-PerplManifest -Path $manifestPath
if ($m.pending.Count -gt 0) {
    Fail-BeforeStart ("манифест не залочен: " + ($m.pending -join ', ') + ". Снять версии с laptop_2 и заполнить releases/manifest.json")
}
Write-PerplJournal -Event info -Step 'bootstrap' -Data @{ manifest = 'locked' }

# 2а) Прогон, оборванный посреди шага, не возобновляется (D64). Откат и его стек
#     живут в памяти процесса установки: после обрыва откатить сделанное прежним
#     прогоном нечем, журнал хранит только факты шагов. Поэтому возобновление
#     после обрыва запрещено машинно, а не описано словами: отказ называет шаг,
#     службы стека, которые держат порты, и путь восстановления. До этой проверки
#     повтор выходил кодом 2 на собственных портах с сообщением «порт занят»,
#     по которому не видно ни шага, ни службы, ни что делать.
$interruptedStep = Get-PerplInterruptedStep
if ($interruptedStep) {
    $holders = @(Get-PerplStackPortHolders -Ports @($cfg.ports_check))
    $holdersText = 'службы стека портов не держат'
    if ($holders.Count -gt 0) { $holdersText = 'держат: ' + ($holders -join ', ') }
    Fail-BeforeStart ('прогон установки оборван посреди шага "' + $interruptedStep + '": возобновление не выполняется, потому что откат сделанного живёт в памяти оборванного процесса и откатить его после обрыва нечем. Порты стека сейчас ' + $holdersText + '. Восстановление: снять установку (uninstall-fok.ps1 без -KeepState) и поставить заново. Журнал: ' + $JournalDir)
}

# 2б) Незаконченный прогон не возобновляется (решение архитектора 01.01.2027):
#     откат живёт в памяти процесса, поэтому после обрыва между шагами откатить
#     сделанное нечем так же, как внутри шага. Следов шагов для этого не требуется:
#     отметки run_start и run_end в журнале отличают оборванный прогон от
#     законченного, даже если при обрыве потерян хвост журнала и строки шага нет.
if (Test-PerplUnfinishedRun) {
    $holders = @(Get-PerplStackPortHolders -Ports @($cfg.ports_check))
    $holdersText = 'службы стека портов не держат'
    if ($holders.Count -gt 0) { $holdersText = 'держат: ' + ($holders -join ', ') }
    Fail-BeforeStart ('прогон установки не закончен: журнал хранит начало прогона без конца, значит процесса установки больше нет, а откат сделанного живёт в памяти того процесса и после обрыва откатить его нечем. Порты стека сейчас ' + $holdersText + '. Восстановление: снять установку (uninstall-fok.ps1 без -KeepState) и поставить заново. Журнал: ' + $JournalDir)
}

# 3) Порты стека свободны до старта (полевая ошибка №6: на FOK 80/443 заняты IIS,
#    стек их не занимает). Список портов берётся из конфигурации установщика:
#    8099 ограничитель (публичный вход), 8100 мост, 4200 prefect, 4096 движок,
#    4040 локальный API ngrok.
#    Порт, занятый своей службой стека, чей шаг записан в журнале как ok, помехой
#    не считается (находка P4E по окну 1.5.22: после красной приёмки кодом 3 стек
#    живёт, свои службы держат порты, и повтор установки выходил кодом 2 на
#    собственных портах). Чужой процесс на порту по-прежнему отказ.
$portStepMap = Get-PerplServiceStepMap
foreach ($cp in @($cfg.ports_check)) {
    try {
        Assert-PerplPortFree -Port ([int]$cp) -What ('port ' + $cp) -OwnServices $portStepMap
    } catch {
        Fail-BeforeStart $_.Exception.Message
    }
}
Write-PerplJournal -Event info -Step 'bootstrap' -Data @{ ports_free = $true; ports = @($cfg.ports_check) }

# 4) Секрет моста: хранилище узла или машинная переменная среды (находка аудита
#    Н8 плюс решение владельца 30.12.2026). Хранилище — DPAPI CurrentUser, поэтому
#    секрет в нём вносится до установки и под той же учёткой, из-под которой идёт
#    установка. Второй путь — машинная переменная с тем же именем, что имя секрета:
#    её владелец задаёт один раз на узел, шаг 07 читает её и кладёт значение в
#    хранилище тем же форматом. Без этой проверки установка доходила до шага
#    туннеля, падала на отсутствии MCP_BEARER и откатывала всё сделанное, хотя
#    решение владельца нужно было раньше и стоило одного шага.
$bridgeTokenName = [string]$cfg.secrets.bridge_token
if ([string]::IsNullOrWhiteSpace($bridgeTokenName)) {
    Fail-BeforeStart 'в конфигурации установщика нет secrets.bridge_token'
}
$bridgeSecretSource = 'store'
try {
    $bridgeSecretState = Assert-PerplSecretReadable -Root $Root -Name $bridgeTokenName
} catch {
    $storeError = $_.Exception.Message
    $bridgeEnvValue = [Environment]::GetEnvironmentVariable($bridgeTokenName, 'Process')
    $bridgeEnvScope = 'Process'
    if ([string]::IsNullOrWhiteSpace($bridgeEnvValue)) {
        $bridgeEnvValue = [Environment]::GetEnvironmentVariable($bridgeTokenName, 'Machine')
        $bridgeEnvScope = 'Machine'
    }
    if ([string]::IsNullOrWhiteSpace($bridgeEnvValue)) {
        Fail-BeforeStart ('Задайте машинную переменную ' + $bridgeTokenName + ' и запустите установку заново в новой сессии; шаг 07 перенесёт значение в хранилище узла')
    }
    # Значение не печатается и в журнал не идёт: шаг 07 положит его в хранилище.
    $bridgeSecretState = ('env-' + $bridgeEnvScope)
    $bridgeSecretSource = 'environment'
}
Write-PerplJournal -Event info -Step 'bootstrap' -Data @{ bridge_secret = $bridgeTokenName; present = $true; source = $bridgeSecretSource; readability = $bridgeSecretState }

# 4b) Два внешних ключа проверяются до первого шага тем же порядком, что и секрет
#    моста: хранилище узла, затем окружение процесса, затем машинное окружение.
#    Отказ называет машинную переменную по имени: это единственный способ, которым
#    владелец передаёт значение, а шаг 07 переносит его в хранилище узла.
foreach ($extKey in @(
    @{ name = [string]$cfg.secrets.deepseek_api_key; variable = 'DEEPSEEK_API_KEY' },
    @{ name = [string]$cfg.secrets.ngrok_authtoken; variable = 'NGROK_AUTHTOKEN' }
)) {
    $extPresent = $true
    try {
        $null = Assert-PerplSecretReadable -Root $Root -Name $extKey.name
    } catch {
        $extPresent = $false
        $extValue = [Environment]::GetEnvironmentVariable($extKey.variable, 'Process')
        if ([string]::IsNullOrWhiteSpace($extValue)) {
            $extValue = [Environment]::GetEnvironmentVariable($extKey.variable, 'Machine')
        }
        if ([string]::IsNullOrWhiteSpace($extValue)) {
            Fail-BeforeStart ('Задайте машинную переменную ' + $extKey.variable + ' и запустите установку заново в новой сессии; шаг 07 перенесёт значение в хранилище узла')
        }
    }
}
Write-PerplJournal -Event info -Step 'bootstrap' -Data @{ external_secrets_checked = @('DEEPSEEK_API_KEY', 'NGROK_AUTHTOKEN', $bridgeTokenName) }

# 5) Замок служб стека (stack-services-lock.json) — справка о доноре, а не источник
#    значений: цели установки берутся из конфигурации и живых проверок, а с замком
#    только сверяются пометкой. Функции чтения лежат в stack-lock.ps1 и до этой
#    правки не вызывались ниоткуда: мёртвый код, заявленная сверка с донором не
#    работала (находка аудита второго порядка). Отсутствие помощника или файла —
#    запись info, а не отказ: справка о доноре для установки не обязательна, а
#    валить установку из-за неё значило бы менять правило «значения не выдумываются»
#    на правило «без справки не ставим». Битый или неполный файл — отказ до первого
#    шага: справка, которой нельзя верить, хуже её отсутствия.
$stackLockHelper = Join-Path $installerDir 'stack-lock.ps1'
$stackLockHelperPresent = Test-Path -LiteralPath $stackLockHelper
if ($stackLockHelperPresent) { . $stackLockHelper }
$lockCandidates = @(
    (Join-Path $installerDir 'stack-services-lock.json'),
    (Join-Path $installerDir 'installer\fok\stack-services-lock.json')
)
$stackLockPath = $null
foreach ($lc in $lockCandidates) {
    if (Test-Path -LiteralPath $lc) { $stackLockPath = $lc; break }
}
if (-not $stackLockHelperPresent) {
    Write-PerplJournal -Event info -Step 'bootstrap' -Data @{ stack_lock = 'helper_absent'; path = $stackLockHelper }
} elseif ($stackLockPath) {
    try {
        $stackLock = Read-PerplStackLock -Path $stackLockPath -RequireFields @{}
    } catch {
        Fail-BeforeStart $_.Exception.Message
    }
    Write-PerplJournal -Event info -Step 'bootstrap' -Data @{
        stack_lock = 'present'
        path = $stackLockPath
        services = @($stackLock.doc.services).Count
        ts = [string]$stackLock.doc.ts
    }
} else {
    Write-PerplJournal -Event info -Step 'bootstrap' -Data @{ stack_lock = 'absent'; candidates = $lockCandidates }
}

# --- Шаги ----------------------------------------------------------------

# Порядок фиксирован дизайном (раздел 4). Каждый файл модуля сам вызывает
# Invoke-PerplStep со своим именем и сам решает идемпотентность внутри.
$modules = @(
    'modules\00-inventory.ps1',
    'modules\01-accounts.ps1',
    'modules\02-python.ps1',
    'modules\03-node.ps1',
    'modules\04-nssm.ps1',
    'modules\05-ngrok.ps1',
    'modules\06-agentsecrets.ps1',
    'modules\07-secrets.ps1',
    # Каталог, обёртки bin и инструменты tools идут до служб: 09-engine — bin\start-opencode.cmd,
    # 09-bridge — bin\start-mcp-bridge.cmd, 10 и 11 — tools\watchdog-fok.ps1 и
    # tools\start-ngrok-fok.ps1, а рабочему потоку Prefect нужен catalog.
    'modules\12-catalog.ps1',
    'modules\08-prefect.ps1',
    'modules\09-engine.ps1',
    'modules\09-bridge.ps1',
    # Ограничитель perpl-limit встаёт после моста и до сторожей и туннеля: он
    # пересылает запросы мосту, поэтому мост должен быть жив, а туннель
    # публикует 8099 — порт ограничителя, поэтому туннель идёт последним.
    'modules\09-limit.ps1',
    'modules\10-watchdogs.ps1',
    'modules\11-tunnel.ps1',
    # Профиль узла собирается после всех служб и учёток (ему нужны их SID) и
    # до приёмки: красная приёмка оставляет стек на месте и завершает установку
    # кодом 3 без отката, а профиль — самостоятельное свидетельство узла и пишется всегда.
    'modules\13-profile.ps1',
    # Хранилище ключей узла наполняется после профиля и до приёмки (D92):
    # приёмка 8.2 спрашивает у хранилища десять имён, и без них окно не может
    # стать зелёным. Проект идёт ПЕРЕД посевом: secrets set и env читают
    # привязку проекта из .agentsecrets\project.json рабочего каталога, поэтому
    # без неё посев некуда положить, и оба шага ждут входа владельца
    # (отложенный шаг в журнале, а не красный).
    'modules\88-vault-project.ps1',
    'modules\89-vault-seed.ps1',
    'modules\90-acceptance.ps1',
    # Окно 8.2 идёт отдельным шагом после окна 8.1: тринадцать критериев
    # живых проб (чек-лист acceptance-8.2-checklist.json, ревизия 10).
    'modules\91-acceptance-82.ps1'
)

# Предполётный проход: наличие всех модулей проверяется до первого шага. Проверка
# внутри цикла ниже для этого не годится: модули до пропуска уже отработали бы,
# а Fail-BeforeStart откат не запускает, поэтому отказ оставил бы полусобранное
# состояние без отката (находка живого прогона шага 19, сценарий «отсутствие
# компонентов пакета»).
$missing = @()
foreach ($mod in $modules) {
    if (-not (Test-Path (Join-Path $installerDir $mod))) { $missing += $mod }
}
if ($missing.Count -gt 0) {
    Fail-BeforeStart ("модули не найдены: " + ($missing -join ', '))
}

Write-PerplJournal -Event run_start -Step 'install-fok'
# Конец прогона пишется только на осознанном выходе из цикла шагов: успех, откат без
# единой ошибки, красная приёмка с сохранённым стеком. Флаг нужен потому, что мягкая
# остановка — PowerShell.Stop, Ctrl+C, остановка конвейера — исполняет finally, но
# пропускает catch (D71, живая проба на настоящем PowerShell): без флага откат не
# выполнялся, а журнал говорил «прогон закончен», и следующий запуск считал шаги
# сделанными. Незаконченным остаётся прогон, у которого процесса не стало или который
# оборвали мягко, — тогда повтор отказывает именованным отказом, а не возобновляется.
$runSettled = $false
try {
    foreach ($mod in $modules) {
        $path = Join-Path $installerDir $mod
        if (-not (Test-Path $path)) {
            # Гонка между предполётным проходом и запуском: откатываем уже сделанное,
            # иначе отказ сам создаёт полусобранное состояние.
            if ((Get-PerplPendingRollbackCount) -gt 0) { Invoke-PerplRollbackAll }
            Fail-BeforeStart "модуль не найден: $mod" -Code 1
        }
        try {
            . $path
        } catch {
            # Ошибка до/внутри Invoke-PerplStep: журнал уже мог получить fail от обёртки.
            # Если нет — пишем сами и откатываем то, что зарегистрировано.
            Write-PerplJournal -Event fail -Step $mod -Data @{ error = $_.Exception.Message }
            if (Get-PerplStackKeptOnFail) {
                # Красная приёмка: отчёт записан телом шага, стек рабочий и остаётся
                # на месте. Откат здесь означал бы снос здорового стека из-за
                # свидетельства о нём, поэтому код возврата отдельный — 3.
                $runSettled = $true
                $script:PerplFailCode = 3
                throw "модуль $mod упал: $($_.Exception.Message)"
            }
            if ((Get-PerplPendingRollbackCount) -gt 0) { Invoke-PerplRollbackAll }
            # Ошибки отката обязаны дойти до оператора, а не остаться в журнале:
            # иначе упавший откат выглядит как успешный (D43, живое следствие на FOK —
            # журнал result=ok по всем шагам при .err 12314 байт).
            if ((Get-PerplRollbackFailureCount) -gt 0) {
                Write-Host ('Откат неполный: ' + (Get-PerplRollbackFailureCount) + ' откатов завершились ошибкой. Журнал: ' + $JournalDir)
            } else {
                # Откат прошёл без единой ошибки: сделанное снято, повтор безопасен.
                $runSettled = $true
            }
            $script:PerplFailCode = 1
            throw "модуль $mod упал: $($_.Exception.Message)"
        }
    }
    $runSettled = $true
} finally {
    if ($runSettled) { Write-PerplJournal -Event run_end -Step 'install-fok' }
}

# Отсутствующие необязательные значения видны в итоговом сообщении, а не только в журнале:
# молчаливый пропуск необязательного маркера не допускается. Список берётся и из
# переменных прогона, и из журнала: при возобновлении шаг 08 или 09 пропускается как
# уже зелёный, переменная пуста, а факт обязан дойти до сообщения (D64).
$absentMarkers = @(@($script:PerplOptionalMarkersAbsent) + @(Get-PerplRecordedList -Field 'absent_optional') | Where-Object { $_ } | Select-Object -Unique)
if ($absentMarkers.Count -gt 0) {
    Write-Host ('Значения, которые доставит владелец: ' + ($absentMarkers -join ', '))
}

# Ключ модели без значения: установка продолжается, но движок моделью не отвечает.
# Запись идёт в итоговое сообщение, а не только в журнал шага движка; при
# возобновлении факт читается из журнала по той же причине (D64).
if ($script:PerplEngineModelWithoutKey -or (Get-PerplRecordedEngineModelWithoutKey)) {
    Write-Host (Get-PerplEngineModelWithoutKeyText)
}

Write-PerplJournal -Event ok -Step 'install-fok.complete' -Data @{ modules = $modules.Count }
Write-Host 'Установка завершена зелёно. Журнал:' $JournalDir
# Код 0 заявляется явно, а не получается по умолчанию: загрузчик читает именно его.
exit 0
