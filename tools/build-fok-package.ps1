# build-fok-package.ps1 — сборка пакета установщика FOK (dist/fok-installer-<ts>.zip
# + dist/bundle.lock.json). Запускается на машине сборки (laptop_2 или сессия
# сборки), результат коммитится в репозиторий. Бинарники хранилища в пакет
# входят: они едут плоским каталогом agentsecrets-svc с описью files.json, где
# размер и отпечаток каждого файла. Исходники API хранилища едут так же
# обязательным носителем в as-server-src. Остальные компоненты вендоров —
# python, node, nssm, opencode, agentsecrets-cli, keychain-auth, prefect, ngrok,
# pgsql — в пакет не входят: установщик тянет их по releases/manifest.json со
# сверкой size+sha256.
#
# powershell -ExecutionPolicy Bypass -File tools\build-fok-package.ps1

param(
    [string]$RepoRoot = (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)),
    [string]$VaultBin = 'C:\Users\pplx_svc\.agentsecrets\bin',
    [string]$AsServerSrc = 'C:\Perpl_onprem\releases\as-server-src',
    [string]$OpaqueSidecar = 'C:\Perpl_onprem\bin\opaque-sidecar.exe',
    [string]$ServicesLock = ''
)

$ErrorActionPreference = 'Stop'

# git дочернего процесса: живой отказ 30.12.2026 на laptop_2 — сборка упала с
# CommandNotFoundException, потому что powershell -File стартует в окружении без
# git в PATH, а сам git лежит в C:\Perpl_onprem\tools\git\cmd. Сначала ищем в
# PATH, затем запасной путь машины сборки; если git нет ни там, ни там, отказ
# остаётся отказом с именем инструмента, а не тихим продолжением сборки.
$gitExe = 'git'
if (-not (Get-Command 'git' -ErrorAction SilentlyContinue)) {
    $gitFallback = 'C:\Perpl_onprem\tools\git\cmd\git.exe'
    if (Test-Path -LiteralPath $gitFallback) { $gitExe = $gitFallback }
}

# Н6: состав пакета берётся по git ls-files, а не обходом каталогов. Обход
# подхватывает любой мусор в рабочем каталоге (живой случай 30.12: лишний
# uninstall-fok.ps1 в modules после копирования) и молча теряет файл, которого
# в обходе нет. Индекс git — первоисточник состава, а запрет грязного дерева
# ниже не даёт собрать пакет из правленого дерева: иначе ZIP и HEAD расходятся,
# и это ровно находка Н6.
function Invoke-PerplGit {
    param([Parameter(Mandatory=$true)][string[]]$GitArgs)
    $out = & $gitExe -C $RepoRoot @GitArgs 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw ("git " + ($GitArgs -join ' ') + " завершился с кодом " + $LASTEXITCODE + ": " + (($out | ForEach-Object { $_.ToString() }) -join ' '))
    }
    $out | ForEach-Object { $_.ToString() } | Where-Object { $_ -ne '' }
}

# П36: состав пакета не зависит от платформы. Get-ChildItem без -Force не
# перечисляет файлы, помеченные скрытыми: в PowerShell для Linux это все имена с
# точки в начале, в Windows — файлы с атрибутом Hidden. Живой случай 30.12.2026:
# сборка на Linux положила в пакет 567 файлов исходников API хранилища вместо 574
# и смолчала, а скрытыми оказались .dockerignore, .env.example, .gitignore и
# .vercelignore. Поэтому перечисление с -Force и без обязано совпадать, а
# расхождение — отказ сборки с именами файлов, а не другой состав пакета.
function Get-PackageCompositionFiles {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [switch]$Recurse
    )
    $withForce = @(Get-ChildItem -LiteralPath $Path -File -Force -Recurse:$Recurse -ErrorAction SilentlyContinue)
    $plain = @(Get-ChildItem -LiteralPath $Path -File -Recurse:$Recurse -ErrorAction SilentlyContinue)
    $missing = @($withForce | Where-Object { $plain.FullName -notcontains $_.FullName })
    if ($missing.Count -gt 0) {
        $names = @($missing | ForEach-Object { $_.FullName.Substring($Path.Length + 1) } | Sort-Object)
        throw ("перечисление состава пакета расходится: " + $Path + ": скрытые файлы " + ($names -join ', ') + " - пакет на этой платформе получил бы другой состав. Сборка остановлена.")
    }
    return $withForce
}

