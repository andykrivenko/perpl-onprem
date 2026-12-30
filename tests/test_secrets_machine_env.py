"""Задача Г: секреты владельца приходят машинными переменными узла.

Решение владельца 30.12.2026: `NGROK_AUTHTOKEN`, `DEEPSEEK_API_KEY` и
`MCP_BEARER` владелец задаёт один раз в машинном окружении узла, окно установки
значения не спрашивает. Здесь закреплено три вещи, без которых решение не
работает: шаг 07 читает машинную переменную после переменной процесса и кладёт
значение в хранилище, предусловие секрета моста принимает переменную с именем
секрета вместо отсутствующего хранилища, а раздел 4 инвентаризации описывает
именно машинные переменные и не содержит ручного пути `GITHUB_TOKEN_DEV`.
"""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE07 = ROOT / "installer" / "fok" / "modules" / "07-secrets.ps1"
INSTALLER = ROOT / "installer" / "fok" / "install-fok.ps1"
INVENTORY = ROOT / "docs" / "perpl-fok-sekrety-inventarizaciya.md"


def module07_text() -> str:
    return MODULE07.read_text(encoding="utf-8-sig")


def installer_text() -> str:
    return INSTALLER.read_text(encoding="utf-8-sig")


def external_block(text: str) -> str:
    start = text.index("3b) Owner-delivered external secrets")
    end = text.index("$result.external_absent = $externalAbsent")
    return text[start:end]


def inventory_section(text: str, heading: str, next_heading: str) -> str:
    start = text.index(heading)
    end = text.index(next_heading, start)
    return text[start:end]


class TestStep07ReadsMachineEnvironment(unittest.TestCase):
    """Шаг 07 доставляет секреты владельца из машинного окружения в хранилище."""

    def test_bridge_token_is_part_of_the_external_map(self):
        t = external_block(module07_text())
        self.assertIn("@{ property = 'bridge_token'; variable = 'MCP_BEARER' }", t)
        self.assertIn("@{ property = 'deepseek_api_key'; variable = 'DEEPSEEK_API_KEY' }", t)
        self.assertIn("@{ property = 'ngrok_authtoken'; variable = 'NGROK_AUTHTOKEN' }", t)
        self.assertEqual(t.count("@{ property = "), 3)

    def test_process_value_wins_over_the_machine_value(self):
        t = external_block(module07_text())
        process = t.index("[Environment]::GetEnvironmentVariable($m.variable, 'Process')")
        machine = t.index("[Environment]::GetEnvironmentVariable($m.variable, 'Machine')")
        absent = t.index("$externalAbsent += $secretName")
        self.assertLess(process, machine, "сначала читается значение процесса")
        self.assertLess(machine, absent, "машинное окружение читается до вывода об отсутствии")
        self.assertIn("$source = 'process'", t)
        self.assertIn("$source = 'machine'", t)
        between = t[process:machine]
        self.assertIn("IsNullOrWhiteSpace($value)", between, "машинное значение берётся только при пустом процессе")

    def test_value_goes_to_the_store_and_the_source_is_reported(self):
        t = external_block(module07_text())
        self.assertIn("Write-PerplSecretValue -Name $secretName -Value $value | Out-Null", t)
        self.assertIn("$externalStored += ($secretName + ':' + $value.Length)", t)
        self.assertIn("$externalSources += ($secretName + ':' + $source)", t)
        full = module07_text()
        self.assertIn("$result.external_sources = $externalSources", full)
        self.assertIn("$result.external_secrets = $externalStored", full)

    def test_the_value_is_never_printed_or_written_to_the_environment(self):
        t = external_block(module07_text())
        self.assertNotIn("Write-Host", t)
        self.assertNotIn("SetEnvironmentVariable", t, "шаг не пишет машинное окружение сам")
        self.assertEqual(t.count("$value.Length"), 1, "в отчёт идёт только длина значения")

    def test_module_stays_pure_ascii_without_bom(self):
        raw = MODULE07.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "BOM в модуле 07 запрещён")
        self.assertEqual([b for b in raw if b > 127], [], "в модуле 07 только ASCII")


