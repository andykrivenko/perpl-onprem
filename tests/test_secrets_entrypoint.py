"""Точка входа ручного ввода секрета: у installer/secrets.py появилась команда.

Решение владельца от 30.12.2026: проверка перед установкой советовала внести
секрет моста через installer/secrets.py, а у модуля не было блока __main__ и
функция prompt_secret не вызывалась ниоткуда. Здесь закреплено, что команда
есть, что она пишет значение в хранилище узла тем же форматом, что читают
модули установщика, и что само значение не попадает ни на экран, ни в отчёт:
печатаются только имя, длина и отпечаток.

Живые проверки идут через запуск файла как программы; запись в хранилище
проверяется на подставном хранилище, потому что DPAPI есть только на Windows,
а набор тестов идёт на Linux. Отказ на не-Windows тоже проверяется живьём —
именно он не даёт тихо записать секрет не туда.
"""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SECRETS = ROOT / "installer" / "secrets.py"


def secrets_module():
    from installer import secrets

    return secrets


class TestEntryPointExists:
    def test_main_block_calls_main_at_the_end_of_the_file(self):
        text = SECRETS.read_text(encoding="utf-8")
        assert 'if __name__ == "__main__":' in text, "у модуля обязана быть точка входа"
        assert "raise SystemExit(main())" in text
        tail = text[-200:]
        assert 'if __name__ == "__main__":' in tail, (
            "точка входа обязана стоять в конце файла: иначе main запустится до "
            "объявления функций DPAPI и упадёт на Windows"
        )

    def test_help_lists_both_owner_secret_names(self):
        run = subprocess.run(
            [sys.executable, str(SECRETS), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        assert run.returncode == 0, run.stderr
        out = (run.stdout or "") + (run.stderr or "")
        assert "NGROK_AUTHTOKEN" in out and "MCP_BEARER" in out, out

    def test_unknown_secret_name_is_refused(self):
        run = subprocess.run(
            [sys.executable, str(SECRETS), "NOT_A_SECRET"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        assert run.returncode != 0, "неизвестное имя не принимается"
        err = run.stderr or ""
        assert "NOT_A_SECRET" in err, err
        assert "NGROK_AUTHTOKEN" in err and "MCP_BEARER" in err, err

    def test_non_windows_refuses_and_writes_nothing(self, tmp_path):
        if os.name == "nt":
            pytest.skip("на Windows отказ не проверяется: там DPAPI доступен")
        run = subprocess.run(
            [sys.executable, str(SECRETS), "MCP_BEARER", "--dir", str(tmp_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
            stdin=subprocess.DEVNULL,
        )
        assert run.returncode == 3, (run.stdout or "") + (run.stderr or "")
        assert "Windows" in (run.stderr or ""), run.stderr
        assert list(tmp_path.iterdir()) == [], "при отказе в хранилище ничего не пишется"


class TestManualEntryWritesToStore:
    def run_main(self, monkeypatch, capsys, argv, value="probe-secret-value"):
        secrets = secrets_module()
        calls = {}

        def fake_prompt(label, confirm=False):
            calls["label"] = label
            calls["confirm"] = confirm
            return value

        def factory(directory):
            calls["directory"] = directory
            calls["store"] = secrets.MemorySecretStore()
            return calls["store"]

        monkeypatch.setattr(secrets, "dpapi_available", lambda: True)
        monkeypatch.setattr(secrets, "prompt_secret", fake_prompt)
        code = secrets.main(argv, store_factory=factory)
        out = capsys.readouterr()
        return code, calls, out, value

    def test_value_is_written_and_never_printed(self, monkeypatch, capsys):
        code, calls, out, value = self.run_main(
            monkeypatch, capsys, ["MCP_BEARER", "--dir", "/tmp/ignored"]
        )
        assert code == 0
        assert calls["store"].load("MCP_BEARER") == value, "значение обязано попасть в хранилище"
        printed = out.out + out.err
        assert value not in printed, "значение секрета не печатается"
        assert "MCP_BEARER" in printed, printed
        assert f"length {len(value)}" in printed, printed
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest().upper()
        assert digest in printed, "отпечаток печатается, чтобы сверить запись"
        assert digest != value

    def test_confirmation_is_asked_by_default(self, monkeypatch, capsys):
        _, calls, _, _ = self.run_main(monkeypatch, capsys, ["NGROK_AUTHTOKEN"])
        assert calls["label"] == "NGROK_AUTHTOKEN"
        assert calls["confirm"] is True, "секрет вводят дважды: опечатку иначе не увидеть"

    def test_no_confirm_asks_once(self, monkeypatch, capsys):
        _, calls, _, _ = self.run_main(
            monkeypatch, capsys, ["NGROK_AUTHTOKEN", "--no-confirm"]
        )
        assert calls["confirm"] is False

    def test_default_directory_is_node_store(self, monkeypatch, capsys):
        _, calls, _, _ = self.run_main(monkeypatch, capsys, ["MCP_BEARER"])
        expected = Path(r"C:\Perpl_onprem\state\secrets")
        assert str(calls["directory"]) == str(expected), calls["directory"]
        assert secrets_module().DEFAULT_SECRETS_DIR == r"C:\Perpl_onprem\state\secrets"

    def test_dir_argument_overrides_the_store(self, monkeypatch, capsys, tmp_path):
        _, calls, _, _ = self.run_main(
            monkeypatch, capsys, ["MCP_BEARER", "--dir", str(tmp_path)]
        )
        assert str(calls["directory"]) == str(tmp_path), calls["directory"]

    def test_fingerprint_is_uppercase_sha256(self):
        secrets = secrets_module()
        value = "probe"
        expected = hashlib.sha256(value.encode("utf-8")).hexdigest().upper()
        assert secrets.fingerprint(value) == expected
        assert len(expected) == 64
