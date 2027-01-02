"""Инварианты модуля 07-secrets.ps1.

Модуль создаёт внутренние секреты сам. Тесты держат то, что нельзя проверять
на Linux: раскладку хранилища, совместимую с installer/secrets.py, формат
строки авторизации Prefect и запрет на значения в отчёте.
"""

from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "installer" / "fok" / "modules" / "07-secrets.ps1"


def _text() -> str:
    return MODULE.read_text(encoding="utf-8")


def test_module_is_pure_ascii():
    raw = MODULE.read_bytes()
    bad = [b for b in raw if b > 0x7F]
    assert bad == [], "пакетный код .ps1 обязан быть чистым ASCII"


def test_storage_layout_matches_python_store():
    text = _text()
    # base64 от DPAPI-блока в state\secrets\<имя>.bin — та же раскладка, что в secrets.py
    assert "state\\secrets" in text
    assert ".bin" in text
    # DPAPI-код один, в common.psm1: модуль зовёт общие помощники и не держит своего
    assert "ConvertTo-PerplAccountSecretBlob -Value" in text
    assert "ConvertFrom-PerplAccountSecretBlob -Base64" in text
    assert "ProtectedData" not in text, "своего DPAPI-кода в модуле нет: он один в common.psm1"
    assert "DataProtectionScope" not in text, "область DPAPI задаётся в common.psm1, не в модуле"
    assert "-Encoding ascii" in text


def test_no_silent_rotation_on_existing_value():
    text = _text()
    assert "-KeepExisting" in text
    assert "reused" in text, "повторный запуск должен переиспользовать значение"


def test_prefect_auth_format_is_pinned_to_node():
    text = _text()
    assert "admin:" in text
    assert "-ne 42" in text, "длина 42 закреплена проверкой, как на узле"
    assert "PREFECT_SERVER_API_AUTH_STRING" in text


def test_both_prefect_auth_strings_come_from_one_value():
    # Prefect ждёт серверную строку на сервере и клиентскую на каждом клиенте;
    # basic authentication работает только при одинаковом значении.
    text = _text()
    assert "$clientAuthName = 'PREFECT_API_AUTH_STRING'" in text
    assert "Write-PerplSecretValue -Name $clientAuthName -Value $auth" in text
    assert "result.prefect_client_auth = 'generated'" in text
    assert "result.prefect_client_auth = 'reused'" in text


def test_divergent_client_auth_string_stops_instead_of_rotating():
    # Расхождение двух строк означает 401 на каждом клиенте. Тихой ротации нет:
    # модуль останавливается и называет конфликт.
    text = _text()
    branch = text.index("elseif ($clientAuth -cne $auth)")
    throw_at = text.index("throw 'prefect auth strings differ", branch)
    write_at = text.find("Write-PerplSecretValue -Name $clientAuthName", branch)
    assert write_at == -1 or write_at > throw_at, "в ветке расхождения не должно быть записи"
    assert "Silent rotation is forbidden" in text
    assert "prefect auth strings read-back mismatch after write" in text


def test_only_lengths_go_to_report():
    text = _text()
    # В отчёт уходят имя и длина, значение остаётся в памяти процесса.
    assert "result.prefect_auth_length" in text
    assert "$result.prefect_auth =" in text
    assert "present = $present" in text


def test_manual_owner_input_is_not_asked_for_here():
    # Ручной ввод владельца остаётся в secrets.py: модуль 07 ничего не
    # спрашивает. NGROK_AUTHTOKEN берётся из окружения процесса установщика,
    # поэтому имя появляется в коде ровно одной строкой разбора окружения.
    # Решение владельца от 30.12.2026: секреты вносятся машинными переменными,
    # поэтому токен моста MCP_BEARER идёт тем же путём и появляется в коде ровно
    # одним вхождением — строкой карты внешних секретов с variable.
    text = _text()
    assert "getpass" not in text.lower(), "ручной ввод остаётся в secrets.py"
    code_lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    hits_bearer = [ln for ln in code_lines if "MCP_BEARER" in ln]
    assert len(hits_bearer) == 1 and "variable = 'MCP_BEARER'" in hits_bearer[0], hits_bearer
    hits = [ln for ln in code_lines if "NGROK_AUTHTOKEN" in ln]
    assert len(hits) == 1, f"ожидалась одна строка с именем туннельного токена: {hits}"
    assert "Write-PerplSecretValue" not in hits[0] and "SetEnvironmentVariable" not in hits[0]


def test_api_venv_is_built_from_shipped_sources():
    text = _text()
    # venv непереносимо между путями, поэтому 07 строит его из закреплённых
    # requirements исходников, которые едут в пакете.
    assert "releases\\as-server-src\\agentsecrets-server-main" in text
    assert "requirements.txt" in text
    assert "releases\\as-venv" in text
    assert "'-m venv \"'" in text
    assert "-m pip install --no-input --disable-pip-version-check --requirement" in text
    assert "releases\\python\\python.exe" in text, "базовый интерпретатор даёт модуль 02"
    assert "uvicorn.exe did not appear after pip install" in text


def test_api_and_opaque_services_are_created_here():
    text = _text()
    assert "'AgentSecretsApi' = @{ program = $apiUvicorn" in text
    assert "'AgentSecretsOpaque' = @{ program = (Join-Path $root 'bin\\opaque-sidecar.exe')" in text
    assert "Install-PerplNssmService" in text
    assert "installer config has no arguments for service $n" in text
    assert "releases\\nssm\\nssm.exe" in text


def test_vault_wrapper_is_generated_from_the_live_template():
    text = _text()
    # Обёртка bin\prefect-vault.cmd ставится этим модулем из шаблона в пакете.
    # Шаблон портативный: AS_BIN=%~dp0agentsecrets.exe_3.4.0, CLI лежит рядом
    # в <Root>\bin. От живого файла laptop_2 он отличается двумя местами: AS_BIN
    # и путь профиля службы хранилища, который берётся из ProfileList по SID
    # (D92), а не зашитым C:\Users\pplx_svc. Поэтому отпечаток закреплён:
    # подменённый шаблон останавливает шаг, а не ставит непроверенную обёртку.
    assert "'tools\\prefect-vault.cmd.template'" in text
    assert "9E124DF701B9EF44FAE996C186C39D73439B4C626ECCD54A9F844D4E9172D30B" in text
    assert "if ($templateBytes.Length -ne 1558 -or $templateHash -ne" in text
    assert "[System.IO.File]::WriteAllBytes($wrapperPath, $templateBytes)" in text
    assert "wrapper template differs from the pinned portable file" in text
    assert "wrapper template is absent in the package" in text
    assert "$result.wrapper = @{ path = $wrapperPath; size = $templateBytes.Length; sha256 = $templateHash }" in text


def test_owner_delivered_secrets_are_stored_and_reported_by_name():
    text = _text()
    # DEEPSEEK_API_KEY и NGROK_AUTHTOKEN приходят из окружения процесса
    # установщика, генерировать их нельзя; в отчёт идут имена и длины.
    assert "[Environment]::GetEnvironmentVariable($m.variable, 'Process')" in text
    assert "Write-PerplSecretValue -Name $secretName -Value $value" in text
    assert "$externalStored += ($secretName + ':' + $value.Length)" in text
    # Отсутствие значения не стоп: имя уходит в отчёт, установка продолжается.
    assert "$externalAbsent += $secretName" in text
    assert "$result.external_absent = $externalAbsent" in text
    # Слово архитектора 30.12.2026: машинной записи секретов больше нет. В
    # реестре машины значение видит любой процесс узла, поэтому токен туннеля
    # живёт только в хранилище, а службы получают его своим окружением (шаг 11).
    # Решение владельца от 30.12.2026: владелец задаёт секреты машинными
    # переменными сам, установщик их только читает. Поэтому запрет записи
    # сохранён и усилен, а чтение машинного значения закреплено отдельно.
    assert "GetEnvironmentVariable($m.variable, 'Machine')" in text
    # Пункт 11 аудита 30.12.2026: значение в машинное окружение не пишется, но
    # переменная снимается, когда значение уже лежит в хранилище узла.
    machine_lines = [ln for ln in text.splitlines() if "SetEnvironmentVariable" in ln]
    assert machine_lines, "снятие машинной переменной не найдено"
    for ln in machine_lines:
        assert "$null" in ln, "машинная запись секрета запрещена: " + ln
    assert "machine = $true" not in text
    assert "machine = $false" not in text
    assert "$result.external_machine" not in text


def test_opaque_token_is_generated_when_the_store_has_none():
    text = _text()
    # Дока вендора: OPAQUE_SIDECAR_TOKEN — случайные 32 байта в base64.
    # Значение внутреннее и свободного формата, поэтому модуль создаёт его сам,
    # а готовое значение хранилища переиспользует без ротации.
    assert "$tokenName = 'OPAQUE_SIDECAR_TOKEN'" in text
    assert "$tokenExisting = Read-PerplSecretValue -Name $tokenName" in text
    assert "New-Object byte[] 32" in text
    assert "[Convert]::ToBase64String($tokenBytes)" in text
    assert "Write-PerplSecretValue -Name $tokenName -Value $tokenValue" in text
    assert "$opaque[$tokenName] = @{ action = 'generated'; length = $tokenValue.Length }" in text
    assert "$opaque[$tokenName] = @{ action = 'reused'; length = $tokenExisting.Length }" in text


def test_opaque_key_material_resolution_order_store_owner_generation():
    text = _text()
    # Материал ключей — скаляр ristretto255: вендорский тест запрещает
    # произвольные байты, поэтому своего генератора в модуле нет. Порядок
    # разрешения: хранилище (переиспользование) -> окружение процесса
    # (явная доставка владельцем) -> однократный вызов -print-keys упакованного
    # бинарника.
    assert "$materialName = 'OPAQUE_SERVER_KEY_MATERIAL'" in text
    assert "$materialValue = Read-PerplSecretValue -Name $materialName" in text
    assert "[Environment]::GetEnvironmentVariable($materialName, 'Process')" in text
    assert "$materialAction = 'owner-delivered'" in text
    assert "$materialAction = 'generated'" in text
    assert "ToBase64String($material" not in text
    store = text.index("$materialValue = Read-PerplSecretValue -Name $materialName")
    owner = text.index("[Environment]::GetEnvironmentVariable($materialName, 'Process')")
    generate = text.index("Invoke-PerplProcess -FilePath $sidecarExe -Arguments '-print-keys'")
    assert store < owner < generate


def test_opaque_key_material_is_generated_by_the_packaged_binary():
    text = _text()
    # Единственный штатный генератор материала — сам бинарник вендора: он
    # печатает sk:pk:oprf в stdout, файлов не пишет и Go не требует. Вывод
    # остаётся в памяти, проверяется на форму до записи в хранилище.
    assert "$sidecarExe = Join-Path $root 'bin\\opaque-sidecar.exe'" in text
    assert "'-print-keys'" in text
    assert "$materialValue = $generated.stdout.Trim()" in text
    generate = text.index("Invoke-PerplProcess -FilePath $sidecarExe")
    check = text.index("^[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+$")
    store = text.index("Write-PerplSecretValue -Name $materialName -Value $materialValue")
    assert generate < check < store


