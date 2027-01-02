# 09-engine.ps1 -- OpenCode engine perpl-engine.
#
# Design: docs/perpl-etap8-ustanovshchik-fok.md, section 4, items 3 and 10.
#
# The live shape of laptop_2 was taken read-only with nssm get on 29.12.2026 and
# is mirrored here as is:
#   perpl-engine  cmd.exe, /c C:\Perpl_onprem\bin\start-opencode.cmd,
#                 account .\perpl_eng, logs logs\nssm-engine.out.log and
#                 logs\nssm-engine.err.log, listens 127.0.0.1:4096, environment
#                 USERPROFILE, HOME, APPDATA, LOCALAPPDATA, XDG_CONFIG_HOME
#                 pointing at the profile of pplx_svc.
# The profile mismatch with the account perpl_eng is the known quirk of design
# section 4 item 10: parity is kept on purpose, the installer does not repair it.
#
# The engine starts without the vault wrapper (variant E1, decision of
# 30.12.2026): bin\start-opencode.cmd calls the inner wrapper directly, and the
# model key reaches the engine as an environment value from an OPTIONAL vault
# marker vault:DEEPSEEK_API_KEY. An absent key does not stop the install: it is
# written to the journal and to the final message, and the step reports
# model_alive=false. The five profile variables stay, because their live
# consumer is the engine cache under that profile: on 26.12.2026 the engine did
# not start until rights on C:\Users\pplx_svc\.cache were granted.
#
# Two runtime parts are supplied here, because the package does not carry them:
# releases\opencode\opencode.exe from the pinned vendor archive, and
# releases\agentsecrets-cli from the pinned npm package. Both are built at place
# the way a venv is built from requirements: the pinned input is verified by its
# own fingerprint before anything runs, and the result is proven afterwards. The
# CLI is no longer part of the engine start; it stays a stack part because the
# catalog flows and the node diagnostics run it.
#
# Readiness has two levels. The port answer proves the listener: the engine of
# the live stack answers 200, 401, 403 and 405, and the code is reported. The
# model answer proves the engine works: when the key is in the store, a model
# that does not answer stops the step, because a green install with a dead model
# is exactly what acceptance would have to discover later.

