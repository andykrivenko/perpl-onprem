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
$journal = Join-Path $JournalDir 'install-journal.jsonl'
if (-not (Test-Path $journal)) { throw "журнал установки не найден: $journal — откат возможен только после установки этим установщиком" }
$nssmExe = Join-Path $Root 'releases\nssm\nssm.exe'

# Журнал читаем ДО удаления каталогов: state\install входит в список шага 2,
# а решение об учётках (шаг 3) зависит от зелёного шага accounts в журнале.
$accountsOk = $false
foreach ($line in [System.IO.File]::ReadLines($journal)) {
    if ($line -match '"step":"accounts"' -and $line -match '"event":"ok"') { $accountsOk = $true; break }
}

# 1. Службы стека окна 8.1 (+ 8.2 на случай их наличия): стоп -> ждать Stopped -> снять.
$services = @(
    'perpl-watchdog-fok', 'perpl-ngrok-fok', 'perpl-ngrok-bridge', 'perpl-worker', 'perpl-prefect',
    'perpl-limit', 'perpl-bridge', 'perpl-engine',
    'AgentSecretsKeychain', 'AgentSecretsOpaque', 'AgentSecretsApi', 'AgentSecretsPostgres'
)
foreach ($s in $services) {
    try {
        if (-not (Get-Service -Name $s -ErrorAction SilentlyContinue)) { continue }
        $null = Stop-PerplService -Name $s -TimeoutSec 60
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
if (-not $KeepState) {
    $sources = @('state\secrets', 'state\pgsql-data')
    $present = @($sources | Where-Object { Test-Path -LiteralPath (Join-Path $Root $_) })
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
            # Копия секретов не должна читаться посторонними: права донора плюс
            # только система и администраторы, наследование снято.
            & icacls $backupRoot /inheritance:r /grant:r '*S-1-5-18:(F)' '*S-1-5-32-544:(F)' | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "icacls копии данных вернул $LASTEXITCODE" }
            $backupFiles = @(Get-ChildItem -LiteralPath $backupRoot -Recurse -File -Force -ErrorAction SilentlyContinue).Count
            $backupBytes = [int64]((Get-ChildItem -LiteralPath $backupRoot -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum)
        } catch {
            # Без копии данные не уничтожаются: источники остаются на диске и
            # попадают в проверку чистоты как остатки.
            Write-Warning "копия данных перед удалением не сделана: $($_.Exception.Message) — каталоги хранилища и базы не удаляю"
            $backupRoot = $null
            $backupRel = $null
            $backupFiles = 0
            $backupBytes = 0
            $backupSkip = $present
            $exitCode = 2
        }
    }
}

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
        'state\secrets', 'state\pgsql-data', 'state\perpl-profil-uzla.json',
        # Манифест развёртываний лежит в корне установки: его кладёт шаг
        # каталога, поэтому снятие установки убирает и его. Слово архитектора
        # 30.12.2026: это артефакт установки, а не файл оператора.
        'prefect.yaml',
        'logs'
    )
    foreach ($rel in $dirs) {
        $p = Join-Path $Root $rel
        if (-not (Test-Path $p)) { continue }
        if ($backupSkip -contains $rel) {
            # Источник остаётся: копия не получилась. Попадает в проверку чистоты.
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
# оставила бы висячий SID удалённой учётки. Способ тот же, что в установщике: выгрузка secedit, правка
# строки права, configure, контрольная выгрузка. Код возврата secedit
# доказательством не служит — он бывает 1 и при успехе, поэтому решение принимает
# только контрольная выгрузка. Терпимо к отсутствию: SID в строке нет — пропуск,
# это не остаток.
function ConvertTo-PerplRightSid {
    # Запись права в выгрузке secedit приходит в двух видах: SID со звёздочкой
    # (*S-1-5-18) и имя учётной записи, причём имя secedit пишет для ЛОКАЛЬНОЙ
    # учётки (живой FOK 31.12.2026: «SeBatchLogonRight = perpl_probe,*S-1-5-32-544»).
    # Сверка по строке такую запись не находит, и снятие уходило бы с ответом
    # «absent», оставляя право на узле. Сравниваем только по SID; неразрешимая
    # запись остаётся несопоставленной.
    param([Parameter(Mandatory=$true)][string]$Entry)
    $text = ([string]$Entry).Trim()
    if (-not $text) { return $null }
    if ($text -match '^\*?S-1-[\d-]+$') { return ($text -replace '^\*', '') }
    # Локальный SAM первым: на доменном узле NTAccount один увёл бы к доменной учётке
    # с тем же именем, а secedit пишет в политику узла локальную.
    try { $local = Get-LocalUser -Name $text -ErrorAction Stop; if ($local -and $local.SID) { return [string]$local.SID.Value } } catch { }
    try { return [string]([System.Security.Principal.NTAccount]::new($text).Translate([System.Security.Principal.SecurityIdentifier]).Value) } catch { return $null }
}

function Remove-PerplBatchLogonRight {
    param([Parameter(Mandatory=$true)][string]$Sid)
    $secedit = Join-Path $env:SystemRoot 'System32\secedit.exe'
    $tag = [guid]::NewGuid().ToString('N')
    $src = Join-Path $env:TEMP ('perpl-right-' + $tag + '-src.inf')
    $dst = Join-Path $env:TEMP ('perpl-right-' + $tag + '-dst.inf')
    $db = Join-Path $env:TEMP ('perpl-right-' + $tag + '.sdb')
    $toolError = ''
    try {
        try { $null = Invoke-PerplProcess -FilePath $secedit -Arguments ('/export /cfg "' + $src + '" /areas USER_RIGHTS') -WorkingDirectory $env:SystemRoot -TimeoutSec 180 } catch { $toolError = $_.Exception.Message }
        if (-not (Test-Path $src)) { throw ('политика не выгружена. ' + $toolError) }
        $lines = @(Get-Content -Path $src -Encoding Unicode)
        $idx = -1
        for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match '^\s*SeBatchLogonRight\s*=') { $idx = $i; break } }
        $entries = @()
        if ($idx -ge 0) {
            $value = [string](($lines[$idx] -split '=', 2)[1]).Trim()
            if ($value) { $entries = @($value -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ }) }
        }
        # Своя запись узнаётся по SID, а не по строке: secedit пишет SID со звёздочкой
        # (*S-1-5-18), а локальную учётку — именем (perpl_svc). Сверка по строке такого
        # права не находила, и снятие уходило с ответом «absent», оставляя запись на узле.
        $present = [bool](@($entries | Where-Object { (ConvertTo-PerplRightSid -Entry $_) -eq $Sid }).Count -gt 0)
        if (-not $present) { return 'absent' }
        # Снятие убирает запись в любом виде — и имя, и *SID: иначе вторая запись того
        # же права переживёт снятие и контрольная выгрузка снова его найдёт.
        $entries = @($entries | Where-Object { (ConvertTo-PerplRightSid -Entry $_) -ne $Sid })
        $lines[$idx] = 'SeBatchLogonRight = ' + ($entries -join ',')
        Set-Content -Path $dst -Value $lines -Encoding Unicode
        try { $null = Invoke-PerplProcess -FilePath $secedit -Arguments ('/configure /db "' + $db + '" /cfg "' + $dst + '" /areas USER_RIGHTS /quiet') -WorkingDirectory $env:SystemRoot -TimeoutSec 300 } catch { $toolError = $_.Exception.Message }
        # Контрольная выгрузка: она и только она решает, применилась ли политика.
        Remove-Item -Path $src -Force -ErrorAction SilentlyContinue
        try { $null = Invoke-PerplProcess -FilePath $secedit -Arguments ('/export /cfg "' + $src + '" /areas USER_RIGHTS') -WorkingDirectory $env:SystemRoot -TimeoutSec 180 } catch { $toolError = $_.Exception.Message }
        $check = @()
        if (Test-Path $src) {
            foreach ($line in @(Get-Content -Path $src -Encoding Unicode)) {
                if ($line -match '^\s*SeBatchLogonRight\s*=') {
                    $v = [string](($line -split '=', 2)[1]).Trim()
                    if ($v) { $check = @($v -split ',' | ForEach-Object { $_.Trim() }) }
                    break
                }
            }
        }
        $stillPresent = [bool](@($check | Where-Object { (ConvertTo-PerplRightSid -Entry $_) -eq $Sid }).Count -gt 0)
        if ($stillPresent) { throw ('право SeBatchLogonRight не снято: контрольная выгрузка его содержит. ' + $toolError) }
        return 'removed'
    } finally {
        foreach ($f in @($src, $dst, $db)) { Remove-Item -Path $f -Force -ErrorAction SilentlyContinue }
    }
}

