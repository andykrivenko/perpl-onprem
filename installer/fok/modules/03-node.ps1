# 03-node.ps1 — Node.js v22.24.0-win-x64, распаковка в releases\node (паритет с
# laptop_2: releases\node\node-v22.24.0-win-x64\node.exe). Без инсталлятора,
# только распаковка zip и живая проверка версии.

Invoke-PerplStep -Name 'node' -Body {
    $e = $m.manifest.entries.node
    Assert-PerplManifestEntry -Entry $e -Name 'node' -NeedUrl
    $nodeDir = Join-Path (Join-Path $script:Root 'releases\node') $e.dist
    $nodeExe = Join-Path $nodeDir 'node.exe'
    if (Test-Path $nodeExe) {
        $r0 = Invoke-PerplProcess -FilePath $nodeExe -Arguments '--version' -WorkingDirectory $nodeDir -TimeoutSec 60
        if ($r0.stdout.Trim() -eq ('v' + $e.version)) {
            return @{ skipped = $true; version = $r0.stdout.Trim() }
        }
        # Версия не та: замена с копией прежнего в state\backup (идемпотентность с обновлением).
        $bak = Join-Path (Join-Path $script:Root 'state\backup') ('node-' + (Get-Date -Format 'yyyyMMddTHHmmss'))
        New-Item -ItemType Directory -Path $bak -Force | Out-Null
        Move-Item (Join-Path (Join-Path $script:Root 'releases\node') $e.dist) $bak -Force
    }

    $zip = Join-Path $env:TEMP ($e.dist + '.zip')
    Invoke-PerplDownload -Url $e.source_url -OutFile $zip -ExpectedSize $e.size_bytes -ExpectedSha256 $e.sha256
    $dst = Join-Path $script:Root 'releases\node'
    New-Item -ItemType Directory -Path $dst -Force | Out-Null
    Expand-Archive -Path $zip -DestinationPath $dst -Force
    Register-PerplRollback -Undo { if (Test-Path (Join-Path $dst $e.dist)) { Remove-Item (Join-Path $dst $e.dist) -Recurse -Force } }
    Remove-Item $zip -Force -ErrorAction SilentlyContinue

    if (-not (Test-Path $nodeExe)) { throw "node.exe не появился: $nodeExe" }
    $r = Invoke-PerplProcess -FilePath $nodeExe -Arguments '--version' -WorkingDirectory $nodeDir -TimeoutSec 60
    $live = $r.stdout.Trim()
    if ($live -ne ('v' + $e.version)) { throw "версия node не совпала: манифест v$($e.version), живой ответ $live" }
    return @{ version = $live; path = $nodeExe }
}
