"""Static tests for the stack health check (debt D36).

Скрипт не запускается: проверяется текст. Живой прогон идёт на узле отдельно,
по слову архитектора. Здесь фиксируется то, что нельзя потерять при правках:
состав проверок по компонентам, происхождение эталонного набора ключей,
отсутствие вывода значений секретов и коды возврата.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "perpl-health-check.ps1"
FORM_MODULE = ROOT / "catalog" / "agentsecrets-webinput" / "flow.py"


def script_text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_script_exists_and_is_pure_ascii():
    raw = SCRIPT.read_bytes()
    assert raw == raw.decode("ascii").encode("ascii")
    assert len(raw) > 4000


def test_five_stack_services_are_probed_by_name():
    t = script_text()
    for name in ("perpl-engine", "perpl-bridge", "perpl-worker", "perpl-prefect", "ngrok"):
        assert name in t
    assert "Get-Service" in t
    assert "Automatic" in t


def test_each_component_has_one_live_probe():
    t = script_text()
    assert "Test-TcpPort" in t and "$EnginePort" in t
    assert "agentsecrets.exe_3.4.0" in t and "'doctor'" in t
    assert "/status" in t and "/mcp" in t and "/api/health" in t
    assert "api.github.com" in t
    assert "4040/api/tunnels" in t
    assert "$pubCode -eq 401" in t


def test_vault_wrapper_is_started_through_cmd():
    # agentsecrets.exe_3.4.0 cannot be started with the call operator in
    # Windows PowerShell 5.1, so the wrapper goes through cmd.exe.
    t = script_text()
    assert "cmd.exe /d /s /c" in t
    assert "@cliArgs" not in t


def test_expected_key_set_comes_from_the_form_module():
    t = script_text()
    assert "agentsecrets-webinput" in t
    assert "KEY_NAMES" in t
    assert "form:expected_drift" in t
    assert "form:extra" in t


def test_github_probe_prints_no_secret_value():
    t = script_text()
    start = t.index("$childText = @'")
    end = t.index("'@", start)
    child = t[start:end]
    assert "Write-Output ('LEN='" in child
    assert "$t" in child
    outputs = [line for line in child.splitlines() if "Write-Output" in line]
    assert len(outputs) == 2
    assert "NO_TOKEN" in outputs[0]
    assert "LEN=" in outputs[1] and "$t" not in outputs[1]
    # Only length leaves the child: no fragment of the value in any form.
    assert "$t.Substring" not in child
    assert "FIRST=" not in child and "LAST=" not in child
    assert "[int][char]" not in child


def test_verdict_lines_and_exit_codes():
    t = script_text()
    assert "HEALTH summary green=" in t
    assert "exit 0" in t and "exit 1" in t and "exit 2" in t
    assert "perpl-health-check.log" in t


def test_optional_names_come_from_the_same_module():
    t = script_text()
    assert "OPTIONAL_NAMES" in t
    assert "form:optional_absent" in t
    assert "form:optional_source" in t
    # Обязательные считаются как эталон минус необязательные: второго списка нет.
    assert "$diskOptional -notcontains $_" in t


def module_name_lists() -> dict:
    found = {}
    for node in ast.parse(FORM_MODULE.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in ("KEY_NAMES", "OPTIONAL_NAMES"):
                found[target.id] = ast.literal_eval(node.value)
    return found


def test_form_module_has_twenty_names_and_ten_optional():
    lists = module_name_lists()
    keys = lists["KEY_NAMES"]
    optional = lists["OPTIONAL_NAMES"]
    assert len(keys) == len(set(keys)) == 20
    assert len(optional) == len(set(optional)) == 10
    # Необязательное имя, которого нет в эталоне, — ошибка модуля, а не данных.
    assert set(optional) <= set(keys)
