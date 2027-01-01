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
        # Имя назначения не $dst: в PowerShell $dst и параметр $Dst — ОДНА
        # переменная (имена регистронезависимы), и после первого файла корень
        # назначения подменялся путём этого файла. Второй файл дерева копировался
        # в «файл\имя» и падал с «Could not find a part of the path», то есть
        # шаг 12 не переносил ни один каталог с двумя и более файлами (находка
        # живой пробы 01.01.2027 при проверке Б8 аудита P4E).
        $dstFile = Join-Path $Dst $rel
        if (Test-Path $dstFile) {
            if ((Get-PerplFileHash -Path $f.FullName) -eq (Get-PerplFileHash -Path $dstFile)) { continue }
            $Conflicts.Value += $rel
            continue
        }
        $dstDir = Split-Path $dstFile
        if (-not (Test-Path $dstDir)) {
            New-Item -ItemType Directory -Path $dstDir -Force | Out-Null
            $DirsList.Value += $dstDir
        }
        Copy-Item $f.FullName $dstFile -Force
        $CopiedList.Value += $dstFile
    }
}

Invoke-PerplStep -Name 'catalog' -Body {
    $pkgDir = $env:PERPL_INSTALLER_DIR
    if (-not $pkgDir -or -not (Test-Path (Join-Path $pkgDir 'catalog'))) {
        throw "каталог в пакете не найден: PERPL_INSTALLER_DIR='$pkgDir'"
    }
    $copied = @(); $conflicts = @(); $madeDirs = @(); $cfgConflicts = @()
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
    # config — обязательная часть пакета: модуль 09 берёт из корня установки
    # config\limit-params.example.json, и на чистой машине этому файлу неоткуда
    # взяться, если пакет не переносит каталог (блокер окна 30.12.2026: шаг 09
    # падал с 'limiter params example is absent' и откатывал все шаги). Правило
    # то же, что у деревьев: одинаковый файл пропускается, отличающийся —
    # конфликт, отсутствие каталога в пакете — отказ шага, а не тихий пропуск.
    $cfgSrc = Join-Path $pkgDir 'config'
    if (-not (Test-Path $cfgSrc)) { throw "каталог config в пакете не найден: $cfgSrc" }
    Copy-PerplTree -Src $cfgSrc -Dst (Join-Path $script:Root 'config') -CopiedList ([ref]$copied) -Conflicts ([ref]$cfgConflicts) -DirsList ([ref]$madeDirs)
    # config\opencode.jsonc в корне установки — не конфигурация движка: движок
    # читает C:\ProgramData\opencode\opencode.jsonc (модуль 09, живой перечень
    # источников 30.12.2026). Остаток прежней установки отличается от шаблона
    # пакета и раньше валил весь шаг 12 общей строкой конфликта — то есть чужой
    # файл останавливал установку раньше, чем вступали правила 09-engine.
    # Теперь отличие называется прямо и шаг не роняет: существующий файл не
    # тронут, решение по нему — за 09-engine, как и записано в его отчёте.
    $cfgOwnDst = Join-Path $script:Root 'config\opencode.jsonc'
    $cfgOwnState = 'absent'
    if (Test-Path -LiteralPath $cfgOwnDst) {
        $cfgOwnSrc = Join-Path $cfgSrc 'opencode.jsonc'
        if ((Test-Path -LiteralPath $cfgOwnSrc) -and ((Get-PerplFileHash -Path $cfgOwnSrc) -eq (Get-PerplFileHash -Path $cfgOwnDst))) {
            $cfgOwnState = 'same'
        } else {
            $cfgOwnState = 'existing_untouched'
            # Чистятся оба списка, но решает второй: дерево config копировалось
            # с -Conflicts ([ref]$cfgConflicts), поэтому отличающийся
            # config\opencode.jsonc попадал именно туда, а прежняя чистка
            # одного $conflicts не убирала ничего — файл, который по решению
            # ниже не блокер, доходил до отказа каталога config и валил шаг 12
            # (D63). Первый список чистится на случай, если запись конфликта
            # config когда-нибудь пойдёт общим списком.
            $conflicts = @($conflicts | Where-Object { $_ -notmatch '(^|\\)opencode\.jsonc$' })
            $cfgConflicts = @($cfgConflicts | Where-Object { $_ -notmatch '(^|\\)opencode\.jsonc$' })
            Write-Host 'config\opencode.jsonc существует и отличается от шаблона пакета — существующий не тронут; движок читает C:\ProgramData\opencode\opencode.jsonc (шаг 09-engine)'
        }
    }
    # Манифест развёртываний лежит в корне пакета одним файлом, а шаг
    # регистрации читает его из корня установки. Правило то же, что у деревьев:
    # одинаковый файл пропускается, отличающийся — конфликт, а не молчаливая
    # замена. Без манифеста на узле регистрировать нечего, поэтому его
    # отсутствие в пакете — отказ шага, а не тихий пропуск.
    $manifestName = 'prefect.yaml'
    $manifestSrc = Join-Path $pkgDir $manifestName
    if (-not (Test-Path $manifestSrc)) { throw "манифест развёртываний в пакете не найден: $manifestSrc" }
    $manifestDst = Join-Path $script:Root $manifestName
    $manifestState = 'copied'
    if (Test-Path $manifestDst) {
        if ((Get-PerplFileHash -Path $manifestSrc) -eq (Get-PerplFileHash -Path $manifestDst)) {
            $manifestState = 'same'
        } else {
            $conflicts += $manifestName
            $manifestState = 'conflict'
        }
    } else {
        Copy-Item $manifestSrc $manifestDst -Force
        $copied += $manifestDst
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
    # Отличающиеся файлы каталога config называются отдельно и своим отказом.
    # Каталог config переживает снятие установки намеренно: config\ngrok-policy.yml
    # хранит внутри значение токена моста, а ngrok\ngrok.exe нужен модулю 05 при
    # повторной установке (uninstall-fok.ps1, шапка). Значит отличие здесь —
    # состояние узла, а не сбой пакета, и общий «конфликт каталога» об этом молчит:
    # по нему не видно ни файла, ни причины. Существующие файлы не тронуты, отказ
    # называет их и объясняет, почему замена силой не годится (значение токена на
    # узле потерялось бы). Автоприём «своего прошлого файла» требовал бы записи
    # отпечатков установленных файлов на узле, которой нет: это отдельное решение,
    # а не эта правка (блокер аудита P4E 01.01.2027, Б8).
    if ($cfgConflicts.Count -gt 0) {
        $cfgList = (@($cfgConflicts | ForEach-Object { 'config\' + $_ }) -join ', ')
        throw ('каталог config на узле отличается от пакета: ' + $cfgList + '. Каталог config переживает снятие установки намеренно — config\ngrok-policy.yml хранит значение токена моста, — поэтому отличие это состояние узла, а не сбой пакета: существующие файлы не тронуты. Замена силой затёрла бы значение токена на узле, поэтому решение за оператором: сверить эти файлы с пакетом вручную')
    }
    if ($conflicts.Count -gt 0) {
        throw "конфликт каталога: отличаются $($conflicts.Count) файлов, например $($conflicts[0]); ручное решение, автообновления нет"
    }
    return @{ copied = $copied.Count; catalog_entries = @(Get-ChildItem (Join-Path $script:Root 'catalog') -Directory -ErrorAction SilentlyContinue).Count; manifest = $manifestState; config_own = $cfgOwnState }
}
