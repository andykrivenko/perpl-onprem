# uninstall-fok.ps1 — полное снятие стека Perpl_onprem с FOK (дизайн, раздел 7).
# КАТАЛОГИ: снимается ФИКСИРОВАННЫЙ список (см. ниже), а не разбор журнала
# построчно; журнал установки читается ДО удаления каталогов и служит
# предусловием и источником факта про учётки. Список покрывает всё, что создаёт
# установщик (решение архитектора 30.12.2026), кроме двух замороженных владельцем
# позиций: каталог config с config\ngrok-policy.yml и ngrok\ngrok.exe не
# снимаются, их остаток документируется в прогоне.
# ДАННЫЕ: перед удалением state\secrets и state\pgsql-data делается копия в
# state\backup\uninstall-<метка> с проверкой полноты и правами только системы и
# администраторов. Источник удаляется лишь после успешной копии: если копия не
# получилась, каталог остаётся на диске и попадает в проверку чистоты. Копия
# переживает снятие и в остатки не засчитывается — это намеренный результат.
# ПРОВЕРКА: сообщение «чисто» печатается только после проверки обещанных позиций
# (службы, каталоги снятого списка, учётки, профили), поэтому при остатках оно не звучит.
# ВАЖНО про pplx_svc: в его профиле лежит хранилище (.agentsecrets). Удаление
# учётки без удаления профиля оставит данные без доступа. Учётки удаляются
# только со сверкой журнала. Профили perpl_eng и perpl_svc снимаются вместе со
# своими учётками всегда, а pplx_svc без -ForceAccounts остаётся намеренно:
# и учётка, и профиль, потому что сессия хранилища живёт в его профиле.
# ПРОФИЛИ: Remove-LocalUser профиль не удаляет, а каталог C:\Users\<имя> остаётся
# за удалённым SID, поэтому профиль снимается отдельно: perpl_eng и perpl_svc
# всегда, pplx_svc только с -ForceAccounts. Любой оставшийся профиль, кроме
# намеренного pplx_svc, попадает в проверку чистоты и меняет код возврата.
# Коды возврата: 0 — чисто, 2 — есть остатки (службы/учётки/профили), см. вывод.
#
# powershell -ExecutionPolicy Bypass -File uninstall-fok.ps1 [-KeepAccounts] [-KeepState] [-ForceAccounts]

param(
    [string]$Root = 'C:\Perpl_onprem',
    [string]$JournalDir,
    [switch]$KeepAccounts,
    [switch]$KeepState,
    [switch]$ForceAccounts
)

$ErrorActionPreference = 'Continue'
$installerDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $JournalDir) { $JournalDir = Join-Path $Root 'state\install' }
Import-Module (Join-Path $installerDir 'common.psm1') -Force
Initialize-PerplInstaller -Root $Root -JournalDir $JournalDir

$exitCode = 0
$dirsRemoved = @()
$accountsRemoved = @()
$accountsIntentional = @()
$tasksRemoved = @()
$policyLeft = @()
# SID учёток, снятых откатом: проверка чистоты ищет профиль по SID, а после
# Remove-LocalUser имя уже не разрешается и SID иначе не восстановить.
$svcSidByName = @{}

# Предусловия: администратор, журнал установки, nssm.
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'нужен запуск от администратора'
}

