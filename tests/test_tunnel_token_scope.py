"""Токен ngrok живёт в хранилище и в окружении службы, а не в реестре машины.

Решение архитектора 30.12.2026: машинное окружение видит любой процесс узла,
поэтому NGROK_AUTHTOKEN из него уходит. Шаг 07 кладёт значение только в
хранилище, шаг 11 берёт его оттуда и ставит в окружение обеих служб туннеля
через nssm, а обёртки читают переменную процесса службы с запасным чтением
машинного для узлов, поставленных до этой правки.
"""

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
TUNNEL = ROOT / "installer" / "fok" / "modules" / "11-tunnel.ps1"
WRAP_FOK = ROOT / "tools" / "start-ngrok-fok.ps1"
WRAP_BRIDGE = ROOT / "tools" / "start-ngrok-bridge-fok.ps1"


def tunnel_text() -> str:
    return TUNNEL.read_text(encoding="utf-8")


def test_token_comes_from_store_with_environment_fallback():
    text = tunnel_text()
    store_at = text.index("Read-PerplSecretValue -Name 'NGROK_AUTHTOKEN'")
    fallback_at = text.index("$ngrokToken = $env:NGROK_AUTHTOKEN")
    assert store_at < fallback_at, "хранилище читается первым, окружение установки — запасной путь"


def test_token_is_written_to_the_service_environment_of_both_tunnels():
    text = tunnel_text()
    assert "Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName 'perpl-ngrok-fok' -Variables @{ NGROK_AUTHTOKEN = $ngrokToken }" in text
    bridge = [ln for ln in text.splitlines() if "ServiceName 'perpl-ngrok-bridge'" in ln and "Set-PerplNssmEnvironment" in ln]
    assert bridge, "окружение службы моста не ставится"
    assert "NGROK_AUTHTOKEN = $ngrokToken" in bridge[0], bridge[0]
    assert "PERPL_MCP_PROXY_PORT" in bridge[0]


def test_machine_environment_is_not_touched():
    text = tunnel_text()
    assert "SetEnvironmentVariable" not in text, "запись в машинное окружение запрещена"
    assert "'Machine'" not in text, "машинное окружение больше не источник для шага 11"


def test_wrappers_read_process_environment_first():
    for path in (WRAP_FOK, WRAP_BRIDGE):
        text = path.read_text(encoding="utf-8-sig")
        process_at = text.index("[Environment]::GetEnvironmentVariable('NGROK_AUTHTOKEN', 'Process')")
        machine_at = text.index("[Environment]::GetEnvironmentVariable('NGROK_AUTHTOKEN', 'Machine')")
        assert process_at < machine_at, f"{path.name}: машинное чтение должно быть запасным"
        assert "NGROK_AUTHTOKEN_NOT_SET" in text