$sourceCommit = @(Invoke-PerplGit @('rev-parse', 'HEAD'))[0]
# Артефакты предыдущей сборки в dist — не правка исходников: проверка
# воспроизводимости в CI собирает пакет дважды в одном дереве, и второй запуск
# упирался в собственный замок и ZIP первой сборки (живой отказ 30.12:
# "изменения:  M dist/bundle.lock.json; ?? dist/fok-installer-20261230013405.zip").
# Поэтому dist из проверки чистоты исключён: пакет несёт только файлы
# репозитория, и они обязаны совпадать с HEAD без исключений.
$dirtyLines = @(Invoke-PerplGit @('status', '--porcelain'))
$sourceDirty = @($dirtyLines | Where-Object {
    $p = $_.Substring(3)
    if ($p -match ' -> ') { $p = ($p -split ' -> ')[-1] }
    ($p -replace '\\', '/') -notlike 'dist/*'
})
if ($sourceDirty.Count -gt 0) {
    throw ("сборка из грязного дерева запрещена: пакет обязан совпадать с HEAD, изменения: " + ($sourceDirty -join '; '))
}
$trackedFiles = @(Invoke-PerplGit @('ls-files'))

# Запись в JSON обязана быть воспроизводимой: ConvertTo-Json перебирает ключи
# обычной хеш-таблицы в порядке хеш-корзин, а он в .NET разный в разных
# процессах. Живой прогон 30.12 дал три разных отпечатка одного и того же JSON
# из пяти запусков, поэтому пакет расходился по байтам при неизменном
# содержимом. Перед записью строки описей переводятся в таблицы с постоянным
# порядком ключей по ординалу; набор полей сохраняется полностью.
function ConvertTo-StableRows($rows) {
    $out = @()
    foreach ($row in @($rows)) {
        $keys = [string[]]@($row.Keys)
        [array]::Sort($keys, [System.StringComparer]::Ordinal)
        $stable = [ordered]@{}
        foreach ($key in $keys) { $stable[$key] = $row[$key] }
        $out += $stable
    }
    , $out
}

$staging = Join-Path $RepoRoot 'dist\staging'
$dist = Join-Path $RepoRoot 'dist'
if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item -ItemType Directory -Path $staging -Force | Out-Null