if (-not $KeepAccounts) {
    # $accountsOk вычислен в предусловиях ДО удаления state\install (шаг 2).
    if (-not $accountsOk) {
        Write-Warning 'шаг accounts в журнале не зелёный — учётки установщиком не создавались, не удаляю'
    } else {
        foreach ($n in @('perpl_eng', 'perpl_svc', 'pplx_svc')) {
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
$installerTasks = @('PerplInitdb')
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
foreach ($n in @('perpl_eng', 'perpl_svc', 'pplx_svc')) {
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
if ($backupRoot) {
    # Копия данных — намеренный остаток: она и есть страховка снятия. Внутри
    # DPAPI-блобы той учётной записи, под которой шла установка: читать копию
    # можно только из-под неё же.
    Write-Host ('копия данных оставлена намеренно: ' + $backupRel + ' (state\secrets и state\pgsql-data)')
    Write-Host 'копия содержит DPAPI-блобы учётной записи установки: чтение требует той же учётной записи'
}
if ($backupKept) {
    Write-Host 'каталог state\backup сохранён целиком: снятие в нём ничего не удаляет'
}
Write-Host ('root_exists=' + (Test-Path $Root))
Write-Host ('ngrok_left=' + (Test-Path (Join-Path $Root 'ngrok\ngrok.exe')))
# Замороженные носители значений переживают снятие намеренно: политика канала
# хранит внутри значение токена моста, а бинарь ngrok нужен модулю 05 при
# повторной установке. Права на политике включают запись для perpl_svc, поэтому
# после удаления учётки запись остаётся за её SID.
Write-Host 'замороженные носители значений переживают снятие: config\ngrok-policy.yml (внутри значение токена моста, права SYSTEM/Администраторы/perpl_svc) и ngrok\ngrok.exe'
exit $exitCode
