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
LOGIN = ROOT / "docs" / "perpl-as-init-service-profile.ps1"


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

    def test_both_steps_defer_only_on_a_confirmed_empty_session(self) -> None:
        # D96: откладывает только подтверждённое «входа нет». Ответ, который не
        # является ни сессией, ни пустым входом, — красный шаг с остановкой:
        # иначе нечитаемый config.json или изменённый вывод CLI откладывали бы шаг
        # навсегда, и окно читало бы это как «сессии нет».
        for name in ("88-vault-project.ps1", "89-vault-seed.ps1"):
            with self.subTest(module=name):
                t = _text(MODULES / name)
                absent = t.index("if ($session -eq 'absent') {")
                unknown = t.index("if ($session -ne 'session') {")
                self.assertLess(absent, unknown, "разбор пустого входа идёт первым")
                deferred = t.index("Set-PerplStepDeferred -Reason 'no-session'")
                self.assertLess(absent, deferred)
                self.assertLess(deferred, unknown, "отложенность стоит только в ветви пустого входа")
                tail = t[unknown:]
                self.assertIn("throw (", tail, "неизвестное состояние сессии — остановка, не отложенность")
                self.assertIn("neither a session nor an empty one", tail)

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


class VaultHomeAccessTests(unittest.TestCase):
    """Права учётной записи потока на домашний каталог хранилища (D96).

    Проба исполнителя на FOK показала стоп-факт: у учётки потока не было прав на
    <профиль>\\.agentsecrets, status читал config.json и получал отказ, а шаг
    откладывался как «сессии нет». Здесь проверяется живая логика новой функции:
    каталог создаётся, право выдаётся по разбору CLI (чтение и обход), профиль
    берётся по SID из ProfileList, а не собирается из имени учётки.
    """

    GRANT = (
        "$m = Get-Module -Name 'common'\n"
        "& $m { function script:Grant-PerplAclSid { param($Path, $Account, $Rights) "
        "$global:GRANT = @{ path = $Path; account = $Account; rights = $Rights }; "
        "return @{ path = $Path; sid = 'S-1-5-21-9-9-9-1001'; state = 'granted'; rights = $Rights } } }\n"
    )

    def test_the_vault_home_is_created_and_the_grant_takes_read_and_execute(self) -> None:
        out = _run(
            "$p = Join-Path ([System.IO.Path]::GetTempPath()) ('vh-' + [guid]::NewGuid().ToString('N'))\n"
            "New-Item -ItemType Directory -Path $p -Force | Out-Null\n"
            + self.GRANT +
            "$h = Set-PerplVaultHomeAccess -Profile $p -Account 'svc_probe'\n"
            "Write-Output ('S=' + $h.state)\n"
            "Write-Output ('P=' + $h.path)\n"
            "Write-Output ('R=' + $h.rights)\n"
            "Write-Output ('I=' + $h.inheritance)\n"
            "Write-Output ('MADE=' + [bool](Test-Path -LiteralPath $h.path -PathType Container))\n"
            "Write-Output ('G=' + $global:GRANT.path + '|' + $global:GRANT.account + '|' + $global:GRANT.rights)\n"
            "Remove-Item -Recurse -Force $p\n"
        )
        self.assertIn("S=created", out, "каталога не было, шаг обязан его создать")
        self.assertIn("R=ReadAndExecute", out, "значения секретов идут в хранилище ОС, файлам нужно чтение")
        self.assertIn("I=container+object", out)
        self.assertIn("MADE=True", out)
        self.assertIn("svc_probe|ReadAndExecute\n", out)
        self.assertIn(".agentsecrets", out)

    def test_an_existing_vault_home_is_reused(self) -> None:
        out = _run(
            "$p = Join-Path ([System.IO.Path]::GetTempPath()) ('vh-' + [guid]::NewGuid().ToString('N'))\n"
            "New-Item -ItemType Directory -Path (Join-Path $p '.agentsecrets') -Force | Out-Null\n"
            + self.GRANT +
            "$h = Set-PerplVaultHomeAccess -Profile $p -Account 'svc_probe'\n"
            "Write-Output ('S=' + $h.state)\n"
            "Remove-Item -Recurse -Force $p\n"
        )
        self.assertIn("S=existing", out)

    def test_the_profile_comes_from_the_sid_in_profilelist(self) -> None:
        # Профиль переустановленной учётки получает суффикс (папка прежнего профиля
        # занята), поэтому путь собирается из ProfileImagePath по SID, а не из имени.
        out = _run(
            "$p = Join-Path ([System.IO.Path]::GetTempPath()) ('vh-' + [guid]::NewGuid().ToString('N'))\n"
            "New-Item -ItemType Directory -Path $p -Force | Out-Null\n"
            "$env:TEMP = $p\n"
            "function Get-ItemProperty { param([string]$LiteralPath, [string]$Name) "
            "return [pscustomobject]@{ ProfileImagePath = '%TEMP%/Users/svc_probe.FOK-AI' } }\n"
            + self.GRANT +
            "$prof = Get-PerplProfilePath -Sid 'S-1-5-21-9-9-9-1001'\n"
            "Write-Output ('PROF=' + $prof)\n"
            "$h = Set-PerplVaultHomeAccess -Profile $prof -Account 'svc_probe'\n"
            "Write-Output ('P=' + $h.path)\n"
            "Write-Output ('G=' + $global:GRANT.path)\n"
            "Remove-Item -Recurse -Force $p\n"
        )
        prof = [line for line in out.splitlines() if line.startswith("PROF=")][0][5:]
        self.assertTrue(prof.endswith("svc_probe.FOK-AI"), prof)
        self.assertNotIn("svc_probe\\", prof, "путь не собирается из имени учётки")
        self.assertIn("P=" + prof, out)
        self.assertIn("G=" + prof, out)

    def test_an_empty_profile_or_account_is_refused(self) -> None:
        out = _run(
            "$p = Join-Path ([System.IO.Path]::GetTempPath()) ('vh-' + [guid]::NewGuid().ToString('N'))\n"
            "New-Item -ItemType Directory -Path $p -Force | Out-Null\n"
            "foreach ($pair in @(@{ p = ''; a = 'svc_probe' }, @{ p = $p; a = '' })) {\n"
            "  try { $null = Set-PerplVaultHomeAccess -Profile $pair.p -Account $pair.a; Write-Output 'NO-THROW' }\n"
            "  catch { Write-Output 'CAUGHT' }\n"
            "}\n"
            "Remove-Item -Recurse -Force $p\n"
        )
        self.assertNotIn("NO-THROW", out)
        self.assertEqual(out.count("CAUGHT"), 2)

    def test_the_grant_is_by_sid_with_downward_inheritance(self) -> None:
        # Право выдаёт Grant-PerplAclSid: одна запись по SID и наследование вниз,
        # иначе config.json, созданный заново при входе, остался бы без права.
        t = _text(COMMON)
        body = t.split("function Set-PerplVaultHomeAccess {", 1)[1].split("\nfunction ", 1)[0]
        self.assertIn("Grant-PerplAclSid -Path $dir -Account $Account -Rights 'ReadAndExecute'", body)
        self.assertIn("Join-Path $Profile '.agentsecrets'", body)
        self.assertIn("if (-not (Test-Path -LiteralPath $dir)) {", body)
        grant = t.split("function Grant-PerplAclSid {", 1)[1].split("\nfunction ", 1)[0]
        self.assertIn("'ContainerInherit, ObjectInherit'", grant)
        self.assertIn("IdentityReference", grant)


class VaultUnknownSessionTests(unittest.TestCase):
    """Неизвестное состояние сессии — красный шаг (D96), пустой вход — отложенность."""

    def state(self, text: str) -> str:
        out = _run(
            f"$t = {text}\n"
            "Write-Output ('s=' + (Get-PerplVaultSessionState -StatusText $t))\n"
        )
        return out.split("s=", 1)[1].strip()

    def test_an_empty_value_after_the_session_label_is_unknown(self) -> None:
        # Метка есть, значения нет: это не сессия и не «входа нет», значит красный.
        self.assertEqual(self.state("'Logged in as:'"), "unknown")
        self.assertEqual(self.state("'Logged in as:   '"), "unknown")

    def test_the_unreadable_config_scenario_reaches_the_red_branch(self) -> None:
        # Отказ чтения config.json даёт вывод без обеих меток; шаг обязан назвать
        # это неизвестностью и остановиться, а не отложиться.
        self.assertEqual(self.state("'error: open config.json: permission denied'"), "unknown")
        for name in ("88-vault-project.ps1", "89-vault-seed.ps1"):
            with self.subTest(module=name):
                t = _text(MODULES / name)
                self.assertIn("if ($session -eq 'absent') {", t)
                self.assertIn("so the session state is unknown", t)
                self.assertNotIn("if ($session -ne 'session') {\n        Set-PerplStepDeferred", t)


class VaultAccessInStepsTests(unittest.TestCase):
    """Права выдаются до проверки сессии, и состояние ACL попадает в результат шага."""

    def test_the_rights_are_granted_before_the_session_check(self) -> None:
        t = _text(MODULES / "88-vault-project.ps1")
        grant = t.index("Set-PerplVaultHomeAccess -Profile")
        status = t.index("Invoke-PerplVaultCli -Root $root -CliPath $cli -Arguments @('status')")
        self.assertLess(grant, status, "права нужны до чтения config.json от учётки потока")

    def test_the_step_result_carries_the_acl_state(self) -> None:
        t = _text(MODULES / "88-vault-project.ps1")
        self.assertIn("$result.vault_home = @{", t)
        for field in ("state = [string]$vaultHome.state", "path = [string]$vaultHome.path",
                      "sid = [string]$vaultHome.sid", "acl = [string]$vaultHome.acl",
                      "rights = [string]$vaultHome.rights",
                      "inheritance = [string]$vaultHome.inheritance"):
            with self.subTest(field=field):
                self.assertIn(field, t)