# 0. Остаток прерванного снятия: state\install~ — соседнее имя, в которое
#    удаление переименовывает каталог (D97). Судим по ФАЙЛУ журнала, а не по
#    наличию каталога: Initialize-PerplInstaller создаёт state\install всегда, а
#    проверка журнала ниже останавливает снятие до раздела 6, и без
#    восстановления повтор после обрыва не нашёл бы журнал. Исходы:
#    R1 — журнал у соседа, в state\install его нет: вернуть журнал и убрать соседа;
#    R2 — журнал на месте и сосед есть: если журнал есть и у соседа, ничего не
#    выбирать (код 2, оба пути), иначе убрать соседа и идти обычным путём;
#    R3 — журнала нет нигде, сосед есть: прежнее снятие дошло до удаления журнала,
#    то есть почти закончилось: убрать соседа, убрать пустой state\install
#    (его создаёт Initialize в начале снятия) и выйти с кодом 0.
#    Любой сбой — предупреждение с фактическим путём журнала, код 2, больше
#    ничего не удаляется.
# Судьба соседа state\install~ (D97, D99). Без -KeepState сосед удаляется
# целиком: состояние всё равно снимается. С -KeepState ключ означает «состояние
# не удалять», поэтому сосед не удаляется, а его содержимое целиком возвращается
# в state\install; журнал идёт первым, потому что по нему принимается решение о
# снятии. Пустой сосед убирается, чтобы остатка не было. Занятое имя в
# state\install не перезаписывается: это неизвестный остаток, его разбирает
# человек, поэтому исключение и код 2 у вызывающего.
function Clear-PerplInstallAside {
    param([string]$Aside, [string]$Target, [switch]$KeepContents)
    if (-not $KeepContents) {
        Remove-Item -LiteralPath $Aside -Recurse -Force -ErrorAction Stop
        return
    }
    if (-not (Test-Path -LiteralPath $Target)) {
        $null = New-Item -ItemType Directory -Path $Target -Force -ErrorAction Stop
    }
    $journalLeaf = 'install-journal.jsonl'
    $journalAside = Join-Path $Aside $journalLeaf
    $items = @()
    if (Test-Path -LiteralPath $journalAside) {
        $items += Get-Item -LiteralPath $journalAside -Force -ErrorAction Stop
    }
    $items += @(Get-ChildItem -LiteralPath $Aside -Force -ErrorAction Stop | Where-Object { $_.Name -ne $journalLeaf })
    foreach ($item in $items) {
        $dest = Join-Path $Target $item.Name
        if (Test-Path -LiteralPath $dest) {
            throw ('имя уже занято в state\install: ' + $dest + '; остаток оставлен по пути ' + $Aside)
        }
        Move-Item -LiteralPath $item.FullName -Destination $dest -ErrorAction Stop
    }
    Remove-Item -LiteralPath $Aside -Force -ErrorAction Stop
}
$installState = Join-Path $Root 'state\install'
$installAside = Join-Path $Root 'state\install~'
if (Test-Path -LiteralPath $installAside) {
    $journalPath = Join-Path $JournalDir 'install-journal.jsonl'
    $journalAside = Join-Path $installAside (Split-Path -Leaf $journalPath)
    $mainHas = Test-Path -LiteralPath $journalPath
    $asideHas = Test-Path -LiteralPath $journalAside
    if ($mainHas -and $asideHas) {
        Write-Warning ('журнал установки найден в двух местах: ' + $journalPath + ' и ' + $journalAside + ' — какой из них верен, решает человек, ничего не удалено')
        exit 2
    }
    if ($mainHas) {
        try {
            Clear-PerplInstallAside -Aside $installAside -Target $installState -KeepContents:$KeepState
        } catch {
            Write-Warning ('каталог state\install~: ' + $_.Exception.Message + '; путь ' + $installAside)
            exit 2
        }
    } elseif ($asideHas) {
        try {
            if (-not (Test-Path -LiteralPath $installState)) {
                $null = New-Item -ItemType Directory -Path $installState -Force -ErrorAction Stop
            }
            Move-Item -LiteralPath $journalAside -Destination $journalPath -ErrorAction Stop
        } catch {
            Write-Warning ('журнал установки: ' + $_.Exception.Message + '; файл остался по пути ' + $journalAside)
            exit 2
        }
        try {
            Clear-PerplInstallAside -Aside $installAside -Target $installState -KeepContents:$KeepState
        } catch {
            Write-Warning ('каталог state\install~: ' + $_.Exception.Message + '; путь ' + $installAside)
            exit 2
        }
    } else {
        try {
            Clear-PerplInstallAside -Aside $installAside -Target $installState -KeepContents:$KeepState
        } catch {
            Write-Warning ('каталог state\install~: ' + $_.Exception.Message + '; путь ' + $installAside)
            exit 2
        }
        # Пустой state\install создаёт Initialize-PerplInstaller в начале снятия.
        # При коде 0 остатков быть не должно, поэтому пустой каталог убираем; с
        # содержимым не трогаем — его появление эта ветка не объясняет.
        # -KeepState состояние не удаляет, поэтому каталог остаётся (D99).
        if ((-not $KeepState) -and (Test-Path -LiteralPath $installState) -and -not (Get-ChildItem -LiteralPath $installState -Force)) {
            try {
                Remove-Item -LiteralPath $installState -Force -ErrorAction Stop
            } catch {
                Write-Warning ('каталог state\install: ' + $_.Exception.Message + '; путь ' + $installState)
                exit 2
            }
        }
        if ($KeepState) {
            Write-Host 'прежнее снятие оборвалось после удаления журнала: остаток state\install~ возвращён в state\install, снимать больше нечего'
        } else {
            Write-Host 'прежнее снятие оборвалось после удаления журнала: остаток state\install~ убран, снимать больше нечего'
        }
        exit 0
    }
}

$journal = Join-Path $JournalDir 'install-journal.jsonl'
if (-not (Test-Path $journal)) { throw "журнал установки не найден: $journal — откат возможен только после установки этим установщиком" }
$nssmExe = Join-Path $Root 'releases\nssm\nssm.exe'

# Журнал читаем ДО удаления каталогов: state\install входит в список шага 2,
# а решение об учётках (шаг 3) зависит от зелёного шага accounts в журнале.
# Читаем целиком: выход по break из перечисления ReadLines в Windows PowerShell 5.1
# оставляет файл открытым, и удаление state\install падает на занятом файле (D84).
$accountsOk = $false
$journalLines = [System.IO.File]::ReadAllLines($journal)
foreach ($line in $journalLines) {
    if ($line -match '"step":"accounts"' -and $line -match '"event":"ok"') { $accountsOk = $true; break }
}

# 0а. Начало прогона снятия (D100, блокер Б1). Установщик судит об оборванном
#     прогоне по отметкам run_start и run_end (install-fok.ps1, проверка
#     Test-PerplUnfinishedRun), а снятие своих отметок не писало: снятие с кодом 2
#     оставляло журнал с зелёными шагами установки и без следа снятия, поэтому
#     следующий цикл установки пропускал шаги как уже выполненные и отвечал
#     зелёным кодом 0 на пустом корне. Начало ставится до первого удаления и
#     пишется в тот же журнал, что и установка: нового файла снятие не создаёт.
#     Конец ставится только при чистом снятии (раздел 6а), поэтому код 2
#     оставляет прогон незаконченным, и установка поверх него отказывает.
Write-PerplJournal -Event run_start -Step 'uninstall-fok'

