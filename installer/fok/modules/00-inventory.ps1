# 00-inventory.ps1 — инвентаризация площадки до установки. Правило плана:
# ничего не ставить, не проверив, что уже стоит. Результат пишется в журнал
# установки и в state\install\fok-inventory.json.

Invoke-PerplStep -Name 'inventory' -Body {
    $inv = [ordered]@{
        ts = (Get-Date).ToUniversalTime().ToString('o')
        os = [System.Environment]::OSVersion.VersionString
        ps = $PSVersionTable.PSVersion.ToString()
        root_exists = (Test-Path $script:Root)
        root_children = @()
        python = $null
        node = $null
        git = $null
        nssm = $null
        ngrok = $null
        services_conflicting = @()
        defender_rt = $null
    }

    if ($inv.root_exists) {
        $inv.root_children = @(Get-ChildItem $script:Root -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name)
    }

    foreach ($tool in @('python.exe','node.exe','git.exe','nssm.exe')) {
        $cmd = Get-Command $tool -ErrorAction SilentlyContinue
        if ($cmd) { $inv.($tool.Replace('.exe','')) = $cmd.Source }
    }

    # ngrok уже лежит на FOK (инвентаризация 26.12.2026): сверяем, а не переустанавливаем.
    $ngrokPath = Join-Path $script:Root 'ngrok\ngrok.exe'
    if (Test-Path $ngrokPath) {
        $f = Get-Item $ngrokPath
        $inv.ngrok = @{
            path = $ngrokPath
            size = $f.Length
            sha256 = Get-PerplFileHash -Path $ngrokPath
            lwt = $f.LastWriteTime.ToString('o')
        }
    }

    # Конфликты имён служб (на 26.12.2026 их не было).
    $pattern = 'perpl|prefect|nssm|ngrok|AgentSecrets'
    $inv.services_conflicting = @(
        Get-Service | Where-Object { $_.Name -match $pattern } | Select-Object -ExpandProperty Name
    )

    $mp = Get-MpPreference -ErrorAction SilentlyContinue
    if ($mp) { $inv.defender_rt = ($null -ne (Get-MpComputerStatus -ErrorAction SilentlyContinue) -and (Get-MpComputerStatus -ErrorAction SilentlyContinue).RealTimeProtectionEnabled) }

    $outPath = Join-Path $script:JournalDir 'fok-inventory.json'
    $inv | ConvertTo-Json -Depth 5 | Set-Content -Path $outPath -Encoding UTF8
    return @{ inventory_path = $outPath; ngrok_present = ($null -ne $inv.ngrok); conflicting = $inv.services_conflicting.Count }
}