# Состав пакета: оркестратор, валидатор конфигурации, общий слой, модули, манифест
# версий и целевая конфигурация: без неё установщик не пройдёт проверку до первого шага.
$items = @(
    @{ src = 'installer\fok\install-fok.ps1';   dst = 'install-fok.ps1' },
    @{ src = 'installer\fok\common.psm1';       dst = 'common.psm1' },
    @{ src = 'installer\fok\uninstall-fok.ps1'; dst = 'uninstall-fok.ps1' },
    # Запускатор в пакет не едет: run-bootstrap.cmd зовёт bootstrap-fok.ps1,
    # которого в пакете нет (он лежит в репозитории), и получался круг — загрузчик
    # скачивает пакет с GitHub, а пакет зовёт файл, доступный только из
    # репозитория. Находка P4E 30.12.2026 (пункт 5). Точка входа — загрузчик из
    # репозитория или сети, он же собирает пакет; запускатор остаётся в
    # репозитории рядом с ним, для узлов с запретом .ps1 по двойному щелчку.
    @{ src = 'installer\fok\config-validate.ps1'; dst = 'config-validate.ps1' },
    @{ src = 'installer\fok\stack-lock.ps1';      dst = 'stack-lock.ps1' },
    # Замок служб стека — справка о доноре (laptop_2). Едет в пакет, потому что
    # сверка с донором возможна только там, где файл есть: без него и предусловие
    # установщика, и приёмка 8.2 видели бы «замок отсутствует» на каждом узле.
    # Источник значений — конфигурация установщика, замок только сверяется.
    @{ src = 'installer\fok\stack-services-lock.json'; dst = 'stack-services-lock.json' },
    # Целевая конфигурация движка в пакете: шаг 09-engine кладёт её в config узла
    # как opencode.jsonc, если файла ещё нет. Без файла в пакете шаг обязан
    # остановиться, поэтому конфигурация едет вместе с установщиком. Источник —
    # шаблон репозитория bootstrap\opencode.config.template.jsonc с запретом shell.
    @{ src = 'bootstrap\opencode.config.template.jsonc'; dst = 'config\opencode.jsonc' },
    @{ src = 'config\schema.json';  dst = 'config\schema.json' },
    @{ src = 'config\example.json'; dst = 'config\example.json' },
    # Параметры ограничителя: модуль 09-limit при первом создании состояния
    # кладёт baseline.json из этого файла и останавливает шаг, если файла нет.
    # Пакет без него роняет чистую установку на FOK — живой дефект, найденный
    # архитектором 30.12.2026: 09-limit.ps1 требует config\limit-params.example.json,
    # а в описи пакета из config были только schema.json и example.json.
    @{ src = 'config\limit-params.example.json'; dst = 'config\limit-params.example.json' },
    # Правила доступа ограничителя: модуль 09-limit кладёт файл из этого образца
    # при первом создании состояния. Отказ по умолчанию (fail-closed) от 30.12.2026
    # делает пропажу файла отказом всех вызовов, поэтому образец обязан ехать в
    # пакете: без него чистая установка либо падает на шаге, либо оставляет
    # ограничитель без файла правил. Режим образца — наблюдение (mode none).
    @{ src = 'config\limit-policy.example.json'; dst = 'config\limit-policy.example.json' },
    # Манифест сторожа ограничителя: поток perpl-limiter-watchdog отказывает
    # цикл без манифеста, поэтому модуль 09-limit кладёт его из этого образца.
    # В образце восстановление выключено: право на возврат включается владельцем
    # после живой пробы последней рабочей копии.
    @{ src = 'config\limiter-watchdog-manifest.example.json'; dst = 'config\limiter-watchdog-manifest.example.json' },
    # Манифест развёртываний едет в корне пакета: шаг регистрации служб зовёт
    # prefect deploy --all из каталога установки, и без манифеста на узле
    # регистрировать нечего. До этой правки prefect.yaml в пакет не попадал,
    # поэтому на чистой машине список развёртываний был пустым.
    @{ src = 'prefect.yaml'; dst = 'prefect.yaml' }
)
# Модули: только файлы индекса git (Н6), по одному на .ps1.
$modulePrefix = 'installer/fok/modules/'
foreach ($rel in @($trackedFiles | Where-Object { $_.StartsWith($modulePrefix) })) {
    $name = $rel.Substring($modulePrefix.Length)
    if ($name -notlike '*.ps1') { continue }
    $items += @{ src = "installer\fok\modules\$name"; dst = "modules\$name" }
}
$items += @{ src = 'releases\manifest.json'; dst = 'releases\manifest.json' }

# Закреплённые зависимости едут в пакете: модуль 08 строит venv Prefect из
# requirements\prefect.txt по пути из конфигурации, и без этого каталога
# чистая установка падает на первом же шаге Prefect.
$reqDir = Join-Path $RepoRoot 'requirements'
if (-not (Test-Path $reqDir)) { throw 'нет каталога закреплённых зависимостей: requirements' }
$reqPrefix = 'requirements/'
$reqFiles = @($trackedFiles | Where-Object { $_.StartsWith($reqPrefix) })
if ($reqFiles.Count -eq 0) { throw 'каталог requirements пуст - пакет без закреплённых зависимостей не собирается' }
foreach ($p in $reqFiles) {
    $rel = $p.Substring($reqPrefix.Length) -replace '/', '\'
    $items += @{ src = "requirements\$rel"; dst = "requirements\$rel" }
}

# Разделение потоков на ядерные и локальные — машинный артефакт сборки
# (дополнение архитектора 30.12.2026 к задаче М). Локальные потоки обслуживают
# роль laptop_2 как узла-донора и разработки и в пакет площадки не идут.
# Неразделённый поток — отказ сборки, а не тихий пропуск: иначе новый локальный
# поток уедет на площадку по умолчанию, никем не замеченный.
$coreFlowsPath = Join-Path $RepoRoot 'build\fok-core-flows.json'
if (-not (Test-Path $coreFlowsPath)) { throw "нет артефакта разделения потоков: $coreFlowsPath" }
$coreDoc = Get-Content -LiteralPath $coreFlowsPath -Raw | ConvertFrom-Json
$coreCatalog = @($coreDoc.core_catalog)
$localCatalog = @($coreDoc.local_catalog)
if ($coreCatalog.Count -eq 0) { throw 'артефакт разделения потоков пуст: build\fok-core-flows.json' }
$catalogDirs = @($trackedFiles | Where-Object { $_.StartsWith('catalog/') } | ForEach-Object { ($_.Substring(8) -split '/')[0] } | Sort-Object -Unique)
$unclassified = @($catalogDirs | Where-Object { ($coreCatalog -notcontains $_) -and ($localCatalog -notcontains $_) })
if ($unclassified.Count -gt 0) { throw ("поток не разделён на ядерный и локальный: " + ($unclassified -join ', ')) }
$missingCore = @($coreCatalog | Where-Object { $catalogDirs -notcontains $_ })
if ($missingCore.Count -gt 0) { throw ("артефакт называет ядерным отсутствующий поток: " + ($missingCore -join ', ')) }

