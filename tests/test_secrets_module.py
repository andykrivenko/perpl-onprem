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
    assert "ProtectedData" in text and "DataProtectionScope" in text
    assert "[Convert]::ToBase64String" in text
    assert "[Convert]::FromBase64String" in text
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


def test_manual_owner_secrets_are_not_touched():
    # Упоминание в комментарии допустимо, обработки значения быть не должно.
    text = _text()
    code_lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    hits = [ln for ln in code_lines if "NGROK_AUTHTOKEN" in ln or "MCP_BEARER" in ln]
    assert hits == [], f"ручной секрет владельца попал в код: {hits}"
    assert "getpass" not in text.lower(), "ручной ввод остаётся в secrets.py"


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
    assert "releases\\nssm\\ssm.exe" in text


def test_api_environment_keeps_vault_markers_named_only():
    text = _text()
    assert "if ($value -like 'vault:*')" in text
    assert "$pending += ($p.Name + '<-' + $value.Substring(6))" in text
    assert "Set-PerplNssmEnvironment" in text


def test_api_start_is_deferred_until_the_database_exists():
    text = _text()
    assert "$result.deferred_start = @('AgentSecretsApi', 'AgentSecretsOpaque')" in text
    assert "Start-PerplService" not in text, "07 не стартует службы до появления базы Api"
