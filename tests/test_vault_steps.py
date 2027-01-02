"""Хранилище ключей узла: отложенный шаг и два шага D92.

Приёмка окна 8.2 спрашивает у хранилища десять имён, поэтому установка сама
переносит ключи узла в AgentSecrets. Сессия хранилища принадлежит владельцу: её
ключ выводится из его пароля, и установщик такую сессию создать не может
(решение 30.12.2026 закрыто как невыполнимое). Отсюда механика отложенного шага:
без сессии шаг не краснеет и не откатывает поднятый стек, а пишет в журнал
пропуск с причиной, статуса ok не получает и выполняется на повторной установке
после входа владельца.

Тесты держат три вещи, которые иначе ломаются молча: журнал трёх прогонов на
одном журнале (отложен, сделан, пропущен как зелёный), разбор вывода status и
проводку шагов — проект до посева, оба до приёмки.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / "installer" / "fok" / "common.psm1"
ORCHESTRATOR = ROOT / "installer" / "fok" / "install-fok.ps1"
MODULES = ROOT / "installer" / "fok" / "modules"
SCHEMA = ROOT / "config" / "schema.json"
PROBE = ROOT / "catalog" / "perpl-key-probe" / "flow.py"


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8-sig")


def _pwsh() -> str | None:
    found = shutil.which("pwsh")
    if found:
        return found
    if Path("/tmp/pwsh/pwsh").exists():
        return str(Path("/tmp/pwsh/pwsh"))
    return None


def _run(body: str) -> str:
    pwsh = _pwsh()
    if pwsh is None:
        raise unittest.SkipTest("pwsh недоступен: поведение журнала не проверяется живьём")
    script = "$ErrorActionPreference = 'Stop'\n"
    script += f"Import-Module '{COMMON}' -Force\n"
    script += body
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "probe.ps1"
        path.write_text(script, encoding="utf-8")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-File", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
    if proc.returncode != 0:
        raise AssertionError(f"pwsh вернул {proc.returncode}: {proc.stderr.strip()[:600]}")
    return proc.stdout


class DeferredStepJournalTests(unittest.TestCase):
    """Отложенный шаг: не зелёный, не красный, и на повторе он работает снова.

    Три прогона на одном журнале (решение архитектора по D92): первый без сессии
    откладывает шаг, второй с сессией делает работу, третий пропускает шаг как
    уже зелёный и не добавляет записей.
    """

    def runs(self) -> tuple[list[dict], str, list[str]]:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "$env:RAN = Join-Path $d 'ran.txt'\n"
            "$b1 = { Add-Content -Path $env:RAN -Value 'run'; Set-PerplStepDeferred -Reason 'no-session' }\n"
            "$b2 = { Add-Content -Path $env:RAN -Value 'run'; return @{ session = 'session' } }\n"
            "Invoke-PerplStep -Name 'vault-seed' -NoRollback -Body $b1\n"
            "Write-Output ('P1=' + [string](Get-PerplStepStatus -Step 'vault-seed'))\n"
            "Invoke-PerplStep -Name 'vault-seed' -NoRollback -Body $b2\n"
            "Write-Output ('P2=' + [string](Get-PerplStepStatus -Step 'vault-seed'))\n"
            "Invoke-PerplStep -Name 'vault-seed' -NoRollback -Body $b2\n"
            "Write-Output ('P3=' + [string](Get-PerplStepStatus -Step 'vault-seed'))\n"
            "Write-Output ('RAN=' + ((Get-Content -Path $env:RAN) -join ','))\n"
            "Write-Output 'JOURNAL-START'\n"
            "Get-Content -Path (Join-Path $d 'install-journal.jsonl')\n"
            "Write-Output 'JOURNAL-END'\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        events: list[dict] = []
        status = ""
        ran = ""
        inside = False
        for line in out.splitlines():
            if line.strip() == "JOURNAL-START":
                inside = True
                continue
            if line.strip() == "JOURNAL-END":
                inside = False
                continue
            if inside:
                if line.strip():
                    events.append(json.loads(line))
                continue
            m = re.match(r"^P([123])=(.*)$", line)
            if m:
                status += m.group(2)
                continue
            m = re.match(r"^RAN=(.*)$", line)
            if m:
                ran = m.group(1)
        return events, status, [x for x in (ran.split(",") if ran else []) if x]

    def test_the_first_run_defers_without_a_status(self) -> None:
        events, status, _ = self.runs()
        first = [e for e in events
                 if e["event"] == "skip" and str(e["data"]["reason"]).startswith("deferred:")]
        self.assertEqual(len(first), 1, events)
        self.assertEqual(first[0]["step"], "vault-seed")
        self.assertEqual(first[0]["data"]["reason"], "deferred:no-session")
        self.assertNotEqual(status[0], "ok", "отложенный шаг не получает статус ok")

    def test_the_second_run_does_the_work_and_the_third_is_a_skip(self) -> None:
        events, status, ran = self.runs()
        self.assertEqual(status, "okok", "второй прогон делает шаг, третий видит его зелёным")
        ok = [e for e in events if e["event"] == "ok"]
        self.assertEqual(len(ok), 1)
        self.assertEqual(ok[0]["step"], "vault-seed")
        skips = [e for e in events if e["event"] == "skip"]
        self.assertEqual(skips[-1]["data"]["reason"], "already-ok-in-journal")
        self.assertEqual(len(ran), 2, "тело шага не выполняется, когда шаг уже зелёный")

    def test_a_deferred_step_writes_no_fail_and_no_rollback(self) -> None:
        events, _, _ = self.runs()
        self.assertEqual([e for e in events if e["event"] == "fail"], [])
        self.assertEqual([e for e in events if e["event"] == "rollback"], [])

    def test_a_deferred_step_is_not_the_interrupted_one(self) -> None:
        # Отложенный шаг закрыт пропуском, а не остатком start: иначе следующая
        # установка отказывала бы как на оборванном прогоне, называя шаг, который
        # закончил работу.
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "$b = { Set-PerplStepDeferred -Reason 'no-session' }\n"
            "Invoke-PerplStep -Name 'vault-project' -NoRollback -Body $b\n"
            "Write-Output ('s=' + [string](Get-PerplInterruptedStep))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("s=\n", out + "\n")

    def test_the_reason_token_is_lowercase_ascii_only(self) -> None:
        out = _run(
            "try { Set-PerplStepDeferred -Reason 'No-Session' ; Write-Output 'NO-THROW' }\n"
            "catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
        )
        self.assertIn("CAUGHT", out)
        self.assertNotIn("NO-THROW", out)


class VaultSessionTextTests(unittest.TestCase):
    """Текст status решает, есть ли сессия: код возврата у CLI нулевой в обоих случаях."""

    def state(self, text: str) -> str:
        script = (
            "$e = [char]27\n"
            f"$t = {text}\n"
            "Write-Output ('s=' + (Get-PerplVaultSessionState -StatusText $t))\n"
        )
        out = _run(script)
        return out.split("s=", 1)[1].strip()

    def test_a_live_session_is_recognised(self) -> None:
        self.assertEqual(self.state("'Logged in as: owner" + "@example.org'"), "session")

    def test_an_empty_session_is_recognised(self) -> None:
        self.assertEqual(self.state("'Logged in: No'"), "absent")

    def test_colour_escapes_between_label_and_value_do_not_hide_the_state(self) -> None:
        # CLI оформляет вывод: последовательность цвета стоит и перед меткой, и
        # между меткой и значением. Без её снятия живая сессия читалась бы как
        # неизвестность, и шаг откладывался бы навсегда.
        self.assertEqual(
            self.state("([string]$e + '[2mLogged in as:' + [string]$e + '[0m owner" + "@example.org')"),
            "session",
        )
        self.assertEqual(
            self.state("([string]$e + '[2mLogged in:' + [string]$e + '[0m No')"),
            "absent",
        )

    def test_an_unexpected_output_is_unknown_and_not_absent(self) -> None:
        self.assertEqual(self.state("'something else'"), "unknown")
        self.assertEqual(self.state("''"), "unknown")


class VaultCliRefusalTests(unittest.TestCase):
    """Значения аргументов не печатаются даже в отказе."""

    def test_a_shell_character_is_refused_by_position_only(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('v-' + [guid]::NewGuid().ToString('N'))\n"
            "New-Item -ItemType Directory -Path $d -Force | Out-Null\n"
            "$cli = Join-Path $d 'agentsecrets.exe'\n"
            "[System.IO.File]::WriteAllText($cli, 'x')\n"
            "try {\n"
            "  Invoke-PerplVaultCli -Root $d -CliPath $cli -Arguments @('secrets','set','K=v%PATH%') "
            "-WorkingDirectory $d -Profile $d -Account 'x' "
            "-Password (ConvertTo-SecureString 'p' -AsPlainText -Force) -TimeoutSec 5\n"
            "  Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("CAUGHT", out)
        self.assertNotIn("NO-THROW", out)
        self.assertIn("argument 3 of 3", out)
        self.assertNotIn("v%PATH%", out)


class VaultModulesSourceTests(unittest.TestCase):
    """Исходники шагов: отложенность, отсутствие зашитых путей и учёток, отчёт без значений."""

    def test_both_steps_are_wired_with_no_rollback(self) -> None:
        self.assertIn("Invoke-PerplStep -Name 'vault-project' -NoRollback -Body {",
                      _text(MODULES / "88-vault-project.ps1"))
        self.assertIn("Invoke-PerplStep -Name 'vault-seed' -NoRollback -Body {",
                      _text(MODULES / "89-vault-seed.ps1"))

    def test_both_steps_defer_without_a_session(self) -> None:
        for name in ("88-vault-project.ps1", "89-vault-seed.ps1"):
            with self.subTest(module=name):
                t = _text(MODULES / name)
                self.assertIn("Set-PerplStepDeferred -Reason 'no-session'", t)
                self.assertIn("if ($session -ne 'session') {", t)

    def test_the_profile_and_the_accounts_come_from_the_configuration(self) -> None:
        for name in ("88-vault-project.ps1", "89-vault-seed.ps1"):
            with self.subTest(module=name):
                t = _text(MODULES / name)
                self.assertIn("Get-PerplVaultRunContext -Config $cfg -Root $root", t)
                self.assertNotIn("C:\\Users", t)
                self.assertNotIn("pplx_svc", t)
                self.assertNotIn("perpl_svc", t)

    def test_the_session_is_decided_by_the_status_text(self) -> None:
        for name in ("88-vault-project.ps1", "89-vault-seed.ps1"):
            with self.subTest(module=name):
                t = _text(MODULES / name)
                self.assertIn("Get-PerplVaultSessionState -StatusText $sessionText", t)

    def test_the_seed_step_reports_names_and_lengths_only(self) -> None:
        t = _text(MODULES / "89-vault-seed.ps1")
        self.assertIn("$seeded += [ordered]@{ name = [string]$p.name; length = [int]$p.length }", t)
        self.assertIn("$result.seeded_count = 0", t)
        self.assertNotIn("$result.value", t)
        # Ошибка команды могла бы вернуть значение в тексте, поэтому перед
        # записью в журнал оно вырезается.
        self.assertIn("$tail = $tail.Replace([string]$p.value, '<redacted>')", t)

    def test_the_seed_names_match_the_probe(self) -> None:
        probe = _text(PROBE)
        block = probe.split("NAMES = [", 1)[1].split("]", 1)[0]
        expected = re.findall(r'"([A-Z0-9_]+)"', block)
        module = _text(MODULES / "89-vault-seed.ps1")
        block = module.split("$names = @(", 1)[1].split(")", 1)[0]
        found = re.findall(r"'([A-Z0-9_]+)'", block)
        self.assertEqual(found, expected,
                         "список имён шага посева разошёлся со списком пробы ключа")

    def test_the_seed_does_not_overwrite_a_working_value(self) -> None:
        t = _text(MODULES / "89-vault-seed.ps1")
        self.assertIn("Get-PerplAccountSecretMap", t)
        self.assertIn("if ($already -and ($rotated -notcontains $name)) {", t)

    def test_the_project_step_runs_before_the_seed_and_both_before_acceptance(self) -> None:
        # Порядок — решение по факту кода CLI: secrets set и env читают привязку
        # проекта из .agentsecrets\\project.json, поэтому посев без привязки
        # некуда положить.
        t = _text(ORCHESTRATOR)
        block = t.split("$modules = @(", 1)[1].split("\n)", 1)[0]
        project = block.index("'modules\\88-vault-project.ps1'")
        seed = block.index("'modules\\89-vault-seed.ps1'")
        acceptance = block.index("'modules\\90-acceptance.ps1'")
        self.assertLess(project, seed)
        self.assertLess(seed, acceptance)

    def test_the_project_name_is_optional_in_the_configuration(self) -> None:
        schema = json.loads(_text(SCHEMA))
        self.assertIn("vault", schema["properties"])
        self.assertIn("project", schema["properties"]["vault"]["properties"])
        self.assertNotIn("vault", schema.get("required", []))
        self.assertNotIn("project", schema["properties"]["vault"].get("required", []))


if __name__ == "__main__":
    unittest.main()
