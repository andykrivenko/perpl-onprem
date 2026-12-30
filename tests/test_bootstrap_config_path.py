"""Конфигурация узла доходит до установщика параметром -ConfigPath.

Блокер E, П32 (решение архитектора 30.12.2026): без пути к конфигурации узла
установщик брал пример из пакета, где поле tunnel.tcp_remote_addr пустое, модуль
11 молча не задавал адрес, и служба туннеля получала случайный адрес при каждом
запуске. Постоянный адрес управления терялся после перезапуска.

Проверяется:

1. Загрузчик принимает -ConfigPath и отказывает до скачивания пакета, если файла
   нет: отказ по отсутствующему файлу не должен стоить полной загрузки.
2. Путь уходит установщику тем же параметром, с кавычками (Start-Process склеивает
   аргументы пробелом), и только когда он задан.
3. Секреты по-прежнему идут переменными окружения: в аргументах установщика их нет.

Отказ по отсутствующему файлу проверяется живым прогоном под pwsh; остальное —
по тексту загрузчика, потому что полный прогон качает пакет из сети.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = ROOT / "installer" / "fok" / "bootstrap-fok.ps1"


def bootstrap_text() -> str:
    return BOOTSTRAP.read_text(encoding="utf-8-sig")


def _pwsh():
    found = shutil.which("pwsh")
    if found:
        return found
    fallback = Path("/tmp/pwsh/pwsh")
    if fallback.exists():
        return str(fallback)
    return None


def test_the_loader_declares_the_node_config_parameter() -> None:
    text = bootstrap_text()
    assert "[string]$ConfigPath" in text, "загрузчик обязан принимать -ConfigPath"
    assert "bootstrap-fok.ps1 -ConfigPath" in text, "путь доставки обязан быть назван"


def test_a_missing_node_config_stops_before_downloading() -> None:
    text = bootstrap_text()
    check = text.index("конфигурация узла не найдена")
    download = text.index("dist/bundle.lock.json")
    assert check < download, (
        "отсутствующий файл конфигурации обязан отказывать до скачивания пакета"
    )
    block = text[text.index("if (-not [string]::IsNullOrWhiteSpace($ConfigPath)) {"):check + 200]
    assert "exit 2" in block, "отказ до первого шага возвращает код 2, как у установщика"


def test_the_config_path_goes_to_the_installer_quoted() -> None:
    text = bootstrap_text()
    start = text.index("$installArgs = @(")
    block = text[start:start + 700]
    assert "'-ConfigPath'" in block, "путь к конфигурации передаётся установщику параметром"
    quoted = "'" + '"' + "'"  # в PowerShell это пара кавычек вокруг пути
    assert "(" + quoted + " + $ConfigPath + " + quoted + ")" in block, (
        "путь в кавычках: Start-Process склеивает аргументы пробелом"
    )
    guard = block.index("[string]::IsNullOrWhiteSpace($ConfigPath)")
    append = block.index("'-ConfigPath'")
    assert guard < append, "без заданного пути аргумент не добавляется"


def test_secrets_still_travel_only_through_the_environment() -> None:
    text = bootstrap_text()
    start = text.index("$installArgs = @(")
    block = text[start:start + 700]
    for name in ("DEEPSEEK_API_KEY", "NGROK_AUTHTOKEN", "MCP_BEARER", "GITHUB_TOKEN_DEV"):
        assert name not in block, f"секрет {name} не передаётся аргументом"


def test_a_missing_file_is_refused_live_by_the_loader() -> None:
    pwsh = _pwsh()
    if pwsh is None:
        pytest.skip("pwsh недоступен: живой отказ загрузчика не проверяется")
    missing = ROOT / "state" / "no-such-node-config.json"
    assert not missing.exists(), "файл-заглушка не должен существовать"
    run = subprocess.run(
        [pwsh, "-NoProfile", "-File", str(BOOTSTRAP), "-ConfigPath", str(missing)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    output = (run.stdout or "") + (run.stderr or "")
    assert run.returncode == 2, f"код возврата {run.returncode}: {output}"
    assert "конфигурация узла не найдена" in output, output
