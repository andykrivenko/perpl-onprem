"""Откат службы nssm: сначала остановка, потом снятие, с проверкой кода (D62).

Install-PerplCmdService создаёт службы prefect, worker, engine и bridge. Его
откат был зарегистрирован как голый `nssm remove ... confirm`: работающая служба
не останавливалась, код возврата не проверялся. Откат оставлял службу, которую
следующая попытка не может ни создать, ни снять, а неудачное снятие выглядело
как чистый откат. Образец починки уже есть в common.psm1 (D43): остановка
службы перед снятием регистрации и проверка кода возврата.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "installer" / "fok" / "modules"
COMMON = ROOT / "installer" / "fok" / "common.psm1"


def _module(name: str) -> str:
    return (MODULES / name).read_bytes().decode("utf-8-sig", errors="replace")


class CommandServiceRollbackTests(unittest.TestCase):
    """Откат создания службы останавливает её и проверяет код возврата."""

    def test_rollback_stops_the_service_before_removing_it(self) -> None:
        text = _module("08-prefect.ps1")
        self.assertIn(
            "Register-PerplRollback -Undo { param($np, $sn) Stop-PerplServiceForRemoval -Name $sn | Out-Null; & $np remove $sn confirm | Out-Null; if ($LASTEXITCODE -ne 0)",
            text,
        )

    def test_rollback_names_the_failed_removal(self) -> None:
        text = _module("08-prefect.ps1")
        self.assertIn('throw "nssm remove $sn confirm returned exit code $LASTEXITCODE"', text)

    def test_no_nssm_removal_rollback_is_registered_without_a_stop(self) -> None:
        offenders = []
        for path in sorted(list(MODULES.glob("*.ps1")) + [COMMON, ROOT / "installer" / "fok" / "install-fok.ps1"]):
            if not path.exists():
                continue
            text = path.read_bytes().decode("utf-8-sig", errors="replace")
            for match in re.finditer(r"Register-PerplRollback -Undo \{ param\(\$np, \$sn\) ([^\n]*)", text):
                body = match.group(1)
                if "remove" in body and "Stop-PerplServiceForRemoval -Name $sn" not in body:
                    offenders.append(f"{path.name}: {body[:80]}")
        self.assertEqual(offenders, [], "снятие службы без остановки: " + "; ".join(offenders))


class FourServicesShareOneRollbackTests(unittest.TestCase):
    """prefect, worker, engine и bridge создаются одной функцией."""

    def test_bridge_and_engine_reuse_the_command_service(self) -> None:
        self.assertIn("Install-PerplCmdService -NssmPath $nssm -ServiceName $name", _module("09-bridge.ps1"))
        self.assertIn("Install-PerplCmdService -NssmPath $nssm -ServiceName $name", _module("09-engine.ps1"))

    def test_prefect_and_worker_go_through_the_same_function(self) -> None:
        text = _module("08-prefect.ps1")
        self.assertIn("function Install-PerplCmdService {", text)
        self.assertIn("$r = Install-PerplCmdService -NssmPath $nssm -ServiceName $n", text)

    def test_common_service_installer_keeps_the_same_pattern(self) -> None:
        text = COMMON.read_bytes().decode("utf-8-sig")
        self.assertIn("Register-PerplRollback -Undo { param($np, $sn) Stop-PerplServiceForRemoval -Name $sn | Out-Null; & $np remove $sn confirm | Out-Null; if ($LASTEXITCODE -ne 0)", text)

    def test_stop_for_removal_is_still_exported(self) -> None:
        text = COMMON.read_bytes().decode("utf-8-sig")
        self.assertIn("function Stop-PerplServiceForRemoval {", text)
        self.assertIn("Stop-PerplServiceForRemoval", text.split("Export-ModuleMember")[1])


if __name__ == "__main__":
    unittest.main()