# Каталог задач и обёртки переносятся как есть (дизайн, раздел 3). Состав — по
# индексу git (Н6): посторонний файл в рабочем каталоге в пакет не попадёт.
foreach ($group in @(@{ prefix = 'catalog/'; dst = 'catalog' }, @{ prefix = 'bin/'; dst = 'bin' })) {
    $groupFiles = @($trackedFiles | Where-Object { $_.StartsWith($group.prefix) })
    if ($groupFiles.Count -eq 0) { throw ("каталог пуст в индексе git: " + $group.prefix) }
    foreach ($rel in $groupFiles) {
        $inner = $rel.Substring($group.prefix.Length) -replace '/', '\'
        if ($group.prefix -eq 'catalog/') {
            $top = $inner.Split([char]92)[0]
            if ($coreCatalog -notcontains $top) { continue }
        }
        $items += @{ src = "$($group.dst)\$inner"; dst = "$($group.dst)\$inner" }
    }
}

# Рантайм-инструменты, которые нужны узлу сразу после установки. stamp-lines.js
# и prefect-schedules.py зовут обёртки bin\start-opencode-inner.cmd и
# bin\start-prefect-schedules.cmd, без них эти службы не стартуют (находка
# аудита шага 22 Н7). Список сверяется тестом с именами из обёрток.
# Инструмент, которого нет в индексе git или нет на диске, — отказ сборки, а не
# тихий пропуск: Н7 показал, чем кончается молчание списка.
# Ограничитель едет связкой: mcp-limit.js подключает соседние модули через
# require('./...'), и без них служба perpl-limit не запускается. Живой дефект
# 30.12.2026: пакет нёс один tools\mcp-limit.js, а семь модулей связки в описи
# отсутствовали, поэтому шаг 09-limit на чистой машине не поднимал службу.
# Состав связки сверяется тестом по графу require, а не по памяти списка.
$limiterTools = @('mcp-limit.js', 'bridge-plugin.js', 'bridge-policy.js', 'delivery-fields.js', 'delivery-attempts.js', 'plugin-guard.js', 'plugin-thread.js', 'session-map.js')
foreach ($t in @('watchdog-fok.ps1', 'start-ngrok-fok.ps1', 'start-ngrok-bridge-fok.ps1', 'ngrok-bridge-policy.yml.template', 'collect-versions-laptop2.ps1', 'prefect-vault.cmd.template', 'stamp-lines.js', 'prefect-schedules.py', 'prefect-deployments.py', 'prefect-db-schema.py') + $limiterTools) {
    if ($trackedFiles -notcontains "tools/$t") { throw "инструмент пакета не под контролем git: tools\$t" }
    $p = Join-Path $RepoRoot "tools\$t"
    if (-not (Test-Path $p)) { throw "нет инструмента пакета: tools\$t" }
    $items += @{ src = "tools\$t"; dst = "tools\$t" }
}