# 1. Службы стека окна 8.1 (+ 8.2 на случай их наличия): стоп -> ждать Stopped -> снять.
$services = @(
    'perpl-watchdog-fok', 'perpl-ngrok-fok', 'perpl-ngrok-bridge', 'perpl-worker', 'perpl-prefect',
    'perpl-limit', 'perpl-bridge', 'perpl-engine',
    'AgentSecretsKeychain', 'AgentSecretsOpaque', 'AgentSecretsApi', 'AgentSecretsPostgres'
)
foreach ($s in $services) {
    try {
        if (-not (Get-Service -Name $s -ErrorAction SilentlyContinue)) { continue }
        # Postgres останавливается помощником снятия, как в откате (D43): под
        # записью его каталог не копируется и не удаляется, и жёсткая остановка
        # с ожиданием Stopped — условие того, что копия снимается с живой базы (D90).
        if ($s -eq 'AgentSecretsPostgres') {
            $null = Stop-PerplServiceForRemoval -Name $s -TimeoutSec 60
        } else {
            $null = Stop-PerplService -Name $s -TimeoutSec 60
        }
        if (Test-Path $nssmExe) {
            & $nssmExe remove $s confirm | Out-Null
        } else {
            sc.exe delete $s | Out-Null
        }
        if (Get-Service -Name $s -ErrorAction SilentlyContinue) {
            Write-Warning "служба $s не снялась"
            $exitCode = 2
        }
    } catch {
        Write-Warning "служба ${s}: $($_.Exception.Message)"
        $exitCode = 2
    }
}

# 1а. Postgres обязан быть остановлен до копии и удаления его каталога: копия,
#     снятая под записью, копией не является, а удаление каталога живой базы
#     оставляет процесс без данных. Не остановилась служба — её каталог не
#     копируется и не удаляется, и снятие отвечает кодом (D90).
$pgLeft = $false
$pgService = Get-Service -Name 'AgentSecretsPostgres' -ErrorAction SilentlyContinue
if ($pgService -and $pgService.Status -ne 'Stopped') {
    $pgLeft = $true
    Write-Warning "служба AgentSecretsPostgres не остановлена (статус: $($pgService.Status)) — каталог state\pgsql-data не копирую и не удаляю"
    $exitCode = 2
}

