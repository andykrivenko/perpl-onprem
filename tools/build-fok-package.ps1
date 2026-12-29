# build-fok-package.ps1 — сборка пакета установщика FOK (dist/fok-installer-<ts>.zip
# + dist/bundle.lock.json). Запускается на машине сборки (laptop_2 или сессия
# сборки), результат коммитится в репозиторий. Бинарники вендоров в пакет не
# входят: установщик тянет их по releases/manifest.json со сверкой size+sha256.
#
# powershell -ExecutionPolicy Bypass -File tools\build-fok-package.ps1

param(
    [string]$RepoRoot = (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)),
    [string]$VaultBin = 'C:\Users\pplx_svc\.agentsecrets\bin'
)

$ErrorActionPreference = 'Stop'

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

# Каталог задач и обёртки переносятся как есть (дизайн, раздел 3).
foreach ($f in Get-ChildItem (Join-Path $RepoRoot 'catalog') -Recurse -File) {
    $rel = $f.FullName.Substring((Join-Path $RepoRoot 'catalog').Length + 1)
    $items += @{ src = "catalog\$rel"; dst = "catalog\$rel" }
}
foreach ($f in Get-ChildItem (Join-Path $RepoRoot 'bin') -Recurse -File) {
    $rel = $f.FullName.Substring((Join-Path $RepoRoot 'bin').Length + 1)
    $items += @{ src = "bin\$rel"; dst = "bin\$rel" }
}

# Рантайм-инструменты, которые нужны узлу сразу после установки.
foreach ($t in @('watchdog-fok.ps1', 'start-ngrok-fok.ps1', 'collect-versions-laptop2.ps1')) {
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
        files = @($vaultFiles)
    }
    $inventory | ConvertTo-Json -Depth 4 | Set-Content -Path (Join-Path $invDir 'files.json') -Encoding UTF8
    Write-Host ("опись бинарников хранилища: agentsecrets-svc\\files.json, файлов " + $vaultFiles.Count)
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
}
$lock | ConvertTo-Json | Set-Content -Path (Join-Path $dist 'bundle.lock.json') -Encoding UTF8

Remove-Item $staging -Recurse -Force
Write-Host "пакет собран: $bundlePath"
Write-Host ("бинарники хранилища: " + $vaultStatus + ", файлов " + $vaultFiles.Count)
foreach ($vf in $vaultFiles) { Write-Host ("  agentsecrets-svc/" + $vf.name + " " + $vf.size + " " + $vf.sha256) }
Write-Host "лок-файл обновлён: dist\bundle.lock.json — закоммитить оба вместе"