def test_absent_opaque_key_material_is_generated_not_left_blocking():
    text = _text()
    # Отсутствие владельца больше не блокирует свежую установку: материал
    # генерируется упакованным бинарником и пишется в хранилище.
    assert "$materialAction = 'generated'" in text
    assert "$result.opaque_absent" not in text
    assert "$materialAbsent" not in text


def test_vault_markers_are_resolved_from_the_store_by_name_only():
    text = _text()
    # Маркер vault:ИМЯ разрешается значением из хранилища только здесь, когда
    # хранилище уже поднято; в отчёт идут имена, значения не печатаются.
    assert "if ($value -like 'vault:*')" in text
    assert "$markers += @{ name = [string]$p.Name; secret = $value.Substring(6) }" in text
    assert "Read-PerplSecretValue -Name $m.secret" in text
    assert "vault marker $($m.name) of service $n has no value" in text
    assert "$result.vault_markers_resolved = $resolvedMarkers" in text
    assert "$result.vault_markers_deferred = $deferredMarkers" in text
    assert "$pending += ($m.name + '<-' + $m.secret)" in text
    assert "Set-PerplNssmEnvironment" in text


def test_services_start_at_the_end_with_a_readiness_probe():
    text = _text()
    # Старт стоит после создания базы и роли и заканчивается пробой готовности:
    # служба в состоянии Running без ответа на порту готовой не считается.
    assert "deferred_start" not in text, "старт больше не откладывается на следующий шаг"
    assert "$started[$n] = (Start-PerplService -Name $n -TimeoutSec 180).started" in text
    assert "did not answer on 127.0.0.1:$port within 120 seconds after start" in text
    assert "$result.readiness = $ready" in text
    index_start = text.index("$started[$n] = (Start-PerplService")
    index_role = text.index("role connection returned")
    assert index_role < index_start, "старт идёт после создания роли и базы"


def test_database_and_role_come_from_the_packaged_psql():
    # База и роль Api создаются после initdb модуля 06 и до службы Api:
    # psql лежит в распакованном архиве PostgreSQL пакета.
    text = _text()
    assert "releases\\pgsql\\bin\\psql.exe" in text
    assert "Module 06 unpacks releases\\pgsql" in text
    assert "Invoke-PerplPsqlScript" in text


def test_sql_and_password_never_travel_on_the_command_line():
    # Решение архитектора 29.12.2026: пароль не в аргументах процесса.
    # Сценарий SQL со паролем роли уходит на stdin, пароль подключения — только
    # в окружение дочернего процесса.
    text = _text()
    args_lines = [ln for ln in text.splitlines() if "$psqlArgs =" in ln or "$roleArgs =" in ln]
    assert len(args_lines) == 2, args_lines
    for line in args_lines:
        assert "$dbPassword" not in line, f"пароль попал в аргументы: {line.strip()}"
        assert "PGPASSWORD" not in line, f"пароль подключения попал в аргументы: {line.strip()}"
    # Сценарий уходит в помощник, который подаёт его на stdin процесса.
    assert "-Script $applySql" in text
    assert "-StandardInput $Script -Environment $Environment" in text
    assert "-Environment @{ 'PGPASSWORD' = $dbPassword }" in text
    assert "'-c '" not in text, "SQL через -c запрещён"


def test_psql_never_waits_for_a_password_prompt():
    # Живая проверка на laptop_2 29.12.2026: pg_hba требует пароль, и psql без -w
    # ждал ввод до таймаута. С -w он падает за секунды с текстом fe_sendauth.
    text = _text()
    args_lines = [ln for ln in text.splitlines() if "$psqlArgs =" in ln or "$roleArgs =" in ln]
    assert len(args_lines) == 2, args_lines
    for line in args_lines:
        assert "'-X -q -w -v ON_ERROR_STOP=1" in line, f"нет -w в аргументах psql: {line.strip()}"


def test_no_temporary_file_carries_the_password():
    # Вариант stdin (pipe) выбран вместо временного файла, поэтому удалять после
    # прогона нечего. Временного носителя пароля в модуле нет; единственный файл
    # с паролем — .env Api, его пишет шаг 5a осознанно, с урезанным ACL и только
    # когда файла нет (находка аудита CODE 2, слово архитектора 30.12.2026).
    text = _text()
    assert "$env:TEMP" not in text
    assert "Set-Content" in text, "Set-Content остаётся только для хранилища секретов"
    storage = [ln for ln in text.splitlines() if "Set-Content" in ln]
    assert all("Get-PerplSecretPath" in ln or "-LiteralPath $path" in ln for ln in storage), storage
    # Сценарий живёт только в памяти: присваивание и передача помощнику.
    uses = [ln.strip() for ln in text.splitlines() if "$applySql" in ln]
    assert len(uses) == 2, uses


def test_psql_error_output_is_scrubbed_of_the_secret():
    # psql печатает текст упавшей инструкции, а в ней пароль роли: сообщение
    # вычищается до того, как попасть в журнал или письмо.
    text = _text()
    assert "$message.Replace($Secret, '***')" in text
    assert "throw ('psql failed: ' + $message)" in text


def test_role_password_is_reused_and_never_rotated_silently():
    text = _text()
    assert "$dbPassword = Read-PerplSecretValue -Name 'POSTGRES_PASSWORD'" in text
    assert "Write-PerplSecretValue -Name 'POSTGRES_PASSWORD'" in text
    assert "$passwordAction = 'reused'" in text
    assert "$passwordAction = 'reused-from-env'" in text
    assert "$passwordAction = 'generated'" in text
    # ALTER выдаётся только когда пароль создан заново: у существующей роли
    # пароль не меняется молча.
    branch = text.index("if ($passwordAction -eq 'generated') {")
    alter_at = text.index("$alterLine = 'ALTER ROLE", branch)
    else_at = text.index("} else {", branch)
    assert alter_at < else_at, "ALTER должен стоять в ветке generated"


def test_connection_parameters_follow_the_application_defaults():
    # Значения по умолчанию сняты с core\settings\base.py на узле 29.12.2026.
    text = _text()
    assert "Get-PerplApiDatabaseSetting -Path $envFile -Key 'POSTGRES_DB'" in text
    assert "Get-PerplApiDatabaseSetting -Path $envFile -Key 'POSTGRES_USER'" in text
    assert "$dbName = 'agentsecrets'" in text
    assert "$dbRole = 'postgres'" in text
    assert "releases\\as-server-src" in text, "источник параметров — .env исходников в пакете"


def test_role_and_database_names_are_validated_before_sql():
    text = _text()
    assert "function Assert-PerplPostgresName {" in text
    assert "^[A-Za-z_][A-Za-z0-9_]*$" in text
    assert "Assert-PerplPostgresName -Name $dbName" in text
    assert "Assert-PerplPostgresName -Name $dbRole" in text


def test_creation_is_read_back_and_the_role_connects():
    text = _text()
    assert "FROM pg_roles WHERE rolname = '" in text
    assert "FROM pg_database WHERE datname = '" in text
    assert "role $dbRole is absent after the create step (read-back)" in text
    assert "database $dbName is absent after the create step (read-back)" in text
    assert "SELECT current_user || " in text
    assert "$roleConn -cne ($dbRole + '@' + $dbName)" in text


def test_report_carries_fingerprint_not_the_password():
    text = _text()
    assert "password_fingerprint = $fingerprint" in text
    assert "password = $passwordAction" in text
    fields = text.split("$result.api_database = @{", 1)[1].split("}", 1)[0]
    # Длина и отпечаток допустимы, само значение — нет.
    for line in fields.splitlines():
        assert not line.strip().endswith("= $dbPassword"), f"значение пароля в отчёте: {line.strip()}"
    assert "$dbPassword.Length" in fields


def test_application_env_read_is_granted_to_the_worker_account():
    # Находка аудита 30.12.2026, пункт про ACL: .env с доступом только учётке Api
    # закрыт для потока perpl-db-backup, который идёт под учёткой perpl-worker.
    # Учётка берётся из конфигурации службы, а не пишется строкой в коде.
    text = _text()
    assert "$workerAccount = [string]$svc['perpl-worker'].account" in text
    assert "installer config has no account for perpl-worker" in text


def test_application_env_is_written_when_the_package_carries_none():
    # Находка аудита CODE 2: сборщик пакета .env не несёт (tools/build-fok-package.ps1
    # исключает его), а поток perpl-db-backup и Api читают именно этот файл.
    # Модуль обязан создать его сам: несекретные параметры и пароль роли, как на
    # донорском узле, с урезанным ACL и обратным чтением.
    text = _text()
    assert "'POSTGRES_HOST=127.0.0.1'" in text
    assert "'POSTGRES_PORT=5432'" in text
    assert "'POSTGRES_DB=' + $dbName" in text
    assert "'POSTGRES_USER=' + $dbRole" in text
    assert "'POSTGRES_PASSWORD=' + $dbPassword" in text
    # Файл пишется только когда его нет: узел с готовым .env сохраняет свои байты.
    assert "if (-not (Test-Path -LiteralPath $envFile)) {" in text
    # Доступ сужен: наследование снято, SYSTEM и администраторы полные, учётки
    # Api и рабочего процесса только на чтение — тот же вид icacls, что в модуле 11.
    # Находка аудита 30.12.2026: поток perpl-db-backup идёт под учёткой
    # perpl-worker и читает .env сам, поэтому одной учётки Api мало.
    acl = [ln for ln in text.splitlines() if "icacls $envFile" in ln]
    assert len(acl) == 2, acl
    write_acl = [ln for ln in acl if "/inheritance:r" in ln]
    assert len(write_acl) == 1, write_acl
    assert "*S-1-5-18:(F)" in write_acl[0] and "*S-1-5-32-544:(F)" in write_acl[0]
    assert "($apiAccount + ':(R)')" in write_acl[0]
    assert "($workerAccount + ':(R)')" in write_acl[0]
    # Узел с готовым .env сохраняет свои байты и свой список доступа: чтение
    # рабочему процессу добавляется на месте, наследование не снимается.
    existing_acl = [ln for ln in acl if "/grant " in ln]
    assert len(existing_acl) == 1, existing_acl
    assert "($workerAccount + ':(R)')" in existing_acl[0]
    assert "($apiAccount + ':(R)')" in existing_acl[0]
    assert "/inheritance:r" not in existing_acl[0]
    # Обратное чтение ACL: шаг отчитывается о готовности только когда обе
    # учётки действительно в списке доступа.
    assert "$envAcl = (Get-Acl -LiteralPath $envFile).Access" in text
    assert "read-back ACL of the application .env: account $need is absent" in text
    # Обратное чтение: записанное сверяется с ролью и паролем этого шага.
    assert "$envUser -cne $dbRole" in text
    assert "$envPw -cne $dbPassword" in text
    assert "state = $envState" in text


# --- D72: psql печатает таблицу, пока не сказано -A -t -----------------------
#
# Живой прогон П60 на FOK 01.01.2027 упал на шаге 07 с кодом 1: psql вызывался
# без -A -t и на «SELECT current_user;» печатал таблицу с заголовком, разделителем
# и строкой «(1 строка)», а код сравнивал весь вывод с именем учётки. Подключение
# было верным, сломан только разбор. Запись живого вывода с FOK:
#   current_user \r\n--------------\r\n pplx_svc\r\n(1 строка)
# С -A -t psql печатает только значение: pplx_svc.

