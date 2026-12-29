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