Invoke-PerplStep -Name 'engine' -Body {
    $root = $script:Root
    $result = @{}
    $name = 'perpl-engine'
    $svc = $null
    foreach ($s in @($cfg.services)) { if ([string]$s.name -eq $name) { $svc = $s } }
    if (-not $svc) { throw "installer config has no service $name" }
    $acct = [string]$svc.account
    if ([string]::IsNullOrWhiteSpace($acct)) { throw "installer config has no account for $name" }
    $port = [int]$svc.port
    if ($port -lt 1) { throw "installer config has no port for $name" }
    $bind = [string]$svc.bind
    if ([string]::IsNullOrWhiteSpace($bind)) { $bind = '127.0.0.1' }

    # 1) The command line is the live one, not a guess: the engine runs through
    #    the wrapper of bin, exactly as on laptop_2. A missing wrapper is a
    #    provisioning fault named by its full path, not a reason to skip.
    $wrapper = Join-Path $root 'bin\start-opencode.cmd'
    if (-not (Test-Path -LiteralPath $wrapper)) {
        throw "engine wrapper is absent: $wrapper. The live command line of the service is cmd.exe /c that wrapper, so the step stops with the file instead of creating a service that cannot start."
    }
    $result.wrapper = $wrapper

    # 1а. Target config of the engine in the node. The engine reads its settings
    #     from C:\ProgramData\opencode\opencode.jsonc: живой GET /api/config
    #     движка 2.6.4 называет ровно этот документ первым в перечне читаемых
    #     источников (проба 30.12.2026). Файл config\opencode.jsonc установки
    #     движок не читает, поэтому запрет shell там ничего не запрещал. Пакет
    #     везёт шаблон с запретом; он кладётся по пути движка, когда файла нет;
    #     существующий файл не трогается, потому что в нём настройки владельца.
    #     Политика читается обратно: непрочитанный запрет не запрет. Решение о
    #     шаблоне репозитория с запретом shell — архитектора, 30.12.2026.
    $cfgDest = Join-Path $env:ProgramData 'opencode\opencode.jsonc'
    if (Test-Path -LiteralPath $cfgDest) {
        $result.opencode_config = 'present'
    } else {
        $pkgDir = $env:PERPL_INSTALLER_DIR
        $cfgSrc = Join-Path $pkgDir 'config\opencode.jsonc'
        if (-not $pkgDir -or -not (Test-Path -LiteralPath $cfgSrc)) {
            throw "opencode config template is absent in the package: $cfgSrc. Without it the engine starts with no shell ban, so the step stops with the file instead of writing a half policy."
        }
        $cfgDir = Split-Path -Parent $cfgDest
        if (-not (Test-Path -LiteralPath $cfgDir)) { New-Item -ItemType Directory -Path $cfgDir -Force | Out-Null }
        Copy-Item -LiteralPath $cfgSrc -Destination $cfgDest -Force
        $cfgBack = Get-Content -LiteralPath $cfgDest -Raw
        if (-not (($cfgBack -match '"action":\s*"shell"') -and ($cfgBack -match 'prefect-run\.cmd'))) {
            throw "opencode config read-back failed: the shell ban is absent in $cfgDest"
        }
        $result.opencode_config = 'written'
    }

    # 2) AgentSecrets CLI, which the catalog flows and diagnostics run: the npm
    #    package is installed at place into releases\agentsecrets-cli from the
    #    pin of requirements\package.json, and the tarball is proven against the
    #    registry integrity before it is installed. A node tree of another
    #    version is moved aside into state\backup and comes back on rollback.
    $nodeEntry = $m.manifest.entries.node
    Assert-PerplManifestEntry -Entry $nodeEntry -Name 'node'
    $nodeDir = Join-Path $root ('releases\node\' + [string]$nodeEntry.dist)
    $nodeExe = Join-Path $nodeDir 'node.exe'
    if (-not (Test-Path -LiteralPath $nodeExe)) {
        throw "node is absent: $nodeExe. Module 03 provisions it; this is a step order fault, not a reason to skip."
    }
    $cliEntry = $m.manifest.entries.'agentsecrets-cli'
    Assert-PerplPinEntry -Entry $cliEntry -Name 'agentsecrets-cli'
    $cliPins = Assert-PerplPinnedInput -Root $root -Entry $cliEntry -Name 'agentsecrets-cli'
    $cliPin = Get-PerplJsonPin -Path $cliPins -Package ([string]$cliEntry.npm_package)
    if ($cliPin -ne [string]$cliEntry.version) {
        throw "pinned input $cliPins gives $($cliEntry.npm_package) $cliPin, the manifest entry says $($cliEntry.version)"
    }
    $cliDir = Join-Path $root 'releases\agentsecrets-cli'
    $cliMarker = Join-Path $cliDir 'node_modules\@the-17\agentsecrets\bin\agentsecrets.js'
    $cliPkg = Join-Path $cliDir 'node_modules\@the-17\agentsecrets\package.json'
    $cliState = 'absent'
    if (Test-Path -LiteralPath $cliMarker) {
        $have = ''
        if (Test-Path -LiteralPath $cliPkg) { $have = [string]((Get-Content -LiteralPath $cliPkg -Raw | ConvertFrom-Json).version) }
        if ($have -eq [string]$cliEntry.version) {
            $cliState = 'present'
        } else {
            $bak = Join-Path (Join-Path $root 'state\backup') ('agentsecrets-cli-' + (Get-Date -Format 'yyyyMMddTHHmmss'))
            New-Item -ItemType Directory -Path $bak -Force | Out-Null
            Move-Item -LiteralPath $cliDir -Destination $bak -Force
            Register-PerplRollback -Undo {
                param($target, $backup)
                if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Recurse -Force }
                if ($backup -and (Test-Path -LiteralPath $backup)) { Move-Item -LiteralPath $backup -Destination $target -Force }
            } -UndoArgs @($cliDir, $bak)
            $cliState = 'replaced'
        }
    }
    if ($cliState -ne 'present') {
        $r = Install-PerplNpmTree -NodeExe $nodeExe -Prefix $cliDir -Package ([string]$cliEntry.npm_package) -Version ([string]$cliEntry.version) -Integrity ([string]$cliEntry.npm_integrity) -MarkerPath $cliMarker -WorkingDirectory $root
        $result.agentsecrets_cli = @{ state = $cliState; version = $r.version; tarball = $r.tarball }
    } else {
        $result.agentsecrets_cli = @{ state = $cliState; version = [string]$cliEntry.version }
    }

    # 3) The engine binary from the pinned vendor archive. The version in the
    #    manifest is the living answer of opencode.exe --version taken on
    #    laptop_2 on 29.12.2026, not the file property: the previous value was
    #    read from file metadata and was wrong. Both the archive and the packed
    #    exe carry their own size and sha256, so a swapped archive stops here.
    $e = $m.manifest.entries.opencode
    Assert-PerplArchiveEntry -Entry $e -Name 'opencode'
    Assert-PerplManifestEntry -Entry $e -Name 'opencode'
    $exe = Join-Path $root 'releases\opencode\opencode.exe'
    $exeDir = Split-Path -Parent $exe
    $wantSize = [long]$e.size_bytes
    $wantSha = ([string]$e.sha256).ToUpper()
    $binaryState = 'present'
    $matches_now = $false
    if (Test-Path -LiteralPath $exe) {
        if ((Get-Item -LiteralPath $exe).Length -eq $wantSize -and (Get-PerplFileHash -Path $exe) -eq $wantSha) { $matches_now = $true }
    }
    if (-not $matches_now) {
        $zip = Join-Path $env:TEMP ('opencode-' + [string]$e.version + '.zip')
        Invoke-PerplDownload -Url $e.archive_url -OutFile $zip -ExpectedSize ([long]$e.archive_size_bytes) -ExpectedSha256 ([string]$e.archive_sha256)
        $unpack = Join-Path $env:TEMP ('opencode-' + [Guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $unpack -Force | Out-Null
        try {
            Expand-Archive -Path $zip -DestinationPath $unpack -Force
            $found = Join-Path $unpack 'opencode.exe'
            if (-not (Test-Path -LiteralPath $found)) {
                throw "opencode.exe is absent in the archive: $($e.archive_url). The pinned archive must carry the binary at its root."
            }
            if ((Get-Item -LiteralPath $found).Length -ne $wantSize -or (Get-PerplFileHash -Path $found) -ne $wantSha) {
                throw "opencode.exe from the archive does not match the manifest: $found size or sha256"
            }
            New-Item -ItemType Directory -Path $exeDir -Force | Out-Null
            $bak = $null
            if (Test-Path -LiteralPath $exe) {
                $bak = Join-Path (Join-Path $root 'state\backup') ('opencode-' + (Get-Date -Format 'yyyyMMddTHHmmss') + '.exe')
                New-Item -ItemType Directory -Path (Split-Path -Parent $bak) -Force | Out-Null
                Move-Item -LiteralPath $exe -Destination $bak -Force
            }
            Move-Item -LiteralPath $found -Destination $exe -Force
            Register-PerplRollback -Undo {
                param($target, $backup)
                if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Force }
                if ($backup -and (Test-Path -LiteralPath $backup)) { Move-Item -LiteralPath $backup -Destination $target -Force }
            } -UndoArgs @($exe, $bak)
            $binaryState = 'downloaded'
        } finally {
            if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue }
            if (Test-Path -LiteralPath $unpack) { Remove-Item -LiteralPath $unpack -Recurse -Force -ErrorAction SilentlyContinue }
        }
    }
    if (-not (Test-Path -LiteralPath $exe)) {
        throw "engine binary is absent: $exe. The manifest entry opencode carries a pinned archive, so the installer supplies the binary from it; an absent file after the download means the step is wrong, not the site."
    }
    if ((Get-Item -LiteralPath $exe).Length -ne $wantSize -or (Get-PerplFileHash -Path $exe) -ne $wantSha) {
        throw "engine binary does not match manifest: $exe size or sha256"
    }
    $result.opencode_source = $binaryState
    $result.opencode_version = $e.version
    $result.opencode_path = $exe

    # 4) Start order of design section 4 item 10: the engine starts after
    #    AgentSecretsKeychain. Missing or stopped keychain is a step order fault
    #    with its name, not a silent skip.
    $kc = Get-Service -Name 'AgentSecretsKeychain' -ErrorAction SilentlyContinue
    if (-not $kc) { throw 'AgentSecretsKeychain is absent: the engine starts after it (design section 4 item 10), module 07 creates that service' }
    if ($kc.Status -ne 'Running') { throw "AgentSecretsKeychain is $($kc.Status): the engine starts after it (design section 4 item 10)" }
    $result.keychain = $kc.Status.ToString()

    # 4b) The server password is a hard requirement of engine 2.6.4: without it
    #     every call gets 401, the bridge cannot reach the engine and the model
    #     probe of this step cannot answer (audit item 17-3, 30.12.2026). The
    #     password is created by step 07, so an absent value is a fault of the
    #     run, not an optional marker: the step stops before the service exists
    #     instead of leaving a service that answers 401 to everything.
    $serverPw = Read-PerplSecretValue -Name 'OPENCODE_SERVER_PASSWORD'
    if ([string]::IsNullOrWhiteSpace([string]$serverPw)) {
        throw 'секрет OPENCODE_SERVER_PASSWORD отсутствует в хранилище: движок 2.6.4 без пароля отвечает 401 на любой вызов, поэтому шаг остановлен до создания службы. Пароль создаёт шаг 07'
    }
    $result.server_password_state = 'store'
    $result.server_password_length = ([string]$serverPw).Length

    # 5) The service in the live shape: cmd.exe, the wrapper, restart on exit,
    #    logs under logs\. Install-PerplCmdService is defined by module 08 and
    #    dot-sourced into the same scope, so one implementation covers both.
    $nssm = Get-PerplNssm -NssmPath (Join-Path $root 'releases\nssm\nssm.exe')
    $logDir = Join-Path $root 'logs'
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    # Каталог логов создаёт установщик от администратора, и сам по себе он прав на
    # запись никому не даёт, а nssm открывает в нём свои файлы stdout и stderr от
    # имени службы при старте: без права служба поднимается без лога или не
    # поднимается вовсе (D93, тот же класс, что лог Api на шаге 07). LocalSystem
    # права не требует — системная учётка уже покрыта наследованием диска.
    if (@('LocalSystem', 'SYSTEM', 'NT AUTHORITY\SYSTEM') -notcontains $acct) {
        $result.log_dir_acl = (Grant-PerplAclSid -Path $logDir -Account $acct -Rights 'Modify').state
    }
    $arguments = '/c ' + $wrapper
    $r = Install-PerplCmdService -NssmPath $nssm -ServiceName $name -Arguments $arguments -AppDirectory $root -Account $acct -StdoutLog (Join-Path $logDir 'nssm-engine.out.log') -StderrLog (Join-Path $logDir 'nssm-engine.err.log')
    $result.service_created = [bool]$r.created

    # 5б) Порядок старта — зависимостью службы в SCM, а не только проверкой пункта 4.
    #     Проверка выше держит порядок один раз, в момент установки; после
    #     перезагрузки службы поднимает Windows, и движок без зависимости стартует
    #     раньше хранилища. Инцидент 01.01.2027 на laptop_2: после ребута
    #     perpl-engine поднялся, а провайдер отвечал 401 Authentication Fails
    #     (governor) — ключ не дошёл до движка при старте. Запись идёт тем же nssm,
    #     которым Install-PerplCmdService создаёт службу, поэтому применяется и на
    #     живом узле, где служба уже существует; повторный прогон шага зависимость
    #     не переписывает, а обратное чтение nssm get доказывает запись.
    $dep = Set-PerplServiceDependency -NssmPath $nssm -ServiceName $name -DependsOn 'AgentSecretsKeychain'
    $result.depend_on = 'AgentSecretsKeychain'
    $result.depend_on_state = [string]$dep.state

    # 6) Environment in the live shape: the five profile variables point at the
    #    vault profile (design section 4 item 10, read back from laptop_2 on
    #    29.12.2026). They are not decoration: the engine cache lives in that
    #    profile, and on 26.12.2026 the engine did not start until rights on the
    #    .cache of the profile were granted. The path is not written here: defect
    #    D9 of the 8r5 cleanup showed that a reinstall gives the vault account a
    #    new SID and a suffixed folder (pplx_svc.FOK-AI by the perpl_probe.FOK-AI
    #    precedent of this node), so a hardcoded path would feed the engine the
    #    cache of the previous run. The profile is resolved from ProfileList by
    #    the SID of the vault account, the account AgentSecretsKeychain runs as:
    #    its store and this cache live in one profile.
    #    An absent record stops the step instead of falling back to
    #    C:\Users\<name>: a service started without its profile fails on the
    #    first model call, far from the reason, and the guess is exactly the
    #    defect. The model key is an optional vault marker: a value in the store
    #    is set here, an absent value does not stop the step, it is named in the
    #    journal and in the final message.
    $vaultSvc = $null
    foreach ($s in @($cfg.services)) { if ([string]$s.name -eq 'AgentSecretsKeychain') { $vaultSvc = $s } }
    if (-not $vaultSvc) { throw 'installer config has no service AgentSecretsKeychain: the profile variables of perpl-engine point at the profile of its account (design section 4 item 10)' }
    $vaultAccount = [string]$vaultSvc.account
    if ([string]::IsNullOrWhiteSpace($vaultAccount)) { throw 'installer config has no account for AgentSecretsKeychain: the profile variables of perpl-engine cannot be resolved without it' }
    $profile = Get-PerplProfilePath -Account $vaultAccount
    if ([string]::IsNullOrWhiteSpace($profile)) {
        throw "profile of $vaultAccount is absent in ProfileList: the profile variables of perpl-engine point at it and the engine cache lives there (design section 4 item 10). The vault step creates that profile before this step; a missing record means it did not, and the installer does not guess with C:\Users\<name> (defect D9)"
    }
    $result.profile = $profile

    # 6a) Права учётки движка на профиль хранилища (дефект D10 замечаний 8r6).
    #     Живой факт шапки модуля: 26.12 движок не стартовал, пока perpl_eng не получил
    #     права на C:\Users\pplx_svc\.cache. Набор прав минимальный: Modify на .cache,
    #     .config и .local профиля хранилища.
    #     Источник прав — живой laptop_2, снятие преемника 01.01.2027, только чтение.
    #     Полная копия прав laptop_2 отвергнута: Modify на весь AppData\Local и
    #     AppData\Roaming открывает движку запись в папки keychain-auth, а ReadAndExecute
    #     на .agentsecrets кодом не обоснован — стор не читается. Новое право добавляется
    #     живым красным с обоснованием, не заранее.
    #     Каталоги создаются здесь: прав на корень профиля у учётки движка нет и быть не
    #     должно, поэтому порядок — создать каталоги, выдать права, стартовать службу.
    #     Снятие прав идёт откатом выдачи (Remove-PerplAclSid по SID) до снятия профиля.
    $rights = @()
    foreach ($rel in @('.cache', '.config', '.local')) {
        $dir = Join-Path $profile $rel
        if (-not (Test-Path -LiteralPath $dir)) { $null = New-Item -ItemType Directory -Path $dir -Force }
        $rights += (Grant-PerplAclSid -Path $dir -Account $acct -Rights 'Modify')
    }
    $result.profile_rights = @($rights | ForEach-Object { $_.path + '=' + $_.state })

    $vars = @{
        USERPROFILE = $profile
        HOME = $profile
        APPDATA = ($profile + '\AppData\Roaming')
        LOCALAPPDATA = ($profile + '\AppData\Local')
        XDG_CONFIG_HOME = ($profile + '\.config')
    }
    $keyPresent = $false
    $absentOptional = @()
    $optCfg = $svc.optional_markers
    if ($optCfg) {
        foreach ($entry in @($optCfg)) {
            $line = [string]$entry
            $sep = $line.IndexOf('=vault:')
            if ($sep -lt 1 -or $sep + 7 -ge $line.Length) {
                throw "optional marker '$line' of service $name must have the form ENV_NAME=vault:SECRET_NAME"
            }
            $envName = $line.Substring(0, $sep)
            $secretName = $line.Substring($sep + 7)
            $secretValue = Read-PerplSecretValue -Name $secretName
            if (-not $secretValue) {
                $absentOptional += ($name + ':' + $envName)
                Write-PerplJournal -Event info -Step 'engine' -Data @{ marker = $envName; secret = $secretName; optional = $true; state = (Get-PerplOptionalMarkerAbsentText) }
                continue
            }
            $vars[$envName] = $secretValue
            if ($envName -eq 'DEEPSEEK_API_KEY') { $keyPresent = $true }
        }
    }
    # The engine and the bridge must carry the same password, otherwise the
    # bridge authenticates with one value while the engine expects another and
    # every call through the bridge gets 401 (audit item 17-2, 30.12.2026).
    $vars['OPENCODE_SERVER_PASSWORD'] = [string]$serverPw
    $result.environment_records = (Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName $name -Variables $vars).total
    $result.optional_markers_absent = $absentOptional
    if ($absentOptional.Count -gt 0) {
        $script:PerplOptionalMarkersAbsent = @(@($script:PerplOptionalMarkersAbsent) + $absentOptional | Where-Object { $_ })
    }
    # One journal event with the whole list: on a resume the step is skipped, the run
    # variable is empty, and the final report still names the missing values (D64).
    Write-PerplJournal -Event info -Step 'engine' -Data @{ absent_optional = @($absentOptional) }

    # 7) Started, then proven alive on its port.
    $result.started = (Start-PerplService -Name $name -TimeoutSec 240).started
    $probe = 'http://' + $bind + ':' + $port + '/'
    $answer = Wait-PerplHttpAnswer -Url $probe -TimeoutSec 120
    $result.readiness = $probe
    $result.readiness_status = $answer.code

    # 8) The model answer, not only the listener. Design section 6 item 4: an
    #    answer of the model is the proof that the engine works, and the key is
    #    an optional marker. No key in the store: the install continues, the
    #    absence is written to the journal and printed by the orchestrator, and
    #    the step reports model_alive=false. Key in the store and no living model
    #    answer: the step is red, because the key was delivered and a silent
    #    model is a real failure, not a missing value.
    $api = 'http://' + $bind + ':' + $port
    $result.model_probe = ($api + '/api/session')
    if (-not $keyPresent) {
        $result.model_alive = $false
        $result.model_state = 'key_absent'
        Write-PerplJournal -Event info -Step 'engine' -Data @{ model_alive = $false; state = (Get-PerplEngineModelWithoutKeyText) }
        $script:PerplEngineModelWithoutKey = $true
        return $result
    }
    # Живая форма движка 2.6.4 (проба 30.12.2026, временный движок, не службы):
    # сессия открывается POST /api/session под базовой авторизацией
    # opencode:<OPENCODE_SERVER_PASSWORD> — без пароля 401, с паролем 200, id
    # лежит в data.id; сообщение отправляется POST /api/session/<id>/prompt с
    # телом {"text":...}; ответ приходит в списке GET /api/session/<id>/message
    # записью type=assistant с частями content[].type=text, а неудачный вызов
    # модели несёт error.message в той же записи. Путь /session у 2.6.4 отвечает
    # 405, поэтому прежняя проба не могла ни открыть сессию, ни получить ответ.
    $engineHeaders = @{}
    $enginePw = Read-PerplSecretValue -Name 'OPENCODE_SERVER_PASSWORD'
    if (-not [string]::IsNullOrWhiteSpace($enginePw)) {
        $engineHeaders['Authorization'] = 'Basic ' + [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes('opencode:' + $enginePw))
    }
    try {
        $session = Invoke-RestMethod -Uri ($api + '/api/session') -Method Post -Headers $engineHeaders -ContentType 'application/json' -Body '{}' -TimeoutSec 60
    } catch {
        throw "engine did not open a session for the model probe at $api/api/session while the key is in the store: $($_.Exception.Message)"
    }
    $sid = [string]$session.data.id
    if ([string]::IsNullOrWhiteSpace($sid)) {
        throw "engine session answer carries no id: $api/api/session. The model probe cannot run without a session, and the key is in the store."
    }
    try {
        $null = Invoke-RestMethod -Uri ($api + '/api/session/' + $sid + '/prompt') -Method Post -Headers $engineHeaders -ContentType 'application/json' -Body '{"text":"ping"}' -TimeoutSec 60
    } catch {
        throw "engine did not accept the model probe message at $api/api/session/$sid/prompt while the key is in the store: $($_.Exception.Message)"
    }
    $answerText = ''
    $engineError = ''
    $deadline = (Get-Date).AddSeconds(180)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 3
        $list = $null
        try { $list = Invoke-RestMethod -Uri ($api + '/api/session/' + $sid + '/message') -Method Get -Headers $engineHeaders -TimeoutSec 60 } catch { $list = $null }
        if (-not $list) { continue }
        foreach ($msg in @($list.data)) {
            if ([string]$msg.type -ne 'assistant') { continue }
            if ($msg.error -and -not [string]::IsNullOrWhiteSpace([string]$msg.error.message)) { $engineError = [string]$msg.error.message }
            foreach ($part in @($msg.content)) {
                if ([string]$part.type -eq 'text' -and -not [string]::IsNullOrWhiteSpace([string]$part.text)) { $answerText = [string]$part.text }
            }
        }
        if (-not [string]::IsNullOrWhiteSpace($answerText)) { break }
        if (-not [string]::IsNullOrWhiteSpace($engineError)) { break }
    }
    if ([string]::IsNullOrWhiteSpace($answerText)) {
        if (-not [string]::IsNullOrWhiteSpace($engineError)) {
            throw "engine model did not answer at $api/api/session/$sid while the key is in the store: $engineError. A green install with a silent model is a real failure (design section 6 item 4)."
        }
        throw "engine model returned no text answer at $api/api/session/$sid/message while the key is in the store: no assistant text within 180 s, the key was delivered, so a silent model is a real failure, not a missing value."
    }
    $result.model_alive = $true
    $result.model_state = 'answered'
    try { $null = Invoke-RestMethod -Uri ($api + '/api/session/' + $sid) -Method Delete -Headers $engineHeaders -TimeoutSec 60 } catch { }
    return $result
}