PSQL_TABLE_OF_THE_LIVE_RUN = "current_user \r\n--------------\r\n pplx_svc\r\n(1 строка)\r\n"
PSQL_TUPLES_OF_THE_SAME_QUERY = "pplx_svc\r\n"
PSQL_ROLE_TABLE = "?column? \r\n----------------------\r\n pplx_svc@agentsecrets\r\n(1 строка)\r\n"
PSQL_ROLE_TUPLES = "pplx_svc@agentsecrets\r\n"

SECRETS_FILE = MODULE
ACCEPTANCE_FILE = MODULE.parent / "91-acceptance-82.ps1"

# Три места, где аргументы psql собираются для шага 07 и приёмки 8.2: имя файла,
# начало строки аргументов, переменная с аргументами и значения для её сборки.
PSQL_ARGS_SITES = (
    (SECRETS_FILE, "    $psqlArgs = '-X -q -w", "$psqlArgs",
     {"pgAccount": "pplx_svc"}),
    (SECRETS_FILE, "    $roleArgs = '-X -q -w", "$roleArgs",
     {"dbRole": "pplx_svc", "dbName": "agentsecrets"}),
    (ACCEPTANCE_FILE, "            $args13 = '-X -q -w", "$args13",
     {"role13": "postgres", "db13": "agentsecrets"}),
)


def _pwsh_path():
    import shutil

    found = shutil.which("pwsh")
    if found:
        return found
    alt = Path("/tmp/pwsh/pwsh")
    return str(alt) if alt.exists() else None


