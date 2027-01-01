# 11-tunnel.ps1 — две службы туннелей: perpl-ngrok-fok (управление, tcp 5985)
# и perpl-ngrok-bridge (публичный вход стека, https на 127.0.0.1:8099 — порт
# ограничителя perpl-limit, который стоит впереди моста).
# NGROK_AUTHTOKEN берётся из хранилища (шаг 07 положил его туда) и уходит в
# ОКРУЖЕНИЕ СЛУЖБЫ через nssm; обёртки tools\start-ngrok-fok.ps1 и
# tools\start-ngrok-bridge-fok.ps1 читают его как переменную процесса, а ngrok
# наследует её от службы. В машинное окружение значение не пишется (решение
# 30.12.2026): там его видит любой процесс узла, а параметры службы — только
# администраторы и SYSTEM.
# Бесплатный тариф (решение владельца): адрес туннеля меняется после
# перезапуска — адреса переснимаются и пишутся в state\ops:
# fok-ngrok-endpoint.txt (управление) и fok-public-endpoint.txt (мост).
# Политика моста не живёт в шаблоне: шаблон tools\ngrok-bridge-policy.yml.template
# без секрета, значение токена подставляется здесь из хранилища. Готовый файл
# config\ngrok-policy.yml несёт значение на диске — известное ограничение,
# повторяющее донора (laptop_2 config\ngrok-policy.yml), поэтому доступ к нему
# ограничен ACL: SYSTEM и администраторы полностью, служба туннеля только чтение.
# Значение токена не печатается и в журнал не попадает: только имя и длина.

