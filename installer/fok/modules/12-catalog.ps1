# 12-catalog.ps1 — каталог задач и обёртки переносится из пакета как есть
# (дизайн, раздел 3) и регистрируется в диспетчере. Идемпотентно: каталог
# копируется только при отличии (по хэшу), существующие файлы не затираются
# без изменения.

Invoke-PerplStep -Name 'catalog' -Body {
    $srcCatalog = Join-Path $env:PERPL_INSTALLER_DIR 'catalog'
    if (-not (Test-Path $srcCatalog)) { throw "каталог в пакете не найден: $srcCatalog" }
    $dstCatalog = Join-Path $script:Root 'catalog'
    if (-not (Test-Path $dstCatalog)) {
        New-Item -ItemType Directory -Path $dstCatalog -Force | Out-Null
    }
    $copied = 0; $skipped = 0; $conflicts = @()
    foreach ($f in Get-ChildItem $srcCatalog -Recurse -File) {
        $rel = $f.FullName.Substring($srcCatalog.Length + 1)
        $dst = Join-Path $dstCatalog $rel
        if (Test-Path $dst) {
            $srcHash = Get-PerplFileHash -Path $f.FullName
            $dstHash = Get-PerplFileHash -Path $dst
            if ($srcHash -eq $dstHash) { $skipped++; continue }
            # Отличающийся файл: не затираем молча, фиксируем конфликт.
            $conflicts += $rel
            continue
        }
        New-Item -ItemType Directory -Path (Split-Path $dst) -Force | Out-Null
        Copy-Item $f.FullName $dst -Force
        $copied++
    }
    if ($conflicts.Count -gt 0) {
        throw "конфликт каталога: отличаются $($conflicts.Count) файлов, например $($conflicts[0]); ручное решение, автообновления нет"
    }
    # Обёртки bin: тот же принцип.
    $srcBin = Join-Path $env:PERPL_INSTALLER_DIR 'bin'
    $dstBin = Join-Path $script:Root 'bin'
    if (Test-Path $srcBin) {
        if (-not (Test-Path $dstBin)) { New-Item -ItemType Directory -Path $dstBin -Force | Out-Null }
        foreach ($f in Get-ChildItem $srcBin -Recurse -File) {
            $rel = $f.FullName.Substring($srcBin.Length + 1)
            $dst = Join-Path $dstBin $rel
            if (Test-Path $dst) { continue }
            New-Item -ItemType Directory -Path (Split-Path $dst) -Force | Out-Null
            Copy-Item $f.FullName $dst -Force
        }
    }
    return @{ copied = $copied; skipped_same = $skipped; entries = @(Get-ChildItem $dstCatalog -Directory).Count }
}