class VaultStepOperatorsTests(unittest.TestCase):
    """Шаг 88 исполняется по-настоящему: зарезервированное имя падает тестом.

    Structural checks saw the text `$home.state` and passed, while the node got
    VariableNotWritable on PS 5.1: $HOME is ReadOnly and AllScope, so the step
    never ran there. Here the real operators of the step run with stubbed
    dependencies, and the assignment to the vault home has to succeed.
    """

    def step_body(self) -> str:
        # The block is taken by meaning, not by variable name: the grant line and
        # the result hash that follows it. So the same test runs the pre-fix code
        # too and fails on the real VariableNotWritable, not on a missing marker.
        lines = _text(MODULES / "88-vault-project.ps1").splitlines()
        start = next(
            i for i, line in enumerate(lines) if "= Set-PerplVaultHomeAccess -Profile" in line
        )
        block = []
        for line in lines[start:]:
            block.append(line)
            if line == "    }":
                break
        return "\n".join(block)

    def test_the_real_step_operators_run_with_the_vault_home_access(self) -> None:
        body = self.step_body()
        self.assertIn("Set-PerplVaultHomeAccess -Profile", body)
        stubs = (
            "function Get-PerplVaultRunContext { param($Config, $Root)\n"
            "    [pscustomobject]@{ vault_account = 'svc_vault'; flow_account = 'svc_flow'; "
            "vault_profile = 'C:\\Users\\pplx_svc'; cli = 'ascli.exe'; "
            "work_dir = 'C:\\Perpl_onprem\\state\\ascli' }\n"
            "}\n"
            "function Set-PerplVaultHomeAccess { param($Profile, $Account)\n"
            "    [pscustomobject]@{ state = 'granted'; path = 'C:\\Users\\pplx_svc\\.agentsecrets'; "
            "sid = 'S-1-5-21-1'; acl = 'inherited'; rights = 'read'; inheritance = '(OI)(CI)' }\n"
            "}\n"
            "$result = [ordered]@{}\n"
            "$ctx = [pscustomobject]@{ vault_profile = 'C:\\Users\\pplx_svc'; flow_account = 'svc_flow' }\n"
        )
        tail = (
            "'STATE=' + [string]$result.vault_home.state\n"
            "'PATH=' + [string]$result.vault_home.path\n"
            "'SID=' + [string]$result.vault_home.sid\n"
            "'DONE'\n"
        )
        out = _run(stubs + body + "\n" + tail)
        self.assertIn("DONE", out)
        self.assertIn("STATE=granted", out)
        self.assertIn("PATH=C:\\Users\\pplx_svc\\.agentsecrets", out)
        self.assertIn("SID=S-1-5-21-1", out)


