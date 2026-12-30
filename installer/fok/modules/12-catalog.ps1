# 12-catalog.ps1 — каталог задач, обёртки bin и рантайм-инструменты tools
# переносятся из пакета как есть (дизайн, раздел 3). Идемпотентно: копия только
# при отличии (по хэшу), одинаковые пропускаются, отличающиеся — конфликт,
# который НЕ затирается молча: шаг краснеет, скопированное откатывается.

function Copy-PerplTree {
    param(
        [Parameter(Mandatory=$true)][string]$Src,
        [Parameter(Mandatory=$true)][string]$Dst,
        [ref]$CopiedList,
        [ref]$Conflicts,
        [ref]$DirsList
    )
    if (-not (Test-Path $Src)) { throw "источник не найден: $Src" }
    if (-not (Test-Path $Dst)) {
        New-Item -ItemType Directory -Path $Dst -Force | Out-Null
        $DirsList.Value += $Dst
    }
    foreach ($f in (Get-ChildItem $Src -Recurse -File)) {
        $rel = $f.FullName.Substring($Src.Length + 1)
        $dst = Join-Path $Dst $rel
        if (Test-Path $dst) {
            if ((Get-PerplFileHash -Path $f.FullName) -eq (Get-PerplFileHash -Path $dst)) { continue }
            $Conflicts.Value += $rel
            continue
        }
        $dstDir = Split-Path $dst
        if (-not (Test-Path $dstDir)) {
            New-Item -ItemType Directory -Path $dstDir -Force | Out-Null
            $DirsList.Value += $dstDir
        }
        Copy-Item $f.FullName $dst -Force
        $CopiedList.Value += $dst
    }
}

Invoke-PerplStep -Name 'catalog' -Body {
    $pkgDir = $env:PERPL_INSTALLER_DIR
    if (-not $pkgDir -or -not (Test-Path (Join-Path $pkgDir 'catalog'))) {
        throw "каталог в пакете не найден: PERPL_INSTALLER_DIR='$pkgDir'"
    }
    $copied = @(); $conflicts = @(); $madeDirs = @()
    # catalog — обязательная часть пакета; bin, tools и requirements —
    # опциональные (пакет без них не роняет шаг, состав пакета управляется
    # сборкой). requirements обязана нести сборка: по ним модули 08 и 09
    # строят venv, а искали они их в корне установки, куда никто не копировал
    # (находка аудита шага 22 Н3).
    Copy-PerplTree -Src (Join-Path $pkgDir 'catalog') -Dst (Join-Path $script:Root 'catalog') -CopiedList ([ref]$copied) -Conflicts ([ref]$conflicts) -DirsList ([ref]$madeDirs)
    foreach ($part in @('bin', 'tools', 'requirements')) {
        if (Test-Path (Join-Path $pkgDir $part)) {
            Copy-PerplTree -Src (Join-Path $pkgDir $part) -Dst (Join-Path $script:Root $part) -CopiedList ([ref]$copied) -Conflicts ([ref]$conflicts) -DirsList ([ref]$madeDirs)
        }
    }
    # Откат скопированного — регистрируется ДО возможного конфликта: красный
    # шаг погонит откат, и смешанного состояния не останется. Откат убирает
    # и созданные каталоги (сначала файлы, потом пустые каталоги). Списки
    # идут одним объектом-хэшем — без унарных запятых в UndoArgs.
    $copiedLocal = @($copied)
    $dirsLocal = @($madeDirs | Sort-Object { $_.Length } -Descending)
    if ($copiedLocal.Count -gt 0 -or $dirsLocal.Count -gt 0) {
        Register-PerplRollback -Undo {
            param($payload)
            foreach ($f in $payload.files) { if (Test-Path $f) { Remove-Item $f -Force } }
            foreach ($d in $payload.dirs) { if ((Test-Path $d) -and -not (Get-ChildItem $d -Recurse -File)) { Remove-Item $d -Force } }
        } -UndoArgs @(@{ files = $copiedLocal; dirs = $dirsLocal })
    }
    if ($conflicts.Count -gt 0) {
        throw "конфликт каталога: отличаются $($conflicts.Count) файлов, например $($conflicts[0]); ручное решение, автообновления нет"
    }
    return @{ copied = $copied.Count; catalog_entries = @(Get-ChildItem (Join-Path $script:Root 'catalog') -Directory -ErrorAction SilentlyContinue).Count }
}
