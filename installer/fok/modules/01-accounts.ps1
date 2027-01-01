# 01-accounts.ps1 — служебные учётные записи perpl_eng, perpl_svc, pplx_svc.
# Локальные; пароли генерируются установщиком, держатся только в памяти процесса
# и заносятся в хранилище FOK модулем 07 (когда хранилище поднято). Не печатаются
# и не пишутся в файлы.
#
# Ограничение возобновления: если установка упадёт между 01 и 07, учётки уже
# существуют, а паролей в хранилище нет. Обработка: модуль 07 перегенерирует
# пароли существующим учёткам тем же вызовом (Set-LocalUser), а не только новым.

# Сверка записи права по SID — одна на весь установщик, ConvertTo-PerplRightSid в
# common.psm1. Своей копии здесь нет: раньше она была, копии разошлись, и модуль
# проверял форму SID иначе, чем помощник права в common. Модуль видит общую функцию,
# потому что дот-сорсится в область, где common уже импортирован.

function Set-PerplBatchLogonRight {
    # Право «Вход в качестве элемента пакетного задания» (SeBatchLogonRight) на политике
    # узла: выдача и снятие. Сам цикл правки политики — выгрузка, правка строки права,
    # применение и ОБЯЗАТЕЛЬНАЯ проверка контрольной выгрузкой — живёт одним общим
    # помощником Invoke-PerplUserRightPolicy в common.psm1: раньше он лежал четырьмя
    # копиями, и копии разошлись. Код возврата secedit доказательством не служит: он
    # бывает 1 и при успехе, поэтому решение принимает только состояние политики в
    # контрольной выгрузке.
    # Нужно потому, что проба ключа приёмки 8.2 запускается разовым заданием
    # планировщика от perpl_svc: запуск с учётными данными из session 0 падает
    # 0xC0000142 STATUS_DLL_INIT_FAILED у любой учётки (живой прогон FOK 31.12.2026),
    # а без права планировщик отказывает 0x80070569 до старта задания.
    param(
        [Parameter(Mandatory=$true)][string]$Sid,
        [Parameter(Mandatory=$true)][ValidateSet('add', 'remove')][string]$Mode
    )
    return Invoke-PerplUserRightPolicy -Right 'SeBatchLogonRight' -Sid $Sid -Mode $Mode
}

Invoke-PerplStep -Name 'accounts' -Body {
    # Список служебных учёток берётся из общего места в common.psm1: там же лежат
    # имена их секретов в хранилище узла. Свой список здесь разошёлся бы с шагом 07
    # и с приёмкой молча (дефект D57).
    $accounts = @((Get-PerplAccountSecretMap).Keys)
    $result = @{}
    foreach ($name in $accounts) {
        $exists = [bool](Get-LocalUser -Name $name -ErrorAction SilentlyContinue)
        # Генерация: 32 символа, криптографический генератор.
        $bytes = New-Object byte[] 32
        [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        $password = [Convert]::ToBase64String($bytes)
        $sec = ConvertTo-SecureString $password -AsPlainText -Force
        # Пароль записывается до смены учётной записи: память, затем хранилище
        # узла, и только потом смена (дефект D57, вторичный аудит). Обрыв сразу
        # после смены пароля иначе терял бы его навсегда — на узле он уже новый,
        # а узнать его неоткуда. Единственный писатель — Set-PerplAccountPassword.
        Set-PerplAccountPassword -Name $name -Password $password
        if ($exists) {
            Set-LocalUser -Name $name -Password $sec
            $result[$name] = 'reset-password'
        } else {
            # Дефект D11 замечаний 8r6: флага «профиль был до установки» нет. Он решался
            # догадкой по папке C:\Users\<имя>, а живой 8r5 оставил там папку прошлого
            # прогона; у созданной учётки SID новый, её запись ProfileList и каталог
            # созданы установкой, поэтому откат снимает профиль по SID всегда.
            New-LocalUser -Name $name -Password $sec -Description 'Perpl_onprem service account (installer)' -UserMayNotChangePassword -PasswordNeverExpires | Out-Null
            $result[$name] = 'created'
            # Откат: учётки, созданные установщиком, снимаются откатом вместе с профилем,
            # созданным установкой (живой 8r5: откат снимал только учётку, профиль и куст
            # HKU\<SID> оставались, профиль pplx_svc снять не удалось). Порядок в откате:
            # ACE учётки снимает откат модуля 06 (он зарегистрирован позже и идёт раньше),
            # затем профиль, затем учётка — пока SID ещё сопоставляется.
            Register-PerplRollback -Undo { param($a) Remove-PerplInstalledAccount -Name $a } -UndoArgs @($name)
        }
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
    # Откат права регистрирует сам Set-PerplBatchLogonRight сразу после применения
    # политики, до контрольной проверки: право, стоявшее на узле до установки, отката
    # не получает, поэтому снятие не уносит чужую настройку.
    $batch = Set-PerplBatchLogonRight -Sid $svcSid -Mode add
    # Уровень прав: pplx_svc — обычная (хранилище), perpl_eng/perpl_svc — по ходу этапа 8.2.
    # В журнал — только факт и длина списка права, без значений политики.
    return @{ accounts = $result; batch_logon_right = @{ result = $batch.result; entries = $batch.entries } }
}
