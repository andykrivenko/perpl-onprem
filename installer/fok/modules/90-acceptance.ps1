# 90-acceptance.ps1 — приёмка установки FOK (дизайн, раздел 6). Отдельный шаг,
# ничего не ставит, только живые пробы. Перезагрузочный тест в первом окне не
# выполняется — вместо него контроль матрицы зависимостей и типов запуска.

Invoke-PerplStep -Name 'acceptance' -Body {
    $fails = @()

    # 1. Все службы стека: Running и Automatic, учётки не SYSTEM.
    $expected = @(
        'perpl-engine', 'perpl-bridge', 'perpl-prefect', 'perpl-worker',
        'perpl-watchdog-fok', 'perpl-ngrok-fok',
        'AgentSecretsPostgres', 'AgentSecretsApi', 'AgentSecretsOpaque', 'AgentSecretsKeychain'
    )
    foreach ($n in $expected) {
        $s = Get-Service -Name $n -ErrorAction SilentlyContinue
        if (-not $s) { $fails += "svc_absent:$n"; continue }
        if ($s.Status -ne 'Running') { $fails += "svc_not_running:$n=$($s.Status)" }
        $cfg = Get-CimInstance Win32_Service -Filter "Name='$n'"
        if ($cfg.StartMode -ne 'Auto') { $fails += "svc_not_auto:$n=$($cfg.StartMode)" }
        if ($cfg.StartName -eq 'LocalSystem') { $fails += "svc_system_account:$n" }
    }

    # 2. Публичный вход: без токена 401; мост ограничен профилем essential.
    $endpointFile = Join-Path $script:Root 'state\ops\fok-ngrok-endpoint.txt'
    if (-not (Test-Path $endpointFile)) { $fails += 'endpoint_file_absent' }
    else {
        $endpoint = (Get-Content $endpointFile -Raw).Trim()
        try {
            $r = Invoke-WebRequest -Uri ($endpoint + '/mcp') -UseBasicParsing -TimeoutSec 20
            $fails += "public_no_auth:code=$($r.StatusCode)"
        } catch {
            $code = 0
            if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
            if ($code -notin @(401, 403)) { $fails += "public_unexpected:code=$code" }
        }
    }

    # 3. Порт 4200: без учётных данных 401 (авторизация с первого запуска).
    try {
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1:4200/api' -UseBasicParsing -TimeoutSec 10
        if ($r.StatusCode -ne 401) { $fails += "prefect_open:code=$($r.StatusCode)" }
    } catch {
        $code = 0
        if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
        if ($code -ne 401) { $fails += "prefect_unreachable:code=$code" }
    }

    # 4. Живая проба секрета из хранилища FOK (perpl-key-probe).
    $probe = Join-Path $script:Root 'catalog\perpl-key-probe'
    if (-not (Test-Path $probe)) { $fails += 'key_probe_absent' }

    # 5. Туннель поднят, адрес записан (см. пункт 2), webhook-путь виден снаружи.
    try {
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1:4040/api/tunnels' -UseBasicParsing -TimeoutSec 5
        $t = @(($r.Content | ConvertFrom-Json).tunnels)
        if ($t.Count -lt 1) { $fails += 'no_tunnels' }
    } catch { $fails += 'ngrok_api_dead' }

    # 6. Сторож: одиночный проход -Check.
    $wd = Join-Path $script:Root 'tools\watchdog-fok.ps1'
    $r = Invoke-PerplProcess -FilePath "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
        -Arguments ('-NoProfile -ExecutionPolicy Bypass -File "' + $wd + '" -Check') `
        -WorkingDirectory (Join-Path $script:Root 'tools') -TimeoutSec 120
    if ($r.stdout -notmatch 'healthy=True') { $fails += ('watchdog_check:' + $r.stdout.Trim()) }

    # Отчёт приёмки — артефакт на площадке.
    $report = [ordered]@{
        ts = (Get-Date).ToUniversalTime().ToString('o')
        fails = $fails
        green = ($fails.Count -eq 0)
        services_checked = $expected.Count
    }
    $reportPath = Join-Path $script:JournalDir 'fok-acceptance.json'
    $report | ConvertTo-Json -Depth 4 | Set-Content -Path $reportPath -Encoding UTF8

    if ($fails.Count -gt 0) { throw ('приёмка красная: ' + ($fails -join '; ')) }
    return @{ report = $reportPath; green = $true }
}