class LoginExitCodeTests(unittest.TestCase):
    """Код возврата cmd.exe читается из глобальной переменной, а не из локальной.

    E's live measurement: with a local $LASTEXITCODE the script launched with &
    from a console read an empty code after a successful login and reported
    INIT FAIL init-not-launched (98); 0 gave 98 and 7 gave 98, while 0 gave 0 and
    7 gave 7 without the local scope. Here the real block of the login script
    runs with cmd.exe replaced by a function that sets the global code the way
    cmd.exe does.
    """

    def block(self) -> str:
        t = _text(LOGIN)
        start = t.index("$oldProfile = $env:USERPROFILE")
        end = t.index("if ($rc -ne 0) { Fail ('init-exit-' + $rc) 3 }")
        end += len("if ($rc -ne 0) { Fail ('init-exit-' + $rc) 3 }")
        return t[start:end]

    def run_block(self, code: int) -> tuple[str, int]:
        pwsh = _pwsh()
        if pwsh is None:
            raise unittest.SkipTest("pwsh недоступен: код возврата входа не проверяется живьём")
        body = self.block()
        self.assertIn("& cmd.exe /c $inner", body)
        prelude = (
            "$profile = 'C:\\Users\\pplx_svc'\n"
            "$cli = 'ascli.exe'\n"
            "$Server = 'https://vault.invalid'\n"
            "$work = (Get-Location).Path\n"
            "function Say { param($Text) Write-Output ('SAY ' + [string]$Text) }\n"
            "function Fail { param($Reason, $Code) Write-Output ('FAIL ' + [string]$Reason + ' ' + [string]$Code); exit $Code }\n"
            "function cmd.exe { $global:LASTEXITCODE = " + str(code) + " }\n"
        )
        script = "$ErrorActionPreference = 'Stop'\n" + prelude + body + "\n'END'\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "login.ps1"
            path.write_text(script, encoding="utf-8")
            # Запуск через & из консоли, а не -File: затенение локальной
            # $LASTEXITCODE проявляется именно так — при -File код читается
            # верно и дефект не виден (замер исполнителя на PS 5.1).
            proc = subprocess.run(
                [pwsh, "-NoProfile", "-Command", "& '" + str(path) + "'"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
                check=False,
            )
        return (proc.stdout or "") + (proc.stderr or ""), proc.returncode

    def test_a_successful_login_reports_code_zero(self) -> None:
        out, rc = self.run_block(0)
        self.assertNotIn("FAIL init-not-launched", out)
        self.assertIn("init exit code 0", out)
        self.assertIn("END", out)
        self.assertEqual(rc, 0, out[-600:])

    def test_a_failed_login_reports_its_own_code(self) -> None:
        out, rc = self.run_block(7)
        self.assertNotIn("FAIL init-not-launched", out)
        self.assertIn("FAIL init-exit-7 3", out)
        # Код процесса при запуске через & несёт сама оболочка, а не скрипт:
        # здесь важно, что вход не объявлен незапущенным и назван свой код.
        self.assertNotEqual(rc, 0, out[-600:])


class VaultJournalWithAccessTests(unittest.TestCase):
    """Три прогона на одном журнале с выданными правами: отложен, сделан, пропущен."""

    def test_three_runs_keep_the_deferred_ok_skip_shape(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "$p = Join-Path $d 'profile'\n"
            "New-Item -ItemType Directory -Path $p -Force | Out-Null\n"
            + VaultHomeAccessTests.GRANT +
            "$b1 = { $null = Set-PerplVaultHomeAccess -Profile $p -Account 'svc_probe'; "
            "Set-PerplStepDeferred -Reason 'no-session' }\n"
            "$b2 = { $h = Set-PerplVaultHomeAccess -Profile $p -Account 'svc_probe'; "
            "return @{ vault_home = $h.state } }\n"
            "Invoke-PerplStep -Name 'vault-project' -NoRollback -Body $b1\n"
            "Write-Output ('P1=' + [string](Get-PerplStepStatus -Step 'vault-project'))\n"
            "Invoke-PerplStep -Name 'vault-project' -NoRollback -Body $b2\n"
            "Write-Output ('P2=' + [string](Get-PerplStepStatus -Step 'vault-project'))\n"
            "Invoke-PerplStep -Name 'vault-project' -NoRollback -Body $b2\n"
            "Write-Output ('P3=' + [string](Get-PerplStepStatus -Step 'vault-project'))\n"
            "Write-Output ('ACL=' + [bool](Test-Path -LiteralPath (Join-Path $p '.agentsecrets')))\n"
            "Write-Output 'JOURNAL-START'\n"
            "Get-Content -Path (Join-Path $d 'install-journal.jsonl')\n"
            "Write-Output 'JOURNAL-END'\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        status = "".join(re.findall(r"^P[123]=(.*)$", out, re.M))
        self.assertEqual(status, "okok")
        self.assertIn("ACL=True", out)
        body = out.split("JOURNAL-START", 1)[1].split("JOURNAL-END", 1)[0]
        events = [json.loads(line) for line in body.splitlines() if line.strip()]
        self.assertEqual([e for e in events if e["event"] == "fail"], [])
        self.assertEqual([e for e in events if e["event"] == "rollback"], [])
        deferred = [e for e in events if e["event"] == "skip"
                    and str(e["data"]["reason"]).startswith("deferred:")]
        self.assertEqual(len(deferred), 1)
        self.assertEqual(deferred[0]["data"]["reason"], "deferred:no-session")
        self.assertEqual(len([e for e in events if e["event"] == "ok"]), 1)


class VaultLoginCommandTests(unittest.TestCase):
    """Команда входа в хранилище из профиля службы (D96), файл репозитория."""

    def text(self) -> str:
        return _text(LOGIN)

    def test_the_command_lives_in_the_repository_and_is_pure_ascii(self) -> None:
        self.assertTrue(LOGIN.exists())
        raw = LOGIN.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "чистый ASCII без BOM")
        raw.decode("ascii")

    def test_the_profile_is_resolved_by_sid_from_the_node_map(self) -> None:
        t = self.text()
        self.assertIn("state\\perpl-profil-uzla.json", t)
        self.assertIn("service_map", t)
        self.assertIn("account_sid", t)
        self.assertIn("ProfileList", t)
        self.assertIn("ProfileImagePath", t)
        self.assertIn("[Environment]::ExpandEnvironmentVariables($raw)", t)
        self.assertIn("service-not-in-profile-map", t)
        self.assertIn("profile-unresolved", t)

    def test_the_cli_path_and_the_init_command_match_the_node_layout(self) -> None:
        t = self.text()
        self.assertIn("Join-Path $Root 'bin\\agentsecrets.exe_3.4.0'", t)
        self.assertIn("state\\ascli", t)
        self.assertIn("--server", t)
        self.assertIn("--storage-mode 1", t)
        self.assertIn("'http://127.0.0.1:8000'", t)

    def test_the_launch_goes_through_cmd_because_the_name_ends_with_dot_zero(self) -> None:
        # PowerShell не исполняет имя с .0 и открывает диалог сопоставления файлов,
        # а keychain-auth авторизует двоичный файл по пути, поэтому путь не меняется.
        t = self.text()
        self.assertIn("cmd.exe /c", t)
        self.assertIn("$LASTEXITCODE", t)
        self.assertIn("init-not-launched", t)

    def test_the_service_profile_is_the_home_of_the_init_process_only(self) -> None:
        t = self.text()
        self.assertIn("$oldProfile = $env:USERPROFILE", t)
        self.assertIn("$env:USERPROFILE = $profile", t)
        self.assertIn("$env:USERPROFILE = $oldProfile", t)
        self.assertIn("finally {", t)

    def test_an_old_token_on_a_clean_base_does_not_survive(self) -> None:
        # Старый config.json заставил бы init пропустить всю фазу учётной записи,
        # поэтому файл копируется в резервную копию и удаляется — только он.
        t = self.text()
        self.assertIn("config.json.' + $stamp + '.bak", t)
        self.assertIn("backup-size-mismatch", t)
        self.assertIn("Remove-Item -LiteralPath $cfg -Force", t)
        self.assertIn("config.json deleted, token.json and the rest of the profile kept", t)
        self.assertNotIn("Remove-Item -LiteralPath (Join-Path $cfgDir 'token.json')", t)
        self.assertEqual(t.count("Remove-Item -LiteralPath"), 1, "удаляется ровно один файл")

    def test_a_cancelled_signup_is_not_mistaken_for_a_finished_one(self) -> None:
        # Значение сервера CLI пишет в config.json до вопросов, поэтому признак
        # законной регистрации — почта учётной записи, а не сам файл.
        t = self.text()
        self.assertIn("$startTime = Get-Date", t)
        self.assertIn("config-missing-after-init", t)
        self.assertIn("config-not-updated", t)
        self.assertIn("ConvertFrom-Json).email", t)
        self.assertIn("config-without-email", t)

    def test_the_operator_sees_the_prompts_and_no_value_reaches_the_log(self) -> None:
        t = self.text()
        self.assertIn("Create a new account", t)
        self.assertIn("first name, last name, email, password and confirmation", t)
        self.assertIn("the password is not displayed and is not written to any log", t)
        self.assertNotIn("$password", t)
        self.assertIn("INIT OK", t)
        self.assertIn("INIT FAIL ", t)


VAULT_CLI = r"C:\Perpl_onprem\vendor\agentsecrets\agentsecrets.exe"
VAULT_WORK = r"C:\Perpl_onprem\state\ops\perpl-vault-abc123"
VAULT_PROFILE = r"C:\Users\perpl_svc"
VAULT_OUT = VAULT_WORK + r"\cli.out"
VAULT_ERR = VAULT_WORK + r"\cli.err"


def _vault_chain(args, workdir, profile=None, cli=None):
    """Ожидаемая командная строка задания в форме L1: одно звено на команду."""
    profile = VAULT_PROFILE if profile is None else profile
    cli = VAULT_CLI if cli is None else cli
    parts = [
        'set "USERPROFILE=' + profile + '"',
        'set "HOME=' + profile + '"',
        'set "APPDATA=' + profile + '\\AppData\\Roaming"',
        'set "LOCALAPPDATA=' + profile + '\\AppData\\Local"',
        'cd /d "' + workdir + '"',
        '"' + cli + '" ' + " ".join('"' + a + '"' for a in args),
    ]
    command = " && ".join(parts)
    command += ' > "' + VAULT_OUT + '" 2> "' + VAULT_ERR + '"'
    return '/s /c "' + command + '"'


def _vault_build(args=("status",), workdir=VAULT_WORK, cli=VAULT_CLI):
    quoted = ",".join("'" + a + "'" for a in args)
    return (
        "$arg = New-PerplVaultCliTaskArgument -CliPath '" + cli + "' -Arguments @(" + quoted + ") "
        "-WorkingDirectory '" + workdir + "' -Profile '" + VAULT_PROFILE + "' "
        "-StdOutPath '" + VAULT_OUT + "' -StdErrPath '" + VAULT_ERR + "'\n"
        "Write-Output ('ARG=' + $arg)\n"
    )


class VaultCliTaskArgumentTests(unittest.TestCase):
    """D101: командная строка задания CLI строится в форме L1 и проверяется до регистрации.

    Обёртка run.cmd ушла: её отказ (set или cd) не останавливал CLI, и запуск шёл с
    чужим профилем. Теперь профиль, каталог и перенаправление стоят в аргументе
    задания, звенья соединены &&, и отказ на пути проверяется до создания задания.
    Здесь исполняется настоящий сборщик из common.psm1; отказы обязаны называть
    роль пути, а не значения аргументов CLI: в них ключи.
    """

    def test_the_argument_is_the_l1_chain_with_no_wrapper_file(self) -> None:
        out = _run(_vault_build())
        self.assertIn("ARG=/s /c \"", out)
        arg = [line[len("ARG="):] for line in out.splitlines() if line.startswith("ARG=")]
        self.assertEqual(arg, [_vault_chain(("status",), VAULT_WORK)], out)
        # Старая форма запускала файл-обёртку двойными кавычками ("/c ""файл.cmd"" ...");
        # в форме L1 первым звеном идёт set профиля, а /s снимает только крайние
        # кавычки и оставляет внутренние кавычки цепочки как есть.
        self.assertTrue(arg[0].startswith('/s /c "set "USERPROFILE='), arg[0])
        self.assertNotIn('""C:', arg[0])
        self.assertNotIn('run.cmd', arg[0])

    def test_every_step_of_the_chain_is_joined_so_a_failure_stops_the_cli(self) -> None:
        out = _run(_vault_build(args=("secrets", "set", "KEY=value")))
        arg = [line[len("ARG="):] for line in out.splitlines() if line.startswith("ARG=")][0]
        self.assertEqual(
            arg,
            _vault_chain(("secrets", "set", "KEY=value"), VAULT_WORK),
            out,
        )
        # set профиля -> set HOME -> set APPDATA -> set LOCALAPPDATA -> cd -> CLI
        order = [
            arg.index('set "USERPROFILE='),
            arg.index('set "HOME='),
            arg.index('set "APPDATA='),
            arg.index('set "LOCALAPPDATA='),
            arg.index('cd /d "'),
            arg.index('"' + VAULT_CLI + '"'),
        ]
        self.assertEqual(order, sorted(order))
        self.assertEqual(arg.count(" && "), 5, arg)

    def test_ten_seed_values_arrive_whole_and_in_order(self) -> None:
        values = tuple("perpl_key_%02d=value-%02d" % (i, i) for i in range(1, 11))
        out = _run(_vault_build(args=("secrets", "set") + values))
        arg = [line[len("ARG="):] for line in out.splitlines() if line.startswith("ARG=")][0]
        self.assertEqual(arg, _vault_chain(("secrets", "set") + values, VAULT_WORK), out)
        positions = [arg.index('"' + v + '"') for v in values]
        self.assertEqual(positions, sorted(positions))
        for value in values:
            self.assertEqual(arg.count('"' + value + '"'), 1, value)

    def test_spaces_in_the_paths_are_kept_inside_quotes(self) -> None:
        workdir = r"C:\Program Files\Perpl_onprem\state\ops\perpl-vault-abc"
        out = _run(_vault_build(workdir=workdir))
        arg = [line[len("ARG="):] for line in out.splitlines() if line.startswith("ARG=")][0]
        self.assertEqual(arg, _vault_chain(("status",), workdir), out)
        self.assertIn('cd /d "' + workdir + '"', arg)

    def test_a_path_character_the_shell_reinterprets_is_refused_before_the_task(self) -> None:
        # Знак, который cmd перетолкует, обязан отказать ДО создания задания: иначе
        # задание уже зарегистрировано, а его описание несёт значение ключа.
        cases = [(37, "%"), (38, "&"), (94, "^"), (33, "!"), (34, '"'), (124, "|"), (60, "<"), (62, ">"), (10, "newline")]
        body = "$codes = @(37,38,94,33,34,124,60,62,10)\n"
        body += "foreach ($c in $codes) {\n"
        body += "  $work = 'C:\\Perpl' + [char]$c + 'x'\n"
        body += "  try {\n"
        body += (
            "    $null = New-PerplVaultCliTaskArgument -CliPath '" + VAULT_CLI + "' -Arguments @('status') "
            "-WorkingDirectory $work -Profile '" + VAULT_PROFILE + "' -StdOutPath '" + VAULT_OUT + "' -StdErrPath '" + VAULT_ERR + "'\n"
        )
        body += "    Write-Output ('C' + $c + '=NO-THROW')\n"
        body += "  } catch { Write-Output ('C' + $c + '=CAUGHT ' + $_.Exception.Message) }\n"
        body += "}\n"
        out = _run(body)
        self.assertNotIn("NO-THROW", out)
        for code, name in cases:
            with self.subTest(character=name):
                self.assertIn("C" + str(code) + "=CAUGHT", out)
        self.assertEqual(out.count("the working directory"), len(cases), out)
        self.assertEqual(out.count("the one-time task is not created"), len(cases), out)

    def test_a_refused_cli_path_is_named_as_a_role_and_not_printed_as_a_value(self) -> None:
        cli = r"C:\Perpl&onprem\agentsecrets.exe"
        out = _run(
            "try {\n"
            "  $null = New-PerplVaultCliTaskArgument -CliPath '" + cli + "' -Arguments @('status') "
            "-WorkingDirectory '" + VAULT_WORK + "' -Profile '" + VAULT_PROFILE + "' "
            "-StdOutPath '" + VAULT_OUT + "' -StdErrPath '" + VAULT_ERR + "'\n"
            "  Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
        )
        self.assertIn("CAUGHT", out)
        self.assertNotIn("NO-THROW", out)
        self.assertIn("the CLI path", out)
        self.assertIn("the one-time task is not created", out)

    def test_a_command_line_longer_than_the_shell_limit_is_refused(self) -> None:
        # Предел cmd — 8191 знак. Десять значений по 900 знаков дают больше;
        # отказ обязан назвать длину и предел, но не сами значения.
        long_value = "k=" + ("a" * 900)
        args = tuple(["secrets", "set"] + [long_value] * 10)
        quoted = ",".join("'" + a + "'" for a in args)
        out = _run(
            "try {\n"
            "  $null = New-PerplVaultCliTaskArgument -CliPath '" + VAULT_CLI + "' -Arguments @(" + quoted + ") "
            "-WorkingDirectory '" + VAULT_WORK + "' -Profile '" + VAULT_PROFILE + "' "
            "-StdOutPath '" + VAULT_OUT + "' -StdErrPath '" + VAULT_ERR + "'\n"
            "  Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
        )
        self.assertIn("CAUGHT", out)
        self.assertNotIn("NO-THROW", out)
        self.assertIn("the command shell takes at most 8191", out)
        self.assertIn("the task is not created", out)
        self.assertNotIn("aaaaaaaaaa", out, "значения аргументов в отказе печатать нельзя")


class VaultCliTaskRemovalRefusalTests(unittest.TestCase):
    """D101: сбой снятия задания — отказ, а не тишина.

    Задание, которое не удалось снять, продолжает жить и запустит CLI ещё раз.
    Отказ называет имя задания и не печатает аргументы: в описании посева ключ.
    Здесь исполняется настоящий блок finally из common.psm1 с подменённым
    Unregister-ScheduledTask, поэтому проверяется само поведение, а не текст.
    """

    def _block(self) -> str:
        t = _text(COMMON)
        start = t.index("        # A registration that cannot be removed")
        end = t.index("        Remove-Item -Path $work -Recurse -Force -ErrorAction SilentlyContinue", start)
        end = t.index("\n", end) + 1
        return t[start:end]

    def _run_block(self, stub: str) -> str:
        block = self._block()
        return _run(
            "$taskName = 'perpl-vault-cli-abc123'\n"
            "$work = Join-Path ([System.IO.Path]::GetTempPath()) 'perpl-vault-work-abc123'\n"
            "$failure = $null\n"
            + stub + "\n"
            "try {\n"
            "  try {\n"
            "    try { throw 'registration failed' } catch { }\n"
            "  } finally {\n"
            + block +
            "  }\n"
            "  if ($failure) { throw $failure }\n"
            "  Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
        )

    def test_a_task_that_cannot_be_removed_stops_the_run_and_names_only_the_task(self) -> None:
        stub = (
            "function Unregister-ScheduledTask { [CmdletBinding()] param([string]$TaskName, [switch]$Confirm) "
            "throw 'access is denied' }"
        )
        out = self._run_block(stub)
        self.assertIn("CAUGHT", out)
        self.assertNotIn("NO-THROW", out)
        self.assertIn("perpl-vault-cli-abc123", out)
        self.assertIn("could not be removed", out)
        self.assertIn("the task arguments are not printed", out)
        # Значение ключа в отказе появиться не может: его нет в сообщении.
        self.assertNotIn("KEY=", out)

    def test_a_task_that_is_removed_leaves_the_run_alone(self) -> None:
        stub = (
            "function Unregister-ScheduledTask { [CmdletBinding()] param([string]$TaskName, [switch]$Confirm) "
            "Write-Output ('REMOVED ' + $TaskName) }"
        )
        out = self._run_block(stub)
        self.assertIn("REMOVED perpl-vault-cli-abc123", out)
        self.assertIn("NO-THROW", out)


class VaultCliSourceFormTests(unittest.TestCase):
    """Исходник: обёртки нет, таймаут снимает дерево процесса по метке, а не по имени."""

    def text(self) -> str:
        t = _text(COMMON)
        start = t.index("function Invoke-PerplVaultCli {")
        return t[start:t.index("\nfunction ", start + 10)]

    def test_the_wrapper_file_is_gone_and_the_argument_builder_is_used(self) -> None:
        t = self.text()
        self.assertIn("New-PerplVaultCliTaskArgument -CliPath $CliPath", t)
        self.assertNotIn("run.cmd", t)
        self.assertNotIn("WriteAllText", t)
        self.assertNotIn("%*", t)

    def test_a_timeout_kills_the_process_tree_of_its_own_task_by_tag(self) -> None:
        t = self.text()
        self.assertIn("Stop-PerplVaultCliProcessTree -Tag $tag -RootPid $rootPid", t)
        # Порядок (D102): дерево снимается ДО остановки задания. На момент таймаута
        # cmd.exe ещё жив и дерево связано, поэтому поиск по метке находит корень.
        # Остановка задания первой завершала cmd.exe, а дочерний процесс CLI с
        # ключом в аргументах оставался жить: метки у него нет, искать нечем.
        self.assertLess(
            t.index("Stop-PerplVaultCliProcessTree -Tag $tag -RootPid $rootPid"),
            t.index("Stop-ScheduledTask -TaskName $taskName"),
            "дерево снимается после остановки задания: живой CLI с ключом останется",
        )
        full = _text(COMMON)
        start = full.index("function Stop-PerplVaultCliProcessTree {")
        kill = full[start:full.index("\nfunction ", start + 10)]
        self.assertIn("taskkill.exe /PID $procId /T /F", kill)
        self.assertNotIn("/IM", kill, "по имени образа убивать нельзя: рядом службы хранилища с тем же именем")
        self.assertIn("did not stop", kill)
        self.assertIn("its stop is not confirmed", kill)

    def test_the_scheduler_limit_follows_the_timeout_and_children_are_checked_on_both_paths(self) -> None:
        # D105, дефект А D102: предел задания планировщика был зашит пятью минутами
        # независимо от TimeoutSec, и кто сработает первым, не гарантировано. Когда
        # первым срабатывал планировщик, задание заканчивалось без нашего таймаута,
        # и дерево не проверялось вовсе: CLI со значениями ключей в аргументах
        # оставался работать молча. Поэтому предел считается от TimeoutSec, а
        # потомки сохранённого корня проверяются после любого завершения задания.
        t = self.text()
        self.assertIn("New-TimeSpan -Seconds ($TimeoutSec + 120)", t,
                      "предел задания не привязан к TimeoutSec с запасом: планировщик может прервать первым")
        self.assertNotIn("New-TimeSpan -Minutes 5", t,
                         "предел задания снова зашит пятью минутами")
        timeout_stop = t.index("$null = Stop-PerplVaultCliProcessTree -Tag $tag -RootPid $rootPid -RootCreated $rootCreated")
        normal_stop = t.index(
            "Stop-PerplVaultCliProcessTree -Tag $tag -RootPid $rootPid -RootCreated $rootCreated -AllowEmpty")
        self.assertLess(timeout_stop, normal_stop,
                        "проверки потомков на обычном пути нет: живой CLI после завершения задания останется")
        tail = t[normal_stop:]
        self.assertIn("the task result does not prove the CLI finished", tail,
                      "живой потомок после обычного завершения задания не даёт отказа")

    def test_the_root_pid_is_remembered_right_after_the_start(self) -> None:
        t = self.text()
        started = t.index("Start-ScheduledTask -TaskName $taskName")
        remembered = t.index("$rootPid = [int]$found[0].ProcessId", started)
        self.assertLess(started, remembered, "PID корня не запоминается сразу после старта задания")
        self.assertIn("Contains('perpl-vault-' + $tag)", t[started:remembered],
                      "PID корня ищется не по метке прогона")

    def test_the_status_and_list_calls_check_their_timeout(self) -> None:
        for name, needles in (
            ("88-vault-project.ps1", (
                "if ($status.timeout) { throw 'vault project: agentsecrets status did not finish within the limit' }",
                "if ($list.timeout) { throw 'vault project: agentsecrets project list did not finish within the limit' }",
            )),
            ("89-vault-seed.ps1", (
                "if ($status.timeout) { throw 'vault seed: agentsecrets status did not finish within the limit' }",
            )),
        ):
            t = _text(MODULES / name)
            for needle in needles:
                with self.subTest(module=name, needle=needle):
                    self.assertIn(needle, t)

class VaultCliTreeStopTests(unittest.TestCase):
    """Снятие дерева своего задания исполнением: подменены только cmd-леты Windows.

    Живой Windows у прогона на Linux нет, поэтому снимок процессов, проверка
    живых и taskkill подменяются, а исполняется настоящая функция модуля.
    Сценарии взяты из находок живой пробы третьей стороны (D102).
    """

    SCENE = (
        "$script:log = New-Object System.Collections.ArrayList\n"
        "$script:alive = New-Object System.Collections.ArrayList\n"
        "$script:snapshot = @()\n"
        "function Reset-Scene([int[]]$aliveNow, $procs) {\n"
        "    $script:alive.Clear(); foreach ($a in $aliveNow) { $null = $script:alive.Add($a) }\n"
        "    $script:snapshot = $procs; $script:log.Clear()\n"
        "}\n"
        "function Get-CimInstance { param($ClassName) return $script:snapshot }\n"
        "function Get-Process { [CmdletBinding()] param([int]$Id) if ($script:alive -contains $Id) { [pscustomobject]@{ Id = $Id } } }\n"
        "function taskkill.exe {\n"
        "    param([Parameter(ValueFromRemainingArguments = $true)]$rest)\n"
        "    $i = [array]::IndexOf($rest, '/PID'); $p = 0\n"
        "    if ($i -ge 0 -and $rest.Count -gt $i + 1) { $p = [int]$rest[$i + 1] }\n"
        "    $null = $script:log.Add('KILL ' + $p)\n"
        "    if (-not ($script:alive -contains $p)) { throw ('The process \"' + $p + '\" not found.') }\n"
        "    $null = $script:alive.Remove($p)\n"
        "}\n"
    )

    def test_a_dead_root_still_stops_the_live_child_by_the_saved_pid(self) -> None:
        body = self.SCENE + (
            "Reset-Scene -aliveNow @(101) -procs @("
            "[pscustomobject]@{ ProcessId = 101; ParentProcessId = 100; CreationDate = [datetime]'2027-01-02T10:00:05'; CommandLine = 'node cli.js --key secret' })\n"
            "try {\n"
            "  $tree = Stop-PerplVaultCliProcessTree -Tag 'tagA' -RootPid 100 -RootCreated ([datetime]'2027-01-02T10:00:00')\n"
            "  Write-Output ('TREE=' + (@($tree) -join ','))\n"
            "  Write-Output ('ALIVE=[' + ($script:alive -join ',') + ']')\n"
            "  Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
        )
        out = _run(body)
        self.assertIn("NO-THROW", out, "снятие дерева отказало при мёртвом корне: " + out)
        self.assertIn("TREE=100,101", out, "потомок не найден по запомненному PID корня: " + out)
        self.assertIn("ALIVE=[]", out, "дочерний процесс CLI остался жив: " + out)

    def test_an_empty_tree_is_a_refusal_not_a_success(self) -> None:
        body = self.SCENE + (
            "Reset-Scene -aliveNow @() -procs @()\n"
            "try { $null = Stop-PerplVaultCliProcessTree -Tag 'tagB'; Write-Output 'NO-THROW' }\n"
            "catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
        )
        out = _run(body)
        self.assertIn("CAUGHT", out, "пустое дерево не дало отказа: " + out)
        self.assertIn("its stop is not confirmed", out, out)
        self.assertNotIn("NO-THROW", out, "пустое дерево выдано за успех: " + out)

    def test_a_reused_pid_and_an_older_namesake_are_not_touched(self) -> None:
        # D102, пункт 8: номер умершего корня может достаться чужому процессу.
        # Сверка времени создания отделяет чужих потомков от наших.
        body = self.SCENE + (
            "$t0 = [datetime]'2027-01-02T10:00:00'\n"
            "$t1 = [datetime]'2027-01-02T10:00:05'\n"
            "# Сцена D: под запомненным PID корня теперь чужой процесс.\n"
            "Reset-Scene -aliveNow @(100,101) -procs @("
            "[pscustomobject]@{ ProcessId = 100; ParentProcessId = 4; CreationDate = $t1; CommandLine = 'unrelated.exe /x' },"
            "[pscustomobject]@{ ProcessId = 101; ParentProcessId = 100; CreationDate = $t1; CommandLine = 'unrelated child' })\n"
            "try { $null = Stop-PerplVaultCliProcessTree -Tag 'tagD' -RootPid 100 -RootCreated $t0; Write-Output 'D-NO-THROW' }\n"
            "catch { Write-Output ('D-CAUGHT ' + $_.Exception.Message) }\n"
            "Write-Output ('D-KILL=[' + ($script:log -join ';') + ']')\n"
            "Write-Output ('D-ALIVE=[' + ($script:alive -join ',') + ']')\n"
            "# Сцена E: потомок с совпавшим PPID, но созданный раньше корня.\n"
            "Reset-Scene -aliveNow @(101) -procs @("
            "[pscustomobject]@{ ProcessId = 101; ParentProcessId = 100; CreationDate = ([datetime]'2027-01-02T09:00:00'); CommandLine = 'old.exe' })\n"
            "try { $null = Stop-PerplVaultCliProcessTree -Tag 'tagE' -RootPid 100 -RootCreated $t0; Write-Output 'E-NO-THROW' }\n"
            "catch { Write-Output ('E-CAUGHT ' + $_.Exception.Message) }\n"
            "Write-Output ('E-KILL=[' + ($script:log -join ';') + ']')\n"
            "Write-Output ('E-ALIVE=[' + ($script:alive -join ',') + ']')\n"
        )
        out = _run(body)
        self.assertNotIn("D-NO-THROW", out, "переиспользованный PID принят за свой корень: " + out)
        self.assertIn("D-CAUGHT vault cli: the process of the one-time task was not found, so its stop is not confirmed",
                      out, "ветка переиспользованного PID не дала отказа снятия: " + out)
        self.assertIn("E-CAUGHT vault cli: the process of the one-time task was not found, so its stop is not confirmed",
                      out, "ветка чужого потомка не дала отказа снятия: " + out)
        self.assertIn("D-KILL=[]", out, "чужой процесс завершён по переиспользованному PID: " + out)
        self.assertIn("D-ALIVE=[100,101]", out, "чужой процесс тронут: " + out)
        self.assertNotIn("E-NO-THROW", out, "процесс, созданный раньше корня, принят за потомка: " + out)
        self.assertIn("E-KILL=[]", out, "завершён чужой процесс с совпавшим ParentProcessId: " + out)

    def test_a_late_death_after_the_kill_is_not_a_false_refusal(self) -> None:
        # D105, дефект Б D102: сразу после taskkill процесс ещё виден, и
        # немедленная проверка живых давала ложный отказ «did not stop» при нуле
        # живых через несколько секунд (2 из 3 параллельных прогонов третьей
        # стороны). Здесь смерть опаздывает на несколько опросов: отказа быть не
        # должно, иначе текст теряет настоящую причину таймаута.
        body = (
            "$script:alive = New-Object System.Collections.ArrayList\n"
            "$script:polls = 0\n"
            "$script:snapshot = @([pscustomobject]@{ ProcessId = 100; ParentProcessId = 4; "
            "CreationDate = [datetime]'2027-01-02T10:00:00'; "
            "CommandLine = 'cmd.exe /c ping -n 60 127.0.0.1 > perpl-vault-tagF\\cli.out' })\n"
            "function Get-CimInstance { param($ClassName) return $script:snapshot }\n"
            "function Get-Process { [CmdletBinding()] param([int]$Id)\n"
            "    if (-not ($script:alive -contains $Id)) { return $null }\n"
            "    $script:polls++\n"
            "    if ($script:polls -gt 4) { $null = $script:alive.Remove($Id); return $null }\n"
            "    return [pscustomobject]@{ Id = $Id } }\n"
            "function taskkill.exe { param([Parameter(ValueFromRemainingArguments = $true)]$rest) }\n"
            "$null = $script:alive.Add(100)\n"
            "try {\n"
            "  $tree = Stop-PerplVaultCliProcessTree -Tag 'tagF'\n"
            "  Write-Output ('TREE=' + (@($tree) -join ','))\n"
            "  Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
        )
        out = _run(body)
        self.assertIn("NO-THROW", out, "опоздание смерти процесса дало ложный отказ «did not stop»: " + out)
        self.assertNotIn("did not stop", out, out)
        self.assertIn("TREE=100", out, "дерево своего задания не найдено: " + out)

    def test_a_dead_process_is_not_killed_again_and_the_live_check_decides(self) -> None:
        # Дефект 2: taskkill по уже мёртвому PID под ErrorActionPreference=Stop на
        # PowerShell 5.1 даёт исключение «процесс не найден». Живых процессов ноль,
        # значит и отказа быть не должно: решение принимает проверка живых.
        body = self.SCENE + (
            "Reset-Scene -aliveNow @(100) -procs @("
            "[pscustomobject]@{ ProcessId = 100; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T10:00:00'; CommandLine = 'cmd.exe /c ... > perpl-vault-tagC\\cli.out' },"
            "[pscustomobject]@{ ProcessId = 101; ParentProcessId = 100; CreationDate = [datetime]'2027-01-02T10:00:05'; CommandLine = 'node cli.js --key secret' })\n"
            "try {\n"
            "  $tree = Stop-PerplVaultCliProcessTree -Tag 'tagC' -RootPid 100\n"
            "  Write-Output ('KILL=[' + ($script:log -join ';') + ']')\n"
            "  Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
        )
        out = _run(body)
        self.assertIn("NO-THROW", out, "ложный отказ по мёртвому PID: " + out)
        self.assertNotIn("CAUGHT", out, out)
        self.assertIn("KILL=[KILL 100]", out, "завершённый PID снова отправлен в taskkill: " + out)

def _vault_cli_windows_stage(tmp: Path) -> str:
    """Сцена исполнения настоящего Invoke-PerplVaultCli: подменены только вызовы Windows.

    Живого Windows на Linux нет, поэтому планировщик, снимок процессов, проверка
    живых и taskkill подменены функциями того же модуля, а сама функция
    вызывается настоящая. Метка прогона заранее неизвестна: она снимается с
    имени задания при регистрации, иначе подменённый снимок процессов не смог бы
    её нести и поиск дерева по метке ничего бы не находил.
    """
    return (
        "$mod = @(Get-Module | Where-Object { $_.Path -eq '" + str(COMMON) + "' })[0]\n"
        "$env:SystemRoot = '" + str(tmp / "fake") + "'\n"
        "& $mod {\n"
        "    $script:log = New-Object System.Collections.ArrayList\n"
        "    $script:tag = ''\n"
        "    $script:scans = 0\n"
        "    $script:alive = New-Object System.Collections.ArrayList\n"
        "    function script:Note([string]$s) { $null = $script:log.Add($s) }\n"
        "    function script:Invoke-PerplProcess { param($FilePath, $Arguments, $WorkingDirectory, $TimeoutSec) Note 'ACL'; return @{ code = 0 } }\n"
        "    function script:New-ScheduledTaskSettingsSet { param([switch]$AllowStartIfOnBatteries, [switch]$DontStopIfGoingOnBatteries, $ExecutionTimeLimit) return [pscustomobject]@{} }\n"
        "    function script:New-ScheduledTaskAction { param($Execute, $Argument) return [pscustomobject]@{ Execute = $Execute } }\n"
        "    function script:Register-ScheduledTask { param($TaskName, $Action, $Settings, $User, $Password, [switch]$Force)\n"
        "        $script:tag = ($TaskName -replace '^perpl-vault-cli-', ''); Note 'REGISTER' }\n"
        "    function script:Start-ScheduledTask { param($TaskName) Note 'START' }\n"
        "    function script:Stop-ScheduledTask { [CmdletBinding()] param($TaskName) Note 'STOP-TASK' }\n"
        "    function script:Unregister-ScheduledTask { [CmdletBinding(SupportsShouldProcess = $true)] param($TaskName) Note 'UNREGISTER' }\n"
        "    function script:Get-ScheduledTask { [CmdletBinding()] param($TaskName)\n"
        "        if ($env:PERPL_SCENE -in @('reused-pid-finish', 'image-only-finish')) { return [pscustomobject]@{ State = 'Ready' } }\n"
        "        return [pscustomobject]@{ State = 'Running' } }\n"
        "    function script:Get-ScheduledTaskInfo { [CmdletBinding()] param($TaskName)\n"
        "        if ($env:PERPL_SCENE -in @('reused-pid-finish', 'image-only-finish')) { Note 'POLL'; return [pscustomobject]@{ LastRunTime = (Get-Date); LastTaskResult = 0 } }\n"
        "        Note 'POLL'; return [pscustomobject]@{ LastRunTime = $null; LastTaskResult = 0 } }\n"
        "    function script:Get-CimInstance { [CmdletBinding()] param($ClassName)\n"
        "        $script:scans++\n"
        "        Note ('SCAN ' + $script:scans)\n"
        "        if (-not $script:tag) { return @() }\n"
        "        $root = [pscustomobject]@{ ProcessId = 500; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T10:00:00';"
        " CommandLine = ('cmd.exe /c node cli.js > perpl-vault-' + $script:tag + '\\cli.out') }\n"
        "        $child = [pscustomobject]@{ ProcessId = 501; ParentProcessId = 500; CreationDate = [datetime]'2027-01-02T10:00:01';"
        " CommandLine = 'node cli.js --key secret' }\n"
        "        if ($env:PERPL_SCENE -like 'image-only*') {\n"
        "            if ($script:scans -eq 1) { return @() }\n"
        "            return @([pscustomobject]@{ ProcessId = 600; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T10:00:00';"
        " CommandLine = 'agentsecrets.exe --key secret'; ExecutablePath = $env:PERPL_CLI_PATH })\n"
        "        }\n"
        "        if ($env:PERPL_SCENE -eq 'root-dies' -and $script:scans -gt 1) { return @($child) }\n"
        "        if ($env:PERPL_SCENE -like 'reused-pid*' -and $script:scans -gt 1) {\n"
        "            $foreign = [pscustomobject]@{ ProcessId = 500; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T10:05:00'; CommandLine = 'unrelated.exe /x' }\n"
        "            $foreignChild = [pscustomobject]@{ ProcessId = 502; ParentProcessId = 500; CreationDate = [datetime]'2027-01-02T10:06:00'; CommandLine = 'unrelated child' }\n"
        "            return @($foreign, $child, $foreignChild)\n"
        "        }\n"
        "        return @($root, $child)\n"
        "    }\n"
        "    function script:Get-Process { [CmdletBinding()] param([int]$Id)\n"
        "        if ($script:alive -contains $Id) { return [pscustomobject]@{ Id = $Id } } return $null }\n"
        "    function script:taskkill.exe { param([Parameter(ValueFromRemainingArguments = $true)]$rest)\n"
        "        $i = [array]::IndexOf($rest, '/PID'); $p = [int]$rest[$i + 1]\n"
        "        Note ('KILL ' + $p)\n"
        "        $null = $script:alive.Remove($p)\n"
        "    }\n"
    )


def _calls(out: str) -> list[str]:
    line = [ln for ln in out.splitlines() if ln.startswith("LOG=")][0]
    return line[len("LOG="):].split(";")


class VaultCliTimeoutOrderTests(unittest.TestCase):
    """Ж5: дерево процессов снимается ДО остановки задания — порядок виден по вызовам.

    Настоящая функция модуля исполняется на Linux: подменены только cmd-леты
    Windows. При таймауте cmd.exe с CLI ещё живы, поэтому дерево привязывается по
    метке прогона и запомненному PID корня. Если остановить задание первым,
    останется живой CLI со значением ключа в аргументах и без метки, по которой
    его можно найти: порядок вызовов и есть предмет проверки.
    """

    def test_the_tree_is_stopped_before_the_task_is_stopped(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "root").mkdir()
        (tmp / "work").mkdir()
        (tmp / "cli.js").write_text("", encoding="utf-8")
        body = _vault_cli_windows_stage(tmp) + (
            "    $null = $script:alive.Add(500)\n"
            "    $null = $script:alive.Add(501)\n"
            "    try {\n"
            "        $out = Invoke-PerplVaultCli -Root '" + str(tmp / "root") + "' -CliPath '" + str(tmp / "cli.js") + "'"
            " -Arguments @('status') -WorkingDirectory '" + str(tmp / "work") + "' -Profile '" + str(tmp / "prof") + "'"
            " -Account 'probe' -Password (ConvertTo-SecureString 'x' -AsPlainText -Force) -TimeoutSec 1\n"
            "        Write-Output ('TIMEOUT=' + [string]$out.timeout)\n"
            "    } catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "    Write-Output ('ALIVE=[' + ($script:alive -join ',') + ']')\n"
            "    Write-Output ('LOG=' + ($script:log -join ';'))\n"
            "}\n"
        )
        out = _run(body)
        self.assertNotIn("CAUGHT", out, out)
        self.assertIn("TIMEOUT=True", out, "таймаут не сработал, порядок снятия не проверен: " + out)
        self.assertIn("ALIVE=[]", out, "процессы своего задания остались живы после снятия: " + out)
        calls = _calls(out)
        self.assertIn("KILL 501", calls, "потомок CLI не снят по дереву задания: " + str(calls))
        self.assertIn("STOP-TASK", calls, "задание не остановлено после снятия дерева: " + str(calls))
        self.assertLess(
            calls.index("KILL 501"), calls.index("STOP-TASK"),
            "дерево снято после остановки задания, а не до неё: " + str(calls),
        )
        self.assertLess(
            calls.index("KILL 500"), calls.index("STOP-TASK"),
            "корень cmd.exe снят после остановки задания: " + str(calls),
        )


class VaultCliRootPidTests(unittest.TestCase):
    """Ж6: PID корня запоминается со старта и потом используется.

    cmd.exe умирает раньше таймаута: метки прогона в снимке процессов больше нет,
    и найти живой CLI можно только по цепочке ParentProcessId от запомненного PID
    корня. Проверяются две вещи сразу: снимок берётся сразу после старта задания
    (до первого опроса планировщика), и снятие дерева этим PID пользуется.
    """

    def test_the_root_pid_is_taken_right_after_the_start_and_used_at_the_timeout(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "root").mkdir()
        (tmp / "work").mkdir()
        (tmp / "cli.js").write_text("", encoding="utf-8")
        body = _vault_cli_windows_stage(tmp) + (
            "    $env:PERPL_SCENE = 'root-dies'\n"
            "    $null = $script:alive.Add(501)\n"
            "    try {\n"
            "        $out = Invoke-PerplVaultCli -Root '" + str(tmp / "root") + "' -CliPath '" + str(tmp / "cli.js") + "'"
            " -Arguments @('status') -WorkingDirectory '" + str(tmp / "work") + "' -Profile '" + str(tmp / "prof") + "'"
            " -Account 'probe' -Password (ConvertTo-SecureString 'x' -AsPlainText -Force) -TimeoutSec 1\n"
            "        Write-Output ('TIMEOUT=' + [string]$out.timeout)\n"
            "    } catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "    Write-Output ('ALIVE=[' + ($script:alive -join ',') + ']')\n"
            "    Write-Output ('LOG=' + ($script:log -join ';'))\n"
            "}\n"
        )
        out = _run(body)
        self.assertNotIn("CAUGHT", out, out)
        self.assertIn("TIMEOUT=True", out, "таймаут не сработал, снятие дерева не проверено: " + out)
        calls = _calls(out)
        self.assertLess(
            calls.index("START"), calls.index("SCAN 1"),
            "снимок процессов не взят после старта задания: " + str(calls),
        )
        self.assertLess(
            calls.index("SCAN 1"), calls.index("POLL"),
            "PID корня искали не сразу после старта, а позже: " + str(calls),
        )
        self.assertIn("KILL 501", calls, "живой CLI не найден по запомненному PID корня: " + str(calls))
        self.assertNotIn("KILL 500", calls, "снят номер, под которым корня уже нет: " + str(calls))
        self.assertIn("ALIVE=[]", out, "потомок CLI остался жив после снятия дерева: " + out)


class VaultCliReusedPidTests(unittest.TestCase):
    """О5 (D114): переиспользованный PID мёртвого корня — живой потомок CLI снимается.

    Живой прогон на чистом продукте (D113) показал дефект: когда номер мёртвого
    корня достался чужому процессу, ветка повторного использования не брала
    цепочку вовсе, поиск по метке при мёртвом cmd.exe ничего не находил, и CLI с
    ключом в аргументах оставался жить, а отказ ложно сообщал «процесс не найден».
    Правка D114 берёт потомков запомненного PID, созданных не раньше нашего корня
    и строго до рождения чужого процесса; глубже по дереву верхней границы нет,
    потому что потомки наших детей, созданные позже, — наши. Чужой процесс и его
    потомки не трогаются. Проверяются оба пути вызова: снятие по таймауту
    (отказная ветка) и обычное завершение задания (-AllowEmpty).
    """

    def test_a_live_child_of_the_recycled_pid_is_stopped_and_foreign_processes_are_not(self) -> None:
        # Сцена живой пробы D113: корень 100 умер, его номер достался чужому
        # процессу в 10:05:00; наш CLI 101 создан в 10:00:05, наш внук 103 — в
        # 10:10:00; ребёнок чужого 102 создан после чужого.
        body = VaultCliTreeStopTests.SCENE + (
            "$t0 = [datetime]'2027-01-02T10:00:00'\n"
            "Reset-Scene -aliveNow @(100,101,102,103) -procs @(\n"
            "[pscustomobject]@{ ProcessId = 100; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T10:05:00'; CommandLine = 'unrelated.exe /x' },\n"
            "[pscustomobject]@{ ProcessId = 101; ParentProcessId = 100; CreationDate = [datetime]'2027-01-02T10:00:05'; CommandLine = 'node cli.js --key secret' },\n"
            "[pscustomobject]@{ ProcessId = 102; ParentProcessId = 100; CreationDate = [datetime]'2027-01-02T10:06:00'; CommandLine = 'unrelated child' },\n"
            "[pscustomobject]@{ ProcessId = 103; ParentProcessId = 101; CreationDate = [datetime]'2027-01-02T10:10:00'; CommandLine = 'node helper.js' })\n"
            "try {\n"
            "  $tree = Stop-PerplVaultCliProcessTree -Tag 'tagG' -RootPid 100 -RootCreated $t0\n"
            "  Write-Output ('TREE=' + (@($tree) -join ','))\n"
            "  Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "Write-Output ('KILL=[' + ($script:log -join ';') + ']')\n"
            "Write-Output ('ALIVE=[' + ($script:alive -join ',') + ']')\n"
        )
        out = _run(body)
        self.assertIn("NO-THROW", out, "живой потомок переиспользованного PID не снят: " + out)
        self.assertIn("TREE=101,103", out, "в дерево взяты не наши процессы: " + out)
        self.assertIn("KILL=[KILL 101;KILL 103]", out, "сняты не те процессы: " + out)
        self.assertIn("ALIVE=[100,102]", out, "чужой процесс или его потомок тронуты: " + out)

    def test_the_normal_completion_switch_takes_the_same_live_child(self) -> None:
        # Тот же сбор на пути обычного завершения задания: -AllowEmpty не отменяет
        # снятие нашего живого потомка, он разрешает только пустое дерево.
        body = VaultCliTreeStopTests.SCENE + (
            "$t0 = [datetime]'2027-01-02T10:00:00'\n"
            "Reset-Scene -aliveNow @(100,101,102,103) -procs @(\n"
            "[pscustomobject]@{ ProcessId = 100; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T10:05:00'; CommandLine = 'unrelated.exe /x' },\n"
            "[pscustomobject]@{ ProcessId = 101; ParentProcessId = 100; CreationDate = [datetime]'2027-01-02T10:00:05'; CommandLine = 'node cli.js --key secret' },\n"
            "[pscustomobject]@{ ProcessId = 102; ParentProcessId = 100; CreationDate = [datetime]'2027-01-02T10:06:00'; CommandLine = 'unrelated child' },\n"
            "[pscustomobject]@{ ProcessId = 103; ParentProcessId = 101; CreationDate = [datetime]'2027-01-02T10:10:00'; CommandLine = 'node helper.js' })\n"
            "try {\n"
            "  $tree = Stop-PerplVaultCliProcessTree -Tag 'tagH' -RootPid 100 -RootCreated $t0 -AllowEmpty\n"
            "  Write-Output ('TREE=' + (@($tree) -join ','))\n"
            "  Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "Write-Output ('KILL=[' + ($script:log -join ';') + ']')\n"
            "Write-Output ('ALIVE=[' + ($script:alive -join ',') + ']')\n"
        )
        out = _run(body)
        self.assertIn("NO-THROW", out, "путь -AllowEmpty отказал на своём живом потомке: " + out)
        self.assertIn("TREE=101,103", out, "на пути -AllowEmpty взяты не наши процессы: " + out)
        self.assertIn("KILL=[KILL 101;KILL 103]", out, "на пути -AllowEmpty сняты не те процессы: " + out)
        self.assertIn("ALIVE=[100,102]", out, "на пути -AllowEmpty тронут чужой процесс: " + out)

    def test_an_empty_tree_on_the_normal_completion_path_leaves_the_namesake_alone(self) -> None:
        # Чужой процесс и его ребёнок остались одни: брать нечего, дерево пустое,
        # и -AllowEmpty возвращает пусто без единого снятия.
        body = VaultCliTreeStopTests.SCENE + (
            "$t0 = [datetime]'2027-01-02T10:00:00'\n"
            "Reset-Scene -aliveNow @(100,102) -procs @(\n"
            "[pscustomobject]@{ ProcessId = 100; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T10:05:00'; CommandLine = 'unrelated.exe /x' },\n"
            "[pscustomobject]@{ ProcessId = 102; ParentProcessId = 100; CreationDate = [datetime]'2027-01-02T10:06:00'; CommandLine = 'unrelated child' })\n"
            "try {\n"
            "  $tree = Stop-PerplVaultCliProcessTree -Tag 'tagI' -RootPid 100 -RootCreated $t0 -AllowEmpty\n"
            "  Write-Output ('TREE=[' + (@($tree) -join ',') + ']')\n"
            "  Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "Write-Output ('KILL=[' + ($script:log -join ';') + ']')\n"
            "Write-Output ('ALIVE=[' + ($script:alive -join ',') + ']')\n"
        )
        out = _run(body)
        self.assertIn("NO-THROW", out, "пустое дерево отказало на пути -AllowEmpty: " + out)
        self.assertIn("TREE=[]", out, "чужой процесс взят в дерево: " + out)
        self.assertIn("KILL=[]", out, "чужой процесс снят: " + out)
        self.assertIn("ALIVE=[100,102]", out, "чужой процесс или его потомок тронуты: " + out)

    def test_the_timeout_path_stops_the_live_child_of_the_recycled_pid(self) -> None:
        # Путь снятия по таймауту: настоящая Invoke-PerplVaultCli, подменены только
        # вызовы Windows. Снимок после старта даёт наш корень 500 с меткой, дальше
        # под тем же номером чужой процесс: наш CLI 501 должен быть снят, чужие
        # 500 и 502 — нет.
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "root").mkdir()
        (tmp / "work").mkdir()
        (tmp / "cli.js").write_text("", encoding="utf-8")
        body = _vault_cli_windows_stage(tmp) + (
            "    $env:PERPL_SCENE = 'reused-pid'\n"
            "    $null = $script:alive.Add(501)\n"
            "    $null = $script:alive.Add(500)\n"
            "    $null = $script:alive.Add(502)\n"
            "    try {\n"
            "        $out = Invoke-PerplVaultCli -Root '" + str(tmp / "root") + "' -CliPath '" + str(tmp / "cli.js") + "'"
            " -Arguments @('status') -WorkingDirectory '" + str(tmp / "work") + "' -Profile '" + str(tmp / "prof") + "'"
            " -Account 'probe' -Password (ConvertTo-SecureString 'x' -AsPlainText -Force) -TimeoutSec 1\n"
            "        Write-Output ('TIMEOUT=' + [string]$out.timeout)\n"
            "    } catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "    Write-Output ('ALIVE=[' + ($script:alive -join ',') + ']')\n"
            "    Write-Output ('LOG=' + ($script:log -join ';'))\n"
            "}\n"
        )
        out = _run(body)
        self.assertNotIn("CAUGHT", out, out)
        self.assertIn("TIMEOUT=True", out, "таймаут не сработал, снятие не проверено: " + out)
        calls = _calls(out)
        self.assertIn("KILL 501", calls, "живой CLI переиспользованного PID не снят: " + str(calls))
        self.assertNotIn("KILL 500", calls, "снят чужой процесс под переиспользованным PID: " + str(calls))
        self.assertNotIn("KILL 502", calls, "снят потомок чужого процесса: " + str(calls))
        self.assertIn("ALIVE=[500,502]", out, "чужой процесс или его потомок тронуты: " + out)

    def test_the_normal_completion_path_stops_the_live_child_of_the_recycled_pid(self) -> None:
        # Путь обычного завершения задания: потомки сохранённого корня проверяются
        # с -AllowEmpty, наш живой CLI снимается, и прогон отказывает, потому что
        # код возврата задания не доказывает, что CLI закончил.
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "root").mkdir()
        (tmp / "work").mkdir()
        (tmp / "cli.js").write_text("", encoding="utf-8")
        body = _vault_cli_windows_stage(tmp) + (
            "    $env:PERPL_SCENE = 'reused-pid-finish'\n"
            "    $null = $script:alive.Add(501)\n"
            "    $null = $script:alive.Add(500)\n"
            "    $null = $script:alive.Add(502)\n"
            "    try {\n"
            "        $out = Invoke-PerplVaultCli -Root '" + str(tmp / "root") + "' -CliPath '" + str(tmp / "cli.js") + "'"
            " -Arguments @('status') -WorkingDirectory '" + str(tmp / "work") + "' -Profile '" + str(tmp / "prof") + "'"
            " -Account 'probe' -Password (ConvertTo-SecureString 'x' -AsPlainText -Force) -TimeoutSec 60\n"
            "        Write-Output ('TIMEOUT=' + [string]$out.timeout)\n"
            "    } catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "    Write-Output ('ALIVE=[' + ($script:alive -join ',') + ']')\n"
            "    Write-Output ('LOG=' + ($script:log -join ';'))\n"
            "}\n"
        )
        out = _run(body)
        self.assertIn("CAUGHT vault cli: the one-time task finished, but its process tree was still alive and was stopped (pids: 501)",
                      out, "живой потомок после обычного завершения не дал отказа: " + out)
        calls = _calls(out)
        self.assertIn("KILL 501", calls, "живой CLI переиспользованного PID не снят: " + str(calls))
        self.assertNotIn("KILL 500", calls, "снят чужой процесс под переиспользованным PID: " + str(calls))
        self.assertNotIn("KILL 502", calls, "снят потомок чужого процесса: " + str(calls))
        self.assertIn("ALIVE=[500,502]", out, "чужой процесс или его потомок тронуты: " + out)


