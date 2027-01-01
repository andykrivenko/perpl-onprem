"""Профиль узла: SID службы читается с узла, пути передаются хеш-таблицей (D61).

Два отказа шага 13-profile. Два места, оба чинятся в модуле:

- Get-PerplProfileServiceSid переводил имя учётной записи службы через
  NTAccount. Win32_Service отдаёт локальную учётку как '.\\perpl_svc', а такая
  форма в NTAccount не переводится вовсе, поэтому профиль падал на первой же
  службе. Рабочий образец уже есть в 06-agentsecrets.ps1: SID берётся из
  локальной базы учётных записей по голому имени, а не из имени.
- пути узла собирались как [ordered]@{} и уходили в New-PerplNodeProfile,
  который объявлен как [hashtable] и проверяет -is [hashtable]. Порядок
  Dictionary не является хеш-таблицей, поэтому шаг падал на разборе фактов.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "installer" / "fok" / "modules" / "13-profile.ps1"
COMMON = ROOT / "installer" / "fok" / "common.psm1"


def _text() -> str:
    return MODULE.read_bytes().decode("ascii")


class ServiceSidTests(unittest.TestCase):
    """SID учётной записи службы берётся с узла, а не переводится из имени."""

    def test_local_account_sid_is_read_from_the_local_user_database(self) -> None:
        text = _text()
        self.assertIn("if ($bare.StartsWith('.\\')) { $bare = $bare.Substring(2) }", text)
        self.assertIn("$user = Get-LocalUser -Name $bare", text)
        self.assertIn("return [string]$user.SID.Value", text)
        self.assertLess(
            text.index("Get-LocalUser -Name $bare"),
            text.index("NTAccount($StartName)"),
            "локальное имя обязано разрешаться до перевода через NTAccount",
        )

    def test_only_a_qualified_name_goes_through_ntaccount(self) -> None:
        text = _text()
        self.assertIn("if ($bare -notmatch '\\\\') {", text)
        self.assertIn("New-Object System.Security.Principal.NTAccount($StartName)", text)

    def test_unknown_or_untranslatable_account_stops_the_step_by_name(self) -> None:
        text = _text()
        self.assertIn("is not found, its SID cannot be read", text)
        self.assertIn("is not translated: ", text)

    def test_well_known_service_sids_stay_fixed(self) -> None:
        text = _text()
        self.assertIn("'LocalSystem' { return 'S-1-5-18' }", text)
        self.assertIn("'NT AUTHORITY\\LocalService' { return 'S-1-5-19' }", text)
        self.assertIn("'NT AUTHORITY\\NetworkService' { return 'S-1-5-20' }", text)


class ProfilePathsTypeTests(unittest.TestCase):
    """Пути узла уходят в разбор фактов хеш-таблицей."""

    def test_paths_are_built_as_a_plain_hashtable(self) -> None:
        text = _text()
        self.assertIn("$paths = @{", text)
        self.assertNotIn("$paths = [ordered]@{", text)

    def test_ordered_dictionary_is_kept_only_for_internal_iteration_order(self) -> None:
        # Карта служба -> компонент остаётся [ordered]: по ней задаётся порядок
        # обхода служб при сборке service_map. В факты она не попадает, поэтому
        # это единственный [ordered] в модуле.
        text = _text()
        self.assertEqual(text.count("[ordered]@{"), 1, "упорядоченный словарь остался только у карты компонентов")
        self.assertIn("$components = [ordered]@{", text)
        self.assertNotIn("[ordered]@{ install_root", text)

    def test_ordered_dictionary_is_not_a_hashtable(self) -> None:
        pwsh = shutil.which("pwsh") or ("/tmp/pwsh/pwsh" if Path("/tmp/pwsh/pwsh").exists() else None)
        if pwsh is None:
            self.skipTest("pwsh недоступен: тип словаря не проверяется живьём")
        body = (
            "Write-Output ('ordered_is_hashtable=' + ([ordered]@{} -is [hashtable]))\n"
            "Write-Output ('plain_is_hashtable=' + (@{} -is [hashtable]))\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "probe.ps1"
            script.write_text("$ErrorActionPreference = 'Stop'\n" + body, encoding="utf-8")
            proc = subprocess.run(
                [pwsh, "-NoProfile", "-File", str(script)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr[:400])
        self.assertIn("ordered_is_hashtable=False", proc.stdout)
        self.assertIn("plain_is_hashtable=True", proc.stdout)


class CommonContractTests(unittest.TestCase):
    """Контракт разбора фактов, на который опирается починка."""

    def test_node_profile_still_requires_a_hashtable(self) -> None:
        text = COMMON.read_bytes().decode("utf-8-sig")
        self.assertIn('if (-not ($pathFacts -is [hashtable])) { throw "node profile: paths must be a hashtable" }', text)
        self.assertIn("foreach ($k in ($pathFacts.Keys | Sort-Object))", text)


if __name__ == "__main__":
    unittest.main()