class TestBridgeSecretPreconditionAcceptsTheVariable(unittest.TestCase):
    """Предусловие секрета моста: хранилище, а при его отсутствии переменная."""

    def test_store_check_still_runs_first(self):
        t = installer_text()
        store = t.index("Assert-PerplSecretReadable -Root $Root -Name $bridgeTokenName")
        env = t.index("[Environment]::GetEnvironmentVariable($bridgeTokenName, 'Process')")
        self.assertLess(store, env, "сначала проверяется хранилище узла")

    def test_machine_variable_is_accepted_when_the_store_is_missing(self):
        t = installer_text()
        self.assertIn("[Environment]::GetEnvironmentVariable($bridgeTokenName, 'Process')", t)
        self.assertIn("[Environment]::GetEnvironmentVariable($bridgeTokenName, 'Machine')", t)
        self.assertIn("$bridgeEnvScope = 'Machine'", t)
        self.assertIn("$bridgeSecretState = ('env-' + $bridgeEnvScope)", t)
        self.assertIn("$bridgeSecretSource = 'environment'", t)

    def test_refusal_speaks_about_both_paths(self):
        t = installer_text()
        self.assertIn("нет ни в окружении процесса, ни в машинном окружении", t)
        self.assertIn("$bridgeTokenName", t.split("нет ни в окружении процесса")[0][-200:])
        self.assertIn("installer/secrets.py", t)
        self.assertIn("задайте машинную переменную с этим именем", t)

    def test_the_journal_carries_the_source_but_never_the_value(self):
        t = installer_text()
        self.assertIn("source = $bridgeSecretSource", t)
        self.assertIn("readability = $bridgeSecretState", t)
        self.assertNotIn("$bridgeEnvValue.Length", t)
        for line in t.splitlines():
            if "Write-Host" in line or "Write-PerplJournal" in line:
                self.assertNotIn("$bridgeEnvValue", line, "значение переменной не печатается и не пишется в журнал")


class TestInventorySectionDescribesMachineVariables(unittest.TestCase):
    """Раздел 4 инвентаризации: готовые строки владельцу для машинного окружения."""

    def section(self) -> str:
        return inventory_section(
            INVENTORY.read_text(encoding="utf-8"),
            "## 4. Готовые строки для владельца",
            "## 5. `GITHUB_TOKEN_DEV` после публикации репозитория",
        )

    def test_three_machine_variable_lines_exist(self):
        t = self.section()
        for name in ("MCP_BEARER", "DEEPSEEK_API_KEY", "NGROK_AUTHTOKEN"):
            self.assertIn("$n = '" + name + "'", t, name)
        self.assertEqual(t.count("[Environment]::SetEnvironmentVariable($n, $v, 'Machine')"), 3)
        self.assertEqual(t.count("Read-Host -AsSecureString $n"), 3)
        self.assertEqual(t.count("[Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b)"), 3)

    def test_the_screen_shows_the_name_and_the_length_only(self):
        t = self.section()
        for name in ("MCP_BEARER", "DEEPSEEK_API_KEY", "NGROK_AUTHTOKEN"):
            self.assertIn(name + ": задана в машинном окружении, длина ' + $len", t)
        self.assertEqual(t.count("$len = $v.Length; $v = $null"), 4, "три строки ввода и строка проверки")

    def test_the_manual_github_token_line_is_gone(self):
        t = self.section()
        self.assertNotIn("GITHUB_TOKEN_DEV", t, "ручной шаг по токену GitHub снят")
        self.assertNotIn("$env:GITHUB_TOKEN_DEV", t)

    def test_no_direct_store_write_is_offered_as_the_main_path(self):
        t = self.section()
        self.assertNotIn("ProtectedData", t, "ручная запись DPAPI-блоба из раздела убрана")
        self.assertIn("оператор не вводит ни одного секрета", t)
        self.assertIn("шаг 07", t)
        self.assertIn("external_sources", t)

    def test_the_verification_line_reads_the_machine_scope(self):
        t = self.section()
        self.assertIn("[Environment]::GetEnvironmentVariable($n, 'Machine')", t)
        self.assertIn("в машинном окружении не задана", t)


if __name__ == "__main__":
    unittest.main()
