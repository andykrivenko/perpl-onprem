# 90-acceptance.ps1 — приёмка установки FOK (дизайн, раздел 6). Отдельный шаг,
# ничего не ставит, только живые пробы. Перезагрузочный тест в первом окне не
# выполняется — вместо него контроль матрицы зависимостей и типов запуска.
# Окно 8.1: проверяется ТО, что ставится этим окном (watchdog, туннель, каталог,
# учётки, компоненты). Службы и пробы этапа 8.2 (engine/bridge/prefect/
# worker/AgentSecrets, публичный вход 401, 4200 401, живой секрет) — отложенный
# список: в отчёте фиксируются как deferred и красным НЕ считаются.

Invoke-PerplStep -Name 'acceptance' -NoRollback -Body {
    $fails = @()
    $notes = @()
    $deferred = [ordered]@{}

    # --- Окно 8.1: обязательные проверки ---

    # 1. Службы окна 8.1: Running и Automatic, учётки не SYSTEM.
    foreach ($n in @('perpl-watchdog-fok', 'perpl-ngrok-fok')) {
        $s = Get-Service -Name $n -ErrorAction SilentlyContinue
        if (-not $s) { $fails += "svc_absent:$n"; continue }
        if ($s.Status -ne 'Running') { $fails += "svc_not_running:$n=$($s.Status)" }
        $cfg = Get-CimInstance Win32_Service -Filter "Name='$n'"
        if ($cfg.StartMode -ne 'Auto') { $fails += "svc_not_auto:$n=$($cfg.StartMode)" }
        if ($cfg.StartName -eq 'LocalSystem') { $fails += "svc_system_account:$n" }
    }

    # 2. Учётки служебные созданы.
    foreach ($n in @('perpl_eng', 'perpl_svc', 'pplx_svc')) {
        if (-not (Get-LocalUser -Name $n -ErrorAction SilentlyContinue)) { $fails += "account_absent:$n" }
    }

    # 3. Компоненты окна 8.1 живым ответом, версия сверяется с манифестом.
    #    check_version = $false: сверка версии не предусмотрена окном (ngrok —
    #    только непустой ответ по документу 1.0.1, пункт 3) — note не пишем.
    $checks = @(
        @{ name = 'python'; exe = Join-Path $script:Root 'releases\python\python.exe'; args = '-c "import sys; print(sys.version.split()[0])"'; expect = $m.manifest.entries.python.version },
        @{ name = 'node';   exe = Join-Path $script:Root ('releases\node\' + $m.manifest.entries.node.dist + '\node.exe'); args = '--version'; expect = ('v' + $m.manifest.entries.node.version) },
        @{ name = 'nssm';   exe = Join-Path $script:Root 'releases\nssm\nssm.exe'; args = 'version'; expect = $m.manifest.entries.nssm.version; banner = $true },
        @{ name = 'ngrok';  exe = Join-Path $script:Root 'ngrok\ngrok.exe'; args = 'version'; expect = $null; check_version = $false }
    )
    foreach ($c in $checks) {
        if (-not (Test-Path $c.exe)) { $fails += "component_absent:$($c.name)"; continue }
        if ($c.banner) {
            # nssm отвечает не как остальные: NSSM 2.24 не знает подкоманды
            # version, выходит с кодом 1 и пишет баннер в stderr, stdout пуст.
            # Общий путь цикла (код 0 и stdout) краснел на нём всегда — блокер
            # аудита P4E 01.01.2027. Зонд берётся у общего помощника пакета.
            $r = Get-PerplNssmVersionBanner -NssmPath $c.exe -WorkingDirectory (Split-Path $c.exe)
            $live = $r.stderr.Trim()
        } else {
            $r = Invoke-PerplProcess -FilePath $c.exe -Arguments $c.args -WorkingDirectory (Split-Path $c.exe) -TimeoutSec 60
            $live = $r.stdout.Trim()
        }
        if ($live.Length -eq 0) { $fails += "component_no_answer:$($c.name)"; continue }
        if ($c.check_version -eq $false) { continue }
        if (-not $c.expect) { $notes += "component_version_unchecked:$($c.name) (версия в манифесте не заполнена)"; continue }
        # Правило то же, что в модуле 04: вхождение версии в ответ, не точное
        # равенство строки — вывод nssm/ngrok может содержать больше номера.
        if ($live -notmatch [regex]::Escape($c.expect)) { $fails += "component_version:$($c.name)=$live (манифест $($c.expect))" }
    }

    # 3а. python по PATH. Установщик PATH узла не меняет, а службы и задачи зовут
    #     интерпретатор по абсолютному пути, поэтому закреплённый python на PATH
    #     оказаться не обязан — красным это не считаем. Факт всё равно пишем в
    #     отчёт: на чистом узле путь ведёт к заглушке Store в WindowsApps (файл
    #     нулевого размера, код выхода 9009), и приёмка должна видеть это сразу,
    #     а не выяснять при первом запуске задачи.
    $pinnedPython = Join-Path $script:Root 'releases\python\python.exe'
    $wherePy = @(& where.exe python 2>$null)
    if ($wherePy.Count -eq 0) {
        $notes += 'python_on_path=absent'
    } else {
        $firstPy = ([string]$wherePy[0]).Trim()
        if ($firstPy -eq $pinnedPython) { $notes += 'python_on_path=pinned' }
        else { $notes += "python_on_path=$firstPy" }
    }

    # 4. Туннель поднят, адрес записан.
    $endpointFile = Join-Path $script:Root 'state\ops\fok-ngrok-endpoint.txt'
    if (-not (Test-Path $endpointFile)) { $fails += 'endpoint_file_absent' }
    else {
        $endpoint = (Get-Content $endpointFile -Raw).Trim()
        if ($endpoint -notmatch '^tcp://') { $fails += "endpoint_unexpected:$endpoint" }
    }
    try {
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1:4040/api/tunnels' -UseBasicParsing -TimeoutSec 5
        $t = @(($r.Content | ConvertFrom-Json).tunnels)
        if ($t.Count -lt 1) { $fails += 'no_tunnels' }
    } catch { $fails += 'ngrok_api_dead' }

    # 5. Сторож: одиночный проход -Check.
    $wd = Join-Path $script:Root 'tools\watchdog-fok.ps1'
    $r = Invoke-PerplProcess -FilePath "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
        -Arguments ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $wd + '" -Check') `
        -WorkingDirectory (Join-Path $script:Root 'tools') -TimeoutSec 120
    if ($r.stdout -notmatch 'healthy=True') { $fails += ('watchdog_check:' + $r.stdout.Trim()) }

    # 6. Каталог задач развёрнут.
    if (-not (Test-Path (Join-Path $script:Root 'catalog'))) { $fails += 'catalog_absent' }

    # --- Отложенные проверки этапа 8.2 (не красные в этом окне) ---
    foreach ($n in @('perpl-engine', 'perpl-bridge', 'perpl-prefect', 'perpl-worker',
                     'AgentSecretsPostgres', 'AgentSecretsApi', 'AgentSecretsOpaque', 'AgentSecretsKeychain')) {
        $deferred[$n] = [bool](Get-Service -Name $n -ErrorAction SilentlyContinue)
    }
    $deferred['public_401'] = 'этап 8.2: публичный вход моста'
    $deferred['prefect_4200_401'] = 'этап 8.2: авторизация prefect с первого запуска'
    $deferred['vault_live_probe'] = 'этап 8.2: живая проба секрета FOK'

    # Отчёт приёмки — артефакт на площадке.
    $report = [ordered]@{
        ts = (Get-Date).ToUniversalTime().ToString('o')
        window = '8.1'
        fails = $fails
        notes = $notes
        green = ($fails.Count -eq 0)
        deferred = $deferred
    }
    $reportPath = Join-Path $script:JournalDir 'fok-acceptance.json'
    $report | ConvertTo-Json -Depth 4 | Set-Content -Path $reportPath -Encoding UTF8

    if ($fails.Count -gt 0) { throw ('приёмка красная: ' + ($fails -join '; ')) }
    return @{ report = $reportPath; green = $true }
}
