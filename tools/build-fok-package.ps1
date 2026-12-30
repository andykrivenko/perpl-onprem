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
    @{ src = 'installer\fok\config-validate.ps1'; dst = 'config-validate.ps1' },
    @{ src = 'installer\fok\stack-lock.ps1';      dst = 'stack-lock.ps1' },
    @{ src = 'config\schema.json';  dst = 'config\schema.json' },
    @{ src = 'config\example.json'; dst = 'config\example.json' }
)
$modulesDir = Join-Path $RepoRoot 'installer\fok\modules'
if (Test-Path $modulesDir) {
    foreach ($f in Get-ChildItem $modulesDir -Filter '*.ps1') {
        $items += @{ src = "installer\fok\modules\$($f.Name)"; dst = "modules\$($f.Name)" }
    }
}
$items += @{ src = 'releases\manifest.json'; dst = 'releases\manifest.json' }

# Закреплённые зависимости едут в пакете: модуль 08 строит venv Prefect из
# requirements\prefect.txt по пути из конфигурации, и без этого каталога
# чистая установка падает на первом же шаге Prefect.
$reqDir = Join-Path $RepoRoot 'requirements'
if (-not (Test-Path $reqDir)) { throw 'нет каталога закреплённых зависимостей: requirements' }
$reqFiles = @(Get-ChildItem $reqDir -Recurse -File)
if ($reqFiles.Count -eq 0) { throw 'каталог requirements пуст - пакет без закреплённых зависимостей не собирается' }
foreach ($rf in $reqFiles) {
    $rel = $rf.FullName.Substring($reqDir.Length + 1)
    $items += @{ src = "requirements\$rel"; dst = "requirements\$rel" }
}

# Каталог задач и обёртки переносятся как есть (дизайн, раздел 3).
foreach ($f in Get-ChildItem (Join-Path $RepoRoot 'catalog') -Recurse -File) {
    $rel = $f.FullName.Substring((Join-Path $RepoRoot 'catalog').Length + 1)
    $items += @{ src = "catalog\$rel"; dst = "catalog\$rel" }
}
foreach ($f in Get-ChildItem (Join-Path $RepoRoot 'bin') -Recurse -File) {
    $rel = $f.FullName.Substring((Join-Path $RepoRoot 'bin').Length + 1)
    $items += @{ src = "bin\$rel"; dst = "bin\$rel" }
}

# Рантайм-инструменты, которые нужны узлу сразу после установки. stamp-lines.js
# и prefect-schedules.py зовут обёртки bin\start-opencode-inner.cmd и
# bin\start-prefect-schedules.cmd, без них эти службы не стартуют (находка
# аудита шага 22 Н7). Список сверяется тестом с именами из обёрток.
foreach ($t in @('watchdog-fok.ps1', 'start-ngrok-fok.ps1', 'start-ngrok-bridge-fok.ps1', 'ngrok-bridge-policy.yml.template', 'collect-versions-laptop2.ps1', 'prefect-vault.cmd.template', 'stamp-lines.js', 'prefect-schedules.py')) {
    $p = Join-Path $RepoRoot "tools\$t"
    if (Test-Path $p) { $items += @{ src = "tools\$t"; dst = "tools\$t" } }
}

# Бинарники хранилища: на FOK они ставятся из пакета, а не тянутся по манифесту
# версий. Состав и отпечатки тот же каталог снимает коллектор (agentsecrets-svc_files),
# поэтому пакет несёт их плоско: agentsecrets-svc\<имя файла>.
# Отсутствие каталога источника — не тихий пропуск, а явная пометка в протоколе:
# пакет без бинарников хранилища должен быть виден сборщику, а не потерян.
$vaultStatus = 'source-missing'
$vaultFiles = @()
if (Test-Path $VaultBin) {
    $vaultFound = @(Get-ChildItem $VaultBin -File -ErrorAction SilentlyContinue)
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
$asFiles = @(Get-ChildItem $AsServerSrc -Recurse -File)
if ($asFiles.Count -eq 0) { throw "каталог исходников API хранилища пуст: $AsServerSrc" }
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
    $asInventory += @{ name = $rel; size = $af.Length; sha256 = (Get-FileHash $af.FullName -Algorithm SHA256).Hash }
    $items += @{ src = $rel; dst = ("as-server-src\" + $rel); from = $af.FullName }
}
if ($asInventory.Count -eq 0) { throw "в каталоге исходников API хранилища нечего класть в пакет: $AsServerSrc" }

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
Write-Host ("исходники API хранилища: " + $asStatus + ", файлов " + $asInventory.Count + ", исключено " + $asSkipped.Count)
foreach ($vf in $vaultFiles) { Write-Host ("  agentsecrets-svc/" + $vf.name + " " + $vf.size + " " + $vf.sha256) }
Write-Host "лок-файл обновлён: dist\bundle.lock.json — закоммитить оба вместе"
