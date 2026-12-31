# 01-accounts.ps1 — служебные учётные записи perpl_eng, perpl_svc, pplx_svc.
# Локальные; пароли генерируются установщиком, держатся только в памяти процесса
# и заносятся в хранилище FOK модулем 07 (когда хранилище поднято). Не печатаются
# и не пишутся в файлы.
#
# Ограничение возобновления: если установка упадёт между 01 и 07, учётки уже
# существуют, а паролей в хранилище нет. Обработка: модуль 07 перегенерирует
# пароли существующим учёткам тем же вызовом (Set-LocalUser), а не только новым.

function Set-PerplBatchLogonRight {
    # Право «Вход в качестве элемента пакетного задания» (SeBatchLogonRight) на политике
    # узла: выдача и снятие через secedit — выгрузка политики, правка строки права,
    # configure, ОБЯЗАТЕЛЬНАЯ проверка контрольной выгрузкой. Код возврата secedit
    # доказательством не служит: он бывает 1 и при успехе, поэтому решение принимает
    # только состояние политики в контрольной выгрузке.
    # Нужно потому, что проба ключа приёмки 8.2 запускается разовым заданием
    # планировщика от perpl_svc: запуск с учётными данными из session 0 падает
    # 0xC0000142 STATUS_DLL_INIT_FAILED у любой учётки (живой прогон FOK 31.12.2026),
    # а без права планировщик отказывает 0x80070569 до старта задания.
    param(
        [Parameter(Mandatory=$true)][string]$Sid,
        [Parameter(Mandatory=$true)][ValidateSet('add', 'remove')][string]$Mode
    )
    $secedit = Join-Path $env:SystemRoot 'System32\secedit.exe'
    $tag = [guid]::NewGuid().ToString('N')
    $src = Join-Path $env:TEMP ('perpl-right-' + $tag + '-src.inf')
    $dst = Join-Path $env:TEMP ('perpl-right-' + $tag + '-dst.inf')
    $db = Join-Path $env:TEMP ('perpl-right-' + $tag + '.sdb')
    $toolError = ''
    try {
        try { $null = Invoke-PerplProcess -FilePath $secedit -Arguments ('/export /cfg "' + $src + '" /areas USER_RIGHTS') -WorkingDirectory $env:SystemRoot -TimeoutSec 180 } catch { $toolError = $_.Exception.Message }
        if (-not (Test-Path $src)) { throw ('право SeBatchLogonRight: политика не выгружена. ' + $toolError) }
        $lines = @(Get-Content -Path $src -Encoding Unicode)
        $idx = -1
        for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match '^\s*SeBatchLogonRight\s*=') { $idx = $i; break } }
        $entries = @()
        if ($idx -ge 0) {
            $value = [string](($lines[$idx] -split '=', 2)[1]).Trim()
            if ($value) { $entries = @($value -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ }) }
        }
        # SID в выгруженной политике идёт со звёздочкой: *S-1-5-18. Своя запись узнаётся
        # в обоих видах, чтобы повторная установка не плодила дубль.
        $needle = '*' + $Sid
        $present = [bool](@($entries | Where-Object { $_ -eq $Sid -or $_ -eq $needle }).Count -gt 0)
        # Идемпотентность: право уже стоит — не трогаем, откат на него не регистрируется.
        if ($Mode -eq 'add' -and $present) { return @{ result = 'already-present'; entries = $entries.Count } }
        if ($Mode -eq 'remove' -and -not $present) { return @{ result = 'absent'; entries = $entries.Count } }
        if ($Mode -eq 'remove') {
            $entries = @($entries | Where-Object { $_ -ne $Sid -and $_ -ne $needle })
        } else {
            $entries += $needle
        }
        $newLine = 'SeBatchLogonRight = ' + ($entries -join ',')
        if ($idx -ge 0) {
            $lines[$idx] = $newLine
        } else {
            # Строки права нет: она дописывается в раздел [Privilege Rights], потому что
            # secedit читает права только оттуда.
            $section = -1
            for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match '^\s*\[Privilege Rights\]') { $section = $i; break } }
            if ($section -lt 0) { throw 'право SeBatchLogonRight: в выгруженной политике нет раздела [Privilege Rights]' }
            $grown = New-Object System.Collections.Generic.List[string]
            for ($i = 0; $i -lt $lines.Count; $i++) {
                $grown.Add($lines[$i])
                if ($i -eq $section) { $grown.Add($newLine) }
            }
            $lines = $grown.ToArray()
        }
        Set-Content -Path $dst -Value $lines -Encoding Unicode
        try { $null = Invoke-PerplProcess -FilePath $secedit -Arguments ('/configure /db "' + $db + '" /cfg "' + $dst + '" /areas USER_RIGHTS /overwrite') -WorkingDirectory $env:SystemRoot -TimeoutSec 300 } catch { $toolError = $_.Exception.Message }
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
        $nowPresent = [bool](@($check | Where-Object { $_ -eq $Sid -or $_ -eq $needle }).Count -gt 0)
        if ($Mode -eq 'add' -and -not $nowPresent) { throw ('право SeBatchLogonRight не выдано: контрольная выгрузка его не содержит. ' + $toolError) }
        if ($Mode -eq 'remove' -and $nowPresent) { throw ('право SeBatchLogonRight не снято: контрольная выгрузка его содержит. ' + $toolError) }
        return @{ result = $(if ($Mode -eq 'add') { 'added' } else { 'removed' }); entries = $check.Count }
    } finally {
        foreach ($f in @($src, $dst, $db)) { Remove-Item -Path $f -Force -ErrorAction SilentlyContinue }
    }
}

