# 01-accounts.ps1 — служебные учётные записи perpl_eng, perpl_svc, pplx_svc.
# Локальные; пароли генерируются установщиком, держатся только в памяти процесса
# и заносятся в хранилище FOK модулем 07 (когда хранилище поднято). Не печатаются
# и не пишутся в файлы.
#
# Ограничение возобновления: если установка упадёт между 01 и 07, учётки уже
# существуют, а паролей в хранилище нет. Обработка: модуль 07 перегенерирует
# пароли существующим учёткам тем же вызовом (Set-LocalUser), а не только новым.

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
    # Уровень прав: pplx_svc — обычная (хранилище), perpl_eng/perpl_svc — по ходу этапа 8.2.
    return @{ accounts = $result }
}