# 1b. Копия данных перед удалением (находка аудита, раздел 12.1 пункт 2):
#     хранилище секретов и база Postgres восстанавливаются только из копии,
#     поэтому копия делается ДО удаления, а каталог-источник удаляется лишь
#     после успешной копии с проверкой полноты. Копия ложится в
#     state\backup\uninstall-<метка>. Каталог state\backup снятием не
#     удаляется никогда и целиком: в нём лежат копии, и второе снятие не должно
#     уничтожать копию первого. Это намеренный остаток.
$backupRoot = $null
$backupRel = $null
$backupFiles = 0
$backupBytes = 0
$backupSkip = @()
$backupKept = $false
$backupPartial = $false
$dataCopyOk = $false
$incompleteCopy = $false
if (-not $KeepState) {
    $sources = @('state\secrets', 'state\pgsql-data')
    if ($pgLeft) {
        # Каталог живой базы в копию не идёт: под записью копия недоказуема (D90).
        $sources = @('state\secrets')
    }
    $present = @($sources | Where-Object { Test-Path -LiteralPath (Join-Path $Root $_) })
    # Источников нет — копировать нечего, и это не неудача копии (D100, пункт 2):
    # признак «копия не сделана» запрещал удаление state\backups (шаг 2) и держал
    # код 2 навсегда, хотя терять было нечего. Живая база сюда не входит: при ней
    # каталог базы остаётся намеренно, и запрет решается отдельно (D90).
    if ($present.Count -eq 0 -and -not $pgLeft) { $dataCopyOk = $true }
    if ($present.Count -gt 0) {
        $stamp = Get-Date -Format 'yyyyMMddTHHmmss'
        $backupRel = 'state\backup\uninstall-' + $stamp
        $suffix = 1
        while (Test-Path -LiteralPath (Join-Path $Root $backupRel)) {
            $suffix++
            $backupRel = 'state\backup\uninstall-' + $stamp + '-' + $suffix
        }
        $backupRoot = Join-Path $Root $backupRel
        try {
            $null = New-Item -ItemType Directory -Path $backupRoot -Force -ErrorAction Stop
            # Права ставим сразу после создания каталога и до первого Copy-Item:
            # файлы, созданные копированием, наследуют закрытые права, и отказ
            # копирования уже не оставляет читаемых секретов (D86).
            # Наследование снято, права с (OI)(CI): без наследования файлы внутри
            # копии получают пустой список доступа (D85).
            & icacls $backupRoot /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
            if ($LASTEXITCODE -ne 0) {
                # Каталог ещё пуст: данных в нём нет, поэтому пустой uninstall-*
                # убираем, чтобы отчёт не показывал копию, которой нет (D86).
                Remove-Item -LiteralPath $backupRoot -Recurse -Force -ErrorAction SilentlyContinue
                throw "icacls копии данных вернул $LASTEXITCODE"
            }
            foreach ($rel in $present) {
                $leaf = Split-Path -Leaf $rel
                $src = Join-Path $Root $rel
                $dst = Join-Path $backupRoot $leaf
                Copy-Item -LiteralPath $src -Destination $dst -Recurse -Force -ErrorAction Stop
                # Полнота копии: меньше файлов, чем в источнике, — не копия.
                $srcCount = @(Get-ChildItem -LiteralPath $src -Recurse -File -Force -ErrorAction SilentlyContinue).Count
                $dstCount = @(Get-ChildItem -LiteralPath $dst -Recurse -File -Force -ErrorAction SilentlyContinue).Count
                if ($dstCount -lt $srcCount) {
                    throw ("копия $rel неполная: файлов в источнике $srcCount, в копии $dstCount")
                }
            }
            $backupFiles = @(Get-ChildItem -LiteralPath $backupRoot -Recurse -File -Force -ErrorAction SilentlyContinue).Count
            $backupBytes = [int64]((Get-ChildItem -LiteralPath $backupRoot -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum)
            # Копия полна только тогда, когда каталог живой базы не пропущен (D90).
            $dataCopyOk = (-not $pgLeft)
        } catch {
            # Без полной копии данные не уничтожаются: источники остаются на диске и
            # попадают в проверку чистоты как остатки.
            # Частичную копию не скрываем: она лежит в state\backup, который снятие
            # сохраняет намеренно, поэтому её путь и число файлов обязаны звучать и
            # в предупреждении, и в итоге (D86).
            $partialFiles = 0
            $partialBytes = [int64]0
            if ($backupRoot -and (Test-Path -LiteralPath $backupRoot)) {
                $partialFiles = @(Get-ChildItem -LiteralPath $backupRoot -Recurse -File -Force -ErrorAction SilentlyContinue).Count
                $partialBytes = [int64]((Get-ChildItem -LiteralPath $backupRoot -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum)
            }
            if ($partialFiles -gt 0) {
                $backupPartial = $true
                $backupFiles = $partialFiles
                $backupBytes = $partialBytes
                Write-Warning "копия данных перед удалением неполная: $($_.Exception.Message) — каталоги хранилища и базы не удаляю; частичная копия осталась: $backupRel, файлов $partialFiles"
            } else {
                Write-Warning "копия данных перед удалением не сделана: $($_.Exception.Message) — каталоги хранилища и базы не удаляю"
                $backupRoot = $null
                $backupRel = $null
                $backupFiles = 0
                $backupBytes = 0
            }
            $backupSkip = $present
            # Копия не сделана или неполна: журнал установки нужен повторному
            # снятию, а без журнала снятие отказывает (D91).
            $incompleteCopy = $true
            $exitCode = 2
        }
    }
}

# 1в. Каталог живой базы не удаляется: копии нет, а удаление каталога под записью
#     оставило бы процесс без данных. Остаток попадёт в проверку чистоты, и снятие
#     ответит кодом (D90).
if ($pgLeft) { $backupSkip = @(@($backupSkip) + @('state\pgsql-data')) }

# 1г. При незакрытой базе остаётся state\secrets: база жива, и удалять нужные
#     ей секреты нельзя (D91). Судьба журнала установки решается не здесь, а в
#     конце снятия по коду возврата (раздел 6): код 2 ставится не только живой
#     базой и сорванной копией, но и службами, учётками и проверкой чистоты, а
#     они становятся известны уже после удаления каталогов (D95).
if ($pgLeft) { $backupSkip = @(@($backupSkip) + @('state\secrets')) }

# 2. Каталоги окна 8.1 — фиксированный список. ngrok на площадке стоял до
#    установки (модуль 05 проверял, а не ставил) — НЕ трогаем.
if (-not $KeepState) {
    $dirs = @(
        'releases\python', 'releases\node', 'releases\nssm', 'releases\installer',
        'releases\agentsecrets-cli', 'releases\prefect-venv',
        'state\install', 'state\ops', 'state\backup', 'state\prefect-home',
        'catalog', 'bin', 'tools', 'requirements',
        # Остальное, что создаёт установщик: без этого второй цикл видит остатки
        # первого (база хранилища, блобы DPAPI, профиль узла, собранные venv).
        'releases\as-server-src', 'releases\as-venv', 'releases\mcp-proxy-venv',
        'releases\opencode', 'releases\opencode-mcp', 'releases\pgsql',
        # Каталог копий базы хранилища создаёт шаг 07 (D82): ключ шифрования
        # лежит там же рядом с дампом, поэтому снятие убирает и его.
        'state\secrets', 'state\pgsql-data', 'state\perpl-profil-uzla.json',
        'state\backups',
        # Рабочий каталог потоков хранилища создаёт шаг 07 (D92): в нём файлы
        # операций с хранилищем, поэтому снятие убирает и его.
        'state\ascli',
        # Манифест развёртываний лежит в корне установки: его кладёт шаг
        # каталога, поэтому снятие установки убирает и его. Слово архитектора
        # 30.12.2026: это артефакт установки, а не файл оператора.
        'prefect.yaml',
        'logs'
    )
    foreach ($rel in $dirs) {
        $p = Join-Path $Root $rel
        if (-not (Test-Path $p)) { continue }
        if ($rel -eq 'state\install') {
            # Журнал установки снятие убирает последним и только при коде 0:
            # судьба решается по коду возврата в разделе 6, потому что код 2
            # ставится и после этого цикла (D95). Здесь каталог не трогается и
            # остатком не считается: он либо уйдёт в разделе 6, либо останется
            # намеренно, и тогда об этом сказано в итоге.
            continue
        }
        if ($backupSkip -contains $rel) {
            # Источник остаётся: копия не получилась. Попадает в проверку чистоты.
            $dirsRemoved += $rel
            continue
        }
        if (($rel -eq 'state\backups') -and (-not $dataCopyOk)) {
            # Копия данных не сделана или неполна: прежние дампы в state\backups —
            # единственное сохранённое, и снятие их не трогает. Каталог остаётся,
            # попадает в проверку чистоты, и снятие отвечает кодом (D90).
            Write-Warning 'каталог state\backups не удаляю: копия данных перед удалением не сделана'
            $dirsRemoved += $rel
            continue
        }
        if ($rel -eq 'state\backup') {
            # Каталог копий не снимается никогда и целиком: иначе второе снятие
            # тихо уничтожает копию первого, а это тот же путь потери данных,
            # против которого писалась находка. Накопление копий ограничивает
            # оператор вручную — это его данные.
            $backupKept = $true
            continue
        }
        try {
            # ErrorAction Stop: неудача удаления должна попасть в предупреждение,
            # а не остаться молчаливой при общем Continue.
            Remove-Item $p -Recurse -Force -ErrorAction Stop
        } catch {
            Write-Warning "каталог ${rel}: $($_.Exception.Message)"
        }
        $dirsRemoved += $rel
    }
}

# 3. Учётки: только созданные установщиком (в журнале есть шаг accounts).
#    pplx_svc несёт профиль хранилища — остаётся намеренно без -ForceAccounts,
#    профили perpl_eng и perpl_svc снимаются вместе со своими учётками всегда.
#    Профиль переживает Remove-LocalUser и остаётся за удалённым SID; тогда второй
#    цикл установки получает либо отказ в доступе к C:\Users\pplx_svc, либо новый
#    каталог C:\Users\pplx_svc.<СУФФИКС> с данными первого цикла. Снимать профиль
#    нужно через Win32_UserProfile: только так уходит запись в реестре, из-за
#    которой Windows выбирает суффиксное имя. Неудача не глушится — остаток
#    попадёт в проверку чистоты ниже.
function Remove-PerplUserProfile {
    # Профиль ищется по SID из ProfileList (ProfileImagePath), а не по имени папки:
    # живой факт чистки после 8r5 — Windows выбирает следующему циклу установки
    # суффиксное имя каталога (pplx_svc.FOK-AI по прецеденту perpl_probe.FOK-AI), и
    # поиск по C:\Users\<имя> такого профиля не находит, оставляя и каталог, и
    # запись в реестре, из-за которой суффикс и появляется. SID передаёт вызывающий:
    # он известен до Remove-LocalUser, а после него имя уже не разрешается, и запись
    # ProfileList остаётся единственным следом профиля.
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [AllowEmptyString()][string]$Sid
    )
    if ([string]::IsNullOrWhiteSpace($Sid)) {
        Write-Warning "профиль ${Name}: SID неизвестен (учётки нет), по имени папки не ищу — профиль не снят"
        return
    }
    $prof = Get-PerplProfilePath -Sid $Sid
    if ([string]::IsNullOrWhiteSpace($prof)) {
        Write-Warning "профиль ${Name}: записи ProfileList для SID $Sid нет"
        return
    }
    if (-not (Test-Path -LiteralPath $prof)) {
        Write-Warning "профиль ${Name}: каталога $prof из ProfileList нет"
        return
    }
    $item = Get-CimInstance -ClassName Win32_UserProfile -ErrorAction SilentlyContinue |
        Where-Object { $_.LocalPath -eq $prof }
    if (-not $item) {
        Write-Warning "профиль ${prof}: записи Win32_UserProfile нет, каталог не снят"
        return
    }
    try {
        Remove-CimInstance -InputObject $item -ErrorAction Stop
    } catch {
        Write-Warning "профиль ${prof}: $($_.Exception.Message)"
    }
}
# Право «Вход в качестве элемента пакетного задания» (SeBatchLogonRight) снимается с
# политики узла вместе с каждой удаляемой учёткой: установщик выдаёт его учётке
# perpl_svc шагом accounts для разового задания пробы ключа в приёмке 8.2 и учётке
# pplx_svc шагом AgentSecrets для разовой задачи initdb, и без снятия политика
# оставила бы висячий SID удалённой учётки. Сам цикл правки политики — выгрузка
# secedit, правка строки права, применение, контрольная выгрузка — живёт одним общим
# помощником Invoke-PerplUserRightPolicy в common.psm1: своей копии снятие установки
# не держит. Код возврата secedit доказательством не служит — он бывает 1 и при
# успехе, поэтому решение принимает только контрольная выгрузка. Терпимо к
# отсутствию: SID в строке нет — помощник отвечает absent, и это не остаток.
function Remove-PerplBatchLogonRight {
    param([Parameter(Mandatory=$true)][string]$Sid)
    $cycle = Invoke-PerplUserRightPolicy -Right 'SeBatchLogonRight' -Sid $Sid -Mode remove
    return $cycle.result
}
if (-not $KeepAccounts) {
    # $accountsOk вычислен в предусловиях ДО удаления state\install (шаг 2).
    if (-not $accountsOk) {
        Write-Warning 'шаг accounts в журнале не зелёный — учётки установщиком не создавались, не удаляю'
    } else {
        foreach ($n in @((Get-PerplAccountSecretMap).Keys)) {
            if (($n -eq 'pplx_svc') -and (-not $ForceAccounts)) {
                # Решение архитектора 30.12.2026: без -ForceAccounts учётка pplx_svc
                # и её профиль с хранилищем остаются намеренно. Это не остаток и не
                # замечание: отдельная строка вывода, в problems не попадает, код 0
                # достижим. С -ForceAccounts учётка и профиль снимаются как прежде.
                $accountsIntentional += $n
                continue
            }
            $svcSid = ''
            if (Get-LocalUser -Name $n -ErrorAction SilentlyContinue) {
                $svcSid = [string](Get-LocalUser -Name $n).SID.Value
                $svcSidByName[$n] = $svcSid
                # Право SeBatchLogonRight снимаем по SID у каждой удаляемой учётки, как и
                # право входа в качестве службы ниже. Привязка к имени учётки оставляла
                # право pplx_svc на узле при -ForceAccounts: установщик выдаёт его там
                # шагом AgentSecrets для разовой задачи initdb, а политика держала
                # висячий SID удалённой учётки (дефект из замечаний 8r4). Права нет —
                # функция ответит absent и политику не тронет.
                try {
                    $null = Remove-PerplBatchLogonRight -Sid $svcSid
                } catch {
                    Write-Warning ('право SeBatchLogonRight: ' + $_.Exception.Message)
                    $policyLeft += $n
                }
                # Право «Вход в качестве службы» выдаёт nssm при set ObjectName (наша
                # копия — Set-PerplServiceLogonRight до создания службы), а снятие его не
                # трогало: живой 8r5 оставил в политике SID удалённой pplx_svc (…-1040 в
                # SeServiceLogonRight против базовой, отличие единственное). Снимаем по SID
                # у каждой удаляемой учётки: если права не было, функция ответит absent и
                # политику не тронет.
                try {
                    $null = Set-PerplServiceLogonRight -Sid $svcSid -Mode remove
                } catch {
                    Write-Warning ('право SeServiceLogonRight: ' + $_.Exception.Message)
                    $policyLeft += $n
                }
                Remove-LocalUser -Name $n
                $accountsRemoved += $n
                if (Get-LocalUser -Name $n -ErrorAction SilentlyContinue) {
                    Write-Warning "учётка $n не удалилась"
                    $exitCode = 2
                }
            }
            # SID снятой учётки передаётся в снятие профиля: после Remove-LocalUser имя
            # не разрешается, а запись ProfileList по SID ещё есть.
            Remove-PerplUserProfile -Name $n -Sid $svcSid
        }
    }
}

# 4. Исключение Defender. Машинная переменная NGROK_AUTHTOKEN не стирается:
#    она принадлежит владельцу, нужна модулю 11 при повторной установке, и
#    асимметрия с DEEPSEEK_API_KEY и MCP_BEARER, которые снятие не трогает,
#    была бы непоследовательной. Решение архитектора 30.12.2026.
try { Remove-MpPreference -ExclusionPath $Root -ErrorAction SilentlyContinue } catch { }

# 4а. Задачи планировщика, которые ставит установщик: PerplInitdb, и при
#     жёстком убийстве установки между регистрацией и finally задача переживает
#     снятие с паролем уже удалённой учётки, а итог звучал «чисто». Снимается
#     ровно это имя. Маска 'Perpl*' не годится: под неё попадают задачи окна
#     (perpl-window-restore, perpl-window-tunnel и остальные) и резерв владельца
#     perpl-tunnel-mgmt-temp, то есть страховка уничтожалась бы в тот самый
#     момент, когда канал снимают и она нужна (блокер 2 P4E, 31.12.2026).
#     Разовые задания CLI хранилища (D100, дополнение аудитора): шаги 88 и 89
#     ставят задания perpl-vault-cli-<метка>, в описании которых лежит значение
#     ключа. Убийство процесса оставляет задание жить: finally не выполняется.
#     Поэтому снятие находит их само и убирает по точному префиксу имени, а не
#     по широкой маске: маска 'perpl-*' унесла бы задания окна и резерв
#     владельца. Найденные имена входят в тот же список, что и PerplInitdb,
#     поэтому проверка чистоты ищет их тем же точным перечнем.
$installerTasks = @('PerplInitdb')
$vaultCliPrefix = 'perpl-vault-cli-'
foreach ($t in @(Get-ScheduledTask -ErrorAction SilentlyContinue)) {
    $taskName = [string]$t.TaskName
    if ($taskName.StartsWith($vaultCliPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        if ($installerTasks -notcontains $taskName) { $installerTasks += $taskName }
    }
}
foreach ($tn in $installerTasks) {
    $t = Get-ScheduledTask -TaskName $tn -ErrorAction SilentlyContinue
    if (-not $t) { continue }
    try {
        Unregister-ScheduledTask -TaskName $t.TaskName -Confirm:$false -ErrorAction Stop
        $tasksRemoved += $t.TaskName
    } catch { Write-Warning "задача $($t.TaskName): $($_.Exception.Message)" }
}

# 5. Проверка чистоты по позициям, которые удаление обещает: службы стека,
#    каталоги снятого списка, учётки, снятые на шаге 3. Раньше сообщение
#    печаталось до проверки и каталоги с учётками не проверялись вовсе, поэтому
#    «чисто» могло звучать при остатках.
$problems = @()
$left = @((Get-Service | Where-Object { $_.Name -match '^perpl-|^AgentSecrets' }))
if ($left.Count -gt 0) { $problems += ('службы остались: ' + (($left | ForEach-Object { $_.Name }) -join ', ')) }
$dirsLeft = @()
foreach ($rel in $dirsRemoved) { if (Test-Path (Join-Path $Root $rel)) { $dirsLeft += $rel } }
if ($dirsLeft.Count -gt 0) { $problems += ('каталоги остались: ' + ($dirsLeft -join ', ')) }
$accountsLeft = @()
foreach ($n in $accountsRemoved) { if (Get-LocalUser -Name $n -ErrorAction SilentlyContinue) { $accountsLeft += $n } }
if ($accountsLeft.Count -gt 0) { $problems += ('учётки остались: ' + ($accountsLeft -join ', ')) }
# Право SeBatchLogonRight, которое не удалось снять, тоже остаток: политика узла
# держала бы SID удалённой учётки.
if ($policyLeft.Count -gt 0) { $problems += ('право SeBatchLogonRight не снято: ' + ($policyLeft -join ', ')) }
# Учётка, пропущенная из-за отсутствия -ForceAccounts, — такой же остаток: раньше
# она не попадала в проверку, и снятие отвечало «чисто» при живой учётке.
# Намеренный остаток pplx_svc без -ForceAccounts в problems не идёт: так решено
# 30.12.2026, иначе код 0 недостижим по построению.
# Задачи установщика, пережившие снятие, — остаток: проверка чистоты их видит.
# Считаются по тому же точному списку, что и снятие: задача окна или резерв
# владельца остатком установки не являются, и предупреждать о них нельзя, иначе
# снятие вечно отвечает кодом 2 на чужой страховке.
$tasksLeft = @()
foreach ($tn in $installerTasks) {
    if (Get-ScheduledTask -TaskName $tn -ErrorAction SilentlyContinue) { $tasksLeft += $tn }
}
if ($tasksLeft.Count -gt 0) { $problems += ('задачи остались: ' + ($tasksLeft -join ', ')) }
# Исключение Defender: Remove-MpPreference глушится, поэтому остаток иначе невидим.
$mpLeft = @()
try { $mpLeft = @((Get-MpPreference -ErrorAction Stop).ExclusionPath | Where-Object { $_ -eq $Root }) } catch { }
if ($mpLeft.Count -gt 0) { $problems += ('исключение Defender осталось: ' + $Root) }
# Профиль переживает снятие учётки и остаётся за удалённым SID, поэтому остаток
# обязан звучать независимо от того, чем закончилось удаление учётки.
$profilesLeft = @()
foreach ($n in @((Get-PerplAccountSecretMap).Keys)) {
    # Намеренный остаток pplx_svc без -ForceAccounts остатком не считается: иначе код 0
    # недостижим на любой машине с живым профилем хранилища. Прочие профили — остаток.
    if (($n -eq 'pplx_svc') -and (-not $ForceAccounts)) { continue }
    # Профиль ищется по SID в ProfileList, а не по папке C:\Users\<имя>: повторная
    # установка даёт суффиксную папку (pplx_svc.FOK-AI по прецеденту
    # perpl_probe.FOK-AI), и проверка по имени отвечала «чисто» при живом профиле.
    # Запись ProfileList без каталога — тоже остаток: вход учётки получил бы профиль
    # прошлой установки. SID известен из снятия, пока учётка была; живая учётка даёт
    # его сама. Неизвестный SID — предупреждение, а не молчаливая зелень.
    $checkSid = [string]$svcSidByName[$n]
    if (-not $checkSid) {
        $liveUser = Get-LocalUser -Name $n -ErrorAction SilentlyContinue
        if ($liveUser) { $checkSid = [string]$liveUser.SID.Value }
    }
    if (-not $checkSid) {
        Write-Warning "профиль ${n}: SID неизвестен, запись ProfileList не проверена — профиль по имени папки не ищу"
        continue
    }
    $profPath = Get-PerplProfilePath -Sid $checkSid
    if (-not [string]::IsNullOrWhiteSpace($profPath)) { $profilesLeft += $n }
}
if ($profilesLeft.Count -gt 0) { $problems += ('профили остались: ' + ($profilesLeft -join ', ')) }
foreach ($msg in $problems) { Write-Warning $msg }
if ($problems.Count -gt 0) { $exitCode = 2 }

# 6. Журнал установки удаляется только при чистом снятии, и решение принимается
#    здесь, после проверки чистоты. Код 2 ставится не только незакрытой базой и
#    сорванной копией: службы (шаг 1), учётки (шаг 3) и сама проверка чистоты
#    (шаг 5) тоже отвечают кодом 2, а к этому времени каталог state\install был
#    бы уже удалён шагом 2. Без журнала повторное снятие отказывает текстом
#    «журнал установки не найден», и остатки после кода 2 убираются только
#    вручную. Поэтому шаг 2 каталог state\install не трогает, а судьба журнала
#    решается по коду возврата: 0 — каталог удаляется, 2 — остаётся намеренно.
#    Остатком каталог не считается ни в одном из исходов (D95).
#    Удаление начинается с переименования каталога целиком (D97): занятость
#    любого файла внутри или самого каталога обнаруживается на переименовании,
#    до первого удаления, и журнал тогда не двигается вовсе. Рекурсивное
#    удаление каталога сразу уносило журнал по пути, а занятый файл обрывал
#    удаление уже после гибели журнала, и итог всё равно сообщал, что журнал
#    оставлен намеренно. Остаток прерванного снятия разбирается в начале
#    снятия, до проверки журнала, поэтому здесь соседа быть не может.
$journalKept = $false
if (-not $KeepState) {
    $installState = Join-Path $Root 'state\install'
    $installAside = Join-Path $Root 'state\install~'
    $workState = $null
    if ($exitCode -eq 0 -and (Test-Path -LiteralPath $installState)) {
        try {
            Rename-Item -LiteralPath $installState -NewName 'install~' -ErrorAction Stop
            $workState = $installAside
        } catch {
            # Каталог не тронут: журнал на месте, повтор снятия возможен.
            Write-Warning "каталог state\install: $($_.Exception.Message)"
            $exitCode = 2
        }
    }
    if ($workState) {
        $journalInWork = Join-Path $workState (Split-Path -Leaf $journal)
        $restRemoved = $true
        foreach ($child in @(Get-ChildItem -LiteralPath $workState -Force)) {
            if ([System.IO.Path]::GetFullPath($child.FullName) -eq [System.IO.Path]::GetFullPath($journalInWork)) { continue }
            try {
                Remove-Item -LiteralPath $child.FullName -Recurse -Force -ErrorAction Stop
            } catch {
                Write-Warning "каталог state\install: $($_.Exception.Message)"
                $exitCode = 2
                $restRemoved = $false
                break
            }
        }
        if ($restRemoved -and (Test-Path -LiteralPath $journalInWork)) {
            # Журнал — последним: до него удаление обязано пройти целиком.
            try {
                Remove-Item -LiteralPath $journalInWork -Force -ErrorAction Stop
            } catch {
                Write-Warning "журнал установки: $($_.Exception.Message)"
                $exitCode = 2
            }
        }
        if ($restRemoved -and -not (Test-Path -LiteralPath $journalInWork)) {
            try {
                Remove-Item -LiteralPath $workState -Force -ErrorAction Stop
            } catch {
                Write-Warning "каталог state\install: $($_.Exception.Message)"
                $exitCode = 2
            }
        }
        # Код 2: журнал возвращается на своё место, иначе повторное снятие
        # откажет «журнал установки не найден» (D91, D95).
        if ($exitCode -ne 0 -and (Test-Path -LiteralPath $journalInWork) -and
                ([System.IO.Path]::GetFullPath($journalInWork) -ne [System.IO.Path]::GetFullPath($journal))) {
            try {
                if (-not (Test-Path -LiteralPath $installState)) {
                    $null = New-Item -ItemType Directory -Path $installState -Force -ErrorAction Stop
                }
                Move-Item -LiteralPath $journalInWork -Destination $journal -ErrorAction Stop
            } catch {
                Write-Warning ('журнал установки: ' + $_.Exception.Message + '; файл остался по пути ' + $journalInWork)
                $exitCode = 2
            }
        }
        if ($exitCode -ne 0 -and (Test-Path -LiteralPath $installAside) -and
                [System.IO.Path]::GetFullPath($workState) -ne [System.IO.Path]::GetFullPath($installState)) {
            Write-Warning ('каталог state\install~ остался с неудалённым содержимым: ' + $workState)
        }
    }
    # Признак «журнал оставлен» ставится по файлу на диске, а не по ходу ветки:
    # итог обязан говорить о том, что есть, и молчать об удалённом.
    $journalKept = Test-Path -LiteralPath $journal
}

# 6а. Конец прогона снятия (D100, блокер Б1): закрывается только чистым снятием.
#     При коде 2 отметки конца нет, прогон остаётся незаконченным, и установка
#     поверх него отказывает, а не пропускает шаги (см. 0а). Чистое снятие без
#     -KeepState убирает журнал вместе с state\install в разделе 6: писать некуда
#     и незачем, и файл заново не создаётся. С -KeepState журнал остаётся, поэтому
#     прогон закрывается отметкой, иначе следующая установка приняла бы законченное
#     снятие за оборванное.
if ($exitCode -eq 0 -and (Test-Path -LiteralPath $journal)) {
    Write-PerplJournal -Event run_end -Step 'uninstall-fok'
}

Write-Host ('Откат завершён' + $(if ($exitCode -ne 0) { ' с замечаниями (код ' + $exitCode + ', есть остатки — см. предупреждения выше)' } else { ' чисто' }) + '. Проверка:')
Write-Host ('services_left=' + $left.Count)
Write-Host ('dirs_left=' + $dirsLeft.Count)
Write-Host ('accounts_left=' + $accountsLeft.Count)
Write-Host ('tasks_left=' + $tasksLeft.Count)
if ($accountsIntentional.Count -gt 0) { Write-Host 'оставлено намеренно (pplx_svc, для удаления -ForceAccounts)' }
Write-Host ('profiles_left=' + $profilesLeft.Count)
Write-Host ('backup=' + $(if ($backupRoot) { $backupRoot } else { '' }))
Write-Host ('backup_files=' + $backupFiles)
Write-Host ('backup_bytes=' + $backupBytes)
if ($backupRoot -and -not $backupPartial) {
    # Копия данных — намеренный остаток: она и есть страховка снятия. Внутри
    # DPAPI-блобы той учётной записи, под которой шла установка: читать копию
    # можно только из-под неё же.
    # Что именно скопировано, зависит от живой базы: под записью каталог базы в
    # копию не идёт, и отчёт не имеет права называть его скопированным (D90).
    $copiedData = $(if ($pgLeft) { 'state\secrets' } else { 'state\secrets и state\pgsql-data' })
    Write-Host ('копия данных оставлена намеренно: ' + $backupRel + ' (' + $copiedData + ')')
    Write-Host 'копия содержит DPAPI-блобы учётной записи установки: чтение требует той же учётной записи'
}
if ($backupPartial) {
    # Частичная копия страховкой не является: говорим прямо, иначе оператор
    # принял бы её за копию данных (D86).
    Write-Host ('частичная копия данных: ' + $backupRel + ', файлов ' + $backupFiles + ' — как страховка не годится, источники не удалялись')
}
if ($backupKept) {
    Write-Host 'каталог state\backup сохранён целиком: снятие в нём ничего не удаляет'
}
if ($pgLeft) {
    # Отказ назван в итоге, а не только предупреждением выше (D90).
    Write-Host 'каталог state\pgsql-data не копировался и не удалялся: служба AgentSecretsPostgres не остановлена'
}
if ($journalKept) {
    # Журнал оставлен намеренно: без него повторное снятие отказывает (D91, D95).
    Write-Host 'каталог state\install оставлен намеренно: журнал нужен повторному снятию'
}
if ($pgLeft) {
    # Секреты при живой базе не удаляются: база ими пользуется (D91).
    Write-Host 'каталог state\secrets оставлен на месте: база не остановлена, секреты ей нужны'
}
Write-Host ('root_exists=' + (Test-Path $Root))
Write-Host ('ngrok_left=' + (Test-Path (Join-Path $Root 'ngrok\ngrok.exe')))
# Замороженные носители значений переживают снятие намеренно: политика канала
# хранит внутри значение токена моста, а бинарь ngrok нужен модулю 05 при
# повторной установке. Права на политике включают запись для perpl_svc, поэтому
# после удаления учётки запись остаётся за её SID.
Write-Host 'замороженные носители значений переживают снятие: config\ngrok-policy.yml (внутри значение токена моста, права SYSTEM/Администраторы/perpl_svc) и ngrok\ngrok.exe'
exit $exitCode
