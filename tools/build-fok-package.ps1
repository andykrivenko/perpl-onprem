# build-fok-package.ps1 — сборка пакета установщика FOK (dist/fok-installer-<ts>.zip
# + dist/bundle.lock.json). Запускается на машине сборки (laptop_2 или сессия
# сборки), результат коммитится в репозиторий. Бинарники вендоров в пакет не
# входят: установщик тянет их по releases/manifest.json со сверкой size+sha256.
#
# powershell -ExecutionPolicy Bypass -File tools\build-fok-package.ps1

param(
    [string]$RepoRoot = (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path))
)

$ErrorActionPreference = 'Stop'

$staging = Join-Path $RepoRoot 'dist\staging'
$dist = Join-Path $RepoRoot 'dist'
if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item -ItemType Directory -Path $staging -Force | Out-Null

# Состав пакета: оркестратор, общий слой, модули, манифест версий.
$items = @(
    @{ src = 'installer\fok\install-fok.ps1';   dst = 'install-fok.ps1' },
    @{ src = 'installer\fok\common.psm1';       dst = 'common.psm1' },
    @{ src = 'installer\fok\uninstall-fok.ps1'; dst = 'uninstall-fok.ps1' }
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

foreach ($it in $items) {
    $srcPath = Join-Path $RepoRoot $it.src
    if (-not (Test-Path $srcPath)) { throw "нет исходника: $($it.src)" }
    $dstPath = Join-Path $staging $it.dst
    New-Item -ItemType Directory -Path (Split-Path $dstPath) -Force | Out-Null
    Copy-Item $srcPath $dstPath -Force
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
}
$lock | ConvertTo-Json | Set-Content -Path (Join-Path $dist 'bundle.lock.json') -Encoding UTF8

Remove-Item $staging -Recurse -Force
Write-Host "пакет собран: $bundlePath"
Write-Host "лок-файл обновлён: dist\bundle.lock.json — закоммитить оба вместе"
