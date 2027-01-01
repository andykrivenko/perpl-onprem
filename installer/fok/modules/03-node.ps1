# 03-node.ps1 — Node.js v22.24.0-win-x64, распаковка в releases\node (паритет с
# laptop_2: releases\node\node-v22.24.0-win-x64\node.exe). Без инсталлятора,
# только распаковка zip и живая проверка версии. Замена: прежняя версия
# уходит в state\backup и ВОССТАНАВЛИВАЕТСЯ откатом при красном пути.

Invoke-PerplStep -Name 'node' -Body {
    $e = $m.manifest.entries.node
    Assert-PerplArchiveEntry -Entry $e -Name 'node'
    $nodeBase = Join-Path $script:Root 'releases\node'
    $nodeDir = Join-Path $nodeBase $e.dist
    $nodeExe = Join-Path $nodeDir 'node.exe'
    $bak = $null
    if (Test-Path $nodeExe) {
        $r0 = Invoke-PerplProcess -FilePath $nodeExe -Arguments '--version' -WorkingDirectory $nodeDir -TimeoutSec 60
        if ($r0.stdout.Trim() -eq ('v' + $e.version)) {
            return @{ skipped = $true; version = $r0.stdout.Trim() }
        }
        # Версия не та: замена с копией прежнего в state\backup (идемпотентность с обновлением).
        $bak = Join-Path (Join-Path $script:Root 'state\backup') ('node-' + (Get-Date -Format 'yyyyMMddTHHmmss'))
        New-Item -ItemType Directory -Path $bak -Force | Out-Null
        Move-Item $nodeDir $bak -Force
    }

    $zip = Join-Path $env:TEMP ($e.dist + '.zip')
    Invoke-PerplDownload -Url $e.archive_url -OutFile $zip -ExpectedSize $e.archive_size_bytes -ExpectedSha256 $e.archive_sha256
    $madeBase = -not (Test-Path -LiteralPath $nodeBase)
    New-Item -ItemType Directory -Path $nodeBase -Force | Out-Null
    Expand-Archive -Path $zip -DestinationPath $nodeBase -Force
    # Откат: удалить новое, вернуть прежнее из бэкапа. Бэкап содержит каталог
    # версии ЦЕЛИКОМ ($bak\<dist>), возврат — на прежнее место $nodeBase\<dist>.
    # Каталог releases\node, созданный этим запуском, откат убирает за собой:
    # иначе после отката остаётся пустой каталог, которого до установки не было.
    Register-PerplRollback -Undo {
        param($nd, $base, $made, $bkp, $dist)
        if (Test-Path $nd) { Remove-Item $nd -Recurse -Force }
        if ($bkp -and (Test-Path (Join-Path $bkp $dist))) {
            Move-Item (Join-Path $bkp $dist) (Split-Path $nd -Parent) -Force
        }
        if ($made -and (Test-Path -LiteralPath $base) -and -not (Get-ChildItem -LiteralPath $base -Force)) {
            Remove-Item -LiteralPath $base -Force
        }
    } -UndoArgs @($nodeDir, $nodeBase, $madeBase, $bak, $e.dist)
    Remove-Item $zip -Force -ErrorAction SilentlyContinue

    if (-not (Test-Path $nodeExe)) { throw "node.exe не появился: $nodeExe" }
    $r = Invoke-PerplProcess -FilePath $nodeExe -Arguments '--version' -WorkingDirectory $nodeDir -TimeoutSec 60
    $live = $r.stdout.Trim()
    if ($live -ne ('v' + $e.version)) { throw "версия node не совпала: манифест v$($e.version), живой ответ $live" }

    # Личность установленного бинарника: пара size_bytes + sha256 из одного замера.
    if ($e.sha256) {
        $liveHash = Get-PerplFileHash -Path $nodeExe
        if ((Get-Item $nodeExe).Length -ne $e.size_bytes -or $liveHash -ne $e.sha256.ToUpper()) {
            throw 'node.exe не совпал с манифестом: размер или sha256 установленного бинарника'
        }
    }
    return @{ version = $live; path = $nodeExe }
}
