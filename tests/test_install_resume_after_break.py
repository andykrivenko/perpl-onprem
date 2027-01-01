"""Оборванный прогон: отказ по имени вместо тихого возобновления (D64).

Откат и его стек живут в памяти процесса установки. После обрыва откатить
сделанное прежним прогоном нечем, а журнал помнит только факты шагов. Выбранный
путь — не переносить стек отката на диск (это переделка всех сорока регистраций
откатa), а машинно запретить возобновление оборванного прогона: установка
отказывает, называя шаг, службы стека на портах и путь восстановления. Иначе
повтор выходил кодом 2 на собственных портах с сообщением «порт занят».

Второе: списки отсутствующих значений и признак «движок без ключа» жили только
в переменных прогона. При возобновлении шаг 08 или 09 пропускается как зелёный,
и итоговое сообщение о них молчало. Теперь они читаются из журнала.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / "installer" / "fok" / "common.psm1"
ORCHESTRATOR = ROOT / "installer" / "fok" / "install-fok.ps1"
MODULES = ROOT / "installer" / "fok" / "modules"


def _common_text() -> str:
    return COMMON.read_bytes().decode("utf-8-sig")


def _orchestrator_text() -> str:
    return ORCHESTRATOR.read_bytes().decode("utf-8-sig")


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


class InterruptedRunTests(unittest.TestCase):
    """Оборванный прогон виден по журналу, зелёный и красный — нет."""

    def test_a_step_started_without_a_result_is_the_interrupted_one(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-PerplJournal -Event start -Step 'prefect'\n"
            "Write-Output ('s=' + [string](Get-PerplInterruptedStep))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("s=prefect", out)

    def test_a_finished_step_is_not_interrupted(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-PerplJournal -Event start -Step 'prefect'\n"
            "Write-PerplJournal -Event ok -Step 'prefect'\n"
            "Write-Output ('s=' + [string](Get-PerplInterruptedStep))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("s=\n", out + "\n")

    def test_a_red_step_is_not_an_interrupted_run(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-PerplJournal -Event start -Step 'bridge'\n"
            "Write-PerplJournal -Event fail -Step 'bridge' -Data @{ error = 'x' }\n"
            "Write-PerplJournal -Event rollback -Step 'rollback#0' -Data @{ result = 'ok' }\n"
            "Write-Output ('s=' + [string](Get-PerplInterruptedStep))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("s=\n", out + "\n")


class MissingValuesSurviveResumeTests(unittest.TestCase):
    """Списки отсутствующих значений и признак без ключа читаются из журнала."""

    def test_absent_optional_markers_are_read_back_from_the_journal(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-PerplJournal -Event info -Step 'prefect' -Data @{ absent_optional = @('perpl-prefect:FOO') }\n"
            "Write-PerplJournal -Event info -Step 'engine' -Data @{ absent_optional = @('perpl-engine:BAR') }\n"
            "Write-Output ('l=' + ((Get-PerplRecordedList -Field 'absent_optional') -join ','))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("l=perpl-prefect:FOO,perpl-engine:BAR", out)

    def test_absent_optional_markers_without_a_record_stay_empty(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-Output ('l=' + ((Get-PerplRecordedList -Field 'absent_optional') -join ','))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("l=\n", out + "\n")

    def test_engine_without_a_model_key_is_read_back_from_the_journal(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-Output ('m=' + [string](Get-PerplRecordedEngineModelWithoutKey))\n"
            "Write-PerplJournal -Event info -Step 'engine' -Data @{ model_alive = $false }\n"
            "Write-Output ('m2=' + [string](Get-PerplRecordedEngineModelWithoutKey))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("m=False", out)
        self.assertIn("m2=True", out)


class OrchestratorRefusalTests(unittest.TestCase):
    """Установка отказывает по имени и называет путь восстановления."""

    def test_the_refusal_names_the_step_and_the_recovery_path(self) -> None:
        text = _orchestrator_text()
        self.assertIn("$interruptedStep = Get-PerplInterruptedStep", text)
        self.assertIn("прогон установки оборван посреди шага", text)
        self.assertIn("Восстановление: снять установку (uninstall-fok.ps1) и поставить заново", text)
        self.assertIn("Fail-BeforeStart ('прогон установки оборван", text)

    def test_the_refusal_names_the_services_holding_the_ports(self) -> None:
        text = _orchestrator_text()
        self.assertIn("Get-PerplStackPortHolders -Ports @($cfg.ports_check)", text)
        self.assertIn("Порты стека сейчас ", text)

    def test_the_refusal_precedes_the_port_check(self) -> None:
        text = _orchestrator_text()
        self.assertLess(
            text.index("$interruptedStep = Get-PerplInterruptedStep"),
            text.index("Assert-PerplPortFree -Port ([int]$cp)"),
            "отказ после проверки портов снова даст код 2 на собственных портах",
        )

    def test_the_semantics_are_documented_in_the_orchestrator_header(self) -> None:
        text = _orchestrator_text()
        self.assertIn("Оборванный прогон (шаг с журнальным следом start без ok/fail) не возобновляется", text)

    def test_the_final_report_reads_the_journal(self) -> None:
        text = _orchestrator_text()
        self.assertIn("Get-PerplRecordedList -Field 'absent_optional'", text)
        self.assertIn("Get-PerplRecordedEngineModelWithoutKey", text)


class JournalRecordsTheListsTests(unittest.TestCase):
    """Шаги 08 и 09 пишут список отсутствующих значений в журнал."""

    def test_prefect_step_records_its_absent_markers(self) -> None:
        text = (MODULES / "08-prefect.ps1").read_bytes().decode("ascii")
        self.assertIn("Write-PerplJournal -Event info -Step 'prefect' -Data @{ absent_optional = @($absentOptional) }", text)

    def test_engine_step_records_its_absent_markers(self) -> None:
        text = (MODULES / "09-engine.ps1").read_bytes().decode("utf-8-sig")
        self.assertIn("Write-PerplJournal -Event info -Step 'engine' -Data @{ absent_optional = @($absentOptional) }", text)


class CommonExportsTests(unittest.TestCase):
    """Новые функции объявлены к экспорту: их зовёт оркестратор."""

    def test_new_functions_are_exported(self) -> None:
        text = _common_text()
        exported = text.split("Export-ModuleMember")[1]
        for name in (
            "Get-PerplInterruptedStep",
            "Get-PerplStackPortHolders",
            "Get-PerplRecordedList",
            "Get-PerplRecordedEngineModelWithoutKey",
        ):
            self.assertIn(name, exported, name)


if __name__ == "__main__":
    unittest.main()
