# 10-watchdogs.ps1 — сторож стека FOK: служба perpl-watchdog-fok (NSSM, от perpl_svc),
# крутит tools\watchdog-fok.ps1. Никаких задач планировщика и ничего от SYSTEM.
# Сердцебиение (perpl-heartbeat) — не служба и не дело этого модуля: метку пишет
# деплоймент планировщика, он регистрируется на шаге задач каталога (дизайн 1.3.9).

Invoke-PerplStep -Name 'watchdogs' -Body {
    $nssm = Get-PerplNssm -NssmPath (Join-Path $script:Root 'releases\nssm\nssm.exe')
    $wd = Join-Path $script:Root 'tools\watchdog-fok.ps1'
    if (-not (Test-Path $wd)) { throw "watchdog-fok.ps1 не найден: $wd (должен приехать в пакете)" }

    $created = Install-PerplNssmService -NssmPath $nssm `
        -ServiceName 'perpl-watchdog-fok' `
        -Program "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
        -Arguments ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $wd + '" -IntervalSeconds 60') `
        -AppDirectory (Join-Path $script:Root 'tools') `
        -AppExit 'Restart' `
        -ObjectName '.\perpl_svc' `
        -ObjectPassword (Get-PerplAccountPassword -Name 'perpl_svc')

    $null = Start-PerplService -Name 'perpl-watchdog-fok' -TimeoutSec 60

    # Права на перезапуск. Сторож перезапускает службы через Restart-Service, а
    # идёт он от perpl_svc: без прав на объект службы управляющий вызов получает
    # отказ 5, и первый же рестарт по кулдауну пропал бы молча в журнале сторожа.
    # Находка аудита 30.12.2026 (пункт А): служба сторожа ставилась без этих прав.
    # Список служб — все, кого задевает перезапуск: Restart-Service -Force
    # останавливает и зависимые службы, а perpl-engine держит perpl-bridge, через
    # него perpl-prefect, perpl-worker и perpl-limit. Находка аудита 30.12.2026
    # (блокер 3): прав на perpl-worker и perpl-limit не выдавалось, и перезапуск
    # по кулдауну отказал бы. Обе службы туннеля здесь не перечислены намеренно:
    # perpl-ngrok-fok и perpl-ngrok-bridge создаются в модуле 11, и права сторожу
    # на них выдаются там же. Раньше в списке стояло «ngrok-bridge» — это метка
    # профиля (13-profile.ps1), а не имя службы: sc sdshow на такое имя отвечает
    # 1060 «служба не установлена», права не выдавалось никому, а шаг падал
    # (блокер аудита P4E 01.01.2027).
    $wdGranted = @()
    foreach ($wdSvc in @('perpl-engine', 'perpl-bridge', 'perpl-prefect', 'perpl-worker', 'perpl-limit')) {
        $wdGranted += ($wdSvc + ':' + (Grant-PerplServiceControl -ServiceName $wdSvc -Account 'perpl_svc'))
    }

    # Живая контрольная проверка: одиночный проход -Check от того же бинаря.
    $r = Invoke-PerplProcess -FilePath "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
        -Arguments ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $wd + '" -Check') `
        -WorkingDirectory (Join-Path $script:Root 'tools') -TimeoutSec 120
    # -Check всегда exit 0; здоровье смотрим в stdout.
    return @{
        service_created = $created.created
        restart_rights = ($wdGranted -join ',')
        check_stdout = $r.stdout.Trim().Substring(0, [Math]::Min(200, $r.stdout.Trim().Length))
    }
}