def _ps_string(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _run_ps(script: str) -> str:
    import subprocess
    import tempfile

    pwsh = _pwsh_path()
    if pwsh is None:
        import pytest

        pytest.skip("pwsh не найден: разбор вывода psql живьём не проверяется")
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "proof.ps1"
        try:
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([pwsh, "-NoProfile", "-NonInteractive", "-File", str(path)],
                                 capture_output=True, text=True, timeout=180)
        finally:
            if path.exists():
                path.unlink()
    return (out.stdout or "") + (out.stderr or "")


def _func_block(name: str) -> str:
    """Тело функции модуля целиком: от строки объявления до закрывающей скобки."""
    lines = SECRETS_FILE.read_text(encoding="utf-8-sig").splitlines()
    begins = [i for i, ln in enumerate(lines) if ln.startswith("function " + name)]
    assert len(begins) == 1, f"не найдена функция {name}: {begins}"
    ends = [i for i, ln in enumerate(lines) if i > begins[0] and ln == "}"]
    assert ends, f"не найден конец функции {name}"
    return "\n".join(lines[begins[0]:ends[0] + 1])


def _statement(path, anchor: str) -> str:
    text = path.read_text(encoding="utf-8-sig")
    lines = [ln for ln in text.splitlines() if anchor in ln]
    assert len(lines) == 1, f"не найдена одна строка аргументов psql по {anchor!r}: {lines}"
    return lines[0]


def _block(path, start: str, end: str) -> str:
    """Строки сверки целиком: от строки с началом до строки с концом включительно."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    begins = [i for i, ln in enumerate(lines) if start in ln]
    assert len(begins) == 1, f"не найдено начало сверки {start!r}: {begins}"
    ends = [i for i, ln in enumerate(lines) if i >= begins[0] and end in ln]
    assert ends, f"не найден конец сверки {end!r}"
    return "\n".join(lines[begins[0]:ends[0] + 1])


def test_psql_prints_tuples_only_where_the_output_is_compared():
    # Без -A -t psql печатает таблицу, и сравнение с именем учётки не сходится.
    for path, anchor, variable, values in PSQL_ARGS_SITES:
        line = _statement(path, anchor)
        prelude = "".join(f"${name} = {_ps_string(val)}\n" for name, val in values.items())
        out = _run_ps(prelude + line + "\n'ARGS=' + " + variable + "\n")
        args = [ln for ln in out.splitlines() if ln.startswith("ARGS=")]
        assert len(args) == 1, f"аргументы psql не собрались в {path.name}: {out[-600:]}"
        built = args[0][len("ARGS="):]
        assert " -A " in built + " ", f"нет -A в аргументах psql {path.name}: {built}"
        assert " -t " in built + " ", f"нет -t в аргументах psql {path.name}: {built}"
        # Прежние свойства аргументов остаются: без -w psql ждёт пароль до таймаута.
        for flag in ("-X", "-q", "-w", "-v ON_ERROR_STOP=1"):
            assert flag in built, f"потерян {flag} в аргументах psql {path.name}: {built}"


def test_the_live_table_output_fails_the_account_comparison():
    # Записанный живой вывод FOK, прогнанный через логику сравнения шага 07:
    # таблица не равна имени учётки, и шаг обязан отказать.
    block = _block(SECRETS_FILE, "    $superUser = $probe.stdout.Trim()", "if ($superUser -cne $pgAccount)")
    script = ("$pgAccount = 'pplx_svc'\n"
              "$probe = [pscustomobject]@{ stdout = " + _ps_string(PSQL_TABLE_OF_THE_LIVE_RUN) + " }\n"
              "try {\n" + block + "\n'SUPER=' + $superUser\n} catch { 'THROW=' + $_.Exception.Message }\n")
    out = _run_ps(script)
    throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
    assert len(throws) == 1, "таблица psql принята за имя учётки: " + out[-600:]
    assert "psql connected as" in throws[0], throws[0]


def test_the_same_query_with_tuples_only_passes_the_account_comparison():
    block = _block(SECRETS_FILE, "    $superUser = $probe.stdout.Trim()", "if ($superUser -cne $pgAccount)")
    script = ("$pgAccount = 'pplx_svc'\n"
              "$probe = [pscustomobject]@{ stdout = " + _ps_string(PSQL_TUPLES_OF_THE_SAME_QUERY) + " }\n"
              "try {\n" + block + "\n'SUPER=' + $superUser\n} catch { 'THROW=' + $_.Exception.Message }\n")
    out = _run_ps(script)
    assert "THROW=" not in out, "-A -t вывод отвергнут сравнением шага 07: " + out[-600:]
    supers = [ln for ln in out.splitlines() if ln.startswith("SUPER=")]
    assert supers and supers[0] == "SUPER=pplx_svc", out[-600:]


def test_the_live_table_output_fails_the_role_comparison():
    block = _block(SECRETS_FILE, "    $roleConn = $roleProbe.stdout.Trim()", "role connection returned")
    script = ("$dbRole = 'pplx_svc'\n$dbName = 'agentsecrets'\n"
              "$roleProbe = [pscustomobject]@{ stdout = " + _ps_string(PSQL_ROLE_TABLE) + " }\n"
              "try {\n" + block + "\n'ROLE=' + $roleConn\n} catch { 'THROW=' + $_.Exception.Message }\n")
    out = _run_ps(script)
    throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
    assert len(throws) == 1, "таблица psql принята за строку роли: " + out[-600:]
    assert "role connection returned" in throws[0], throws[0]


def test_the_same_role_query_with_tuples_only_passes_the_comparison():
    block = _block(SECRETS_FILE, "    $roleConn = $roleProbe.stdout.Trim()", "role connection returned")
    script = ("$dbRole = 'pplx_svc'\n$dbName = 'agentsecrets'\n"
              "$roleProbe = [pscustomobject]@{ stdout = " + _ps_string(PSQL_ROLE_TUPLES) + " }\n"
              "try {\n" + block + "\n'ROLE=' + $roleConn\n} catch { 'THROW=' + $_.Exception.Message }\n")
    out = _run_ps(script)
    assert "THROW=" not in out, "-A -t вывод отвергнут сравнением роли: " + out[-600:]
    roles = [ln for ln in out.splitlines() if ln.startswith("ROLE=")]
    assert roles and roles[0] == "ROLE=pplx_svc@agentsecrets", out[-600:]


# D74. Живой прогон аудитора на стенде PostgreSQL 17.2 с исходниками as-server-src
# из П60: следом за разбором psql падает manage.py migrate с
# decouple.UndefinedValueError: SECRET_KEY not found. Вендор читает SECRET_KEY,
# ALLOWED_HOSTS и ENCRYPTION_KEY без умолчаний (core\settings\base.py строки 25-26
# и 203), SETTINGS без значения даёт dev, а opaque.py поднимает SidecarError
# «OPAQUE sidecar is not configured», когда адреса и токена нет. Прогон с полным
# составом .env дал migrate код 0 и /health 200, поэтому состав закреплён тестами.
# Состав, принятый аудитором как образец: SECRET_KEY — base64 от 48 байт,
# ENCRYPTION_KEY — base64url от 32 байт с «=» на конце, ALLOWED_HOSTS —
# 127.0.0.1 localhost, SETTINGS — prod, адрес OPAQUE — из аргументов службы.

API_ENV_KEYS = ("SETTINGS", "ALLOWED_HOSTS", "SECRET_KEY", "ENCRYPTION_KEY",
                "OPAQUE_SIDECAR_URL", "OPAQUE_SIDECAR_TOKEN")

STORE_STUBS = """$script:store = @{}
$result = @{}
function Read-PerplSecretValue { param([string]$Name) if ($script:store.ContainsKey($Name)) { return $script:store[$Name] } return $null }
function Write-PerplSecretValue { param([string]$Name, [string]$Value, [switch]$KeepExisting) $script:store[$Name] = $Value; return $true }
"""


def _values_block() -> str:
    return _block(SECRETS_FILE, "    $apiEnvRequired = @(",
                  "    $result.api_app_secrets = $appSecrets")


def _values_script(prelude: str) -> str:
    return (STORE_STUBS + prelude + "try {\n" + _values_block() +
            "\nforeach ($k in $appSecrets.Keys) { 'ACT=' + $k + ':' + $appSecrets[$k].action }\n"
            "'SK=' + $secretKeyValue\n'EK=' + $encryptionKeyValue\n'URL=' + $opaqueSidecarUrl\n"
            "'TOK=' + $opaqueSidecarToken\n'SET=' + $apiSettings\n'HOSTS=' + $allowedHosts\n"
            "} catch { 'THROW=' + $_.Exception.Message }\n")


def test_api_values_are_generated_once_in_the_accepted_shape():
    # Свежий узел: базы нет, .env нет, в хранилище только токен OPAQUE из 3c.
    # Оба секрета создаются и попадают в хранилище, форма значений та, что
    # проверена аудитором на стенде.
    import base64
    import re

    prelude = ("$script:store['OPAQUE_SIDECAR_TOKEN'] = 'tok-abc123'\n"
               "$dbPreexisting = $false\n$dbName = 'agentsecrets'\n"
               "$envFile = '/nonexistent/.env'\n"
               "$cfg = [pscustomobject]@{ services = @([pscustomobject]@{ name = 'AgentSecretsOpaque'; arguments = '-addr 127.0.0.1:8790' }) }\n")
    out = _run_ps(_values_script(prelude))
    assert "THROW=" not in out, out[-800:]
    actions = dict(ln[4:].split(":", 1) for ln in out.splitlines() if ln.startswith("ACT="))
    assert actions.get("SECRET_KEY") == "generated", actions
    assert actions.get("ENCRYPTION_KEY") == "generated", actions
    assert actions.get("OPAQUE_SIDECAR_TOKEN") == "reused", actions
    values = dict(ln.split("=", 1) for ln in out.splitlines() if re.match(r"^(SK|EK|URL|TOK|SET|HOSTS)=", ln))
    secret_key = values["SK"]
    assert len(base64.b64decode(secret_key)) == 48, secret_key
    encryption_key = values["EK"]
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}=", encryption_key), encryption_key
    assert len(base64.urlsafe_b64decode(encryption_key)) == 32, encryption_key
    assert values["SET"] == "prod", values
    assert values["HOSTS"] == "127.0.0.1 localhost", values
    # Адрес модуля входа берётся из аргументов службы, а не зашит в код.
    assert values["URL"] == "http://127.0.0.1:8790", values
    assert values["TOK"] == "tok-abc123", values


def test_stored_values_are_reused_not_rotated():
    # Повтор установки: значения уже в хранилище и обязаны остаться теми же.
    prelude = ("$script:store['SECRET_KEY'] = 'saved-secret-key'\n"
               "$script:store['ENCRYPTION_KEY'] = 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA='\n"
               "$script:store['OPAQUE_SIDECAR_TOKEN'] = 'tok-abc123'\n"
               "$dbPreexisting = $true\n$dbName = 'agentsecrets'\n"
               "$envFile = '/nonexistent/.env'\n"
               "$cfg = [pscustomobject]@{ services = @([pscustomobject]@{ name = 'AgentSecretsOpaque'; arguments = '-addr 127.0.0.1:8790' }) }\n")
    out = _run_ps(_values_script(prelude))
    assert "THROW=" not in out, out[-800:]
    actions = dict(ln[4:].split(":", 1) for ln in out.splitlines() if ln.startswith("ACT="))
    assert actions.get("SECRET_KEY") == "reused", actions
    assert actions.get("ENCRYPTION_KEY") == "reused", actions
    assert "SK=saved-secret-key" in out, out[-400:]


def test_missing_encryption_key_over_a_live_database_is_refused():
    # Ключом зашифрованы секреты в базе: новый ключ сделал бы их нечитаемыми,
    # поэтому на живой базе отсутствие ключа — именованный отказ, не генерация.
    prelude = ("$script:store['OPAQUE_SIDECAR_TOKEN'] = 'tok-abc123'\n"
               "$dbPreexisting = $true\n$dbName = 'agentsecrets'\n"
               "$envFile = '/nonexistent/.env'\n"
               "$cfg = [pscustomobject]@{ services = @([pscustomobject]@{ name = 'AgentSecretsOpaque'; arguments = '-addr 127.0.0.1:8790' }) }\n")
    out = _run_ps(_values_script(prelude))
    throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
    assert len(throws) == 1, "ключ сгенерирован поверх живой базы: " + out[-800:]
    assert "ENCRYPTION_KEY" in throws[0] and "unreadable" in throws[0], throws[0]


def test_broken_stored_encryption_key_is_refused_by_name():
    # Значение другой формы упадёт внутри вендора на первом же расшифровании,
    # поэтому оно отвергается здесь и не подменяется.
    prelude = ("$script:store['ENCRYPTION_KEY'] = 'not-a-fernet-key'\n"
               "$script:store['OPAQUE_SIDECAR_TOKEN'] = 'tok-abc123'\n"
               "$dbPreexisting = $false\n$dbName = 'agentsecrets'\n"
               "$envFile = '/nonexistent/.env'\n"
               "$cfg = [pscustomobject]@{ services = @([pscustomobject]@{ name = 'AgentSecretsOpaque'; arguments = '-addr 127.0.0.1:8790' }) }\n")
    out = _run_ps(_values_script(prelude))
    throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
    assert len(throws) == 1, "битый ключ принят: " + out[-800:]
    assert "Fernet" in throws[0], throws[0]


def test_existing_env_without_the_new_values_is_refused_by_name():
    # Существующий .env без имён — именованный отказ: файл работающего узла не
    # переписывается молча, а отсутствующие имена называются поимённо.
    import tempfile

    required = _statement(SECRETS_FILE, "    $apiEnvRequired = @(")
    block = _block(SECRETS_FILE, "        $envMissing = @($apiEnvRequired",
                   "The file was left untouched")
    helper = ("function Get-PerplApiDatabaseSetting { param([string]$Path, [string]$Key)\n"
              "  if (-not (Test-Path -LiteralPath $Path)) { return $null }\n"
              "  foreach ($line in (Get-Content -LiteralPath $Path)) {\n"
              "    if ($line -match ('^\\s*' + [regex]::Escape($Key) + '\\s*=\\s*(.*)$')) { $v = $Matches[1].Trim(); if ($v.Length -eq 0) { return $null }; return $v }\n"
              "  }\n  return $null }\n")
    with tempfile.TemporaryDirectory() as td:
        env = Path(td) / ".env"
        env.write_text("POSTGRES_HOST=127.0.0.1\nPOSTGRES_USER=pplx_svc\n", encoding="ascii")
        script = (helper + required + "\n$envFile = " + _ps_string(str(env)) + "\n" +
                  "try {\n" + block + "\n'OK=no-throw'\n} catch { 'THROW=' + $_.Exception.Message }\n")
        out = _run_ps(script)
    throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
    assert len(throws) == 1, "существующий .env без значений принят молча: " + out[-800:]
    for key in API_ENV_KEYS:
        assert key in throws[0], f"{key} не назван в отказе: {throws[0]}"


def test_written_env_carries_every_value_and_migrate_receives_them():
    # Значения попадают и в файл, который читает служба, и в окружение migrate:
    # команда миграций обязана видеть то же, что увидит Api.
    write = _block(SECRETS_FILE, "        $envText = 'POSTGRES_HOST=127.0.0.1'",
                   "OPAQUE_SIDECAR_TOKEN=' + $opaqueSidecarToken")
    for key in API_ENV_KEYS:
        assert "'" + key + "=" in write, f"{key} не пишется в .env: {write}"
    migrate = _block(SECRETS_FILE, "    $migrateEnv = @{", "    }")
    for key in API_ENV_KEYS:
        assert "'" + key + "'" in migrate, f"{key} не передан в окружение migrate: {migrate}"


def test_readiness_gate_wants_health_and_the_login_module():
    # /health само по себе не доказательство: связь Api с модулем входа
    # проверяется живым обращением к возможностям входа.
    gate = _block(SECRETS_FILE, "            if ($probe.health -ne 200) {",
                  "            $ready[$n] = ('schema ")
    assert "Test-PerplOpaqueToken" in gate and "Test-PerplServiceOwnsPort" in gate
    cases = (
        ("@{ health = 500; opaque = $false; health_url = 'u1'; capabilities_url = 'u2' }", "instead of 200"),
        ("@{ health = 200; opaque = $false; health_url = 'u1'; capabilities_url = 'u2' }", "does not report opaque true"),
        ("@{ health = 200; opaque = $true; health_url = 'u1'; capabilities_url = 'u2' }", None),
    )
    for probe, expected in cases:
        script = ("$requiredTables = @('a'); $n = 'AgentSecretsApi'; $ready = @{}; $port = 8000\n"
                  "$opaqueSidecarUrl = 'http://127.0.0.1:8790'; $opaqueSidecarToken = 'tok'\n"
                  "function Test-PerplServiceOwnsPort { param([string]$ServiceName, [int]$Port) return $true }\n"
                  "function Test-PerplOpaqueToken { param([string]$BaseUrl, [string]$Token) return @{ status = 400; url = 'u' } }\n"
                  "$serviceLogs = @{}; $logSecrets = @()\n"
                  "function Get-PerplReadinessLogTail { param([string]$ServiceName, [hashtable]$Logs, [int]$Lines, [string[]]$SecretValues) return '' }\n"
                  "$probe = " + probe +
                  "\ntry {\n" + gate + "\n'OK=' + $ready[$n]\n} catch { 'THROW=' + $_.Exception.Message }\n")
        out = _run_ps(script)
        if expected is None:
            assert "THROW=" not in out, out[-600:]
            assert "OK=schema 1 tables, health 200, opaque ready, token proven" in out, out[-600:]
        else:
            throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
            assert len(throws) == 1, f"ворота приняли {probe}: " + out[-600:]
            assert expected in throws[0], throws[0]


def _http_server(body: str, status: int):
    """Локальный сервис на свободном порту: любой GET получает код и тело."""
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - имя задано базовым классом
            payload = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


def test_http_probe_returns_the_status_and_the_body():
    # Проверка ворот идёт через настоящий HTTP, поэтому помощник проверен живым
    # сервисом: код ответа и тело читаются, отказ связи даёт ноль.
    probe = _func_block("Invoke-PerplHttpProbe")
    server, port = _http_server('{"data": {"opaque": true}}', 200)
    try:
        out = _run_ps(probe + f"\n$r = Invoke-PerplHttpProbe -Uri 'http://127.0.0.1:{port}/health' -TimeoutSec 5\n"
                              "'STATUS=' + $r.status + ' BODY=' + $r.body\n")
    finally:
        server.shutdown()
        server.server_close()
    assert "STATUS=200" in out, out[-600:]
    assert '"opaque": true' in out, out[-600:]


def test_readiness_wait_times_out_instead_of_hanging():
    # Служба молчит: ожидание заканчивается по сроку и говорит «не готово»,
    # а не висит до таймаута задачи.
    import socket

    wait = _func_block("Wait-PerplApiReady")
    probe = _func_block("Invoke-PerplHttpProbe")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    out = _run_ps(probe + "\n" + wait + f"\n$r = Wait-PerplApiReady -Port {port} -TimeoutSec 1\n"
                                  "'HEALTH=' + $r.health + ' OPAQUE=' + $r.opaque\n")
    assert "HEALTH=0 OPAQUE=False" in out, out[-600:]


# D75. Прогон аудитора на c4b6db3: установка доходит до ворот и падает с
# «does not report opaque true within 120 seconds». Причина не в воротах, а в
# порядке: Api стартовал первым и ждал модуль входа, который стартовал следующим
# витком. Второе: capabilities берёт opaque из /healthz модуля, а /healthz токен
# не проверяет, поэтому зелёные ворота не доказывали токен. Третье: у
# существующего .env проверялось только наличие имён, а не совпадение значений с
# хранилищем. Четвёртое: чужой процесс на порту Api засчитывался как наш.


def test_services_start_with_the_login_module_first():
    # Порядок запуска проверяется живым прогоном раздела: подставлены только
    # запуск служб, опрос базы, ожидание Api и владелец порта, а служба Opaque
    # отвечает настоящим TCP. Виток обязан начинаться с AgentSecretsOpaque.
    import socket
    import subprocess

    block = _block(SECRETS_FILE, "    $started = @{}", "    $result.readiness = $ready")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    opaque_port = sock.getsockname()[1]
    sock.close()

    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", opaque_port))
    listener.listen(5)
    try:
        prelude = (
            "$script:order = @()\n$result = @{}\n"
            "$svc = @{ 'AgentSecretsApi' = [pscustomobject]@{ arguments = 'core.asgi:application --host 127.0.0.1 --port 8000' }; "
            "'AgentSecretsOpaque' = [pscustomobject]@{ arguments = '-addr 127.0.0.1:" + str(opaque_port) + "' } }\n"
            "$requiredTables = @('t1', 't2')\n$tableSql = 'sql'\n$psql = 'psql'\n$roleArgs = 'args'\n"
            "$dbPassword = 'pw'\n$root = '/tmp'\n$dbName = 'agentsecrets'\n"
            "function Start-PerplService { param([string]$Name, [int]$TimeoutSec) $script:order += $Name; return @{ started = 'running' } }\n"
            "function Invoke-PerplPsqlScript { param([string]$Psql, [string]$Arguments, [string]$Root, [int]$TimeoutSec, [hashtable]$Environment, [string]$Secret, [string]$Script) return @{ stdout = \"t1`nt2\" } }\n"
            "function Wait-PerplApiReady { param([int]$Port, [int]$TimeoutSec) return @{ health = 200; opaque = $true; health_url = 'h'; capabilities_url = 'c' } }\n"
            "function Test-PerplServiceOwnsPort { param([string]$ServiceName, [int]$Port) return $true }\n"
            "function Test-PerplOpaqueToken { param([string]$BaseUrl, [string]$Token) return @{ status = 400; url = 'u' } }\n"
            "$opaqueSidecarUrl = 'http://127.0.0.1:8790'; $opaqueSidecarToken = 'tok'\n")
        out = _run_ps(prelude + block + "\n'ORDER=' + ($script:order -join ',')\n")
    finally:
        listener.close()
    orders = [ln for ln in out.splitlines() if ln.startswith("ORDER=")]
    assert orders and orders[0] == "ORDER=AgentSecretsOpaque,AgentSecretsApi", out[-800:]


def test_token_gate_refuses_a_token_the_login_module_rejects():
    # 401 значит токен не принят, 400 значит принят, а тело отвергнуто. Ворота
    # обязаны отказывать на 401 и на любом другом коде, кроме 400.
    gate = _block(SECRETS_FILE, "            if ($tokenProbe.status -eq 401) {",
                  "            $ready[$n] = ('schema '")
    cases = (
        ("@{ status = 401; url = 'u' }", "rejected the bearer token"),
        ("@{ status = 200; url = 'u' }", "instead of 400"),
        ("@{ status = 400; url = 'u' }", None),
    )
    for probe, expected in cases:
        script = ("$requiredTables = @('a'); $n = 'AgentSecretsApi'; $ready = @{}\n"
                  "$opaqueSidecarUrl = 'http://127.0.0.1:8790'; $opaqueSidecarToken = 'tok'\n"
                  "$probe = @{ health = 200; opaque = $true; health_url = 'h'; capabilities_url = 'c' }\n"
                  "$serviceLogs = @{}; $logSecrets = @()\n"
                  "function Get-PerplReadinessLogTail { param([string]$ServiceName, [hashtable]$Logs, [int]$Lines, [string[]]$SecretValues) return '' }\n"
                  "$tokenProbe = " + probe + "\ntry {\n" + gate + "\n'OK=' + $ready[$n]\n"
                  "} catch { 'THROW=' + $_.Exception.Message }\n")
        out = _run_ps(script)
        if expected is None:
            assert "THROW=" not in out, out[-600:]
        else:
            throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
            assert len(throws) == 1, f"ворота приняли {probe}: " + out[-600:]
            assert expected in throws[0], throws[0]


def test_opaque_token_probe_sends_the_bearer_token():
    # Проба токена проверена живым сервисом: с верным токеном 400, с чужим 401.
    probe = _func_block("Invoke-PerplHttpProbe")
    token_fn = _func_block("Test-PerplOpaqueToken")
    import http.server
    import threading

    state = {"expected": "Bearer good-token"}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - имя задано базовым классом
            code = 400 if self.headers.get("Authorization") == state["expected"] else 401
            body = b"bad request" if code == 400 else b"unauthorized"
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        out = _run_ps(probe + "\n" + token_fn +
                      f"\n'GOOD=' + (Test-PerplOpaqueToken -BaseUrl 'http://127.0.0.1:{port}' -Token 'good-token').status\n"
                      f"'BAD=' + (Test-PerplOpaqueToken -BaseUrl 'http://127.0.0.1:{port}' -Token 'other-token').status\n")
    finally:
        server.shutdown()
        server.server_close()
    assert "GOOD=400" in out, out[-600:]
    assert "BAD=401" in out, out[-600:]


def test_existing_env_with_divergent_secret_is_refused_by_fingerprint():
    # Значения .env и хранилища расходятся — отказ по имени с отпечатками, без
    # печати самих значений: иначе миграции и служба пойдут с разными наборами.
    import tempfile

    block = _block(SECRETS_FILE, "        foreach ($k in @('SECRET_KEY', 'ENCRYPTION_KEY', 'OPAQUE_SIDECAR_TOKEN')) {",
                   "A file that agrees with the store passes this point unchanged")
    assert "Get-PerplValueFingerprint" in block
    helper = ("function Get-PerplApiDatabaseSetting { param([string]$Path, [string]$Key)\n"
              "  foreach ($line in (Get-Content -LiteralPath $Path)) {\n"
              "    if ($line -match ('^\\s*' + [regex]::Escape($Key) + '\\s*=\\s*(.*)$')) { $v = $Matches[1].Trim(); if ($v.Length -eq 0) { return $null }; return $v }\n"
              "  }\n  return $null }\n" + _func_block("Get-PerplValueFingerprint") + "\n")
    with tempfile.TemporaryDirectory() as td:
        env = Path(td) / ".env"
        env.write_text("SECRET_KEY=file-secret\nENCRYPTION_KEY=ek-one\nOPAQUE_SIDECAR_TOKEN=tok-one\n", encoding="ascii")
        base = (helper + "$envFile = " + _ps_string(str(env)) + "\n"
                "$secretKeyValue = 'store-secret'\n$encryptionKeyValue = 'ek-one'\n$opaqueSidecarToken = 'tok-one'\n")
        out = _run_ps(base + "try {\n" + block + "\n'OK=no-throw'\n} catch { 'THROW=' + $_.Exception.Message }\n")
        throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
        assert len(throws) == 1, "расхождение SECRET_KEY принято молча: " + out[-800:]
        assert "SECRET_KEY" in throws[0], throws[0]
        assert "file-secret" not in throws[0] and "store-secret" not in throws[0], throws[0]
        same = base.replace("$secretKeyValue = 'store-secret'", "$secretKeyValue = 'file-secret'")
        out2 = _run_ps(same + "try {\n" + block + "\n'OK=no-throw'\n} catch { 'THROW=' + $_.Exception.Message }\n")
        assert "OK=no-throw" in out2, out2[-600:]


def test_fingerprint_names_a_value_without_printing_it():
    fn = _func_block("Get-PerplValueFingerprint")
    out = _run_ps(fn + "\n$r = Get-PerplValueFingerprint -Value 'secret-value-1'\n$r\n"
                       "'SAME=' + [bool]((Get-PerplValueFingerprint -Value 'secret-value-1') -ceq $r)\n"
                       "'DIFF=' + [bool]((Get-PerplValueFingerprint -Value 'secret-value-2') -cne $r)\n")
    assert "secret-value-1" not in out, out
    assert "SAME=True" in out and "DIFF=True" in out, out


def test_port_owned_by_a_foreign_process_is_not_our_service():
    # Чужой процесс на порту отвечает за нас: его ответ не доказательство.
    fn = _func_block("Test-PerplServiceOwnsPort") + "\n" + _func_block("Test-PerplProcessDescendsFrom")
    prelude = (
        "function Get-CimInstance { param([string]$ClassName, [string]$Filter)\n"
        "  if ($ClassName -eq 'Win32_Service') { return [pscustomobject]@{ ProcessId = $script:svcPid } }\n"
        "  foreach ($p in @($script:procs)) { if ($Filter -eq ('ProcessId=' + $p.ProcessId)) { return $p } }\n"
        "  return $null }\n"
        "function Get-NetTCPConnection { param([string]$State, [int]$LocalPort) return @($script:listeners) }\n")
    cases = (
        ("$script:svcPid = 100; $script:listeners = @([pscustomobject]@{ OwningProcess = 100 }); $script:procs = @()", "True"),
        ("$script:svcPid = 100; $script:listeners = @([pscustomobject]@{ OwningProcess = 250 }); $script:procs = @([pscustomobject]@{ ProcessId = 250; ParentProcessId = 100 })", "True"),
        ("$script:svcPid = 100; $script:listeners = @([pscustomobject]@{ OwningProcess = 250 }); $script:procs = @([pscustomobject]@{ ProcessId = 250; ParentProcessId = 9 })", "False"),
        ("$script:svcPid = 100; $script:listeners = @(); $script:procs = @()", "False"),
        ("$script:svcPid = 0; $script:listeners = @([pscustomobject]@{ OwningProcess = 0 }); $script:procs = @()", "False"),
    )
    for setup, expected in cases:
        out = _run_ps(prelude + fn + "\n" + setup + "\n'RES=' + (Test-PerplServiceOwnsPort -ServiceName 'AgentSecretsApi' -Port 8000)\n")
        assert "RES=" + expected in out, f"{setup}: " + out[-500:]


def test_a_port_held_by_a_grandchild_belongs_to_the_service():
    # Живой узел: nssm.exe запускает uvicorn.exe, тот python.exe из окружения,
    # тот базовый python.exe — порт держит правнук службы. Аудитор 01.01.2027:
    # цепочка python[9760] <- python[9720] <- uvicorn[9548] <- nssm[6200],
    # служба получала отказ «порт не наш» на исправной установке.
    fn = _func_block("Test-PerplServiceOwnsPort") + "\n" + _func_block("Test-PerplProcessDescendsFrom")
    prelude = (
        "function Get-CimInstance { param([string]$ClassName, [string]$Filter)\n"
        "  if ($ClassName -eq 'Win32_Service') { return [pscustomobject]@{ ProcessId = $script:svcPid } }\n"
        "  foreach ($p in @($script:procs)) { if ($Filter -eq ('ProcessId=' + $p.ProcessId)) { return $p } }\n"
        "  return $null }\n"
        "function Get-NetTCPConnection { param([string]$State, [int]$LocalPort) return @($script:listeners) }\n")
    chain = (
        "$script:svcPid = 6200\n"
        "$script:listeners = @([pscustomobject]@{ OwningProcess = 9760 })\n"
        "$script:procs = @(\n"
        "  [pscustomobject]@{ ProcessId = 6200; ParentProcessId = 4;    CreationDate = [datetime]'2027-01-01T10:00:00' },\n"
        "  [pscustomobject]@{ ProcessId = 9548; ParentProcessId = 6200; CreationDate = [datetime]'2027-01-01T10:00:01' },\n"
        "  [pscustomobject]@{ ProcessId = 9720; ParentProcessId = 9548; CreationDate = [datetime]'2027-01-01T10:00:02' },\n"
        "  [pscustomobject]@{ ProcessId = 9760; ParentProcessId = 9720; CreationDate = [datetime]'2027-01-01T10:00:03' })\n")
    out = _run_ps(prelude + fn + "\n" + chain
                  + "\n'RES=' + (Test-PerplServiceOwnsPort -ServiceName 'AgentSecretsApi' -Port 8000)\n")
    assert "RES=True" in out, "правнук службы не признан: " + out[-500:]


def test_a_chain_deeper_than_the_limit_is_not_the_service():
    # Предел глубины: подъём по родителям не бесконечен и отвечает отказом.
    fn = _func_block("Test-PerplServiceOwnsPort") + "\n" + _func_block("Test-PerplProcessDescendsFrom")
    prelude = (
        "function Get-CimInstance { param([string]$ClassName, [string]$Filter)\n"
        "  if ($ClassName -eq 'Win32_Service') { return [pscustomobject]@{ ProcessId = $script:svcPid } }\n"
        "  foreach ($p in @($script:procs)) { if ($Filter -eq ('ProcessId=' + $p.ProcessId)) { return $p } }\n"
        "  return $null }\n"
        "function Get-NetTCPConnection { param([string]$State, [int]$LocalPort) return @($script:listeners) }\n")
    deep = ("$script:svcPid = 1\n"
            "$script:listeners = @([pscustomobject]@{ OwningProcess = 1001 })\n"
            "$script:procs = @()\n"
            "for ($i = 1; $i -le 40; $i++) {\n"
            "  $script:procs += [pscustomobject]@{ ProcessId = 1000 + $i; ParentProcessId = 999 + $i;\n"
            "    CreationDate = [datetime]'2027-01-01T10:00:00'.AddSeconds($i) }\n"
            "}\n")
    out = _run_ps(prelude + fn + "\n" + deep
                  + "\n'RES=' + (Test-PerplServiceOwnsPort -ServiceName 'AgentSecretsApi' -Port 8000)\n")
    assert "RES=False" in out, "предел глубины не соблюдён: " + out[-500:]


def test_a_cycle_in_the_parent_chain_does_not_hang_the_walk():
    # Цикл в родителях не должен вешать подъём: два процесса не могут быть
    # родителями друг друга, ответ — отказ, а не зависание.
    fn = _func_block("Test-PerplServiceOwnsPort") + "\n" + _func_block("Test-PerplProcessDescendsFrom")
    prelude = (
        "function Get-CimInstance { param([string]$ClassName, [string]$Filter)\n"
        "  if ($ClassName -eq 'Win32_Service') { return [pscustomobject]@{ ProcessId = $script:svcPid } }\n"
        "  foreach ($p in @($script:procs)) { if ($Filter -eq ('ProcessId=' + $p.ProcessId)) { return $p } }\n"
        "  return $null }\n"
        "function Get-NetTCPConnection { param([string]$State, [int]$LocalPort) return @($script:listeners) }\n")
    loop = ("$script:svcPid = 100\n"
            "$script:listeners = @([pscustomobject]@{ OwningProcess = 250 })\n"
            "$script:procs = @(\n"
            "  [pscustomobject]@{ ProcessId = 250; ParentProcessId = 300; CreationDate = [datetime]'2027-01-01T10:00:02' },\n"
            "  [pscustomobject]@{ ProcessId = 300; ParentProcessId = 250; CreationDate = [datetime]'2027-01-01T10:00:01' })\n")
    out = _run_ps(prelude + fn + "\n" + loop
                  + "\n'RES=' + (Test-PerplServiceOwnsPort -ServiceName 'AgentSecretsApi' -Port 8000)\n")
    assert "RES=False" in out, "цикл родителей не остановлен: " + out[-500:]


def test_a_parent_created_after_its_child_breaks_the_chain():
    # PID переиспользуются: родитель, созданный позже потомка, — другой процесс,
    # и цепочка на нём обрывается, иначе чужой порт сошёл бы за наш.
    fn = _func_block("Test-PerplServiceOwnsPort") + "\n" + _func_block("Test-PerplProcessDescendsFrom")
    prelude = (
        "function Get-CimInstance { param([string]$ClassName, [string]$Filter)\n"
        "  if ($ClassName -eq 'Win32_Service') { return [pscustomobject]@{ ProcessId = $script:svcPid } }\n"
        "  foreach ($p in @($script:procs)) { if ($Filter -eq ('ProcessId=' + $p.ProcessId)) { return $p } }\n"
        "  return $null }\n"
        "function Get-NetTCPConnection { param([string]$State, [int]$LocalPort) return @($script:listeners) }\n")
    reused = ("$script:svcPid = 100\n"
              "$script:listeners = @([pscustomobject]@{ OwningProcess = 250 })\n"
              "$script:procs = @(\n"
              "  [pscustomobject]@{ ProcessId = 250; ParentProcessId = 300; CreationDate = [datetime]'2027-01-01T10:00:05' },\n"
              "  [pscustomobject]@{ ProcessId = 300; ParentProcessId = 100; CreationDate = [datetime]'2027-01-01T10:00:09' })\n")
    out = _run_ps(prelude + fn + "\n" + reused
                  + "\n'RES=' + (Test-PerplServiceOwnsPort -ServiceName 'AgentSecretsApi' -Port 8000)\n")
    assert "RES=False" in out, "переиспользованный PID принят за предка: " + out[-500:]


def test_api_gate_refuses_a_port_held_by_someone_else():
    gate = _block(SECRETS_FILE, "            # A foreign process on the Api port answers health for itself, so its",
                  "            $ready[$n] = ('schema '")
    for owns, expected in ((("$true"), None), (("$false"), "is not held by service")):
        script = ("$requiredTables = @('a'); $n = 'AgentSecretsApi'; $ready = @{}; $port = 8000\n"
                  "function Test-PerplServiceOwnsPort { param([string]$ServiceName, [int]$Port) return " + owns + " }\n"
                  "function Test-PerplOpaqueToken { param([string]$BaseUrl, [string]$Token) return @{ status = 400; url = 'u' } }\n"
                  "$probe = @{ health = 200; opaque = $true; health_url = 'h'; capabilities_url = 'c' }\n"
                  "$tokenProbe = @{ status = 400; url = 'u' }\n"
                  "$serviceLogs = @{}; $logSecrets = @()\n"
                  "function Get-PerplReadinessLogTail { param([string]$ServiceName, [hashtable]$Logs, [int]$Lines, [string[]]$SecretValues) return '' }\n"
                  "try {\n" + gate + "\n'OK=' + $ready[$n]\n} catch { 'THROW=' + $_.Exception.Message }\n")
        out = _run_ps(script)
        if expected is None:
            assert "THROW=" not in out, out[-600:]
        else:
            throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
            assert len(throws) == 1 and expected in throws[0], out[-600:]

def test_a_readiness_refusal_carries_the_service_log_tail():
    # Отказ ворот без хвоста журнала слепой: на стенде аудитора одна чистая
    # установка из пяти ответила 0 на /health за 120 секунд, а к разбору журнал
    # Api был уже затёрт следующим запуском (D77). Отказ обязан нести хвост.
    gate = _block(SECRETS_FILE, "$probe = Wait-PerplApiReady -Port $port -TimeoutSec 120",
                  "A schema and a listening port are not a working vault.")
    script = ("$n = 'AgentSecretsApi'; $port = 8000; $serviceLogs = @{}\n"
              "function Wait-PerplApiReady { param([int]$Port, [int]$TimeoutSec)\n"
              "  return [pscustomobject]@{ health = 0; health_url = 'http://127.0.0.1:8000/health' } }\n"
              "function Get-PerplReadinessLogTail { param([string]$ServiceName, [hashtable]$Logs, [int]$Lines, [string[]]$SecretValues)\n"
              "  return (' LOGTAIL_CALLED=' + $ServiceName) }\n"
              "try {\n" + gate + "\n            }\n'OK=no refusal'\n} catch { 'THROW=' + $_.Exception.Message }\n")
    out = _run_ps(script)
    throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
    assert len(throws) == 1, out[-600:]
    assert "answered 0 instead of 200" in throws[0], "смена поведения ворот: " + throws[0]
    assert "LOGTAIL_CALLED=AgentSecretsApi" in throws[0], \
        "отказ ворот не несёт хвоста журнала службы: " + throws[0]


def test_the_log_tail_in_a_refusal_masks_secret_values(tmp_path=None):
    # Значения из хранилища и .env не попадают в вывод даже хвостом журнала:
    # в журнал их пишет и сам Api, и обёртка службы при ошибке.
    import tempfile, os
    d = tempfile.mkdtemp()
    log_out = os.path.join(d, "nssm-secrets-api.out.log")
    log_err = os.path.join(d, "nssm-secrets-api.err.log")
    secret_key = "plain-value-one-for-the-test"
    opaque_token = "plain-value-two-for-the-test"
    bearer = "plain-bearer-three"
    db_password = "plain-db-four"
    keyword_value = "plain-keyword-five"
    with open(log_out, "w", encoding="utf-8", newline="\n") as f:
        f.write("[ERROR] startup failed: SECRET_KEY=" + secret_key + "\n")
        f.write("Authorization: Bearer " + bearer + "\n")
        f.write("connection postgresql://agentsecrets:" + db_password + "@127.0.0.1:5432/agentsecrets failed\n")
        f.write("password: " + keyword_value + "\n")
        f.write("raw value " + opaque_token + " echoed\n")
        f.write("last line kept for the operator\n")
    fn = _func_block("Hide-PerplSecretValues") + "\n" + _func_block("Get-PerplReadinessLogTail")
    prelude = ("$n = 'AgentSecretsApi'; $port = 8000\n"
               "$serviceLogs = @{ 'AgentSecretsApi' = @{ stdout = " + _ps_string(log_out)
               + "; stderr = " + _ps_string(log_err) + " } }\n"
               "$logSecrets = @(" + _ps_string(secret_key) + ", " + _ps_string(opaque_token) + ")\n")
    gate = _block(SECRETS_FILE, "$probe = Wait-PerplApiReady -Port $port -TimeoutSec 120",
                  "A schema and a listening port are not a working vault.")
    script = (prelude
              + "function Wait-PerplApiReady { param([int]$Port, [int]$TimeoutSec)\n"
              + "  return [pscustomobject]@{ health = 0; health_url = 'http://127.0.0.1:8000/health' } }\n"
              + fn + "\n"
              + "try {\n"
              + gate
              + "\n            }\n'OK=no refusal'\n} catch { 'THROW=' + $_.Exception.Message }\n")
    out = _run_ps(script)
    throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
    assert len(throws) == 1, out[-800:]
    message = throws[0]
    for value in (secret_key, opaque_token, bearer, db_password, keyword_value):
        assert value not in message, "значение секрета в отказе: " + message
    assert "<masked>" in message, "маскировка не отмечена в отказе: " + message
    assert "last line kept for the operator" in message, "хвост журнала не доехал до отказа: " + message
    assert "absent" in message, "отсутствующий журнал не назван: " + message


def test_both_secret_services_get_logs_the_step_can_read():
    # Хвост читается только из журнала, который кто-то завёл: шаг 07 сам
    # направляет вывод Api и модуля входа в logs\ и читает настройку обратно.
    src = SECRETS_FILE.read_text(encoding="utf-8")
    assert "nssm-secrets-api.out.log" in src and "nssm-secrets-opaque.out.log" in src, \
        "журналы служб секретов не заводятся"
    assert "@('AppStdout', $logOut), @('AppStderr', $logErr), @('AppRotateFiles', '1')" in src, \
        "вывод службы не направлен в журнал"
    assert "read-back AppStdout for " in src, "настройка журнала не сверена обратным чтением"



def test_every_secret_of_the_step_is_masked_in_the_refusal():
    # Служба Opaque получает материал ключа, и её журнал идёт в тот же отказ:
    # значение материала не входило в список маскировки, поэтому отказ мог унести
    # его открытым текстом (блокер аудитора, D79). Проверяется настоящая сборка
    # списка из шага, а не подставной перечень.
    secret_key = "plain-secret-key-five"
    encryption = "plain-encryption-six"
    token = "plain-token-seven"
    db_password = "plain-db-eight"
    material = "plainmat-one:plainmat-two:plainmat-three"
    block = _block(SECRETS_FILE, "$logSecrets = @(",
                   "foreach ($part in @(([string]$materialValue).Split")
    script = ("$secretKeyValue = " + _ps_string(secret_key) + "\n"
              "$encryptionKeyValue = " + _ps_string(encryption) + "\n"
              "$opaqueSidecarToken = " + _ps_string(token) + "\n"
              "$dbPassword = " + _ps_string(db_password) + "\n"
              "$materialValue = " + _ps_string(material) + "\n"
              + block + "\n"
              + _func_block("Hide-PerplSecretValues") + "\n"
              + "$lines = @(\n"
              + "  ('SECRET_KEY=' + " + _ps_string(secret_key) + "),\n"
              + "  ('ENCRYPTION_KEY=' + " + _ps_string(encryption) + "),\n"
              + "  ('OPAQUE_SIDECAR_TOKEN=' + " + _ps_string(token) + "),\n"
              + "  ('password=' + " + _ps_string(db_password) + "),\n"
              + "  ('material ' + " + _ps_string(material) + "),\n"
              + "  ('field plainmat-two alone'),\n"
              + "  ('last line kept for the operator')\n"
              + ")\n"
              + "$masked = Hide-PerplSecretValues -Text ($lines -join \"`n\") -Values $logSecrets\n"
              + "'COUNT=' + $logSecrets.Count\n"
              + "'MASKED=' + ($masked -replace [char]10, ' | ')\n")
    out = _run_ps(script)
    masked = [ln[len("MASKED="):] for ln in out.splitlines() if ln.startswith("MASKED=")]
    assert len(masked) == 1, "маскировка не отработала: " + out[-800:]
    text = masked[0]
    for value in (secret_key, encryption, token, db_password, material,
                  "plainmat-two", "plainmat-three"):
        assert value not in text, "значение секрета в отказе: " + text
    assert text.count("<masked>") >= 5, "маскировка не отмечена в хвосте: " + text
    assert "last line kept for the operator" in text, "последняя строка журнала потеряна: " + text


def test_the_fallback_shapes_mask_values_the_step_does_not_hold():
    # Хвост журнала — чужая запись: в нём бывают значения, которых шаг не держит,
    # поэтому запасные шаблоны обязаны узнавать имя с приставкой, кавычку между
    # именем и двоеточием, имена на _KEY и _MATERIAL и схему Basic (D79).
    shapes = [
        ("POSTGRES_PASSWORD=ushape-one-password", "ushape-one-password"),
        ("OPAQUE_SIDECAR_TOKEN=ushape-two-token", "ushape-two-token"),
        ("ENCRYPTION_KEY=ushape-three-key", "ushape-three-key"),
        ("OPAQUE_SERVER_KEY_MATERIAL=ushape-four-material", "ushape-four-material"),
        ('{"password": "ushape-five-json"}', "ushape-five-json"),
        ("{'PASSWORD': 'ushape-six-single'}", "ushape-six-single"),
        ("Authorization: Basic dXNoYXBlLXNldmVuLXRva2Vu", "dXNoYXBlLXNldmVuLXRva2Vu"),
    ]
    script = (_func_block("Hide-PerplSecretValues") + "\n"
              + "$text = @'\n" + "\n".join(s for s, _ in shapes) + "\n'@\n"
              + "$masked = Hide-PerplSecretValues -Text $text\n"
              + "'MASKED=' + ($masked -replace [char]10, ' | ')\n")
    out = _run_ps(script)
    masked = [ln[len("MASKED="):] for ln in out.splitlines() if ln.startswith("MASKED=")]
    assert len(masked) == 1, "маскировка не отработала: " + out[-800:]
    text = masked[0]
    for shape, value in shapes:
        assert value not in text, "запасной шаблон пропустил " + shape + ": " + text
    assert text.count("<masked>") == len(shapes), \
        "замаскировано не всё: " + text


def test_the_name_of_a_missing_setting_survives_masking():
    # Имя ошибки Python содержит слово key, и шаблон принимал его за имя секрета:
    # «KeyError: 'DATABASE'» превращалось в «KeyError: <masked>», а имя пропавшей
    # настройки — единственное, что объясняет отказ, — терялось (находка
    # аудитора, D81). Маскировка настоящих значений при этом обязана остаться.
    text_lines = [
        "KeyError: 'DATABASE'",
        "ValueError: 'SECRET_KEY'",
        "POSTGRES_PASSWORD=keyerr-one-password",
    ]
    script = (_func_block("Hide-PerplSecretValues") + "\n"
              + "$text = @'\n" + "\n".join(text_lines) + "\n'@\n"
              + "$masked = Hide-PerplSecretValues -Text $text\n"
              + "'MASKED=' + ($masked -replace [char]10, ' | ')\n")
    out = _run_ps(script)
    masked = [ln[len("MASKED="):] for ln in out.splitlines() if ln.startswith("MASKED=")]
    assert len(masked) == 1, "маскировка не отработала: " + out[-800:]
    text = masked[0]
    for kept in ("KeyError: 'DATABASE'", "ValueError: 'SECRET_KEY'"):
        assert kept in text, "маскировка съела имя ошибки " + kept + ": " + text
    assert "keyerr-one-password" not in text, "настоящее значение осталось открытым: " + text
    assert text.count("<masked>") == 1, "замаскировано лишнее: " + text


def test_the_bare_token_form_and_escaped_json_are_masked():
    # Запасной слой без списка значений не закрывал форму «token VALUE» и json
    # с экранированными кавычками: в хвосте журнала они оставались открытыми
    # (находка аудитора, D81).
    shapes = [
        ("token barespaceeight", "barespaceeight"),
        ('{\\"password\\": \\"escapedjsonvalue\\"}', "escapedjsonvalue"),
    ]
    script = (_func_block("Hide-PerplSecretValues") + "\n"
              + "$text = @'\n" + "\n".join(s for s, _ in shapes) + "\n'@\n"
              + "$masked = Hide-PerplSecretValues -Text $text\n"
              + "'MASKED=' + ($masked -replace [char]10, ' | ')\n")
    out = _run_ps(script)
    masked = [ln[len("MASKED="):] for ln in out.splitlines() if ln.startswith("MASKED=")]
    assert len(masked) == 1, "маскировка не отработала: " + out[-800:]
    text = masked[0]
    for shape, value in shapes:
        assert value not in text, "запасной шаблон пропустил " + shape + ": " + text
    assert text.count("<masked>") == len(shapes), "замаскировано не всё: " + text


def test_the_prose_of_a_refusal_survives_the_space_form_mask():
    # Форма «имя, пробел, значение» маскировала обычные слова: отказ «password
    # authentication failed for user "agentsecrets"» превращался в «password
    # <masked> failed ...», а «ENCRYPTION_KEY environment variable is missing» —
    # в «ENCRYPTION_KEY <masked> variable is missing». Утечки не было, но причина
    # отказа, ради которой маскировка и делалась, становилась нечитаемой (D88).
    # Значение из одних букв в середине строки — это проза, а не секрет; значение
    # из одних букв в конце строки — это эхо конфигурации, и оно маскируется,
    # как раньше (случай D81 «token VALUE»), но от двенадцати знаков: слово
    # прозы короче, поэтому «no password supplied» и «key material» читаются.
    text_lines = [
        'password authentication failed for user "agentsecrets"',
        "ENCRYPTION_KEY environment variable is missing",
        "fatal: no password supplied",
        "could not load key material",
        "token barespaceeight",
    ]
    script = (_func_block("Hide-PerplSecretValues") + "\n"
              + "$text = @'\n" + "\n".join(text_lines) + "\n'@\n"
              + "$masked = Hide-PerplSecretValues -Text $text\n"
              + "'MASKED=' + ($masked -replace [char]10, ' | ')\n")
    out = _run_ps(script)
    masked = [ln[len("MASKED="):] for ln in out.splitlines() if ln.startswith("MASKED=")]
    assert len(masked) == 1, "маскировка не отработала: " + out[-800:]
    text = masked[0]
    for kept in text_lines[:4]:
        assert kept in text, "маскировка съела прозу отказа " + kept + ": " + text
    assert "barespaceeight" not in text, "значение в конце строки осталось открытым: " + text
    assert text.count("<masked>") == 1, "замаскировано лишнее: " + text


def test_the_log_tail_is_masked_before_the_lines_are_joined():
    # Хвост журнала склеивался в одну строку и только потом маскировался, поэтому
    # условие «слово из одних букв в конце строки» видело конец строки только у
    # последней строки хвоста: значение в конце любой другой строки оставалось
    # открытым (находка аудитора, D89). Маскировка идёт построчно до склейки.
    import tempfile, os
    d = tempfile.mkdtemp()
    log_out = os.path.join(d, "nssm-secrets-api.out.log")
    log_err = os.path.join(d, "nssm-secrets-api.err.log")
    with open(log_out, "w", encoding="utf-8", newline="\n") as f:
        f.write("vault started\n")
        f.write("token barespaceeight\n")
        f.write("then the port stayed closed\n")
    script = ("$serviceLogs = @{ 'AgentSecretsApi' = @{ stdout = " + _ps_string(log_out)
              + "; stderr = " + _ps_string(log_err) + " } }\n"
              + _func_block("Hide-PerplSecretValues") + "\n"
              + _func_block("Get-PerplReadinessLogTail") + "\n"
              + "$out = Get-PerplReadinessLogTail -ServiceName 'AgentSecretsApi' -Logs $serviceLogs -Lines 20 -SecretValues @()\n"
              + "Write-Output ('TAIL=' + $out)\n")
    out = _run_ps(script)
    tails = [ln[len("TAIL="):] for ln in out.splitlines() if ln.startswith("TAIL=")]
    assert len(tails) == 1, "хвост журнала не собран: " + out[-800:]
    tail = tails[0]
    assert "barespaceeight" not in tail, \
        "значение в конце не последней строки осталось открытым: " + tail
    assert "token <masked>" in tail, "маскировка не отмечена в хвосте: " + tail
    assert "then the port stayed closed" in tail, "соседняя строка журнала потеряна: " + tail
    assert "vault started" in tail, "первая строка журнала потеряна: " + tail


def test_the_sentence_dot_of_the_refusal_prose_is_not_a_secret_sign():
    # Точка входила в набор знаков значения, поэтому проза с точкой в конце
    # строки маскировалась: «could not load key material.» становилось «could not
    # load key <masked>», терялись и «login refused: password required.» (находка
    # аудитора, D89). Точка внутри значения остаётся знаком и маскируется как
    # раньше, иначе открытым стало бы значение вида ab.cdefgh.
    text_lines = [
        "could not load key material.",
        "login refused: password required.",
        "key ab.cdefgh",
    ]
    script = (_func_block("Hide-PerplSecretValues") + "\n"
              + "$text = @'\n" + "\n".join(text_lines) + "\n'@\n"
              + "$masked = Hide-PerplSecretValues -Text $text\n"
              + "'MASKED=' + ($masked -replace [char]10, ' | ')\n")
    out = _run_ps(script)
    masked = [ln[len("MASKED="):] for ln in out.splitlines() if ln.startswith("MASKED=")]
    assert len(masked) == 1, "маскировка не отработала: " + out[-800:]
    text = masked[0]
    for kept in text_lines[:2]:
        assert kept in text, "маскировка съела прозу отказа " + kept + ": " + text
    assert "ab.cdefgh" not in text, "точка внутри значения перестала считаться знаком: " + text
    assert text.count("<masked>") == 1, "замаскировано не то: " + text


def test_the_backup_directory_is_created_with_a_cut_access_list():
    # perpl-db-backup кладёт ключ шифрования рядом с дампом (D74), а папку
    # создаёт сама на первом прогоне — под корнем она наследует широкую
    # читаемость, и ключ с дампом читает любой местный пользователь, хотя .env
    # закрыт (находка аудитора, D82). Шаг 07 создаёт папку сам и срезает
    # наследование: системе и администраторам полностью, учётке, которая гоняет
    # потоки, — изменение. Отказ icacls обязан останавливать шаг, а созданный
    # каталог обязан уходить откатом.
    block = _block(SECRETS_FILE, "$backupDir = Join-Path $root 'state\\backups'",
                   "acl = 'system+administrators-full+worker-account-modify'") + "\n}\n"
    for state, code, expect_throw in (("absent", 0, False), ("present", 0, False), ("absent", 5, True)):
        work = "/tmp/perpl-bak-" + state + "-" + str(code)
        prepare = ""
        if state == "present":
            prepare = ("New-Item -ItemType Directory -Path (Join-Path $root 'state\\backups') -Force | Out-Null\n")
        script = ("$root = " + _ps_string(work) + "\n"
                  "$workerAccount = 'pplx_test_worker'\n"
                  "$result = @{}\n"
                  "$global:Grants = @(); $global:Undos = @()\n"
                  "$LASTEXITCODE = " + str(code) + "\n"
                  "function icacls { param([Parameter(ValueFromRemainingArguments=$true)]$Rest) $global:Grants += ($Rest -join ' ') }\n"
                  "function Register-PerplRollback { param($Undo, $UndoArgs) $global:Undos += ($UndoArgs -join '|') }\n"
                  + prepare +
                  "try {\n" + block + "\n'OK=' + $result.backup_dir.state + '|' + $result.backup_dir.path + '|' + $result.backup_dir.acl\n"
                  "} catch { 'THROW=' + $_.Exception.Message }\n"
                  "'GRANTS=' + ($global:Grants -join ';')\n"
                  "'UNDOS=' + ($global:Undos -join ';')\n"
                  "'EXISTS=' + (Test-Path -LiteralPath (Join-Path $root 'state\\backups'))\n"
                  "Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue\n")
        out = _run_ps(script)
        if expect_throw:
            assert "THROW=" in out and "icacls of the backup directory returned " + str(code) in out, \
                "отказ icacls не остановил шаг: " + out[-800:]
            continue
        ok = [ln[len("OK="):] for ln in out.splitlines() if ln.startswith("OK=")]
        assert len(ok) == 1, "блок прав на папку бэкапа не отработал: " + out[-800:]
        fields = ok[0].split("|")
        expected = "created" if state == "absent" else "existing"
        assert fields[0] == expected, "состояние папки бэкапа не то, что ожидалось: " + ok[0]
        assert fields[1].endswith("state/backups") or fields[1].endswith("state\\backups"), \
            "папка бэкапа не та: " + ok[0]
        grants = [ln[len("GRANTS="):] for ln in out.splitlines() if ln.startswith("GRANTS=")]
        assert len(grants) == 1, "выдача прав не отработала: " + out[-800:]
        for part in ("/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F",
                     "*S-1-5-32-544:(OI)(CI)F", "pplx_test_worker:(OI)(CI)M"):
            assert part in grants[0], "в выдаче прав нет " + part + ": " + grants[0]
        undos = [ln[len("UNDOS="):] for ln in out.splitlines() if ln.startswith("UNDOS=")]
        assert len(undos) == 1, "откат не отработал: " + out[-800:]
        if state == "absent":
            assert work in undos[0], "созданный каталог не зарегистрирован откатом: " + undos[0]
        else:
            assert undos[0] == "", "существующий каталог попал в откат: " + undos[0]
        assert "EXISTS=True" in out, "папки бэкапа нет после шага: " + out[-800:]


def test_the_log_directory_rights_are_granted_to_the_service_account():
    # Журнал заводит служба под своей учёткой, а не установщик: право на папку
    # журналов выдаётся явно и снимается откатом, а не остаётся на наследовании
    # (находка аудитора, D79). Отказ icacls обязан останавливать шаг.
    block = _block(SECRETS_FILE, "$logAccounts = @([string]$svc['AgentSecretsApi'].account",
                   "Register-PerplRollback -Undo { param($sid, $p) $null = Remove-PerplAclSid") + "\n}\n}\n"
    for code, expect_throw in ((0, False), (5, True)):
        script = ("$root = " + _ps_string("/tmp/perpl-logdir") + "\n"
                  "$logDir = $root + '/logs'\n"
                  "$env:SystemRoot = '/tmp'\n"
                  "$svc = @{ 'AgentSecretsApi' = @{ account = 'pplx_test_svc' }; 'AgentSecretsOpaque' = @{ account = 'pplx_test_svc' } }\n"
                  "$global:Grants = @(); $global:Undos = @()\n"
                  "$LASTEXITCODE = " + str(code) + "\n"
                  "function icacls { param([Parameter(ValueFromRemainingArguments=$true)]$Rest) $global:Grants += ($Rest -join ' ') }\n"
                  "function Get-LocalUser { param([string]$Name, $ErrorAction) return [pscustomobject]@{ SID = [pscustomobject]@{ Value = 'S-1-5-21-9-9-9-1001' } } }\n"
                  "function Register-PerplRollback { param($Undo, $UndoArgs) $global:Undos += ($UndoArgs -join '|') }\n"
                  "try {\n" + block + "\n'OK=done'\n} catch { 'THROW=' + $_.Exception.Message }\n"
                  "'GRANTS=' + ($global:Grants -join ';')\n"
                  "'UNDOS=' + ($global:Undos -join ';')\n")
        out = _run_ps(script)
        if expect_throw:
            throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
            assert len(throws) == 1 and "icacls of the log directory" in throws[0], out[-600:]
            continue
        assert "OK=done" in out, "выдача права уронила шаг: " + out[-600:]
        grants = [ln[len("GRANTS="):] for ln in out.splitlines() if ln.startswith("GRANTS=")]
        assert len(grants) == 1, out[-600:]
        assert grants[0].count(":(OI)(CI)M") == 1, \
            "право на журналы выдано не один раз или не той форме: " + grants[0]
        assert "pplx_test_svc:(OI)(CI)M" in grants[0] and "/logs" in grants[0], \
            "право на папку журналов не выдано учётке службы: " + grants[0]
        undos = [ln[len("UNDOS="):] for ln in out.splitlines() if ln.startswith("UNDOS=")]
        assert len(undos) == 1 and "S-1-5-21-9-9-9-1001" in undos[0] and "/logs" in undos[0], \
            "снятие права на папку журналов не зарегистрировано откатом: " + (undos or ["<нет>"])[0]


def test_the_vault_flow_directory_is_created_with_a_cut_access_list():
    # Потоки хранилища пишут в state\ascli: as-seed — вывод посева, as-cli —
    # команду и ответ, perpl-key-probe — отчёт, asdoctor и perpl-health-check
    # читают обратно. Установщик этот каталог не создавал, поэтому первым
    # прогоном он появлялся под корнем и наследовал широкую читаемость: файлы
    # операции с хранилищем, вывод посева в том числе, читал любой местный
    # пользователь (D92, тот же класс, что находка D82). Шаг 07 создаёт каталог
    # сам и срезает наследование тем же способом. Отказ icacls обязан
    # останавливать шаг, а созданный каталог обязан уходить откатом.
    block = _block(SECRETS_FILE, "$ascliDir = Join-Path $root 'state\\ascli'",
                   "acl = 'system+administrators-full+worker-account-modify'") + "\n}\n"
    for state, code, expect_throw in (("absent", 0, False), ("present", 0, False), ("absent", 5, True)):
        work = "/tmp/perpl-ascli-" + state + "-" + str(code)
        prepare = ""
        if state == "present":
            prepare = ("New-Item -ItemType Directory -Path (Join-Path $root 'state\\ascli') -Force | Out-Null\n")
        script = ("$root = " + _ps_string(work) + "\n"
                  "$workerAccount = 'pplx_test_worker'\n"
                  "$result = @{}\n"
                  "$global:Grants = @(); $global:Undos = @()\n"
                  "$LASTEXITCODE = " + str(code) + "\n"
                  "function icacls { param([Parameter(ValueFromRemainingArguments=$true)]$Rest) $global:Grants += ($Rest -join ' ') }\n"
                  "function Register-PerplRollback { param($Undo, $UndoArgs) $global:Undos += ($UndoArgs -join '|') }\n"
                  + prepare +
                  "try {\n" + block + "\n'OK=' + $result.ascli_dir.state + '|' + $result.ascli_dir.path + '|' + $result.ascli_dir.acl\n"
                  "} catch { 'THROW=' + $_.Exception.Message }\n"
                  "'GRANTS=' + ($global:Grants -join ';')\n"
                  "'UNDOS=' + ($global:Undos -join ';')\n"
                  "'EXISTS=' + (Test-Path -LiteralPath (Join-Path $root 'state\\ascli'))\n"
                  "Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue\n")
        out = _run_ps(script)
        if expect_throw:
            assert "THROW=" in out and "icacls of the vault flow directory returned " + str(code) in out, \
                "отказ icacls не остановил шаг: " + out[-800:]
            continue
        ok = [ln[len("OK="):] for ln in out.splitlines() if ln.startswith("OK=")]
        assert len(ok) == 1, "блок прав на каталог потоков не отработал: " + out[-800:]
        fields = ok[0].split("|")
        expected = "created" if state == "absent" else "existing"
        assert fields[0] == expected, "состояние каталога потоков не то, что ожидалось: " + ok[0]
        assert fields[1].endswith("state/ascli") or fields[1].endswith("state\\ascli"), \
            "каталог потоков не тот: " + ok[0]
        grants = [ln[len("GRANTS="):] for ln in out.splitlines() if ln.startswith("GRANTS=")]
        assert len(grants) == 1, "выдача прав не отработала: " + out[-800:]
        for part in ("/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F",
                     "*S-1-5-32-544:(OI)(CI)F", "pplx_test_worker:(OI)(CI)M"):
            assert part in grants[0], "в выдаче прав нет " + part + ": " + grants[0]
        undos = [ln[len("UNDOS="):] for ln in out.splitlines() if ln.startswith("UNDOS=")]
        assert len(undos) == 1, "откат не отработал: " + out[-800:]
        if state == "absent":
            assert work in undos[0], "созданный каталог не зарегистрирован откатом: " + undos[0]
        else:
            assert undos[0] == "", "существующий каталог попал в откат: " + undos[0]
        assert "EXISTS=True" in out, "каталога потоков нет после шага: " + out[-800:]
