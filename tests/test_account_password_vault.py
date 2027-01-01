"""Пароль учётки, созданный заново, обязан попадать в хранилище узла (дефект D57).

Возобновление установки после обрыва между шагами 01 и 07 теряло пароль perpl_svc:
реестр паролей учёток живёт только в памяти процесса (common.psm1), новый процесс
пропускает шаг 01 по журналу, шаг 07 переносил в хранилище только известные пароли и
молча пропускал остальные, а приёмка 8.2 читает PERPL_SVC_PASSWORD из хранилища.
Итог — стабильно красная приёмка, которую не лечат ни вход владельца, ни повторный
запуск (шаг 07 уже ok и пропускается).

Утверждения этих тестов: пароль пишется в хранилище в момент создания (единый
писатель Set-PerplAccountPassword), чтение знает два источника — память прогона и
хранилище, поэтому возобновление не ротирует пароль учётки, под которой работают
службы; список служебных учёток и имён их секретов задан один раз в common.psm1 и
им пользуются шаг 01 и шаг 07; шаг 07 отказывает с именем учётки, если пароль
неизвестен, вместо тихого пропуска.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / "installer" / "fok" / "common.psm1"
MODULES = ROOT / "installer" / "fok" / "modules"


def _module_text(name: str) -> str:
    return (MODULES / name).read_text(encoding="utf-8-sig")


def _pwsh() -> str | None:
    """Путь к PowerShell 7, если он есть в окружении прогона тестов."""
    import shutil

    found = shutil.which("pwsh")
    if found:
        return found
    fallback = Path("/tmp/pwsh/pwsh")
    return str(fallback) if fallback.exists() else None


def _common_function(name: str) -> str:
    """Текст одной функции из common.psm1 до начала следующей."""
    text = COMMON.read_text(encoding="utf-8-sig")
    declaration = "function " + name + " {"
    assert declaration in text, "нет функции " + name
    start = text.index(declaration)
    rest = text[start + 1 :]
    return text[start : start + 1 + rest.index("\nfunction ")]


# Функции реестра паролей и хранилища, которые участвуют в живых проверках.
_SLICED = (
    "Get-PerplAccountSecretMap",
    "Get-PerplAccountSecretName",
    "Get-PerplAccountSecretPath",
    "Write-PerplAccountSecret",
    "Read-PerplAccountSecret",
    "Set-PerplAccountPassword",
    "Get-PerplKnownAccountPassword",
    "Get-PerplAccountPassword",
)


def _harness(body: str, root: Path, *, services: int = 0) -> str:
    """Скрипт проверки: настоящие функции common.psm1 и заглушки только на границе.

    DPAPI на прогоне в POSIX физически нет, поэтому пара преобразований блоба
    заменена обратимой заглушкой: проверяется логика «создал -> положил в
    хранилище -> новый процесс прочитал», а не сама криптография. Формат блоба
    (DPAPI CurrentUser, base64) утверждается структурно.
    """
    sliced = "\n".join(_common_function(name) for name in _SLICED)
    return (
        "$ErrorActionPreference = 'Stop'\n"
        "$script:Root = '" + str(root).replace("'", "''") + "'\n"
        "$script:PerplAccounts = @{}\n"
        "$script:Rotations = 0\n"
        "$script:ServiceHits = " + str(services) + "\n"
        "function ConvertTo-PerplAccountSecretBlob { param([string]$Value) "
        "return [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes('B' + $Value)) }\n"
        "function ConvertFrom-PerplAccountSecretBlob { param([string]$Base64) "
        "$t = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($Base64)); return $t.Substring(1) }\n"
        "function Get-CimInstance { [CmdletBinding()] param($ClassName, $Filter) "
        "if ($script:ServiceHits -gt 0) { return @([pscustomobject]@{ Name = 'perpl-vault' }) }; return @() }\n"
        "function Set-LocalUser { [CmdletBinding()] param($Name, $Password) "
        "$script:Rotations = $script:Rotations + 1; $global:RotatedName = $Name }\n"
        + sliced
        + "\n"
        + body
    )


def _run_ps(source: str) -> str:
    pwsh = _pwsh()
    if not pwsh:
        raise unittest.SkipTest("pwsh не найден в окружении")
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "harness.ps1"
        script.write_text(source, encoding="utf-8-sig")
        done = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
            capture_output=True,
            text=True,
            timeout=180,
        )
        return done.stdout + done.stderr


class AccountPasswordVaultSourceTests(unittest.TestCase):
    """Структура: единый список учёток, запись пароля в хранилище, отказ шага 07."""

    def test_common_owns_the_single_account_map(self) -> None:
        text = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Get-PerplAccountSecretMap {", text)
        block = _common_function("Get-PerplAccountSecretMap")
        for account, secret in (
            ("perpl_eng", "PERPL_ENG_PASSWORD"),
            ("perpl_svc", "PERPL_SVC_PASSWORD"),
            ("pplx_svc", "PPLX_SVC_PASSWORD"),
        ):
            self.assertIn("'" + account + "'", block)
            self.assertIn("'" + secret + "'", block)

    def test_accounts_step_takes_its_list_from_common(self) -> None:
        t = _module_text("01-accounts.ps1")
        self.assertIn("$accounts = @((Get-PerplAccountSecretMap).Keys)", t)
        self.assertNotIn("$accounts = @('perpl_eng', 'perpl_svc', 'pplx_svc')", t)

    def test_creation_writes_the_password_into_the_node_store(self) -> None:
        block = _common_function("Set-PerplAccountPassword")
        self.assertIn("$script:PerplAccounts[$Name] = $Password", block)
        self.assertIn("Write-PerplAccountSecret -Name $Name -Password $Password", block)
        self.assertIn("хранилищ", block)

    def test_registry_has_a_single_writer(self) -> None:
        """Реестр в памяти и хранилище пишутся одной функцией, не двумя путями."""
        rotation = _common_function("Get-PerplAccountPassword")
        self.assertIn("Set-PerplAccountPassword -Name $Name -Password $pw", rotation)
        self.assertNotIn("$script:PerplAccounts[$Name] = $pw", rotation)

    def test_known_password_reads_memory_and_store(self) -> None:
        block = _common_function("Get-PerplKnownAccountPassword")
        self.assertIn("$script:PerplAccounts.ContainsKey($Name)", block)
        self.assertIn("Read-PerplAccountSecret -Name $Name", block)

    def test_store_helpers_keep_the_node_format(self) -> None:
        path_block = _common_function("Get-PerplAccountSecretPath")
        self.assertIn("[System.IO.Path]::Combine($script:Root, 'state', 'secrets', $Name + '.bin')", path_block)
        blob = _common_function("ConvertTo-PerplAccountSecretBlob")
        self.assertIn("System.Security.Cryptography.ProtectedData]::Protect", blob)
        self.assertIn("DataProtectionScope]::CurrentUser", blob)
        self.assertIn("[Convert]::ToBase64String($blob)", blob)
        read_back = _common_function("ConvertFrom-PerplAccountSecretBlob")
        self.assertIn("System.Security.Cryptography.ProtectedData]::Unprotect", read_back)
        write_block = _common_function("Write-PerplAccountSecret")
        self.assertIn("Set-Content -LiteralPath $path -Value $b64 -Encoding ascii -NoNewline", write_block)
        self.assertIn("Read-PerplAccountSecret -Name $Name", write_block, "запись обязана проверяться обратным чтением")

    def test_secrets_step_takes_names_from_common_and_refuses_unknown(self) -> None:
        t = _module_text("07-secrets.ps1")
        self.assertIn("$accountSecrets = Get-PerplAccountSecretMap", t)
        self.assertNotIn("'perpl_eng' = 'PERPL_ENG_PASSWORD'", t)
        transfer = t.split("$storedAccounts = @()", 1)[1].split("$result.account_secrets", 1)[0]
        self.assertIn("Get-PerplKnownAccountPassword -Name $acct", transfer)
        self.assertNotIn("if ($pw) {", transfer, "тихий пропуск неизвестного пароля недопустим")
        self.assertIn("if (-not $pw) {", transfer)
        self.assertIn("throw", transfer)
        self.assertIn("'account password unknown: ' + $acct", transfer)

    def test_presence_report_does_not_repeat_secret_names(self) -> None:
        t = _module_text("07-secrets.ps1")
        self.assertNotIn("'PERPL_ENG_PASSWORD', 'PERPL_SVC_PASSWORD', 'PPLX_SVC_PASSWORD'", t)


class AccountPasswordVaultLiveTests(unittest.TestCase):
    """Живые проверки на настоящей логике реестра и хранилища."""

    def _root(self) -> Path:
        return Path(tempfile.mkdtemp(prefix="d57-"))

    def test_map_names_the_three_service_accounts(self) -> None:
        out = _run_ps(
            _harness(
                "$m = Get-PerplAccountSecretMap\n"
                "Write-Output ('MAP=' + (($m.Keys) -join ',') + '|' + (($m.Values) -join ','))\n",
                self._root(),
            )
        )
        self.assertIn("MAP=perpl_eng,perpl_svc,pplx_svc|PERPL_ENG_PASSWORD,PERPL_SVC_PASSWORD,PPLX_SVC_PASSWORD", out)

    def test_created_password_lands_in_the_store_and_survives_a_new_process(self) -> None:
        root = self._root()
        out = _run_ps(
            _harness(
                "Set-PerplAccountPassword -Name 'perpl_svc' -Password 'pw-created'\n"
                "$path = Get-PerplAccountSecretPath -Name 'PERPL_SVC_PASSWORD'\n"
                "Write-Output ('FILE=' + (Test-Path -LiteralPath $path))\n"
                "Write-Output ('MEMORY=' + (Get-PerplKnownAccountPassword -Name 'perpl_svc'))\n"
                "$script:PerplAccounts = @{}\n"
                "Write-Output ('RESUME=' + (Get-PerplKnownAccountPassword -Name 'perpl_svc'))\n",
                root,
            )
        )
        self.assertIn("FILE=True", out)
        self.assertIn("MEMORY=pw-created", out)
        self.assertIn("RESUME=pw-created", out)
        self.assertTrue((root / "state" / "secrets" / "PERPL_SVC_PASSWORD.bin").exists())

    def test_resume_does_not_rotate_a_password_that_is_in_the_store(self) -> None:
        root = self._root()
        out = _run_ps(
            _harness(
                "Set-PerplAccountPassword -Name 'perpl_svc' -Password 'pw-stored'\n"
                "$script:PerplAccounts = @{}\n"
                "$pw = Get-PerplAccountPassword -Name 'perpl_svc'\n"
                "Write-Output ('PW=' + $pw)\n"
                "Write-Output ('ROTATIONS=' + $script:Rotations)\n",
                root,
                services=1,
            )
        )
        self.assertIn("PW=pw-stored", out)
        self.assertIn("ROTATIONS=0", out)

    def test_unknown_password_is_rotated_once_and_stored(self) -> None:
        root = self._root()
        out = _run_ps(
            _harness(
                "$pw = Get-PerplAccountPassword -Name 'pplx_svc'\n"
                "Write-Output ('PW=' + $pw)\n"
                "Write-Output ('ROTATIONS=' + $script:Rotations)\n"
                "$script:PerplAccounts = @{}\n"
                "Write-Output ('RESUME=' + (Get-PerplKnownAccountPassword -Name 'pplx_svc'))\n",
                root,
            )
        )
        self.assertIn("ROTATIONS=1", out)
        parts = dict(line.split("=", 1) for line in out.splitlines() if "=" in line and line.isascii())
        self.assertEqual(parts.get("PW"), parts.get("RESUME"))
        self.assertTrue(parts.get("PW"))

    def test_rotation_is_refused_while_services_run_under_the_account(self) -> None:
        out = _run_ps(
            _harness(
                "Get-PerplAccountPassword -Name 'perpl_svc'\n"
                "Write-Output 'NOT_REACHED'\n",
                self._root(),
                services=1,
            )
        )
        self.assertIn("неизвестен (возобновление)", out)
        self.assertIn("perpl-vault", out)
        self.assertNotIn("NOT_REACHED", out)

    def test_store_read_of_a_stranger_account_is_absent_not_silent(self) -> None:
        out = _run_ps(
            _harness(
                "Write-Output ('KNOWN=' + [string](Get-PerplKnownAccountPassword -Name 'perpl_svc'))\n"
                "Set-PerplAccountPassword -Name 'stranger' -Password 'x'\n"
                "Write-Output 'NOT_REACHED'\n",
                self._root(),
            )
        )
        self.assertIn("KNOWN=", out)
        self.assertIn("stranger", out)
        self.assertIn("не входит в список служебных учёток", out)
        self.assertNotIn("NOT_REACHED", out)


class AccountPasswordOrderTests(unittest.TestCase):
    """Порядок записи: память, затем хранилище, и только потом смена пароля.

    Расширение D57 по вторичному аудиту: если пароль сначала меняется, а потом
    пишется в хранилище, обрыв между этими двумя действиями теряет пароль
    навсегда — ровно тот класс, из которого вырос дефект.
    """

    def test_rotation_records_the_password_in_the_store_before_the_change(self) -> None:
        out = _run_ps(
            _harness(
                "$global:Order = @()\n"
                "function Write-PerplAccountSecret { param([string]$Name, [string]$Password) "
                "$global:Order += ('store:' + [bool](Get-PerplKnownAccountPassword -Name $Name)) }\n"
                "function Set-LocalUser { [CmdletBinding()] param($Name, $Password) "
                "$global:Order += 'change' }\n"
                "[void](Get-PerplAccountPassword -Name 'perpl_svc')\n"
                "Write-Output ('ORDER=' + ($global:Order -join '|'))\n",
                Path(tempfile.mkdtemp(prefix="d57-")),
            )
        )
        self.assertIn("ORDER=store:True|change", out)

    def test_accounts_step_records_the_password_before_it_changes_the_account(self) -> None:
        t = _module_text("01-accounts.ps1")
        loop = t.split("foreach ($name in $accounts) {", 1)[1].split("# Право входа в пакетном режиме", 1)[0]
        record = loop.index("Set-PerplAccountPassword -Name $name -Password $password")
        self.assertLess(record, loop.index("Set-LocalUser -Name $name -Password $sec"))
        self.assertLess(record, loop.index("New-LocalUser -Name $name"))


class AccountPasswordResumeTests(unittest.TestCase):
    """Возобновление после обрыва в любой точке между 01 и приёмкой.

    Каждый прогон — отдельный процесс PowerShell: память первого процесса
    недоступна второму, поэтому проверяется именно живучесть пароля, а не
    поведение одной и той же области видимости.
    """

    def _root(self) -> Path:
        return Path(tempfile.mkdtemp(prefix="d57-"))

    def test_resume_between_one_and_seven_resolves_every_account_from_the_store(self) -> None:
        root = self._root()
        _run_ps(
            _harness(
                "foreach ($n in @('perpl_eng', 'perpl_svc', 'pplx_svc')) { "
                "Set-PerplAccountPassword -Name $n -Password ('pw-' + $n) }\n",
                root,
            )
        )
        out = _run_ps(
            _harness(
                "$m = Get-PerplAccountSecretMap\n"
                "foreach ($n in $m.Keys) { Write-Output ('PW_' + $n + '=' + (Get-PerplAccountPassword -Name $n)) }\n"
                "Write-Output ('ROTATIONS=' + $script:Rotations)\n",
                root,
                services=1,
            )
        )
        for account in ("perpl_eng", "perpl_svc", "pplx_svc"):
            self.assertIn("PW_" + account + "=pw-" + account, out)
        self.assertIn("ROTATIONS=0", out)

    def test_break_between_six_and_seven_creates_a_password_that_survives(self) -> None:
        root = self._root()
        _run_ps(
            _harness(
                "foreach ($n in @('perpl_eng', 'perpl_svc')) { "
                "Set-PerplAccountPassword -Name $n -Password ('pw-' + $n) }\n",
                root,
            )
        )
        first = _run_ps(
            _harness(
                "$pw = Get-PerplAccountPassword -Name 'pplx_svc'\n"
                "Write-Output ('PW=' + $pw)\n"
                "Write-Output ('ROTATIONS=' + $script:Rotations)\n",
                root,
            )
        )
        parts = dict(line.split("=", 1) for line in first.splitlines() if "=" in line and line.isascii())
        self.assertEqual(parts.get("ROTATIONS"), "1")
        self.assertTrue(parts.get("PW"))
        second = _run_ps(
            _harness(
                "Write-Output ('RESUME=' + (Get-PerplAccountPassword -Name 'pplx_svc'))\n"
                "Write-Output ('ROTATIONS=' + $script:Rotations)\n",
                root,
                services=1,
            )
        )
        self.assertIn("RESUME=" + parts["PW"], second)
        self.assertIn("ROTATIONS=0", second)

    def test_resume_after_eight_serves_late_steps_from_the_store(self) -> None:
        """Шаги после 08 берут пароль perpl_svc тем же чтением, что проверен выше."""
        for name in ("08-prefect.ps1", "09-limit.ps1", "10-watchdogs.ps1", "11-tunnel.ps1"):
            self.assertIn("Get-PerplAccountPassword -Name", _module_text(name), name)
        root = self._root()
        _run_ps(_harness("Set-PerplAccountPassword -Name 'perpl_svc' -Password 'pw-after-08'\n", root))
        out = _run_ps(
            _harness(
                "Write-Output ('PW=' + (Get-PerplAccountPassword -Name 'perpl_svc'))\n"
                "Write-Output ('ROTATIONS=' + $script:Rotations)\n",
                root,
                services=1,
            )
        )
        self.assertIn("PW=pw-after-08", out)
        self.assertIn("ROTATIONS=0", out)


if __name__ == "__main__":
    unittest.main()
