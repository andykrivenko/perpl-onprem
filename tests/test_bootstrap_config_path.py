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


def _ps_literal(text: str) -> str:
    """Строковый литерал PowerShell в одинарных кавычках: обратные слэши не экранируются."""
    return "'" + text.replace("'", "''") + "'"


def _tokenize(pwsh: str, text: str) -> list[tuple[str, str]]:
    """Разбор строки аргументов токенизатором PowerShell: как её увидит дочерний процесс."""
    script = (
        "$ErrorActionPreference='Stop';"
        "$errs=$null;"
        "$t=[System.Management.Automation.PSParser]::Tokenize(" + _ps_literal(text) + ",[ref]$errs);"
        "$rows=@(); foreach($x in $t){ $rows += [pscustomobject]@{type=$x.Type.ToString(); text=$x.Content} };"
        "ConvertTo-Json -InputObject @{tokens=$rows; errors=$errs.Count} -Compress"
    )
    run = subprocess.run(
        [pwsh, "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    assert run.returncode == 0, (run.stdout or "") + (run.stderr or "")
    import json

    parsed = json.loads(run.stdout.strip())
    assert parsed["errors"] == 0, f"строка аргументов не разобралась: {parsed}"
    return [(row["type"], row["text"]) for row in parsed["tokens"]]


def test_a_path_with_a_space_reaches_the_loader_whole(tmp_path) -> None:
    """Живой отказ по пути с пробелом: путь доходит одним значением, а не двумя."""
    pwsh = _pwsh()
    if pwsh is None:
        pytest.skip("pwsh недоступен: живой путь с пробелом не проверяется")
    config = tmp_path / "node config with space.json"
    assert not config.exists()
    run = subprocess.run(
        [pwsh, "-NoProfile", "-File", str(BOOTSTRAP), "-ConfigPath", str(config)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    output = (run.stdout or "") + (run.stderr or "")
    assert run.returncode == 2, f"код возврата {run.returncode}: {output}"
    assert ("конфигурация узла не найдена: " + str(config)) in output, output


def test_the_quoted_path_is_one_argument_with_a_space() -> None:
    """Кавычки в аргументах установщика: путь с пробелом остаётся одним аргументом.

    Кавычки берутся в том виде, в каком их ставит загрузчик (это же утверждает
    test_the_config_path_goes_to_the_installer_quoted). Разбор идёт токенизатором
    PowerShell, потому что Start-Process на Windows склеивает аргументы пробелом и
    дочерний процесс разбирает уже строку: без кавычек путь распался бы на два
    аргумента, и установщик получил бы обрезанный путь.
    """
    pwsh = _pwsh()
    if pwsh is None:
        pytest.skip("pwsh недоступен: разбор кавычек не проверяется")
    path_with_space = "C:\\Perpl_onprem\\config\\node config.json"
    quoted = _tokenize(pwsh, '-ConfigPath "' + path_with_space + '"')
    assert quoted == [("Command", "-ConfigPath"), ("String", path_with_space)], quoted
    bare = _tokenize(pwsh, "-ConfigPath " + path_with_space)
    assert len(bare) == 3, f"без кавычек путь обязан распадаться: {bare}"
