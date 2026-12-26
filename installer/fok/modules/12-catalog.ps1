# 12-catalog.ps1 — каталог задач, обёртки bin и рантайм-инструменты tools
# переносятся из пакета как есть (дизайн, раздел 3). Идемпотентно: копия только
# при отличии (по хэшу), одинаковые пропускаются, отличающиеся — конфликт,
# который НЕ затирается молча: шаг краснеет, скопированное откатывается.

function Copy-PerplTree {
    param(
        [Parameter(Mandatory=$true)][string]$Src,
        [Parameter(Mandatory=$true)][string]$Dst,
        [ref]$CopiedList,
        [ref]$Conflicts
    )
    if (-not (Test-Path $Src)) { throw "источник не найден: $Src" }
    if (-not (Test-Path $Dst)) { New-Item -ItemType Directory -Path $Dst -Force | Out-Null }
    foreach ($f in (Get-ChildItem $Src -Recurse -File)) {
        $rel = $f.FullName.Substring($Src.Length + 1)
        $dst = Join-Path $Dst $rel
        if (Test-Path $dst) {
            if ((Get-PerplFileHash -Path $f.FullName) -eq (Get-PerplFileHash -Path $dst)) { continue }
            $Conflicts.Value += $rel
            continue
        }
        New-Item -ItemType Directory -Path (Split-Path $dst) -Force | Out-Null
        Copy-Item $f.FullName $dst -Force
        $CopiedList.Value += $dst
    }
}

Invoke-PerplStep -Name 'catalog' -Body {
    $pkgDir = $env:PERPL_INSTALLER_DIR
    if (-not $pkgDir -or -not (Test-Path (Join-Path $pkgDir 'catalog'))) {
        throw "каталог в пакете не найден: PERPL_INSTALLER_DIR='$pkgDir'"
    }
    $copied = @(); $conflicts = @()
    Copy-PerplTree -Src (Join-Path $pkgDir 'catalog') -Dst (Join-Path $script:Root 'catalog') -CopiedList ([ref]$copied) -Conflicts ([ref]$conflicts)
    Copy-PerplTree -Src (Join-Path $pkgDir 'bin') -Dst (Join-Path $script:Root 'bin') -CopiedList ([ref]$copied) -Conflicts ([ref]$conflicts)
    # tools: рантайм-инструменты пакета (watchdog-fok, start-ngrok-fok и др.).
    if (Test-Path (Join-Path $pkgDir 'tools')) {
        Copy-PerplTree -Src (Join-Path $pkgDir 'tools') -Dst (Join-Path $script:Root 'tools') -CopiedList ([ref]$copied) -Conflicts ([ref]$conflicts)
    }
    # Откат скопированного — регистрируется ДО возможного конфликта: красный
    # шаг погонит откат, и смешанного состояния не останется.
    $copiedLocal = @($copied)
    if ($copiedLocal.Count -gt 0) {
        Register-PerplRollback -Undo { param($files) foreach ($f in $files) { if (Test-Path $f) { Remove-Item $f -Force } } } -UndoArgs @(,$copiedLocal)
    }
    if ($conflicts.Count -gt 0) {
        throw "конфликт каталога: отличаются $($conflicts.Count) файлов, например $($conflicts[0]); ручное решение, автообновления нет"
    }
    return @{ copied = $copied.Count; catalog_entries = @(Get-ChildItem (Join-Path $script:Root 'catalog') -Directory -ErrorAction SilentlyContinue).Count }
}
