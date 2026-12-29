"""Ворота secret-scan: зелёное на чистом дереве, красное на находке, отказ не «чисто».

Тесты подменяют сканеры, поэтому настоящие Gitleaks и TruffleHog здесь не нужны.
Смысл проверки: код возврата ворот и то, что значения ключей не печатаются.
"""
import pathlib

import pytest

pytestmark = pytest.mark.unit

WORKFLOW = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows" / "secret-scan.yml"


@pytest.fixture
def gate(load_module):
    return load_module("cred-scan", "cred_scan_ci.py")


@pytest.mark.unit
def test_clean_tree_is_green(gate, monkeypatch, capsys):
    monkeypatch.setattr(gate.scanners, "run_gitleaks", lambda root, config: [])
    monkeypatch.setattr(gate.scanners, "run_trufflehog", lambda root, config: [])
    assert gate.main() == 0
    out = capsys.readouterr().out
    assert "находки секретов: 0, ворота зелёные" in out


@pytest.mark.unit
def test_finding_turns_the_gate_red(gate, monkeypatch, capsys):
    monkeypatch.setattr(gate.scanners, "run_gitleaks",
                        lambda root, config: [{"path": str(gate.ROOT / "leak.py"), "line": 3,
                                               "kind": "gitleaks:github-pat"}])
    monkeypatch.setattr(gate.scanners, "run_trufflehog", lambda root, config: [])
    assert gate.main() == 1
    out = capsys.readouterr().out
    assert "leak.py:3 gitleaks:github-pat" in out
    assert "находки секретов: 1, ворота красные" in out


@pytest.mark.unit
def test_scanner_failure_is_not_clean(gate, monkeypatch, capsys):
    def fail(root, config):
        raise gate.scanners.ScannerError("gitleaks: код выхода 1")

    monkeypatch.setattr(gate.scanners, "run_gitleaks", fail)
    monkeypatch.setattr(gate.scanners, "run_trufflehog", lambda root, config: [])
    assert gate.main() == 2
    out = capsys.readouterr().out
    assert "проход не состоялся" in out and "ворота красные" in out


@pytest.mark.unit
def test_liveness_state_is_shown(gate, monkeypatch, capsys):
    monkeypatch.setattr(gate.scanners, "run_gitleaks", lambda root, config: [])
    monkeypatch.setattr(gate.scanners, "run_trufflehog",
                        lambda root, config: [{"path": str(gate.ROOT / "leak.py"), "line": 7,
                                               "kind": "trufflehog:Github", "state": "not_confirmed"}])
    assert gate.main() == 1
    assert "leak.py:7 trufflehog:Github [not_confirmed]" in capsys.readouterr().out


@pytest.mark.unit
def test_workflow_runs_the_gate_on_every_commit():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "push:" in text and "pull_request:" in text
    assert "python catalog/cred-scan/cred_scan_ci.py" in text
    assert "python catalog/cred-scan/cred_scan_scanners.py install" in text
    # Ветки не перечисляются: секрет на любой ветке должен краснеть.
    assert "branches:" not in text
