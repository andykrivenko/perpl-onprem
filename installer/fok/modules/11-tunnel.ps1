# 11-tunnel.ps1 — служба туннеля perpl-ngrok-fok (NSSM, от perpl_svc).
# NGROK_AUTHTOKEN кладётся в МАШИННОЕ окружение (по дизайну) и читается
# обёрткой tools\start-ngrok-fok.ps1 в рантайме (службы не видят машинные
# переменные, выставленные после загрузки, без перезагрузки).
# Бесплатный тариф (решение владельца): адрес туннеля меняется после
# перезапуска — адрес переснимается с локального API ngrok (4040) и
# записывается в state\ops\fok-ngrok-endpoint.txt.

Invoke-PerplStep -Name 'tunnel' -Body {
    if ([string]::IsNullOrWhiteSpace($env:NGROK_AUTHTOKEN)) {
        throw 'NGROK_AUTHTOKEN не передан в окружении установки'
    }

    # Машинное окружение: токен живёт в реестре машины, не в файлах.
    [Environment]::SetEnvironmentVariable('NGROK_AUTHTOKEN', $env:NGROK_AUTHTOKEN, 'Machine')
    Register-PerplRollback -Undo { [Environment]::SetEnvironmentVariable('NGROK_AUTHTOKEN', $null, 'Machine') }
    $back = [Environment]::GetEnvironmentVariable('NGROK_AUTHTOKEN', 'Machine')
    if ([string]::IsNullOrWhiteSpace($back)) { throw 'NGROK_AUTHTOKEN не записался в машинное окружение (read-back пуст)' }

    $nssm = Get-PerplNssm -NssmPath (Join-Path $script:Root 'releases\nssm\nssm.exe')
    $wrap = Join-Path $script:Root 'tools\start-ngrok-fok.ps1'
    if (-not (Test-Path $wrap)) { throw "обёртка туннеля не найдена: $wrap (должна приехать в пакете)" }

    $created = Install-PerplNssmService -NssmPath $nssm `
        -ServiceName 'perpl-ngrok-fok' `
        -Program "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
        -Arguments ('-NoProfile -ExecutionPolicy Bypass -File "' + $wrap + '"') `
        -AppDirectory (Join-Path $script:Root 'tools') `
        -AppExit 'Restart' `
        -ObjectName '.\perpl_svc' `
        -ObjectPassword (Get-PerplAccountPassword -Name 'perpl_svc')

    $null = Start-PerplService -Name 'perpl-ngrok-fok' -TimeoutSec 60

    # Ждём локальный API ngrok и снимаем адрес туннеля.
    $endpoint = $null
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 2
        try {
            $r = Invoke-WebRequest -Uri 'http://127.0.0.1:4040/api/tunnels' -UseBasicParsing -TimeoutSec 5
            $tunnels = (($r.Content | ConvertFrom-Json).tunnels)
            if (@($tunnels).Count -ge 1) {
                $endpoint = @($tunnels)[0].public_url
                break
            }
        } catch { continue }
    }
    if (-not $endpoint) { throw 'локальный API ngrok (4040) не отдал туннель за 60 c' }
    Set-Content -Path (Join-Path $script:Root 'state\ops\fok-ngrok-endpoint.txt') -Value $endpoint -Encoding ASCII

    return @{ service_created = $created.created; endpoint = $endpoint }
}