class VaultCliImagePathFallbackTests(unittest.TestCase):
    """Вариант C аудитора в Ж14 (D114): запасной поиск по точному пути образа CLI.

    PID корня сохраняется не всегда: он ищется не дольше 2 секунд и только пока
    задание Running или Queued. Если номер не пойман, а cmd.exe умер отдельно от
    CLI, ни по PID, ни по метке дерево не собрать — метка есть только у cmd.exe.
    Тогда включается запасной поиск по точному равенству пути образа CLI, который
    передают вызывающие. По имени образа убивать нельзя: рядом работают службы
    хранилища с тем же именем, поэтому чужой путь, копия CLI в профиле службы и
    cmd.exe чужого задания не трогаются. Пустое дерево после запасного поиска
    остаётся нормой обычного завершения и отказом на пути таймаута.
    """

    CLI = "C:\\Perpl_onprem\\bin\\agentsecrets.exe_3.4.0"

    def test_a_live_cli_found_by_the_exact_image_path_is_stopped(self) -> None:
        # PID не пойман: в снимке только CLI, метки прогона нет ни у кого.
        body = VaultCliTreeStopTests.SCENE + (
            "Reset-Scene -aliveNow @(300) -procs @(\n"
            "[pscustomobject]@{ ProcessId = 300; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T10:00:00';"
            " CommandLine = 'agentsecrets.exe --key secret'; ExecutablePath = 'C:\\Perpl_onprem\\bin\\agentsecrets.exe_3.4.0' })\n"
            "try {\n"
            "  $tree = Stop-PerplVaultCliProcessTree -Tag 'tagJ' -CliImagePath 'C:\\Perpl_onprem\\bin\\agentsecrets.exe_3.4.0'\n"
            "  Write-Output ('TREE=' + (@($tree) -join ','))\n"
            "  Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "Write-Output ('KILL=[' + ($script:log -join ';') + ']')\n"
            "Write-Output ('ALIVE=[' + ($script:alive -join ',') + ']')\n"
        )
        out = _run(body)
        self.assertIn("NO-THROW", out, "живой CLI по точному пути образа не снят: " + out)
        self.assertIn("TREE=300", out, "дерево собрано не по пути образа: " + out)
        self.assertIn("KILL=[KILL 300]", out, "снят не тот процесс: " + out)
        self.assertIn("ALIVE=[]", out, "живой CLI остался жив: " + out)

    def test_services_and_other_paths_are_not_touched_by_the_image_search(self) -> None:
        # Службы стека, копия CLI в профиле службы и cmd.exe чужого задания лежат
        # рядом и должны остаться живы: запасной поиск берёт только точный путь.
        body = VaultCliTreeStopTests.SCENE + (
            "Reset-Scene -aliveNow @(300,401,402,403,404,405,406,407,408) -procs @(\n"
            "[pscustomobject]@{ ProcessId = 300; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T10:00:00';"
            " CommandLine = 'agentsecrets.exe --key secret'; ExecutablePath = 'C:\\Perpl_onprem\\bin\\agentsecrets.exe_3.4.0' },\n"
            "[pscustomobject]@{ ProcessId = 401; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T09:00:00';"
            " CommandLine = 'uvicorn agentsecrets_server'; ExecutablePath = 'C:\\Perpl_onprem\\releases\\as-venv\\Scripts\\uvicorn.exe' },\n"
            "[pscustomobject]@{ ProcessId = 402; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T09:00:00';"
            " CommandLine = 'keychain-auth.exe'; ExecutablePath = 'C:\\Perpl_onprem\\bin\\keychain-auth.exe' },\n"
            "[pscustomobject]@{ ProcessId = 403; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T09:00:00';"
            " CommandLine = 'opaque-sidecar.exe'; ExecutablePath = 'C:\\Perpl_onprem\\bin\\opaque-sidecar.exe' },\n"
            "[pscustomobject]@{ ProcessId = 404; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T09:00:00';"
            " CommandLine = 'node server.js'; ExecutablePath = 'C:\\Perpl_onprem\\releases\\node\\node-v22.24.0-win-x64\\node.exe' },\n"
            "[pscustomobject]@{ ProcessId = 405; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T09:00:00';"
            " CommandLine = 'pg_ctl.exe runservice'; ExecutablePath = 'C:\\Perpl_onprem\\releases\\pgsql\\bin\\pg_ctl.exe' },\n"
            "[pscustomobject]@{ ProcessId = 406; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T09:00:00';"
            " CommandLine = 'ngrok.exe service run'; ExecutablePath = 'C:\\Perpl_onprem\\releases\\ngrok\\ngrok.exe' },\n"
            "[pscustomobject]@{ ProcessId = 407; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T09:00:00';"
            " CommandLine = 'agentsecrets.exe status'; ExecutablePath = 'C:\\Users\\pplx_svc\\.agentsecrets\\bin\\agentsecrets.exe_3.4.0' },\n"
            "[pscustomobject]@{ ProcessId = 408; ParentProcessId = 4; CreationDate = [datetime]'2027-01-02T09:00:00';"
            " CommandLine = 'cmd.exe /c node cli.js > perpl-vault-other\\cli.out'; ExecutablePath = 'C:\\Windows\\System32\\cmd.exe' })\n"
            "try {\n"
            "  $tree = Stop-PerplVaultCliProcessTree -Tag 'tagK' -CliImagePath 'C:\\Perpl_onprem\\bin\\agentsecrets.exe_3.4.0'\n"
            "  Write-Output ('TREE=' + (@($tree) -join ','))\n"
            "  Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "Write-Output ('KILL=[' + ($script:log -join ';') + ']')\n"
            "Write-Output ('ALIVE=[' + ($script:alive -join ',') + ']')\n"
        )
        out = _run(body)
        self.assertIn("NO-THROW", out, "снятие отказало при живом CLI по точному пути: " + out)
        self.assertIn("TREE=300", out, "в дерево взяты чужие пути: " + out)
        self.assertIn("KILL=[KILL 300]", out, "снят процесс с чужим путём образа: " + out)
        self.assertIn("ALIVE=[401,402,403,404,405,406,407,408]", out, "службы или чужой путь тронуты: " + out)

    def test_no_cli_behind_the_image_path_keeps_the_empty_tree_contract(self) -> None:
        # PID не пойман и CLI нет: пустое дерево — отказ на пути таймаута и норма
        # на пути обычного завершения.
        body = VaultCliTreeStopTests.SCENE + (
            "Reset-Scene -aliveNow @() -procs @()\n"
            "try { $null = Stop-PerplVaultCliProcessTree -Tag 'tagL' -CliImagePath 'C:\\Perpl_onprem\\bin\\agentsecrets.exe_3.4.0'"
            "; Write-Output 'T-NO-THROW' }\n"
            "catch { Write-Output ('T-CAUGHT ' + $_.Exception.Message) }\n"
            "try {\n"
            "  $tree = Stop-PerplVaultCliProcessTree -Tag 'tagL' -CliImagePath 'C:\\Perpl_onprem\\bin\\agentsecrets.exe_3.4.0' -AllowEmpty\n"
            "  Write-Output ('A-TREE=[' + (@($tree) -join ',') + ']')\n"
            "  Write-Output 'A-NO-THROW'\n"
            "} catch { Write-Output ('A-CAUGHT ' + $_.Exception.Message) }\n"
        )
        out = _run(body)
        self.assertIn("T-CAUGHT vault cli: the process of the one-time task was not found, so its stop is not confirmed",
                      out, "пустое дерево на пути таймаута не дало отказа: " + out)
        self.assertIn("A-TREE=[]", out, "пустое дерево на пути -AllowEmpty взяло лишнее: " + out)
        self.assertIn("A-NO-THROW", out, "пустое дерево на пути -AllowEmpty отказало: " + out)

    def test_the_timeout_path_stops_the_cli_found_by_the_exact_image_path(self) -> None:
        # Настоящая Invoke-PerplVaultCli: PID корня не пойман (снимок после старта
        # пуст), живой CLI виден только по точному пути образа.
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "root").mkdir()
        (tmp / "work").mkdir()
        (tmp / "cli.js").write_text("", encoding="utf-8")
        body = _vault_cli_windows_stage(tmp) + (
            "    $env:PERPL_SCENE = 'image-only'\n"
            "    $env:PERPL_CLI_PATH = '" + str(tmp / "cli.js") + "'\n"
            "    $null = $script:alive.Add(600)\n"
            "    try {\n"
            "        $out = Invoke-PerplVaultCli -Root '" + str(tmp / "root") + "' -CliPath '" + str(tmp / "cli.js") + "'"
            " -Arguments @('status') -WorkingDirectory '" + str(tmp / "work") + "' -Profile '" + str(tmp / "prof") + "'"
            " -Account 'probe' -Password (ConvertTo-SecureString 'x' -AsPlainText -Force) -TimeoutSec 1\n"
            "        Write-Output ('TIMEOUT=' + [string]$out.timeout)\n"
            "    } catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "    Write-Output ('ALIVE=[' + ($script:alive -join ',') + ']')\n"
            "    Write-Output ('LOG=' + ($script:log -join ';'))\n"
            "}\n"
        )
        out = _run(body)
        self.assertNotIn("CAUGHT", out, out)
        self.assertIn("TIMEOUT=True", out, "таймаут не сработал, снятие не проверено: " + out)
        calls = _calls(out)
        self.assertIn("KILL 600", calls, "живой CLI по точному пути образа не снят: " + str(calls))
        self.assertIn("ALIVE=[]", out, "живой CLI остался жив после снятия: " + out)

    def test_the_normal_completion_path_stops_the_cli_found_by_the_exact_image_path(self) -> None:
        # Тот же запасной поиск на пути обычного завершения задания: наш живой CLI
        # снимается, и прогон отказывает, потому что код возврата задания не
        # доказывает, что CLI закончил.
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "root").mkdir()
        (tmp / "work").mkdir()
        (tmp / "cli.js").write_text("", encoding="utf-8")
        body = _vault_cli_windows_stage(tmp) + (
            "    $env:PERPL_SCENE = 'image-only-finish'\n"
            "    $env:PERPL_CLI_PATH = '" + str(tmp / "cli.js") + "'\n"
            "    $null = $script:alive.Add(600)\n"
            "    try {\n"
            "        $out = Invoke-PerplVaultCli -Root '" + str(tmp / "root") + "' -CliPath '" + str(tmp / "cli.js") + "'"
            " -Arguments @('status') -WorkingDirectory '" + str(tmp / "work") + "' -Profile '" + str(tmp / "prof") + "'"
            " -Account 'probe' -Password (ConvertTo-SecureString 'x' -AsPlainText -Force) -TimeoutSec 60\n"
            "        Write-Output ('TIMEOUT=' + [string]$out.timeout)\n"
            "    } catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "    Write-Output ('ALIVE=[' + ($script:alive -join ',') + ']')\n"
            "    Write-Output ('LOG=' + ($script:log -join ';'))\n"
            "}\n"
        )
        out = _run(body)
        self.assertIn("CAUGHT vault cli: the one-time task finished, but its process tree was still alive and was stopped (pids: 600)",
                      out, "живой CLI после обычного завершения не дал отказа: " + out)
        calls = _calls(out)
        self.assertIn("KILL 600", calls, "живой CLI по точному пути образа не снят: " + str(calls))
        self.assertIn("ALIVE=[]", out, "живой CLI остался жив после снятия: " + out)


if __name__ == "__main__":
    unittest.main()