Invoke-PerplStep -Name 'accounts' -Body {
    $accounts = @('perpl_eng', 'perpl_svc', 'pplx_svc')
    $result = @{}
    foreach ($name in $accounts) {
        $exists = [bool](Get-LocalUser -Name $name -ErrorAction SilentlyContinue)
        # Генерация: 32 символа, криптографический генератор.
        $bytes = New-Object byte[] 32
        [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        $password = [Convert]::ToBase64String($bytes)
        $sec = ConvertTo-SecureString $password -AsPlainText -Force
        if ($exists) {
            Set-LocalUser -Name $name -Password $sec
            $result[$name] = 'reset-password'
        } else {
            New-LocalUser -Name $name -Password $sec -Description 'Perpl_onprem service account (installer)' -UserMayNotChangePassword -PasswordNeverExpires | Out-Null
            $result[$name] = 'created'
            # Откат: учётки, созданные установщиком, снимаются откатом.
            Register-PerplRollback -Undo { param($a) Remove-LocalUser -Name $a -ErrorAction SilentlyContinue } -UndoArgs @($name)
        }
        # Единственный реестр паролей — в common.psm1: пишем через его функцию,
        # иначе шаги 06/07 читают другую переменную и пароль теряется.
        Set-PerplAccountPassword -Name $name -Password $password
        # read-back
        $u = Get-LocalUser -Name $name -ErrorAction SilentlyContinue
        if (-not $u) { throw "учётка $name не найдена после создания (read-back)" }
    }
    # Право входа в пакетном режиме для perpl_svc: приёмка 8.2 запускает пробу
    # ключа разовым заданием планировщика от этой учётки (запуск с учётными
    # данными из session 0 падает 0xC0000142, живой прогон FOK 31.12.2026), а без
    # права планировщик отказывает 0x80070569 до старта задания. SID берётся у
    # учётки, не по имени: локализованное имя на узле ничего не доказывает.
    $svcUser = Get-LocalUser -Name 'perpl_svc' -ErrorAction SilentlyContinue
    if (-not $svcUser) { throw 'учётка perpl_svc не найдена: право SeBatchLogonRight не выдано' }
    $svcSid = [string]$svcUser.SID.Value
    $batch = Set-PerplBatchLogonRight -Sid $svcSid -Mode add
    if ($batch.result -eq 'added') {
        # Откат снимает только выданное установщиком: право, стоявшее до него, не
        # трогается, иначе снятие уносило бы чужую настройку узла.
        Register-PerplRollback -Undo { param($s) $null = Set-PerplBatchLogonRight -Sid $s -Mode remove } -UndoArgs @($svcSid)
    }
    # Уровень прав: pplx_svc — обычная (хранилище), perpl_eng/perpl_svc — по ходу этапа 8.2.
    # В журнал — только факт и длина списка права, без значений политики.
    return @{ accounts = $result; batch_logon_right = @{ result = $batch.result; entries = $batch.entries } }
}