# Бинарники хранилища: на FOK они ставятся из пакета, а не тянутся по манифесту
# версий. Состав и отпечатки тот же каталог снимает коллектор (agentsecrets-svc_files),
# поэтому пакет несёт их плоско: agentsecrets-svc\<имя файла>.
# Отсутствие каталога источника — не тихий пропуск, а явная пометка в протоколе:
# пакет без бинарников хранилища должен быть виден сборщику, а не потерян.
$vaultStatus = 'source-missing'
$vaultFiles = @()
if (Test-Path $VaultBin) {
    $vaultFound = @(Get-PackageCompositionFiles -Path $VaultBin)
    if ($vaultFound.Count -eq 0) {
        $vaultStatus = 'source-empty'
        Write-Host ("ВНИМАНИЕ: каталог бинарников хранилища пуст: " + $VaultBin + " - пакет собран БЕЗ бинарников хранилища")
    } else {
        $vaultStatus = 'included'
        foreach ($vf in $vaultFound) {
            $vaultFiles += @{ name = $vf.Name; size = $vf.Length; sha256 = (Get-FileHash $vf.FullName -Algorithm SHA256).Hash }
            $items += @{ src = ("agentsecrets-svc\" + $vf.Name); dst = ("agentsecrets-svc\" + $vf.Name); from = $vf.FullName }
        }
    }
} else {
    Write-Host ("ВНИМАНИЕ: каталог бинарников хранилища не найден: " + $VaultBin + " - пакет собран БЕЗ бинарников хранилища, модулю 06 ставить нечего")
}

# opaque-sidecar.exe — закреплённый бинарник вендора из живого стека. В каталоге
# бинарников хранилища его нет, а без него модуль 06 останавливает свежую
# установку: служба AgentSecretsOpaque без своего бинарника не ставится.
# Источник по умолчанию — bin живого стека на машине сборки; размер и sha256
# сверяются с замком служб стека (stack-services-lock.json) ДО копирования.
# Отсутствие источника и расхождение отпечатка — ошибка сборки, а не
# предупреждение. Файл едет тем же механизмом, что и бинарники хранилища:
# плоский каталог agentsecrets-svc рядом с описью files.json, по которой модуль
# 06 сверяет файл и кладёт его в bin стека, откуда его запускает модуль 07.
$opaqueName = 'opaque-sidecar.exe'
$lockPath = $ServicesLock
if ([string]::IsNullOrWhiteSpace($lockPath)) { $lockPath = Join-Path $RepoRoot 'installer\fok\stack-services-lock.json' }
if (-not (Test-Path -LiteralPath $lockPath)) { throw "нет замка служб стека: $lockPath" }
$lockDoc = Get-Content -LiteralPath $lockPath -Raw | ConvertFrom-Json
$lockEntry = $null
foreach ($b in @($lockDoc.bin_files)) {
    if ([string]$b.name -eq $opaqueName) { $lockEntry = $b }
}
if (-not $lockEntry) { throw "в замке служб стека нет записи $opaqueName : $lockPath" }
if (-not (Test-Path -LiteralPath $OpaqueSidecar)) {
    throw "нет бинарника $opaqueName : $OpaqueSidecar - без него модуль 06 останавливает свежую установку"
}
$opaqueSize = (Get-Item -LiteralPath $OpaqueSidecar).Length
$opaqueHash = (Get-FileHash -LiteralPath $OpaqueSidecar -Algorithm SHA256).Hash
$wantSize = [long]$lockEntry.size
$wantHash = ([string]$lockEntry.sha256).ToUpper()
if ($opaqueSize -ne $wantSize -or $opaqueHash -ne $wantHash) {
    throw ("$opaqueName не совпадает с замком служб стека: размер " + $opaqueSize + " против " + $wantSize + ", sha256 " + $opaqueHash + " против " + $wantHash + ". Сборка остановлена до копирования.")
}
$vaultFiles += @{ name = $opaqueName; size = $opaqueSize; sha256 = $opaqueHash; origin = $OpaqueSidecar }
$items += @{ src = ("agentsecrets-svc\" + $opaqueName); dst = ("agentsecrets-svc\" + $opaqueName); from = $OpaqueSidecar }
$opaqueStatus = 'included'
Write-Host ("бинарник opaque-sidecar.exe сверен с замком служб стека: " + $opaqueSize + " " + $opaqueHash)

# Исходники API хранилища — обязательный носитель пакета (дизайн, раздел 4,
# пункт 6): venv непереносим между путями, поэтому модуль 07 строит его на узле
# из этих исходников. Дерево едет рядом с описью as-server-src\files.json.
# Секреты в пакет не попадают: файлы .env исключаются, а служебные каталоги
# сборки не копируются. Каталог журналов logs тоже не копируется: живой журнал
# службы — изменяемый файл узла, а не исходник, и django держит свой журнал с
# режимом совместного доступа, который Get-FileHash не проходит (прогон
# 29.12.2026 остановился на logs\\django.log). Исключение видно в протоколе
# сборки и в bundle.lock.json полем as_server_src_skipped, а не молчит.
$asStatus = 'included'
$asInventory = @()
$asSkipped = @()
if (-not (Test-Path $AsServerSrc)) { throw "нет каталога исходников API хранилища: $AsServerSrc" }
$asFiles = @(Get-PackageCompositionFiles -Path $AsServerSrc -Recurse)
if ($asFiles.Count -eq 0) { throw "каталог исходников API хранилища пуст: $AsServerSrc" }
$asEnumerated = $asFiles.Count
foreach ($af in $asFiles) {
    $rel = $af.FullName.Substring($AsServerSrc.Length + 1)
    if ($rel -match '(^|[\\/])(__pycache__|\.venv|venv|node_modules|\.git|logs)([\\/]|$)') {
        $asSkipped += $rel
        continue
    }
    if ($af.Name -match '^\.env($|\.)' -and $af.Name -ne '.env.example') {
        $asSkipped += $rel
        continue
    }
    # Чужие идентификаторы проекта в пакет не едут: .agentsecrets/project.json и
    # .vercel/repo.json принадлежат чужой рабочей области, а не стеку, и в
    # исходниках API хранилища оказались случайно. Находка P4E 30.12.2026.
    if ($rel -match '(^|[\\/])(\.agentsecrets|\.vercel)([\\/]|$)') {
        $asSkipped += $rel
        continue
    }
    $asInventory += @{ name = $rel; size = $af.Length; sha256 = (Get-FileHash $af.FullName -Algorithm SHA256).Hash }
    $items += @{ src = $rel; dst = ("as-server-src\" + $rel); from = $af.FullName }
}
if ($asInventory.Count -eq 0) { throw "в каталоге исходников API хранилища нечего класть в пакет: $AsServerSrc" }
# Три числа состава (П36): перечислено, отгружено, исключено. Лок обязан нести
# все три, иначе по нему нельзя отличить платформенную потерю файлов от
# намеренного исключения: у прежнего лока было только «файлов» и «исключено».
$asShipped = $asInventory.Count
$asExcluded = $asSkipped.Count

# Происхождение дерева upstream (находка досье шага 22, пункт 8): снимок едет из
# живого узла, и в описи пакета было только as_server_src_source, то есть путь на
# узле. По такой описи нельзя сказать, что это за проект и какой upstream-коммит
# в нём лежит, а отпечатки файлов доказывают лишь неизменность после съёмки.
# Поэтому в лок пишется то происхождение, которое видно в самом снимке: корневые
# каталоги и git-метаданные с коммитом, если они есть. Чего в снимке нет, то
# названо отсутствующим: коммит не выдумывается.
$asTopDirs = @(Get-ChildItem -LiteralPath $AsServerSrc -Directory -Force | ForEach-Object { $_.Name } | Sort-Object)
$asGitRoot = ''
$asCands = @($AsServerSrc)
foreach ($d in $asTopDirs) { $asCands += (Join-Path $AsServerSrc $d) }
foreach ($cand in $asCands) {
    if (Test-Path -LiteralPath (Join-Path $cand '.git')) { $asGitRoot = $cand; break }
}
# Имя проекта upstream берётся из первого заголовка README снимка: это то, чем
# дерево себя называет. Нет README или заголовка — поле пустое, а не выдумано.
$asUpstreamProject = ''
foreach ($cand in $asCands) {
    $readme = Join-Path $cand 'README.md'
    if (Test-Path -LiteralPath $readme) {
        $firstLine = [string](Get-Content -LiteralPath $readme -TotalCount 1)
        if ($firstLine -match '^#\s*(.+)$') { $asUpstreamProject = $Matches[1].Trim() }
        break
    }
}
$asUpstreamCommit = ''
$asUpstreamNote = 'git-метаданных в снимке нет: upstream-коммит не зафиксирован, снимок снят с живого узла'
if ($asGitRoot) {
    $gitOut = & git -C $asGitRoot rev-parse HEAD 2>$null
    if ($LASTEXITCODE -eq 0 -and $gitOut) {
        $asUpstreamCommit = ([string]$gitOut).Trim()
        $asUpstreamNote = 'коммит прочитан из git-метаданных снимка'
    } else {
        $asUpstreamNote = 'каталог .git в снимке есть, но коммит не прочитан'
    }
}

# Н6: каждый исходник из репозитория обязан быть в индексе git. Иначе в пакет
# уедет файл, которого нет в HEAD, и сверка ZIP с HEAD на воротах станет ложной.
foreach ($it in $items) {
    if ($it.from) { continue }
    $gitPath = $it.src -replace '\\', '/'
    if ($trackedFiles -notcontains $gitPath) { throw ("исходник пакета не под контролем git: " + $gitPath) }
}

foreach ($it in $items) {
    if ($it.from) { $srcPath = $it.from } else { $srcPath = Join-Path $RepoRoot $it.src }
    if (-not (Test-Path $srcPath)) { throw "нет исходника: $($it.src)" }
    $dstPath = Join-Path $staging $it.dst
    New-Item -ItemType Directory -Path (Split-Path $dstPath) -Force | Out-Null
    Copy-Item $srcPath $dstPath -Force
}

# Опись бинарников хранилища едет ВНУТРИ пакета рядом с самими файлами: на узле
# dist\bundle.lock.json нет, а проверять отпечатки при установке надо. Опись
# пишется из тех же файлов, что и копируются, поэтому расхождение возможно
# только при порче уже собранного пакета. Без файлов опись не пишется: пакет
# без бинарников хранилища виден модулю 06 по отсутствию описи и падает громко.
if ($vaultFiles.Count -gt 0) {
    $invDir = Join-Path $staging 'agentsecrets-svc'
    New-Item -ItemType Directory -Path $invDir -Force | Out-Null
    $inventory = [ordered]@{
        generated_by = 'tools/build-fok-package.ps1'
        source = $VaultBin
        opaque_sidecar_source = $OpaqueSidecar
        files = @($vaultFiles)
    }
    $inventory['files'] = ConvertTo-StableRows $vaultFiles
    $inventory | ConvertTo-Json -Depth 4 | Set-Content -Path (Join-Path $invDir 'files.json') -Encoding UTF8
    Write-Host ("опись бинарников хранилища: agentsecrets-svc\\files.json, файлов " + $vaultFiles.Count)
}

if ($asInventory.Count -gt 0) {
    $asInvDir = Join-Path $staging 'as-server-src'
    New-Item -ItemType Directory -Path $asInvDir -Force | Out-Null
    $asInv = [ordered]@{
        generated_by = 'tools/build-fok-package.ps1'
        source = $AsServerSrc
        files = @($asInventory)
    }
    $asInv['files'] = ConvertTo-StableRows $asInventory
    $asInv | ConvertTo-Json -Depth 4 | Set-Content -Path (Join-Path $asInvDir 'files.json') -Encoding UTF8
    Write-Host ("опись исходников API хранилища: as-server-src\\files.json, файлов " + $asInventory.Count)
    if ($asSkipped.Count -gt 0) { Write-Host ("исключено из дерева исходников: " + ($asSkipped -join ', ')) }
}

# Н6: опись пакета с парами src→dst по файлам репозитория. Ворота CI читают её
# из ZIP и сверяют каждый файл с git show HEAD:src, поэтому устаревший пакет
# (живой случай: ZIP от 29.12 против HEAD) больше не может сойти за HEAD.
# Вендорские носители сюда не входят: у них свои files.json с отпечатками.
$pkgFiles = @()
foreach ($it in $items) {
    if ($it.from) { continue }
    $staged = Join-Path $staging $it.dst
    $pkgFiles += @{
        src = ($it.src -replace '\\', '/')
        dst = ($it.dst -replace '\\', '/')
        size = (Get-Item $staged).Length
        sha256 = (Get-FileHash $staged -Algorithm SHA256).Hash
    }
}
$pkgInv = [ordered]@{
    generated_by = 'tools/build-fok-package.ps1'
    source_commit = $sourceCommit
    worktree_clean = $true
    files = @($pkgFiles)
}
$pkgInv['files'] = ConvertTo-StableRows $pkgFiles
$pkgInv | ConvertTo-Json -Depth 4 | Set-Content -Path (Join-Path $staging 'files.json') -Encoding UTF8
Write-Host ("опись пакета: files.json, файлов репозитория " + $pkgFiles.Count + ", источник HEAD " + $sourceCommit)

# Манифест должен быть залочен: в пакет не уезжает недозаполненный.
$m = Get-Content (Join-Path $staging 'releases\manifest.json') -Raw | ConvertFrom-Json
$pending = @()
foreach ($name in $m.entries.PSObject.Properties.Name) {
    $e = $m.entries.$name
    $st = $null
    if ($e.PSObject.Properties['version_status']) { $st = $e.version_status }
    if ($st -ne 'locked') { $pending += "$name(status=$st)" }
}
if ($pending.Count -gt 0) { throw "манифест не залочен: $($pending -join ', ')" }

# Пакет обязан воспроизводиться побайтово: Compress-Archive пишет время файла в
# заголовок записи и в центральный каталог, поэтому один и тот же набор файлов
# без фиксации даёт разные байты при равном размере. Дата одна на всё дерево,
# меняется только заголовок, содержимое файлов не трогается.
$zipStamp = [datetime]::new(2000, 1, 1, 0, 0, 0, [System.DateTimeKind]::Utc)
foreach ($entry in @(Get-ChildItem $staging -Recurse -Force | Sort-Object FullName -Descending)) {
    $entry.LastWriteTimeUtc = $zipStamp
}
(Get-Item $staging).LastWriteTimeUtc = $zipStamp

$stamp = Get-Date -Format 'yyyyMMddHHmmss'
$bundleName = "fok-installer-$stamp.zip"
$bundlePath = Join-Path $dist $bundleName
if (Test-Path $bundlePath) { Remove-Item $bundlePath -Force }
Compress-Archive -Path (Join-Path $staging '*') -DestinationPath $bundlePath

$lock = [ordered]@{
    bundle_file = $bundleName
    ts = (Get-Date).ToUniversalTime().ToString('o')
    source_commit = $sourceCommit
    worktree_clean = $true
    size_bytes = (Get-Item $bundlePath).Length
    sha256 = (Get-FileHash -Path $bundlePath -Algorithm SHA256).Hash
    manifest_locked = $true
    agentsecrets_svc_status = $vaultStatus
    agentsecrets_svc_source = $VaultBin
    agentsecrets_svc_files = @($vaultFiles)
    opaque_sidecar_status = $opaqueStatus
    opaque_sidecar_source = $OpaqueSidecar
    opaque_sidecar_size = $opaqueSize
    opaque_sidecar_sha256 = $opaqueHash
    as_server_src_status = $asStatus
    as_server_src_source = $AsServerSrc
    as_server_src_origin = 'live-node-snapshot'
    as_server_src_top_dirs = @($asTopDirs)
    as_server_src_git_root = $asGitRoot
    as_server_src_upstream_project = $asUpstreamProject
    as_server_src_upstream_commit = $asUpstreamCommit
    as_server_src_upstream_note = $asUpstreamNote
    as_server_src_enumerated = $asEnumerated
    as_server_src_shipped = $asShipped
    as_server_src_excluded = $asExcluded
    as_server_src_files = @($asInventory)
    as_server_src_skipped = @($asSkipped)
}
$lock['agentsecrets_svc_files'] = ConvertTo-StableRows $vaultFiles
$lock['as_server_src_files'] = ConvertTo-StableRows $asInventory
$lock | ConvertTo-Json | Set-Content -Path (Join-Path $dist 'bundle.lock.json') -Encoding UTF8

Remove-Item $staging -Recurse -Force
Write-Host "пакет собран: $bundlePath"
Write-Host ("бинарники хранилища: " + $vaultStatus + ", файлов " + $vaultFiles.Count)
Write-Host ("opaque-sidecar.exe: " + $opaqueStatus + ", " + $opaqueSize + " " + $opaqueHash)
Write-Host ("исходники API хранилища: " + $asStatus + ", перечислено " + $asEnumerated + ", отгружено " + $asShipped + ", исключено " + $asExcluded)
Write-Host ("происхождение исходников API хранилища: проект " + $asUpstreamProject + ", " + $asUpstreamNote + ", коммит " + $asUpstreamCommit)
foreach ($vf in $vaultFiles) { Write-Host ("  agentsecrets-svc/" + $vf.name + " " + $vf.size + " " + $vf.sha256) }
Write-Host ("источник пакета: HEAD " + $sourceCommit + ", дерево исходников чистое")
Write-Host "лок-файл обновлён: dist\bundle.lock.json — закоммитить оба вместе"