Invoke-PerplStep -Name 'tunnel' -Body {
    # Токен ngrok владелец передаёт в окружении установки, шаг 07 кладёт его в
    # хранилище. Источник здесь — хранилище, окружение установки остаётся
    # запасным путём (перенос узла, ручной прогон). Значение не печатается.
    $ngrokToken = Read-PerplSecretValue -Name 'NGROK_AUTHTOKEN'
    if ([string]::IsNullOrWhiteSpace($ngrokToken)) { $ngrokToken = $env:NGROK_AUTHTOKEN }
    if ([string]::IsNullOrWhiteSpace($ngrokToken)) {
        throw 'NGROK_AUTHTOKEN не найден ни в хранилище, ни в окружении установки'
    }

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

    # Токен уходит в окружение самой службы: обёртка читает её как переменную
    # процесса, ngrok наследует её же. В отчёт и журнал идёт только длина.
    $null = Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName 'perpl-ngrok-fok' -Variables @{ NGROK_AUTHTOKEN = $ngrokToken }

    # Зарезервированный адрес туннеля: единый источник истины — конфигурация
    # установки (поле tunnel.tcp_remote_addr). Пустое или отсутствующее поле —
    # именованный отказ точки подготовки (provisioning fault), а не молчаливый
    # запуск со случайным адресом: на случайном адресе удалённое управление
    # площадкой теряется после каждого перезапуска службы (блокер E, П32).
    # Значение уходит в окружение службы отдельной записью (слияние по именам
    # сохраняет токен выше), и обёртка передаёт адрес агенту как --url tcp://<адрес>.
    $remoteAddr = ''
    if ($cfg.PSObject.Properties['tunnel'] -and $cfg.tunnel -and $cfg.tunnel.PSObject.Properties['tcp_remote_addr']) {
        $remoteAddr = [string]$cfg.tunnel.tcp_remote_addr
    }
    if ([string]::IsNullOrWhiteSpace($remoteAddr)) {
        throw 'provisioning fault: tunnel.tcp_remote_addr не задан в конфигурации установки. Нужен зарезервированный адрес ngrok вида host:port; без него служба туннеля получила бы случайный адрес и удалённое управление площадкой потерялось бы после перезапуска. Конфигурация узла передаётся загрузчику параметром: bootstrap-fok.ps1 -ConfigPath <путь>'
    }
    if ($remoteAddr -notmatch '^[A-Za-z0-9][A-Za-z0-9.-]*:[0-9]{1,5}$') {
        throw "tunnel.tcp_remote_addr не в виде host:port: нужен зарезервированный адрес ngrok, например 1.tcp.eu.ngrok.io:14332"
    }
    # Диапазон порта проверяется отдельно от формы: шаблон host:port допускает
    # пять цифр и пропускал 99999, а такой адрес уходит агенту туннеля как
    # --url tcp://host:port, где канал заведомо не поднимется. Мелочь из вердикта
    # P4E 30.12.2026, П34.
    $remotePort = 0
    if ($remoteAddr -match ':(\d{1,5})$') {
        $remotePort = [int]$Matches[1]
    }
    if ($remotePort -lt 1 -or $remotePort -gt 65535) {
        throw "tunnel.tcp_remote_addr с портом вне диапазона 1-65535: $remoteAddr. Порт зарезервированного адреса уходит агенту туннеля, и недопустимый порт означает, что канал не поднимется. Проверьте поле tunnel.tcp_remote_addr в конфигурации узла: нужен адрес вида 1.tcp.eu.ngrok.io:14332"
    }
    $null = Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName 'perpl-ngrok-fok' -Variables @{ NGROK_TCP_REMOTE_ADDR = $remoteAddr }
    $null = Start-PerplService -Name 'perpl-ngrok-fok' -TimeoutSec 60
    # Право сторожу на перезапуск этой службы: Restart-Service идёт от perpl_svc,
    # а служба туннеля создаётся только здесь, поэтому права выдаются здесь, а не
    # в модуле 10 (находка аудита 30.12.2026, пункт А). Подтверждение — обратным
    # чтением SDDL внутри помощника, откат — восстановлением прежнего SDDL.
    $tunnelCtrl = Grant-PerplServiceControl -ServiceName 'perpl-ngrok-fok' -Account 'perpl_svc'

    # Ждём локальный API ngrok и снимаем адрес туннеля. Адрес выбирается
    # сверкой с зарезервированным адресом из конфигурации узла, а не «первый в
    # списке»: на машине может работать другой агент ngrok, и молчаливая запись
    # его адреса в state\ops\fok-ngrok-endpoint.txt не отличима от успеха
    # (П38, вердикт P4E 30.12.2026).
    $endpoint = $null
    $seenTunnels = @()
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 2
        try {
            $r = Invoke-WebRequest -Uri 'http://127.0.0.1:4040/api/tunnels' -UseBasicParsing -TimeoutSec 5
            $seenTunnels = @((($r.Content | ConvertFrom-Json).tunnels))
            $endpoint = Select-PerplTunnelAddress -Tunnels $seenTunnels -RemoteAddr $remoteAddr
            if ($endpoint) { break }
        } catch { continue }
    }
    if (-not $endpoint) {
        # Чужой туннель на 4040 не превращается в запись случайного адреса:
        # отказ с перечнем найденных адресов, а не подмена адреса службы.
        $null = Select-PerplTunnelAddress -Tunnels $seenTunnels -RemoteAddr $remoteAddr -ThrowIfUnmatched
        throw 'локальный API ngrok (4040) не отдал туннель за 60 c'
    }
    Set-Content -Path (Join-Path $script:Root 'state\ops\fok-ngrok-endpoint.txt') -Value $endpoint -Encoding ASCII

    # --- Второй туннель: публичный вход стека (дизайн, раздел 4 п.10 и п.12) ---
    # Публикуется порт ОГРАНИЧИТЕЛЯ, а не моста: каждый внешний запрос обязан
    # пройти ограничитель первым (раздел 4 п.10a), мост слушает свой порт за ним.
    $entrySvc = $null
    foreach ($s in @($cfg.services)) { if ([string]$s.name -eq 'perpl-limit') { $entrySvc = $s } }
    if (-not $entrySvc) { throw 'installer config has no service perpl-limit (limiter port is the public entry of the tunnel)' }
    $entryPort = [int]$entrySvc.port
    if ($entryPort -lt 1) { throw 'installer config has no port for perpl-limit' }

    # 1) Политика: шаблон без секрета, значение токена из хранилища.
    $tokenName = [string]$cfg.secrets.bridge_token
    if ([string]::IsNullOrWhiteSpace($tokenName)) { throw 'installer config has no secrets.bridge_token' }
    $tokenValue = Read-PerplSecretValue -Name $tokenName
    if ([string]::IsNullOrWhiteSpace($tokenValue)) {
        throw ("секрет моста $tokenName отсутствует в хранилище: политика без него пропускала бы запросы без Bearer, поэтому шаг останавливается")
    }
    if ($tokenValue -match "'" -or $tokenValue -match "[`r`n]") {
        throw ("секрет моста $tokenName содержит кавычку или перевод строки: политика YAML исказится, нужен токен без них")
    }
    $templatePath = Join-Path $script:Root 'tools\ngrok-bridge-policy.yml.template'
    if (-not (Test-Path -LiteralPath $templatePath)) {
        throw "шаблон политики моста не найден: $templatePath (должен приехать в пакете)"
    }
    $templateText = [System.IO.File]::ReadAllText($templatePath)
    if ($templateText -notmatch '\{\{BRIDGE_TOKEN\}\}') {
        throw "шаблон политики моста не содержит метку {{BRIDGE_TOKEN}}: $templatePath"
    }
    $policyPath = Join-Path $script:Root 'config\ngrok-policy.yml'
    $configDir = Join-Path $script:Root 'config'
    if (-not (Test-Path -LiteralPath $configDir)) { New-Item -ItemType Directory -Path $configDir -Force | Out-Null }
    $policyText = $templateText.Replace('{{BRIDGE_TOKEN}}', $tokenValue)
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($policyPath, $policyText, $utf8NoBom)
    Register-PerplRollback -Undo { param($p) Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue } -UndoArgs @($policyPath)

    # 2) ACL: значение токена на диске не должно читаться посторонними. Права
    #    донора (SYSTEM и администраторы) плюс чтение учётке службы туннеля.
    $acct = 'perpl_svc'
    & icacls $policyPath /inheritance:r /grant:r '*S-1-5-18:(F)' '*S-1-5-32-544:(F)' ($acct + ':(R)') | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls политики моста вернул $LASTEXITCODE" }
    $aclBack = (Get-Acl -LiteralPath $policyPath).Access | ForEach-Object { $_.IdentityReference.Value }
    if (-not ($aclBack -match $acct)) { throw "read-back ACL политики моста: учётки $acct нет" }
    $policySha = (Get-FileHash -LiteralPath $policyPath -Algorithm SHA256).Hash.Substring(0, 16)

    # 3) Служба туннеля моста: своя обёртка, свой лог, порт моста в окружении.
    $bridgeWrap = Join-Path $script:Root 'tools\start-ngrok-bridge-fok.ps1'
    if (-not (Test-Path -LiteralPath $bridgeWrap)) {
        throw "обёртка туннеля моста не найдена: $bridgeWrap (должна приехать в пакете)"
    }
    $createdBridge = Install-PerplNssmService -NssmPath $nssm `
        -ServiceName 'perpl-ngrok-bridge' `
        -Program "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
        -Arguments ('-NoProfile -ExecutionPolicy Bypass -File "' + $bridgeWrap + '"') `
        -AppDirectory (Join-Path $script:Root 'tools') `
        -AppExit 'Restart' `
        -ObjectName '.\perpl_svc' `
        -ObjectPassword (Get-PerplAccountPassword -Name 'perpl_svc')
    $null = Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName 'perpl-ngrok-bridge' -Variables @{ PERPL_MCP_PROXY_PORT = [string]$entryPort; NGROK_AUTHTOKEN = $ngrokToken }
    $null = Start-PerplService -Name 'perpl-ngrok-bridge' -TimeoutSec 60
    # Право сторожу на перезапуск службы моста: создаётся она только здесь,
    # поэтому и право выдаётся здесь, как у туннеля perpl-ngrok-fok выше. В
    # модуле 10 стояло имя «ngrok-bridge» — метка профиля, а не служба: право не
    # выдавалось, и sc sdshow отвечал 1060 (блокер аудита P4E 01.01.2027).
    # Подтверждение — обратным чтением SDDL внутри помощника, откат —
    # восстановлением прежнего SDDL.
    $bridgeCtrl = Grant-PerplServiceControl -ServiceName 'perpl-ngrok-bridge' -Account 'perpl_svc'

    # 4) Адрес публичного входа. Основной путь — logfmt-лог самой службы: у
    #    каждого агента свой журнал, а строка 'started tunnel' несёт url=
    #    (живой формат донора, 29.12.2026), поэтому путь детерминирован и не
    #    зависит от портов. Запасной путь — локальный API ngrok со сканом портов
    #    4040-4044 и опознанием туннеля по адресу пересылки с портом моста:
    #    второй агент занимает следующий свободный порт web-сервиса
    #    (проба архитектора 29.12.2026, ngrok 3.39.17: первый взял 4040,
    #    второй написал starting web service addr=127.0.0.1:4041).
    $publicUrl = $null
    $publicSource = $null
    $logPath = Join-Path $script:Root 'logs\ngrok-bridge.log'
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 2

        # Основной путь: свой журнал службы, последняя строка с url=.
        if (Test-Path -LiteralPath $logPath) {
            $hit = Select-String -LiteralPath $logPath -Pattern 'url=(https://[^\s]+)' -AllMatches |
                Select-Object -Last 1
            if ($hit) { $publicUrl = $hit.Matches[0].Groups[1].Value; $publicSource = 'log'; break }
        }

        # Запасной путь: API на любом из портов 4040-4044, туннель опознаётся
        # по адресу пересылки с портом моста, а не по порядку.
        for ($apiPort = 4040; $apiPort -le 4044; $apiPort++) {
            try {
                $r = Invoke-WebRequest -Uri ('http://127.0.0.1:' + $apiPort + '/api/tunnels') -UseBasicParsing -TimeoutSec 3
                foreach ($t in @((($r.Content | ConvertFrom-Json).tunnels))) {
                    $addr = [string]$t.config.addr
                    if ($addr -match (':' + $entryPort + '$')) { $publicUrl = [string]$t.public_url; $publicSource = 'api'; break }
                }
            } catch { }
            if ($publicUrl) { break }
        }
        if ($publicUrl) { break }
    }
    if (-not $publicUrl) { throw 'адрес публичного входа моста не получен за 60 c: ни лог службы, ни локальный API ngrok не дали url' }
    $publicEndpointPath = Join-Path $script:Root 'state\ops\fok-public-endpoint.txt'
    $publicLines = @(
        ('address=' + $publicUrl),
        ('port=' + $entryPort)
    )
    Set-Content -Path $publicEndpointPath -Value $publicLines -Encoding ASCII
    Register-PerplRollback -Undo { param($p) Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue } -UndoArgs @($publicEndpointPath)

    # 5) Порядок старта служб. Единый источник цепочки — конфигурация
    #    установщика: services[].depend_on (поле объявлено в config\schema.json).
    #    Ставится здесь, потому что последняя служба стека — perpl-ngrok-bridge —
    #    создаётся в этом модуле, а sc.exe config depend= требует, чтобы служба
    #    из списка уже существовала. Замок донора
    #    installer\fok\stack-services-lock.json цепочку не несёт (в нём только
    #    Postgres -> RPCSS), поэтому эталоном он быть не может и остаётся
    #    справкой. Код возврата sc.exe запись не доказывает: после каждой службы
    #    идёт обратное чтение qc, и шаг падает, если зависимости там нет.
    $depsApplied = [ordered]@{}
    $depFails = @()
    foreach ($s in @($cfg.services)) {
        $depSvc = [string]$s.name
        if ([string]::IsNullOrWhiteSpace($depSvc)) { continue }
        $want = @()
        if ($s.PSObject.Properties.Name -contains 'depend_on' -and $s.depend_on) {
            $want = @($s.depend_on | ForEach-Object { [string]$_ })
        }
        if ($want.Count -eq 0) { $depsApplied[$depSvc] = @(); continue }
        $local = @()
        if (-not (Get-Service -Name $depSvc -ErrorAction SilentlyContinue)) { $local += ('dependency_service_absent:' + $depSvc) }
        foreach ($d in $want) {
            if (-not (Get-Service -Name $d -ErrorAction SilentlyContinue)) { $local += ('dependency_target_absent:' + $depSvc + '/' + $d) }
        }
        if ($local.Count -gt 0) { $depFails += $local; continue }
        & sc.exe config $depSvc 'depend=' ($want -join '/') | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "sc.exe config depend= для $depSvc вернул $LASTEXITCODE" }
        $qc = (& sc.exe qc $depSvc | Out-String)
        foreach ($d in $want) {
            if ($qc -notmatch [regex]::Escape($d)) { throw "обратное чтение sc.exe qc для $depSvc не показывает зависимость $d" }
        }
        $depsApplied[$depSvc] = $want
    }
    if ($depFails.Count -gt 0) { throw ('порядок старта не построен: ' + ($depFails -join ', ')) }

    return @{
        dependencies = @{ applied = $depsApplied; count = @($depsApplied.Keys).Count }
        service_created = $created.created
        watchdog_restart_right = $tunnelCtrl
        bridge_watchdog_restart_right = $bridgeCtrl
        endpoint = $endpoint
        bridge_service_created = $createdBridge.created
        bridge_policy = @{ path = $policyPath; sha256_16 = $policySha; token_name = $tokenName; token_length = $tokenValue.Length }
        public_endpoint = @{ address = $publicUrl; port = $entryPort; source = $publicSource }
    }
}
